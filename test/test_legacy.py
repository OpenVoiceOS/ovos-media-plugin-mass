"""The legacy ovos-audio adapter, loaded through ``load_service``."""
import unittest
from unittest.mock import patch

from ovos_utils.fakebus import FakeBus

from ovos_media_plugin_mass import audio
from fake_mass import FakeMass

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
