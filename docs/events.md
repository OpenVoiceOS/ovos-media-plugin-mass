# Events

The watcher thread of the current play reports each event. The verbs
`play()`, `pause()`, `resume()` and `stop()` report nothing.

| Event | When | `uri` |
|---|---|---|
| `TRACK_START` | the first poll after `play_media` returned shows the state `playing` | the uri of `load_track()` |
| `ERROR` | `play_media` raised | the uri of `load_track()` |
| `ERROR` | no poll showed `playing` within `start_timeout` (30 seconds) | the uri of `load_track()` |
| `ERROR` | a poll failed, or the server did not know the player, while a start was awaited or the track played | the uri of `load_track()` |
| `END_OF_MEDIA` | after the start, a poll shows a state that is not `playing` or `paused` | the uri of `load_track()` |
| `END_OF_MEDIA` | after the start, the local clock reached the known track duration | the uri of `load_track()` |
| `PAUSED` | a poll shows `paused`, and the plugin did not ask for a pause | the uri of `load_track()` |
| `RESUMED` | a poll shows `playing` after `paused`, and the plugin did not ask for a resume | the uri of `load_track()` |

All ends go through `report_track_end()`, so an end after `stop()` is
`STOPPED`. `_stop()` ends the play, so its watcher does not report the
stop: the host reports it.

Each watcher reports its events one time. A watcher whose play is not the
current play reports nothing and ends.

## Two ways to see the end

The watcher keeps two tests for the end:

- The state is not `playing` or `paused`. This is the end of a stream and
  of a track with no known duration.
- The local clock reached the duration that `track_info()` gave. A queue
  that holds more items can keep the player in the state `playing` after
  the track ended, so the state alone is not sufficient.

## Pause commands

Music Assistant has one `play_pause` command that toggles. `pause()` sends
it only when the last poll showed `playing`, and `resume()` sends `play` only
when the last poll showed `paused`.

---
[← Architecture](architecture.md) · [Home](index.md) · [Limits →](limits.md)
