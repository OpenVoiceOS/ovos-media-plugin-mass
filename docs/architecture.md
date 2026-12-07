# Architecture

The plugin has one MediaBackend v2 backend for `ovos-media` and one v1 backend
for the legacy `ovos-audio` service. The two backends share no state.

| Class | Base | Role |
|---|---|---|
| `MAssOCPAudioService` | `MAssBaseService` | `opm.media.audio` entry point for `ovos-media` |
| `MAssBaseService` | `RemoteAudioPlayerBackend` | the v2 playback logic |
| `MAssAudioService` | `AudioBackend` (v1) | `mycroft.plugin.audioservice` backend for `ovos-audio` |
| `PlaybackTimestampTracker` | none | local clock for the track position |

Each backend holds a `SimpleHTTPMusicAssistantClient` (from
`py-music-assistant`) as `self.api`, and the player `identifier` from the
configuration.

## Playback flow on ovos-media

1. `load_track(uri)` reads the metadata with `api.track_info(uri)` and keeps
   the uri. It does not start the audio.
2. `play()` gives the play a number and sends `api.play_media(queue_id, uri)`.
   It reports `ERROR` only when `play_media` raises. When `play_media` returned, `play()` starts the
   watcher thread of this play.
3. The watcher polls `api.get_player_state(identifier)` each
   `player_ping_interval` seconds. It is the only part that reports events.
   [events.md](events.md) has the rules.
4. `pause()`, `resume()` and `_stop()` only send commands to the server.
   `stop()` belongs to the template and calls `_stop()`.
5. `_stop()` sends `players/cmd/stop`, ends the current play and returns
   `True`. With no current play it sends nothing and returns `False`.
6. `shutdown()` stops the playback and waits for the watcher thread to end.

## Which play an event belongs to

The backend counts the plays. A watcher keeps the number of its play. A new
`play()` or a `stop()` changes the current number, and a watcher with an old
number reports nothing and ends. Each event names the uri that the host asked
for in that play.

## Position

The HTTP client gives no position, so `PlaybackTimestampTracker` counts the
time from the confirmed start, capped at the track duration.

| Call | Nothing plays | Unknown length | Known length |
|---|---|---|---|
| `get_track_length()` | `None` | `-1` | milliseconds |
| `get_track_position()` | `None` | milliseconds | milliseconds |

`can_seek` is `True`: `set_track_position()` sends `players/cmd/seek` with
whole seconds.

## Supported uris

`supported_uris()` reads the player state. It returns `["library"]` when the
player is available. `force_enable_http` and `force_enable_spotify` add
`http`/`https` and `spotify`.

## Legacy backend

`MAssAudioService` is a v1 `AudioBackend`. `play()` sends `play_media` and
calls the track start callback at once. A poll thread per play reads the
player state. When the track ends, the thread calls the callback with
`None` one time. The track ends when a poll after the first `playing`
shows a state that is not `playing` or `paused`, or when a poll shows
`playing` and the local clock reached the known duration. When no poll
shows `playing` within `start_timeout` (30 seconds), the thread also calls
the callback with `None` one time and ends. `stop()` sends the
stop command, ends the poll thread and calls the callback with `None`. A
new `play()` ends the poll thread with no callback. `shutdown()` calls
`stop()`, so each ended or stopped play gets one `None`.

---
[Home](index.md) · [Events →](events.md)
