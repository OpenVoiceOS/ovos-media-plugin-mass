"""Events of ``MAssOCPAudioService`` on the fake client, one rule per test."""
import threading
import unittest

from ovos_plugin_manager.templates.media import PlaybackEvent
from py_music_assistant import SimpleHTTPMusicAssistantClient

from fake_mass import FakeMass, make_backend, settle, watcher_threads

A = "library://track/1"
B = "library://track/2"
START, END, ERROR = PlaybackEvent.TRACK_START, PlaybackEvent.END_OF_MEDIA, PlaybackEvent.ERROR


class Recorder:
    def __init__(self):
        self.events = []
        self.cond = threading.Condition()

    def __call__(self, event, **data):
        with self.cond:
            self.events.append((event, data.get("uri")))
            self.cond.notify_all()

    def wait(self, count, timeout=2.0):
        with self.cond:
            return self.cond.wait_for(lambda: len(self.events) >= count, timeout)


class EventTest(unittest.TestCase):
    def setUp(self):
        self.fake = FakeMass()
        self.backend = make_backend(self.fake)
        self.rec = Recorder()
        self.backend.bind_event_reporter(self.rec)
        self.addCleanup(lambda: self.assertEqual(watcher_threads(), []))
        self.addCleanup(self.backend.shutdown)

    def start(self, uri):
        self.backend.load_track(uri)
        self.backend.play()
        count = len(self.rec.events) + 1
        self.assertTrue(self.rec.wait(count), self.rec.events)
        self.assertEqual(self.rec.events[-1], (START, uri))

    def settle(self):
        settle(self.backend, self.fake)


class TestStart(EventTest):
    def test_play_reports_nothing_and_a_later_poll_confirms(self):
        self.fake.holding = True
        self.backend.load_track(A)
        self.backend.play()
        self.fake.wait_polls(2)
        self.assertEqual(self.rec.events, [])
        self.fake.holding = False
        self.assertTrue(self.rec.wait(1))
        self.settle()
        self.assertEqual(self.rec.events, [(START, A)])

    def test_no_start_within_timeout_is_one_error(self):
        self.backend.start_timeout = 0.05
        self.fake.holding = True
        self.backend.load_track(A)
        self.backend.play()
        self.assertTrue(self.rec.wait(1))
        self.backend._watcher.join(2)
        self.fake.holding = False
        self.fake.wait_polls(0)
        self.assertEqual(self.rec.events, [(ERROR, A)])

    def test_lost_server_while_start_awaited_is_error(self):
        self.fake.holding = True
        self.backend.load_track(A)
        self.backend.play()
        self.fake.lost = True
        self.assertTrue(self.rec.wait(1))
        self.backend._watcher.join(2)
        self.assertEqual(self.rec.events, [(ERROR, A)])

    def test_switch_while_old_track_plays(self):
        """The known limit ISSUE-start-not-tied-to-track: when the player
        still plays the old track, the first poll after play_media shows
        "playing", so TRACK_START names the asked uri while the old track
        is audible."""
        self.start(A)
        self.fake.switch_keeps_playing = True
        self.fake.start_after_polls = 1000  # the new track is never audible
        audible = []
        self.backend.bind_event_reporter(
            lambda event, **data: (audible.append(self.fake.audible), self.rec(event, **data)))
        self.backend.load_track(B)
        self.backend.play()
        self.assertTrue(self.rec.wait(2))
        self.settle()
        self.assertEqual(self.rec.events, [(START, A), (START, B)])
        self.assertEqual(audible, [A])


class TestEnd(EventTest):
    def test_end_goes_through_report_track_end_once(self):
        calls = []
        original = self.backend.report_track_end
        self.backend.report_track_end = lambda **kw: (calls.append(kw), original(**kw))
        self.start(A)
        self.fake.state = "idle"
        self.assertTrue(self.rec.wait(2))
        self.settle()
        self.assertEqual(calls, [{"uri": A, "error": None}])
        self.assertEqual(self.rec.events, [(START, A), (END, A)])

    def test_known_duration_ends_while_server_shows_playing(self):
        self.fake.tracks[A] = {"name": "a", "duration": 0.05}
        self.start(A)
        self.assertTrue(self.rec.wait(2))
        self.assertEqual(self.rec.events, [(START, A), (END, A)])
        self.assertEqual(self.fake.state, "playing")

    def test_lost_server_while_playing_is_error(self):
        self.start(A)
        self.fake.lost = True
        self.assertTrue(self.rec.wait(2))
        self.settle()
        self.assertEqual(self.rec.events, [(START, A), (ERROR, A)])

    def test_replaced_play_watcher_ends_and_reports_nothing(self):
        self.start(A)
        first = self.backend._watcher
        self.fake.holding = True
        self.backend.load_track(B)
        self.backend.play()
        first.join(2)
        self.assertFalse(first.is_alive())
        self.fake.wait_polls(3)
        self.assertEqual(self.rec.events, [(START, A)])

    def test_stop_returns_bool_and_reports_nothing(self):
        self.assertIs(self.backend.stop(), False)
        self.start(A)
        self.assertIs(self.backend.stop(), True)
        self.backend._watcher.join(2)
        self.assertEqual(self.rec.events, [(START, A)])
        self.assertIn(("stop",), self.fake.calls)


class TestPause(EventTest):
    def test_own_pause_is_not_reported(self):
        self.start(A)
        self.settle()
        self.backend.pause()
        self.settle()
        self.backend.resume()
        self.settle()
        self.assertEqual(self.rec.events, [(START, A)])
        self.assertEqual(self.fake.calls.count(("play_pause",)), 1)

    def test_pause_from_outside_is_reported(self):
        self.start(A)
        self.fake.state = "paused"
        self.assertTrue(self.rec.wait(2))
        self.fake.state = "playing"
        self.assertTrue(self.rec.wait(3))
        self.assertEqual(self.rec.events, [(START, A), (PlaybackEvent.PAUSED, A),
                                           (PlaybackEvent.RESUMED, A)])


class TestPosition(EventTest):
    def test_position_trio(self):
        self.assertIsNone(self.backend.get_track_length())
        self.assertIsNone(self.backend.get_track_position())
        self.start(A)
        self.assertEqual(self.backend.get_track_length(), -1)
        self.assertGreaterEqual(self.backend.get_track_position(), 0)
        self.backend.stop()
        self.assertIsNone(self.backend.get_track_length())

    def test_known_length_in_ms(self):
        self.fake.tracks[A] = {"name": "a", "duration": 200}
        self.start(A)
        self.assertEqual(self.backend.get_track_length(), 200000)

    def test_seek(self):
        self.assertTrue(self.backend.can_seek)
        self.assertTrue(callable(SimpleHTTPMusicAssistantClient.player_command_seek))
        self.start(A)
        self.backend.set_track_position(42500)
        self.assertIn(("seek", 42), self.fake.calls)


class TestSupportedUris(EventTest):
    def test_available_player(self):
        self.assertEqual(self.backend.supported_uris(), ["library"])

    def test_unavailable_player(self):
        self.fake.available = False
        self.assertEqual(self.backend.supported_uris(), [])
