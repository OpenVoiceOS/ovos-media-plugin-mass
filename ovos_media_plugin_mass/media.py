# Copyright 2025 Tigre Gótico Lda.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#    http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
#
import threading
import time
from typing import Optional

from ovos_plugin_manager.templates.media import PlaybackEvent, RemoteAudioPlayerBackend
from ovos_utils.log import LOG

from py_music_assistant import SimpleHTTPMusicAssistantClient

# config key for the seconds between two polls of the player state
PLAYER_PING_INTERVAL_CONF_KEY = "player_ping_interval"
DEFAULT_PLAYER_PING_INTERVAL = 5



class PlaybackTimestampTracker:
    """helper to approximately track current track timestamp for players that don't report it"""

    def __init__(self, duration=-1):
        self.accumulator = 0
        self.start_ts = 0
        self.recording = False
        self.duration = duration

    def start(self):
        self.start_ts = time.time()
        self.accumulator = 0
        self.recording = True

    def seek(self, position: int):
        self.accumulator = position
        if self.recording:
            self.start_ts = time.time()

    def resume(self):
        self.start_ts = time.time()
        self.recording = True

    def pause(self):
        if self.recording:
            self.accumulator += time.time() - self.start_ts
            self.start_ts = 0
            self.recording = False

    def stop(self):
        self.accumulator = 0
        self.start_ts = 0
        self.recording = False

    @property
    def accumulated_time(self):
        if self.start_ts == 0:
            return self.accumulator
        return self.accumulator + time.time() - self.start_ts

    @property
    def current_timestamp(self) -> float:
        """Return the current playback position in seconds, capped at track duration.

        Returns -1 when the tracker has never been started.
        """
        if not self.recording and not self.accumulator:
            return -1
        ts = self.accumulated_time
        if self.duration > 0:
            ts = min(ts, self.duration)
        return ts


