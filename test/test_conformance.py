"""MediaBackend v2 conformance of ``MAssOCPAudioService`` on a fake client.

Switched-off flags:

- ``SUPPORTS_LATE_EVENT``: the client gives no event that names a track, so
  there is no late event of an earlier track to drive. ``test_events``
  shows that the watcher of a replaced play reports nothing.
- ``REQUIRE_PAUSED``: a pause that the plugin asks for is not reported; only
  a pause from outside is. ``test_events`` covers both.
- ``REQUIRE_STOPPED``: ``_stop()`` reports nothing, the host reports the
  stop. ``test_events`` covers the value that ``stop()`` returns.
"""
from ovoscope.media_backend import MediaBackendConformanceHarness

from fake_mass import FakeMass, make_backend, settle, watcher_threads


class TestMAssConformance(MediaBackendConformanceHarness):
    SUPPORTS_PAUSE = True
    SUPPORTS_FAILED_START = True
    CHECK_FAILED_START_ORDER = True
    CHECK_RESUME_NO_TRACK_START = True
    CHECK_STOP_WHILE_PAUSED = True
    CHECK_REPLAY = True
    CHECK_FAILED_START_WHILE_PLAYING = True
    CHECK_STOP_BEFORE_START = True

    uri_a = "library://track/1"
    uri_b = "library://track/2"

    def setUp(self):
        # runs after the shutdown that the harness registers
        self.addCleanup(lambda: self.assertEqual(watcher_threads(), []))
        super().setUp()

    def make_backend(self):
        self.fake = FakeMass()
        return make_backend(self.fake)

    def finish_track(self):
        with self.fake.cond:
            self.fake.state, self.fake.audible = "idle", None

    def fail_track(self):
        self.fake.lost = True

    def fail_next_start(self):
        self.fake.fail_play = RuntimeError("player_queues/play_media failed")

    def hold_next_start(self):
        self.fake.holding = True
        self.addCleanup(self.release_start)

    def release_start(self):
        self.fake.holding = False

    def wait_ready(self):
        # pause() needs the poll that saw "playing"
        settle(self.backend, self.fake)

    def settle(self):
        settle(self.backend, self.fake)
