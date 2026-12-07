# FAQ

## What is Music Assistant?

[Music Assistant](https://www.music-assistant.io/) is a self-hosted music library
and playback server. This plugin drives one of its players over the server's HTTP
API.

## Which uri schemes does it play?

`library://…` uris (Music Assistant library references) when the player is
available. `force_enable_http` and `force_enable_spotify` config flags add
`http`/`https` and `spotify` schemes for players that can handle them directly.

## `supported_uris()` returns an empty list. Why?

The player reports as unavailable: the server did not return a healthy state for
the configured `identifier`. Check that the server is running and that `url` and
`identifier` are correct.

## How is track position tracked?

A local clock (`PlaybackTimestampTracker`) counts the time from the
confirmed start, because the HTTP API gives no position.

## Why does `TRACK_START` come some seconds after `play()`?

The plugin reports the start when a poll of the player state shows
`playing`. The poll interval is `player_ping_interval` (5 seconds by
default). See [events.md](events.md).

## Can it skip tracks?

On `ovos-media`, no: `ovos-media` owns the playlist and loads each track.
The legacy backend sends `next()` and `previous()` to the Music Assistant
queue.

## How do I configure multiple players?

Add one backend entry per player, each with a unique `identifier` matching its
Music Assistant `player_id`. See [configuration.md](configuration.md).

## What does `track_info()` return?

The metadata captured during the last `load_track()`: keys may include `name`,
`artist`, `album`, `duration`, `uri`, `track_number`, `disc_number` and
`external_ids`. It returns `{}` before any track is loaded.

---
[← Configuration](configuration.md) · [Home](index.md)
