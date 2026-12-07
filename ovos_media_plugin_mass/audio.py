import threading
import time

from ovos_plugin_manager.templates.audio import AudioBackend
from ovos_utils.log import LOG

from py_music_assistant import SimpleHTTPMusicAssistantClient

from ovos_media_plugin_mass.media import (DEFAULT_PLAYER_PING_INTERVAL,
                                          PLAYER_PING_INTERVAL_CONF_KEY,
                                          PlaybackTimestampTracker)


class MAssAudioService(AudioBackend):
    """Music Assistant backend for the legacy ovos-audio service.

    A v1 ``AudioBackend`` of its own: it does not wrap the v2 backend. A
    poll thread per play calls the track start callback with ``None`` when
    the track ends.
    """

    start_timeout = 30  # seconds that the player has to show "playing"

    def __init__(self, config, bus, name='mass'):
        super().__init__(config, bus, name)
        if 'url' not in self.config:
            raise ValueError("MAss server url not set!")
        if 'identifier' not in self.config:
            raise ValueError("MAss identifier not set!")
        self.player_id = self.config['identifier']
        self.api = SimpleHTTPMusicAssistantClient(self.config['url'],
                                                  token=self.config.get("token"))
        self.tracker = PlaybackTimestampTracker()
        self.meta: dict = {}
        self._playing = False
        self._play = 0  # number of the current play
        self.poll_interval = self.config.get(PLAYER_PING_INTERVAL_CONF_KEY,
                                             DEFAULT_PLAYER_PING_INTERVAL)
        self._lock = threading.Lock()
        self._closed = threading.Event()
        self._watcher = None

    @property
    def _queue_id(self) -> str:
        return self.api.get_active_queue(self.player_id)["queue_id"]

    def supported_uris(self):
        state = self.api.get_player_state(self.player_id) or {}
        if not state.get("available"):
            return []
        uris = ["library"]
        if self.config.get("force_enable_http"):
            uris += ["http", "https"]
        if self.config.get("force_enable_spotify"):
            uris += ["spotify"]
        return uris

    def play(self, repeat=False):
        uri = self._now_playing
        info = self.api.track_info(uri) or {}
        self.meta = {"uri": uri, "name": info.get("name"),
                     "duration": info.get("duration")}
        with self._lock:
            self._play += 1
            play = self._play
            self._playing = False
        self.tracker = PlaybackTimestampTracker(info.get("duration") or -1)
        self.api.play_media(self._queue_id, uri)
        self.tracker.start()
        self._playing = True
        if self._track_start_callback:
            self._track_start_callback(uri)
        self._watcher = threading.Thread(target=self._watch, args=(play,), daemon=True,
                                         name=f"MAss-watch-legacy-{play}")
        self._watcher.start()

    def _watch(self, play: int) -> None:
        started = False  # the player showed "playing" in this play
        deadline = time.monotonic() + self.start_timeout
        while not self._closed.wait(self.poll_interval):
            if play != self._play:
                return
            if not started and time.monotonic() > deadline:
                LOG.error(f"the MAss player did not start within {self.start_timeout}s")
                self._end_play(play)
                return
            try:
                seen = (self.api.get_player_state(self.player_id) or {}).get("state")
            except Exception as e:
                LOG.warning(f"failed to read MAss player state: {e}")
                continue
            started = started or seen == "playing"
            if not started:
                continue
            duration = self.tracker.duration
            ended = seen not in ("playing", "paused") or (
                seen == "playing" and duration > 0
                and self.tracker.current_timestamp >= duration)
            if ended:
                self._end_play(play)
                return

    def _end_play(self, play: int) -> None:
        """Call the track start callback with None once for ``play``."""
        with self._lock:
            if play != self._play:
                return
            self._play += 1
            self._playing = False
        self.tracker.stop()
        if self._track_start_callback:
            self._track_start_callback(None)

    def stop(self) -> bool:
        with self._lock:
            if not self._playing:
                return False
            self._playing = False
            self._play += 1  # the poll thread of this play ends
        self.api.player_command_stop(self.player_id)
        self.tracker.stop()
        if self._track_start_callback:
            self._track_start_callback(None)
        return True

    def shutdown(self):
        self.stop()
        self._closed.set()
        if self._watcher is not None and self._watcher is not threading.current_thread():
            self._watcher.join(timeout=self.poll_interval + 1)

    def pause(self):
        self.api.queue_command_pause(self._queue_id)
        self.tracker.pause()

    def resume(self):
        self.api.queue_command_play(self._queue_id)
        self.tracker.resume()

    def next(self):
        self.api.queue_command_next(self._queue_id)

    def previous(self):
        self.api.queue_command_previous(self._queue_id)

    def lower_volume(self):
        self.api.player_command_volume_down(self.player_id)

    def restore_volume(self):
        self.api.player_command_volume_up(self.player_id)

    def track_info(self):
        return self.meta

    def get_track_length(self) -> int:
        """Milliseconds, 0 when the length is unknown."""
        return int(max(self.tracker.duration, 0) * 1000)

    def get_track_position(self) -> int:
        return int(max(self.tracker.current_timestamp, 0) * 1000)

    def set_track_position(self, milliseconds):
        seconds = int(milliseconds / 1000)
        self.api.player_command_seek(self.player_id, seconds)
        self.tracker.seek(seconds)


def load_service(base_config, bus):
    backends = base_config.get('backends', {})
    services = [(b, backends[b]) for b in backends
                if backends[b].get('type') in ['mass', 'ovos_mass'] and
                backends[b].get('active', True)]
    instances = [MAssAudioService(s[1], bus, s[0]) for s in services]
    if len(instances) == 0:
        LOG.warning("No MAss backends have been configured")
    return instances
