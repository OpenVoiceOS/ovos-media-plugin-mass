# ovos-media-plugin-mass

Music Assistant **playback backend** for OVOS. It controls
[Music Assistant](https://www.music-assistant.io/) players, playing the
`library://<type>/<id>` uris that the Music Assistant catalog returns.

It ships **one backend on both media stacks**: the same plugin works with the
legacy `ovos-audio` service and with the modern `ovos-media` service.

| Stack | Entry-point group | Class |
|---|---|---|
| `ovos-media` (current) | `opm.media.audio` | `MAssOCPAudioService` |
| `ovos-audio` (legacy) | `mycroft.plugin.audioservice` | `MAssAudioService` |

To **search** Music Assistant by voice you also need a catalog component:
[ovos-media-provider-mass](https://github.com/OpenVoiceOS/ovos-media-provider-mass)
on the `ovos-media` stack, or
[ovos-skill-music-assistant](https://github.com/OpenVoiceOS/ovos-skill-music-assistant)
on the legacy OCP/`ovos-audio` stack.

## Install

```bash
uv pip install ovos-media-plugin-mass
```

## Configuration

```bash
ovos-mass-autoconfigure        # scans the server and writes mycroft.conf
```

See [docs/configuration.md](docs/configuration.md) for the keys.

## Related projects

- [py-music-assistant](https://github.com/TigreGotico/py-music-assistant): the shared HTTP client and mediavocab bridge (this plugin's transport layer)
- [ovos-media-provider-mass](https://github.com/OpenVoiceOS/ovos-media-provider-mass): the Music Assistant MediaProvider (search, `ovos-media` stack)
- [ovos-skill-music-assistant](https://github.com/OpenVoiceOS/ovos-skill-music-assistant): the Music Assistant OCP search skill (legacy stack)
- [hivemind-homeassistant](https://github.com/JarbasHiveMind/hivemind-homeassistant): exposes OVOS as a player in Home Assistant

## Docs

- [docs/index.md](docs/index.md): overview
- [docs/architecture.md](docs/architecture.md): classes and playback flow
- [docs/events.md](docs/events.md): which event is reported when
- [docs/configuration.md](docs/configuration.md): configuration keys
- [docs/limits.md](docs/limits.md): known limits
- [docs/faq.md](docs/faq.md): questions

## Tests

```bash
uv pip install -e .[test]
pytest test/
```

The tests use a fake Music Assistant client. No server is necessary.

## License

Apache-2.0