class MAssBaseService(RemoteAudioPlayerBackend):
    """Playback on one Music Assistant player.

    The player is remote. ``pause()``, ``resume()`` and ``_stop()`` only send
    commands. ``play()`` reports ``ERROR`` when ``play_media`` raises. Else
    the watcher thread of each play polls the player state and reports the
    events.
    """

    can_pause = True
    can_seek = True  # SimpleHTTPMusicAssistantClient.player_command_seek
    start_timeout = 30  # seconds that the player has to show "playing"

    def __init__(self, config, bus=None):
        super().__init__(config, bus)
        if 'url' not in self.config:
            raise ValueError("MAss server url not set!")
        if 'identifier' not in self.config:
            raise ValueError("MAss identifier not set!")
        self.url = self.config['url']
        self.player_id = self.config['identifier']
        self.api = SimpleHTTPMusicAssistantClient(self.url, token=self.config.get("token"))
        self.poll_interval = self.config.get(PLAYER_PING_INTERVAL_CONF_KEY,
                                             DEFAULT_PLAYER_PING_INTERVAL)
        self.tracker = PlaybackTimestampTracker()
        self.player_state = {"available": False}
        self._uri: Optional[str] = None
        self._play = 0  # number of the current play
        self._live = False  # the current play has not ended
        self._confirmed_play = 0  # number of the play whose start the player showed
        # The state that the player has for the plugin: set by the verbs and
        # by the watcher when it sees a change from outside.
        self._asked_state: Optional[str] = None
        # The state that an own verb asked for and no poll showed yet.
        self._pending_state: Optional[str] = None
        # Reentrant: the host can call a verb from an event that the
        # watcher reports while it holds the lock.
        self._lock = threading.RLock()
        self._closed = threading.Event()
        self._watcher: Optional[threading.Thread] = None

    def refresh_player_state(self) -> dict:
        state = self.api.get_player_state(self.player_id)
        self.player_state = state if state is not None else {"available": False}
        return self.player_state

    def supported_uris(self):
        try:
            state = self.refresh_player_state()
        except Exception as e:
            LOG.warning(f"failed to read MAss player state: {e}")
            return []
        if not state.get("available"):
            return []
        uris = ["library"]
        if self.config.get("force_enable_http"):
            uris += ["http", "https"]
        if self.config.get("force_enable_spotify"):
            uris += ["spotify"]
        return uris

    def load_track(self, uri: str, metadata: dict = None) -> bool:
        """Keep the uri and add the metadata that the server has."""
        metadata = dict(metadata or {})
        try:
            track_info = self.api.track_info(uri) or {}
        except Exception as e:
            LOG.warning(f"no MAss metadata for {uri}: {e}")
            track_info = {}
        for k in ('name', 'external_ids', 'duration', 'track_number', 'disc_number'):
            if k in track_info:
                metadata[k] = track_info[k]
        artists = track_info.get('artists') or []
        if artists and isinstance(artists[0], dict) and artists[0].get('name'):
            metadata["artist"] = artists[0]['name']
        album = track_info.get('album')
        if isinstance(album, dict) and album.get('name'):
            metadata["album"] = album['name']
        metadata['uri'] = uri
        self.meta = metadata
        self._uri = uri
        return True

    def _queue_id(self) -> Optional[str]:
        try:
            return self.api.get_active_queue(self.player_id)["queue_id"]
        except Exception as e:
            LOG.warning(f"no active MAss queue for {self.player_id}: {e}")
            return None

    def play(self):
        """Ask the server to play the loaded track. The watcher of this play
        reports the start and the end. A failed ``play_media`` is an ERROR."""
        uri = self._uri
        if not uri:
            LOG.warning("play() called with no track loaded")
            return
        with self._lock:
            self._play += 1
            play = self._play
            self._live = True
            self._asked_state = None
            self._pending_state = None
            self.tracker = PlaybackTimestampTracker(self.meta.get("duration") or -1)
        try:
            self.api.play_media(self.api.get_active_queue(self.player_id)["queue_id"], uri)
        except Exception as e:
            LOG.error(f"failed to start MAss playback of {uri}: {e}")
            self._end(play, uri, error=e)
            return
        # Started after play_media returned: no poll of this play was sent
        # before the server had the command.
        self._watcher = threading.Thread(target=self._watch, args=(play, uri),
                                         daemon=True, name=f"MAss-watch-{play}")
        self._watcher.start()

    @property
    def _started(self) -> bool:
        return self._live and self._confirmed_play == self._play

    def _current(self, play: int) -> bool:
        return play == self._play and self._live and not self._closed.is_set()

    def _end(self, play: int, uri: str, error=None) -> None:
        """The one end path: ends ``play`` and reports its end once."""
        with self._lock:
            if not self._current(play):
                return
            self._live = False
            self.tracker.stop()
            self.report_track_end(uri=uri, error=error)

    def _watch(self, play: int, uri: str) -> None:
        deadline = time.monotonic() + self.start_timeout
        while not self._closed.wait(self.poll_interval):
            if not self._current(play):
                return
            try:
                state = self.api.get_player_state(self.player_id)
                if state is None:
                    raise ConnectionError(f"MAss player {self.player_id} not found")
                seen = state.get("state")
            except Exception as e:
                LOG.error(f"lost the MAss player during {uri}: {e}")
                self._end(play, uri, error=e)
                return
            with self._lock:
                # A later play() or stop() can come during the poll.
                if not self._current(play):
                    return
                self.player_state = state
                if self._confirmed_play != play:
                    if seen == "playing":
                        self._confirmed_play = play
                        self._asked_state = "playing"
                        self.tracker.start()
                        self.report(PlaybackEvent.TRACK_START, uri=uri)
                    elif time.monotonic() > deadline:
                        self._end(play, uri, error=f"the player did not start {uri} "
                                                    f"within {self.start_timeout}s")
                        return
                    continue
                if seen not in ("playing", "paused") or (
                        seen == "playing" and self._duration_reached()):
                    self._end(play, uri)
                    return
                self._observe(seen, uri)

    def _duration_reached(self) -> bool:
        # A queue that holds more items can keep the player "playing" after
        # this track ended, so a known duration also ends the track.
        duration = self.tracker.duration
        return duration > 0 and self.tracker.current_timestamp >= duration

    def _observe(self, seen: str, uri: str) -> None:
        """Report a pause or a resume that this plugin did not ask for.
        A poll that does not show the state of an own command yet is stale."""
        if self._pending_state is not None:
            if seen == self._pending_state:
                self._pending_state = None
            return
        if seen == self._asked_state:
            return
        self._asked_state = seen
        if seen == "paused":
            self.tracker.pause()
            self.report(PlaybackEvent.PAUSED, uri=uri)
        else:
            self.tracker.resume()
            self.report(PlaybackEvent.RESUMED, uri=uri)

    def _stop(self) -> bool:
        """Ask the server to stop and end the current play with no report."""
        with self._lock:
            if not self._live:
                return False
        try:
            self.api.player_command_stop(self.player_id)
        except Exception as e:
            LOG.warning(f"failed to stop MAss player: {e}")
            return False
        with self._lock:
            self._live = False
            self.tracker.stop()
        return True

    def pause(self):
        with self._lock:
            if not (self._started and self._asked_state == "playing"):
                return
            queue_id = self._queue_id()
            if queue_id is None:
                return
            # player_queues/play_pause toggles
            self.api.queue_command_pause(queue_id)
            self._asked_state = self._pending_state = "paused"
            self.tracker.pause()

    def resume(self):
        with self._lock:
            if not (self._started and self._asked_state == "paused"):
                return
            queue_id = self._queue_id()
            if queue_id is None:
                return
            self.api.queue_command_play(queue_id)
            self._asked_state = self._pending_state = "playing"
            self.tracker.resume()

    def lower_volume(self):
        self.api.player_command_volume_down(self.player_id)

    def restore_volume(self):
        self.api.player_command_volume_up(self.player_id)

    def shutdown(self):
        """Stop the playback and end the watcher thread."""
        super().shutdown()
        self._closed.set()
        watcher = self._watcher
        if watcher is not None and watcher is not threading.current_thread():
            watcher.join(timeout=self.poll_interval + 1)

    def get_track_length(self) -> Optional[int]:
        """Milliseconds; None when nothing plays, -1 when the length is unknown."""
        if not self._started:
            return None
        if self.tracker.duration > 0:
            return int(self.tracker.duration * 1000)
        return -1

    def get_track_position(self) -> Optional[int]:
        """Milliseconds from the confirmed start; None when nothing plays."""
        if not self._started:
            return None
        return int(max(self.tracker.current_timestamp, 0) * 1000)

    def set_track_position(self, milliseconds: int) -> None:
        seconds = int(milliseconds / 1000)
        self.api.player_command_seek(self.player_id, seconds)
        self.tracker.seek(seconds)

    def track_info(self) -> dict:
        return self.meta


class MAssOCPAudioService(MAssBaseService):
    """Entry point class of the ``opm.media.audio`` plugin."""
