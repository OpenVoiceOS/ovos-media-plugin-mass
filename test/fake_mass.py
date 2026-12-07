"""A fake Music Assistant client for the tests.

No Music Assistant server runs in the tests. The fake has the calls of
``SimpleHTTPMusicAssistantClient`` that the plugin uses. It is not kinder
than a server: after ``play_media`` the state turns "playing" only on a
later poll, and the test can hold that start.
"""
import threading
import time
from unittest.mock import patch

from ovos_media_plugin_mass import media

WATCH_PREFIX = "MAss-watch-"


class PolledState(dict):
    """A poll result that calls ``fake.on_read`` when the plugin reads it."""
    fake = None

    def get(self, key, default=None):
        if key == "state" and self.fake.on_read:
            hook, self.fake.on_read = self.fake.on_read, None
            hook()
        return super().get(key, default)


class FakeMass:
    start_after_polls = 3  # polls after play_media until "playing"

    def __init__(self):
        self.cond = threading.Condition()
        self.state = "idle"
        self.available = True
        self.audible = None  # uri that the fake player plays
        self.pending = None  # uri that play_media asked for
        self.pending_polls = 0
        self.holding = False
        self.lost = False
        self.fail_play = None
        self.switch_keeps_playing = False
        self.polls = 0
        self.calls = []
        self.tracks = {}
        self.queue_none = False  # get_active_queue returns None
        self.state_none = False  # get_player_state returns None
        self.refuse_stop = False  # player_command_stop raises
        # One (apply_first, Event) per stop call: the call waits for the Event
        # before or after it applies the stop.
        self.stop_steps = []
        self.pause_gate = None  # Event: queue_command_pause waits for it
        self.ignore_pause = False  # queue_command_pause changes no state
        self.on_read = None  # called once, when the plugin reads "state" of a poll

    def get_player_state(self, player_id):
        with self.cond:
            self.polls += 1
            self.cond.notify_all()
            if self.lost:
                raise ConnectionError("MAss server unreachable")
            if self.state_none:
                return None
            if self.pending and not self.holding:
                self.pending_polls += 1
                if self.pending_polls >= self.start_after_polls:
                    self.state, self.audible, self.pending = "playing", self.pending, None
            result = PolledState(state=self.state, available=self.available,
                                 current_track="fake")
            result.fake = self
        return result

    def get_active_queue(self, player_id):
        if self.lost:
            raise ConnectionError("MAss server unreachable")
        if self.queue_none:
            return None
        return {"queue_id": "queue-1"}

    def play_media(self, queue_id, media_uri):
        self.calls.append(("play_media", media_uri))
        if self.fail_play:
            error, self.fail_play = self.fail_play, None
            raise error
        with self.cond:
            self.pending, self.pending_polls = media_uri, 0
            if not self.switch_keeps_playing:
                self.state, self.audible = "idle", None

    def player_command_stop(self, player_id):
        self.calls.append(("stop",))
        if self.refuse_stop:
            raise ConnectionError("stop refused")
        apply_first, gate = self.stop_steps.pop(0) if self.stop_steps else (True, None)
        if gate and not apply_first:
            gate.wait(5)
        with self.cond:
            self.state, self.audible, self.pending = "idle", None, None
        if gate and apply_first:
            gate.wait(5)

    def queue_command_pause(self, queue_id):
        # player_queues/play_pause toggles
        self.calls.append(("play_pause",))
        if self.pause_gate:
            self.pause_gate.wait(5)
        if self.ignore_pause:
            return
        with self.cond:
            self.state = {"playing": "paused", "paused": "playing"}.get(self.state, self.state)

    def queue_command_play(self, queue_id):
        self.calls.append(("play",))
        with self.cond:
            if self.state == "paused":
                self.state = "playing"

    def queue_command_next(self, queue_id):
        self.calls.append(("next",))

    def queue_command_previous(self, queue_id):
        self.calls.append(("previous",))

    def player_command_seek(self, player_id, position):
        self.calls.append(("seek", position))

    def player_command_volume_down(self, player_id):
        self.calls.append(("volume_down",))

    def player_command_volume_up(self, player_id):
        self.calls.append(("volume_up",))

    def track_info(self, uri):
        return self.tracks.get(uri, {})

    def wait_polls(self, count, timeout=2.0):
        """Block until ``count`` more polls arrived."""
        with self.cond:
            target = self.polls + count
            return self.cond.wait_for(lambda: self.polls >= target, timeout)


def make_backend(fake, poll_interval=0.01, **config):
    with patch.object(media, "SimpleHTTPMusicAssistantClient", return_value=fake):
        backend = media.MAssOCPAudioService(
            {"url": "http://mass.invalid:8095", "identifier": "player-1", **config})
    backend.poll_interval = poll_interval
    return backend


def watcher_threads():
    return [t for t in threading.enumerate()
            if t.name.startswith(WATCH_PREFIX) and t.is_alive()]


def settle(backend, fake):
    """Wait until the watcher ended or polled three more times."""
    watcher = backend._watcher
    if watcher is None or not watcher.is_alive():
        return
    with fake.cond:
        target = fake.polls + 3
    deadline = time.monotonic() + 2.0
    while watcher.is_alive() and fake.polls < target and time.monotonic() < deadline:
        # the watcher can end with no poll, so check it again often
        watcher.join(0.005)
