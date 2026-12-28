# CommaView overlay packs SDK

[![Buy me a coffee](https://img.shields.io/badge/Buy%20me%20a%20coffee-support-FFDD00?logo=buymeacoffee&logoColor=black)](https://buymeacoffee.com/commaview)

An overlay pack adds to what [CommaView](https://commaview.com) draws over a comma's onroad view: a fork's blue
path, a stop marker, a badge, a gauge, a dashcam stamp. This SDK is what you need to write one: the pack format,
the checker that tests a pack the way the comma and the app read it, CommaView's example and official packs, and
the docs.

| Folder | Holds |
| --- | --- |
| [`docs/extensions.md`](docs/extensions.md) | Overlay packs: the files, `manifest.json`, the `export.py` API, the limits a pack runs under, bundles, previews, and how to submit one. Start here. |
| [`docs/overlay-packs.md`](docs/overlay-packs.md) | `overlay.json`, the drawing half: every layer, expression, function and name. |
| [`tools/new-pack.py`](tools/new-pack.py) | Starts a clock or Python test pack with matching IDs. |
| [`tools/check-pack.py`](tools/check-pack.py) | The checker: checks a pack's manifest, overlay and preview, runs its `export.py` against a stand-in UI, and writes its `.cvpack`. |
| [`tools/commaview_pack_host.py`](tools/commaview_pack_host.py) | The pack host: the code the comma runs packs with (loading, limits, watchdog, the `ctx` a pack sees). The checker runs your pack through it. |
| [`tools/build-examples.sh`](tools/build-examples.sh) | Checks every example and writes its bundle. |
| [`examples/`](examples) | CommaView's example packs, and its official ones (`bluepilot`, `dragonpilot-hud`). |

You need Python 3.11 or newer, nothing else: the tools use only Python's standard library.

## Remix a design

Open [gallery.html](gallery.html) from your local SDK folder in a browser. The gallery runs offline.
Copy a layout into **Display → Your designs → New design → Paste design code** on a CommaView version
with design codes. Rename and edit your copy. This uses built-in widgets and needs no Python or pack installation.
See [Contributing](CONTRIBUTING.md#contribute-a-gallery-design) to propose another design.

## Getting started

Open [playground.html](playground.html) in a browser from your local SDK folder. Search sample fields by
name or unit, try the same text layer on a clear road and in traffic, then copy the layer into
`overlay.json` under `layers`. The offline playground approximates text layout with simulated values.
It supports simple field names and decimal formats. Use Studio to check the actual drawing.

**1. Create and check a pack.** Run `python3 tools/new-pack.py` from the SDK root. Pick **clock** for a
timestamp drawn from data already in the app. Pick **runtime** to explore Python on the comma with
the [diagnostic example](examples/pack-test). Read its `export.py` before checking it.

The wizard creates a new folder in the current directory and sets the same ID in both JSON files.
It leaves existing folders alone. To skip the prompts and start with a clock, run

```sh
python3 tools/new-pack.py my-pack --starter clock --author "Your name"
python3 tools/check-pack.py my-pack
```

Edit the text and position in `my-pack/overlay.json`. Update the name and description in
`my-pack/manifest.json` and run the checker again. Keep the two IDs identical when renaming a pack.

The checker reads `overlay.json` as the app reads it and lists every problem at once, then loads `export.py`
through the comma's own pack host against a stand-in UI state (engaged, 10 m/s, a lead 32.5 m ahead), runs 120
frames and prints the pack's state, its last payload and the time a frame took. `--attr`, `--service` and
`--module` set what the stand-in UI has ([docs](docs/extensions.md#check-a-pack)).

**2. Preview it.** To see the pack drawn on your own comma, install it from a file (step 3). CommaView's pack studio,
at [my.commaview.com/studio](https://my.commaview.com/studio), can draw a pack and make its `preview.png` (the still the
store shows); like submitting, it's open to CommaView members with pack access for now. The checker checks a
`preview.png` in the pack's folder by the catalog's rules ([docs](docs/extensions.md#the-preview-previewpng)).

**3. Check and bundle it.** Review any `export.py` first. The checker runs it locally.
Run `python3 tools/check-pack.py my-pack --publish-check` to validate the complete bundle in memory.
The checklist distinguishes verified items from recommendations and manual checks. A passing result
covers the local checks only. No submission happens. To write the file the app installs, run

```sh
python3 tools/check-pack.py my-pack --bundle my-pack.cvpack
```

Send the `.cvpack` to your phone and use the app's Install from a file. A pack nobody reviewed runs only while
your comma allows unreviewed packs, which you turn on on the comma itself, over SSH:
`sudo touch /data/commaview/extensions/.allow-unreviewed` (the app shows the setting and can turn it off).

**4. Submit it.** Submit it at [my.commaview.com › Packs](https://my.commaview.com/packs). Pack submission is
currently open to CommaView members with pack access; ask in the
[CommaView Discord](https://discord.gg/UuMhz9K8ft) to get it. Every submission is reviewed by hand by CommaView before
it's listed; official packs are CommaView's own ([docs](docs/extensions.md#sharing-a-pack-the-catalog)).

`tools/build-examples.sh` checks every example and writes its bundle into `dist/extensions/`.

## Community and links

- [CommaView Discord](https://discord.gg/UuMhz9K8ft): questions, pack access, and showing what you've made
- [commaview.com](https://commaview.com)
- [X](https://x.com/CommaView)
- [YouTube](https://www.youtube.com/@CommaView)
- [Instagram](https://www.instagram.com/commaview/)
- [Buy me a coffee](https://buymeacoffee.com/commaview)

## Contributing

Issues and pull requests are welcome: see [CONTRIBUTING.md](CONTRIBUTING.md). This repository is published from
CommaView's own source, so a maintainer ports an accepted pull request there and it comes back with the next sync.

## License

MIT: see [LICENSE](LICENSE). Each pack says its own license in its `manifest.json`.
