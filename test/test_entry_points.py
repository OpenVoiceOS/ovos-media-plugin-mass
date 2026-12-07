"""Both entry points load through ovos-plugin-manager."""
import unittest

from ovos_plugin_manager.audio import find_audio_service_plugins
from ovos_plugin_manager.ocp import find_ocp_audio_plugins

from ovos_media_plugin_mass import audio
from ovos_media_plugin_mass.media import MAssOCPAudioService


class TestEntryPoints(unittest.TestCase):
    def test_legacy_entry_point_is_the_module(self):
        self.assertIs(find_audio_service_plugins()["ovos_mass"], audio)

    def test_media_entry_point_is_the_class(self):
        self.assertIs(find_ocp_audio_plugins()["ovos-media-audio-plugin-mass"],
                      MAssOCPAudioService)
