"""ovos-mass-autoconfigure: only the default player is active."""
import unittest
from unittest.mock import MagicMock, patch


class TestAutoconfigureDefaultOnly(unittest.TestCase):
    """Defect 4: only the chosen default player gets active: true."""

    def _fake_player(self, name, provider, player_id):
        p = MagicMock()
        p.name = name
        p.provider = provider
        p.player_id = player_id
        return p

    def test_only_selected_player_is_active(self):
        from ovos_media_plugin_mass import autoconfigure

        players = [
            self._fake_player("Living Room", "dlna", "id-1"),
            self._fake_player("Kitchen", "dlna", "id-2"),
            self._fake_player("Office", "cast", "id-3"),
        ]

        fake_api = MagicMock()
        fake_api.get_players.return_value = players

        class FakeUserConfig(dict):
            def store(self):
                pass

        fake_cfg = FakeUserConfig()

        with patch.object(autoconfigure, "SimpleHTTPMusicAssistantClient", return_value=fake_api), \
                patch.object(autoconfigure, "MycroftUserConfig", return_value=fake_cfg), \
                patch("builtins.input", side_effect=AssertionError("should not prompt with --default")):
            import sys
            argv = ["ovos-mass-autoconfigure", "--url", "http://localhost:8095", "--default", "1"]
            with patch.object(sys, "argv", argv):
                autoconfigure.main()

        active_flags = {
            name: cfg["active"]
            for name, cfg in fake_cfg["media"]["audio_players"].items()
        }
        self.assertEqual(sum(active_flags.values()), 1,
                          "exactly one player must be active")
        kitchen_key = [k for k in active_flags if k.startswith("mass-Kitchen")][0]
        self.assertTrue(active_flags[kitchen_key])
        for k, v in active_flags.items():
            if k != kitchen_key:
                self.assertFalse(v)
        # legacy Audio backends section must only contain the default player
        self.assertEqual(len(fake_cfg["Audio"]["backends"]), 1)

    def test_select_default_non_interactive_raises_clear_error(self):
        from ovos_media_plugin_mass.autoconfigure import _select_default

        players = [MagicMock(player_id="id-1"), MagicMock(player_id="id-2")]
        with patch("sys.stdin.isatty", return_value=False):
            with self.assertRaises(SystemExit):
                _select_default(players, None)

    def test_select_default_by_index_arg(self):
        from ovos_media_plugin_mass.autoconfigure import _select_default

        players = [MagicMock(player_id="id-1"), MagicMock(player_id="id-2")]
        self.assertEqual(_select_default(players, "1"), 1)

    def test_select_default_by_player_id_arg(self):
        from ovos_media_plugin_mass.autoconfigure import _select_default

        players = [MagicMock(player_id="id-1"), MagicMock(player_id="id-2")]
        self.assertEqual(_select_default(players, "id-2"), 1)
