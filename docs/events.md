# Events

The watcher thread of the current play reports each event, with one
exception: `play()` reports `ERROR` when `play_media` raises. The verbs
`pause()`, `resume()` and `stop()` report nothing.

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

Music Assistant has one `play_pause` command that toggles. The plugin
keeps the state that it thinks the player has. Its own verbs and the
changes from outside that a poll sees set this state.

- `pause()` sends `play_pause` only when the start is confirmed and the
  state is `playing`. It then pauses the local clock at once.
- `resume()` sends `play` only when the state is `paused`.

After an own command, the watcher ignores the first poll when it does not
show the state that the command asked for: the server can answer that poll
before it applies the command. Each later poll is an ordinary observation,
so a resume from the Music Assistant application after an own pause gives
`RESUMED` on the second poll. A pause and a resume inside
one poll interval report no event, and the player plays at the end.

The end by duration applies only to a poll that shows `playing`.

---
[← Architecture](architecture.md) · [Home](index.md) · [Limits →](limits.md)
