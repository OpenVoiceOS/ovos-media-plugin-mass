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
        """The known limit of issue #14: when the player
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


class TestPauseGuards(EventTest):
    """F2: pause() and resume() decide from the state that the plugin asked for."""

    def commands(self):
        return [c for c in self.fake.calls if c in (("play_pause",), ("play",))]

    def test_pause_then_resume_inside_one_poll_interval(self):
        self.start(A)
        self.settle()
        self.backend.poll_interval = 0.2
        self.settle()
        self.backend.pause()
        self.backend.resume()
        self.backend.poll_interval = 0.01
        self.settle()
        self.assertEqual(self.commands(), [("play_pause",), ("play",)])
        self.assertEqual(self.fake.state, "playing")
        self.assertEqual(self.rec.events, [(START, A)])

    def test_pause_two_times_sends_one_toggle(self):
        self.start(A)
        self.backend.pause()
        self.backend.pause()
        self.settle()
        self.assertEqual(self.commands(), [("play_pause",)])
        self.assertEqual(self.fake.state, "paused")

    def test_resume_two_times_sends_one_play(self):
        self.start(A)
        self.backend.pause()
        self.backend.resume()
        self.backend.resume()
        self.settle()
        self.assertEqual(self.commands(), [("play_pause",), ("play",)])

    def test_resume_with_no_pause_sends_nothing(self):
        self.start(A)
        self.backend.resume()
        self.settle()
        self.assertEqual(self.commands(), [])

    def test_no_queue_leaves_the_state(self):
        self.start(A)
        self.fake.queue_none = True
        self.backend.pause()
        self.assertEqual(self.commands(), [])
        self.fake.queue_none = False
        self.backend.pause()
        self.assertEqual(self.commands(), [("play_pause",)])


class TestClockWhilePaused(EventTest):
    """F3: the local clock does not end a paused track."""

    def test_seek_while_paused_keeps_the_target(self):
        self.fake.tracks[A] = {"name": "a", "duration": 100}
        self.start(A)
        self.backend.pause()
        self.backend.set_track_position(99500)
        self.settle()
        self.assertEqual(self.backend.get_track_position(), 99000)
        self.assertEqual(self.rec.events, [(START, A)])

    def test_outside_pause_before_the_end_does_not_end(self):
        self.fake.tracks[A] = {"name": "a", "duration": 0.15}
        self.start(A)
        self.fake.state = "paused"
        self.assertTrue(self.rec.wait(2))
        self.assertEqual(self.rec.events[-1], (PlaybackEvent.PAUSED, A))
        self.backend.tracker.seek(0.14)  # 10 ms before the end
        self.fake.wait_polls(20)  # 200 ms of polls while paused
        self.assertEqual(self.rec.events, [(START, A), (PlaybackEvent.PAUSED, A)])
        self.fake.state = "playing"
        self.assertTrue(self.rec.wait(4))
        self.assertEqual(self.rec.events[2:], [(PlaybackEvent.RESUMED, A), (END, A)])


    def test_paused_poll_past_the_duration_does_not_end(self):
        self.fake.tracks[A] = {"name": "a", "duration": 100}
        self.start(A)
        self.fake.state = "paused"
        self.backend.tracker.seek(100)
        self.assertTrue(self.rec.wait(2))
        self.fake.wait_polls(5)
        self.assertEqual(self.rec.events, [(START, A), (PlaybackEvent.PAUSED, A)])


class TestStartPerPlay(EventTest):
    """F4: a start belongs to one play."""

    def test_play_between_poll_and_start_report(self):
        self.backend.load_track(A)

        def replace():
            self.backend.load_track(B)
            self.backend.play()

        self.fake.start_after_polls = 1
        self.fake.switch_keeps_playing = True
        self.fake.on_read = replace
        self.backend.play()
        self.assertTrue(self.rec.wait(1))
        self.settle()
        self.assertEqual(self.rec.events, [(START, B)])


class TestExactValues(EventTest):
    """F5."""

    def test_refused_stop_keeps_the_play(self):
        self.start(A)
        self.fake.refuse_stop = True
        self.assertIs(self.backend.stop(), False)
        self.assertEqual(self.backend.get_track_length(), -1)
        self.assertTrue(self.backend._watcher.is_alive())
        self.fake.refuse_stop = False
        self.assertIs(self.backend.stop(), True)

    def test_position_in_milliseconds(self):
        self.fake.tracks[A] = {"name": "a", "duration": 100}
        self.start(A)
        self.backend.pause()
        self.backend.set_track_position(42500)
        self.assertEqual(self.backend.get_track_position(), 42000)

    def test_volume_commands(self):
        self.backend.lower_volume()
        self.backend.restore_volume()
        self.assertEqual(self.fake.calls, [("volume_down",), ("volume_up",)])

    def test_none_player_state_gives_no_uris(self):
        self.fake.state_none = True
        self.assertEqual(self.backend.supported_uris(), [])


class TestNoReportUnderLock(EventTest):
    """F10: no report and no HTTP command while the plugin lock is held."""

    def tearDown(self):
        # a deadlock must fail the test, not hang the run
        for gate in [*getattr(self, "gates", []), self.fake.pause_gate]:
            if gate:
                gate.set()

    def doCleanups(self):
        shutdown = threading.Thread(target=super().doCleanups, daemon=True)
        shutdown.start()
        shutdown.join(5)
        self.assertFalse(shutdown.is_alive(), "cleanup hangs: deadlock")

    def test_late_start_stop_and_next_play_from_the_end(self):
        """The host stops while the start is held; the player starts while
        the stop command is in flight, so the template stops the late start
        with a slow second stop; the watcher sees the stop applied and the
        end opens the next play on the watcher thread."""
        def reporter(event, **data):
            self.rec(event, **data)
            if event is PlaybackEvent.STOPPED:
                self.backend.load_track(B)
                self.backend.play()

        self.backend.bind_event_reporter(reporter)
        self.fake.holding = True
        self.backend.load_track(A)
        self.backend.play()
        first_watcher = self.backend._watcher
        first_stop, late_stop = threading.Event(), threading.Event()
        self.gates = [first_stop, late_stop]
        self.fake.stop_steps = [(False, first_stop), (True, late_stop)]
        stopper = threading.Thread(target=self.backend.stop, daemon=True)
        stopper.start()
        while ("stop",) not in self.fake.calls:
            stopper.join(0.005)
        self.fake.holding = False  # the player starts during the stop
        self.assertTrue(self.rec.wait(1), self.rec.events)  # STOPPED from the watcher
        late = [t for t in threading.enumerate() if t.name == "MediaBackend-late-stop"]
        # The server applies the first stop before the play of B arrives.
        first_stop.set()
        stopper.join(3)
        late_stop.set()
        for thread in [stopper, first_watcher, *late]:
            thread.join(3)
            self.assertFalse(thread.is_alive(), f"{thread.name} waits for ever")
        self.assertTrue(self.rec.wait(2), self.rec.events)
        self.assertEqual(self.rec.events, [(PlaybackEvent.STOPPED, A), (START, B)])

    def _open_b_from_error(self, event, **data):
        self.rec(event, **data)
        if event is ERROR and data.get("uri") == A:
            self.fake.lost = False
            self.backend.load_track(B)
            self.backend.play()

    def test_next_play_from_the_error_of_a_failed_play_media(self):
        self.backend.bind_event_reporter(self._open_b_from_error)
        self.fake.fail_play = RuntimeError("player_queues/play_media failed")
        self.backend.load_track(A)
        host = threading.Thread(target=self.backend.play, daemon=True)
        host.start()
        host.join(3)
        self.assertFalse(host.is_alive(), "play() waits for ever")
        self.assertTrue(self.rec.wait(2), self.rec.events)
        self.assertEqual(self.rec.events, [(ERROR, A), (START, B)])

    def test_next_play_from_the_error_of_a_lost_server(self):
        self.backend.bind_event_reporter(self._open_b_from_error)
        self.start(A)
        first_watcher = self.backend._watcher
        self.fake.lost = True
        first_watcher.join(3)
        self.assertFalse(first_watcher.is_alive(), "the watcher of A waits for ever")
        self.assertTrue(self.rec.wait(3), self.rec.events)
        self.assertEqual(self.rec.events, [(START, A), (ERROR, A), (START, B)])

    def test_late_stop_command_does_not_end_the_next_play(self):
        """The stop of A is in flight when the host opens B. The fake
        applies each command in the order it receives it, as a server does:
        the stop is applied when it arrives, its answer is held, and the
        play_media of B comes after it, so B plays."""
        self.start(A)
        gate = threading.Event()
        self.gates = [gate]
        self.fake.stop_steps = [(True, gate)]
        stopper = threading.Thread(target=self.backend.stop, daemon=True)
        stopper.start()
        while ("stop",) not in self.fake.calls:
            stopper.join(0.005)
        self.backend.load_track(B)
        self.backend.play()
        second_watcher = self.backend._watcher
        gate.set()
        stopper.join(3)
        self.assertFalse(stopper.is_alive())
        self.assertTrue(self.rec.wait(2), self.rec.events)
        self.assertEqual(self.rec.events, [(START, A), (START, B)])
        self.assertTrue(self.backend._live)
        self.assertTrue(second_watcher.is_alive())

    def test_blocked_reporter_does_not_block_stop(self):
        release = threading.Event()

        def reporter(event, **data):
            self.rec(event, **data)
            release.wait(3)

        self.backend.bind_event_reporter(reporter)
        self.backend.load_track(A)
        self.backend.play()
        self.assertTrue(self.rec.wait(1))  # the watcher is inside the report
        stopper = threading.Thread(target=self.backend.stop, daemon=True)
        stopper.start()
        stopper.join(1)
        alive = stopper.is_alive()
        release.set()
        self.assertFalse(alive, "stop() waits for the reporter")

    def test_stop_returns_while_pause_command_in_flight(self):
        self.start(A)
        self.fake.pause_gate = threading.Event()
        pauser = threading.Thread(target=self.backend.pause, daemon=True)
        pauser.start()
        while ("play_pause",) not in self.fake.calls:
            pauser.join(0.005)
        stopper = threading.Thread(target=self.backend.stop, daemon=True)
        stopper.start()
        stopper.join(1)
        alive = stopper.is_alive()
        self.fake.pause_gate.set()
        pauser.join(2)
        self.assertFalse(alive, "stop() waits for the pause command")


class TestPendingState(EventTest):
    """F9: the pending state covers only the first poll after a command."""

    def test_outside_resume_after_own_pause(self):
        self.start(A)
        self.settle()
        self.backend.poll_interval = 0.2
        self.settle()
        self.backend.pause()  # the server applies it at once
        self.fake.state = "playing"  # the Music Assistant app resumes
        self.backend.poll_interval = 0.01
        self.assertTrue(self.rec.wait(2), self.rec.events)
        self.assertEqual(self.rec.events, [(START, A), (PlaybackEvent.RESUMED, A)])
        self.backend.pause()
        self.assertEqual(self.fake.calls.count(("play_pause",)), 2)

    def test_stale_first_poll_reports_nothing(self):
        self.start(A)
        self.fake.ignore_pause = True
        self.backend.pause()
        self.fake.wait_polls(1)  # the first poll still shows "playing"
        self.fake.state = "paused"  # the server applies the pause late
        self.fake.wait_polls(4)
        self.assertEqual(self.rec.events, [(START, A)])
