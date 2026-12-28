# carrotpilot HUD (example pack)

CommaView lists carrotpilot (`ajouatom/openpilot`) and draws its
comma 3X screen from what the runtime sends. This pack adds what only carrotpilot's own services and fields say, read
the way carrotpilot's own UI reads them (written against `carrot-wip` at
`2cd1d797`).

## What it shows

CommaView's carrotpilot comma 3X design draws carrotpilot's own screen from what the runtime already sends: its
panel (CPU, MEM, DISK, the speed over carrotpilot's arc, the green set speed, the follow gap, the gear and its step),
the clock and date, the DM box, the split border, the chevron path (red while braking), the lane lines by their
types, and the lead box with the vision distance's blue tag and the radar lead's red or orange one (the runtime
reference says which fields those need; CommaView
`design/cockpit-v2/design-system/features/carrotpilot-overlay.md`). This pack adds what only carrotpilot's own services
or fields say, each where carrotpilot's comma 3X draws it, over that design:

- **The follow-distance line** (`selfdrive/ui/onroad/model_renderer.py`, `_draw_tf_marker_carrot`): a thin white
  line across the path at `longitudinalPlan.desiredDistance`, the gap carrotpilot's planner keeps to the lead.
  Drawn with `pathLine`, which follows the model's path to that distance as carrotpilot's does, 1 m either side.
  Its label ("25 m") sits beside the line's right end: a `group` pinned to the path
  (`"pin": {"path": "ext.followDistance", "offset": 1.0}`) holding a `text`.
- **The speed limit box** (`selfdrive/ui/onroad/hud_renderer.py`, `_draw_carrot_speed_limit_box`): carrotMan's
  speed camera limit (`xSpdLimit`, labelled `CAM`, unless `xSignType` is 22) or else the road's limit
  (`nRoadLimitSpeed`, labelled `LIMIT`; 0 without one, as carrotpilot shows it whenever carrotMan runs), in the
  comma's units, rounded to mph as carrotpilot rounds it, in the design's panel where carrotpilot puts it, over the
  panel (`"slot": "overHud"`). The box blinks red and yellow for a camera as carrotpilot's does (its blink timer: 16
  frames at 20 Hz, red for 9 of them), a colour expression over `clock`:
  `"=ext.camera ? (clock % 800 < 450 ? '#FF0000D2' : '#FFFF00D2') : ext.overLimit ? '#FF0000D2' : '#FFFFFFD2'"`.
  For a road limit it's red when the car's speed (the cluster's, once the car sends one, as carrotpilot's HUD) is
  more than 2 over it, white otherwise. The `LIMIT` / `CAM` label is a `text` layer above it.

From 0.4.1 the pack is for carrotpilot's own look alone: its manifest's `designs` is `["comma3x", "comma4"]`, the
app's designs that match carrotpilot's screen, so the app never draws it on CommaView's own design. Its layers leave
CommaView's design out too (`screen != 'commaview'`), for an app from before `designs`.

Until 0.4.0 the pack drew the radar lead's distance tag too; the design draws it now, so the pack no longer does. The
design needs an app and a runtime that send and draw the lead's radar flag: with either from before, a radar lead shows
no tag.

carrotpilot's comma four screen has its own layout of the same kinds of things (`selfdrive/ui/mici/onroad/hud_renderer.py`:
its clock and date, speed panel, gear and DM box), but CommaView still draws carrotpilot's comma four in openpilot's
look, so these comma 3X places don't fit it: the pack is `inactive` there (its `applies()`), as it is on every other
fork (`requiresModules`: `openpilot.selfdrive.ui.carrot_param_cache`, which carrotpilot's UIState imports on every
device).

## What it can't show yet, and why

| carrotpilot draws | Why it's left out |
| --- | --- |
| Its red / green traffic light icons (`carrotMan.trafficState`) and turn-by-turn arrows (`xTurnInfo`, `turn_l.png` …). | Drawable now (`image` layers from the pack's `images`, or `circle`s), but they need `export.py` to send `trafficState` and the turn info, and carrotpilot's icons as PNGs (96 KiB in all). Left out to keep the example small. |
| APN / APM (`carrotMan.activeCarrot`), ROUTE and the driving mode (`longitudinalPlan.myDrivingMode`). | Easy with today's layers in the panel, from `export.py`; left out to keep the example small. |
| TPMS, the voltage half of the DISK box, the border's texts. | Easy to add with `text` layers from `export.py`; left out to keep the example small. |

## Check it

```
tools/check-pack.py examples/carrot-hud \
  --module openpilot.selfdrive.ui.carrot_param_cache \
  --service 'longitudinalPlan={"desiredDistance": 24.6}' \
  --service 'carrotMan={"xSpdLimit": 50, "xSignType": 1, "nRoadLimitSpeed": 60}'
```

`preview.png` is the studio's sample drive drawn as carrotpilot on the comma 3X at 3.2 s, with a radar lead on track 3
and the standard personality (the design's orange radar tag and box, its gap), and a block of a 60 road limit and the
follow distance (the pack previewer: `--fork carrotpilot --design comma3x --size 1280x720
--ext carrot-hud=<block> --preview-out preview.png --preview-at 3.2`).
The comma four keeps none: the pack draws nothing there.
