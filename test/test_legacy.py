"""The legacy ovos-audio adapter, loaded through ``load_service``."""
import threading
import unittest
from unittest.mock import patch

from ovos_utils.fakebus import FakeBus

from ovos_media_plugin_mass import audio
from fake_mass import FakeMass, watcher_threads

URI = "library://track/1"


class TestLegacyAdapter(unittest.TestCase):
    def test_load_service_and_play(self):
        fake = FakeMass()
        config = {"backends": {"mass": {"type": "ovos_mass", "active": True,
                                        "url": "http://mass.invalid:8095",
                                        "identifier": "player-1"}}}
        with patch.object(audio, "SimpleHTTPMusicAssistantClient", return_value=fake):
            services = audio.load_service(config, FakeBus())
        self.assertEqual(len(services), 1)
        service = services[0]
        service.poll_interval = 0.01
        self.addCleanup(service.shutdown)
        started = []
        service.set_track_start_callback(started.append)
        self.assertEqual(service.supported_uris(), ["library"])
        service.load_track(URI)
        service.play()
        self.assertEqual(fake.calls, [("play_media", URI)])
        self.assertEqual(started, [URI])
        self.assertTrue(service.stop())
        self.assertFalse(service.stop())
        self.assertEqual(started, [URI, None])
        self.assertEqual(fake.calls[-1], ("stop",))

    def test_no_backend_configured(self):
        self.assertEqual(audio.load_service({"backends": {}}, FakeBus()), [])


class TestLegacyEnd(unittest.TestCase):
    """F1: one None callback for each ended or stopped play."""

    def setUp(self):
        self.fake = FakeMass()
        with patch.object(audio, "SimpleHTTPMusicAssistantClient", return_value=self.fake):
            self.service = audio.MAssAudioService(
                {"url": "http://mass.invalid:8095", "identifier": "player-1"}, FakeBus())
        self.service.poll_interval = 0.01
        self.started = []
        self.ended = threading.Event()
        self.service.set_track_start_callback(self.callback)
        self.addCleanup(lambda: self.assertEqual(watcher_threads(), []))
        self.addCleanup(self.service.shutdown)

    def callback(self, uri):
        self.started.append(uri)
        if uri is None:
            self.ended.set()

    def play(self, uri=URI):
        self.service.load_track(uri)
        self.service.play()
        self.fake.wait_polls(4)  # the fake shows "playing"

    def test_natural_end_by_state(self):
        self.play()
        self.fake.state = "idle"
        self.assertTrue(self.ended.wait(2))
        self.service._watcher.join(2)
        self.assertFalse(self.service._watcher.is_alive())
        self.assertEqual(self.started, [URI, None])

    def test_natural_end_by_duration(self):
        self.fake.tracks[URI] = {"name": "a", "duration": 0.05}
        self.play()
        self.assertTrue(self.ended.wait(2))
        self.assertEqual(self.fake.state, "playing")
        self.assertEqual(self.started, [URI, None])

    def test_stop_then_idle_gives_one_none(self):
        self.play()
        self.assertTrue(self.service.stop())
        self.service._watcher.join(2)
        self.assertFalse(self.service._watcher.is_alive())
        self.assertEqual(self.started, [URI, None])

    def test_replaced_play_gives_no_none(self):
        other = "library://track/2"
        self.play()
        self.service.load_track(other)
        self.service.play()
        self.fake.wait_polls(5)
        self.assertEqual(self.started, [URI, other])

    def test_thread_gone_after_shutdown(self):
        self.play()
        self.service.shutdown()
        self.assertEqual(watcher_threads(), [])
        self.assertEqual(self.started, [URI, None])

    def test_no_start_within_timeout_gives_one_none(self):
        self.service.start_timeout = 0.05
        self.fake.holding = True
        self.service.load_track(URI)
        self.service.play()
        self.assertTrue(self.ended.wait(2))
        self.service._watcher.join(2)
        self.assertFalse(self.service._watcher.is_alive())
        self.assertEqual(self.started, [URI, None])
