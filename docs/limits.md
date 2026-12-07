# Limits

## Tests

No Music Assistant server runs in the tests or in CI. Each test uses a fake
of `SimpleHTTPMusicAssistantClient` (`test/fake_mass.py`). After
`play_media`, the state of the fake changes to `playing` only on a later
poll. The events are not verified against a real server.

The conformance test has no strict xfail.

## The start is not tied to the track

Issue [#14](https://github.com/OpenVoiceOS/ovos-media-plugin-mass/issues/14). The client gives the player state and the
name of the current track, but no uri of the item that plays. The watcher
therefore accepts the first `playing` state after `play_media` returned as
the start of the asked track.

- When the player plays another track at the time of `play_media` (a
  switch with no stop), the first poll can show `playing` for the old
  track. `TRACK_START` can then come before the asked track is audible.
- The events name the uri that the host asked for, not the uri that the
  server plays.

`test/test_events.py::TestStart::test_switch_while_old_track_plays` shows
this behaviour.

## Reports and the next play

The watcher reports with no lock held, so the host can call a verb from an
event. A `play()` of the host can therefore come between the check of the
watcher and its report. Such a report names the uri of the earlier track.
ovos-media drops an end or an error with the uri of an earlier track.

## Position

The position comes from a local clock, not from the server. A seek from
the Music Assistant application never moves the clock. A pause from the
Music Assistant application stops the clock when a poll sees the pause.

---
[← Events](events.md) · [Home](index.md)
