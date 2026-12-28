# dragonpilot HUD (official pack)

CommaView lists this pack as an official pack in the app's overlay pack catalog, offered to commas running dragonpilot.

dragonpilot (`dragonpilot/dragonpilot`) changes a few things on openpilot's onroad screen. This pack brings the ones
CommaView's runtime doesn't export to the app, read the way dragonpilot's own UI reads them (written against its
release `0.11.1`; `pre-build`'s UI is the same). All of them are on its comma 3X screen: its comma four screen adds
only ALKA, which the runtime exports itself (below). Its overlay is level 3. It draws on the app's comma 3X design
alone (`screen == 'comma3x'`), whichever comma sends it, since the design shown isn't always the comma's own.
It's `inactive` on every other fork (`requiresModules`: `dragonpilot.selfdrive.ui.dashy_qr`, which dragonpilot's UI
loads on every device).

## What dragonpilot adds, and where each goes

Against the openpilot commit dragonpilot 0.11.1 is built on (`selfdrive/ui`):

| dragonpilot draws | Where | Goes |
| --- | --- | --- |
| **ALKA** steering while openpilot is disengaged: the comma 3X's border in ALKA's blue, the comma four's path blue and its wheel shown. | `ui_state.py`, `onroad/augmented_road_view.py`, `mici/onroad/*` | **The runtime**: its own capability and `uiStateOnroad.dragonpilot.alkaActive`, which the app's dragonpilot source draws. A pack can draw a blue border, but not make the app's own status, path and wheel say the car is steering. |
| **The rainbow path** (`dp_ui_rainbow`). | `onroad/model_renderer.py` | This pack |
| **Lead stats** (`dp_ui_lead` Lead or All): the lead's speed and distance, and the time to reach it under 5 s. | `onroad/model_renderer.py` | This pack |
| **Radar tracks** (`dp_ui_lead` Radar or All): every `liveTracks` point that projects on its view (inside its clip region, the view and 500 px round it), with its id, distance, offset and relative speed. | `onroad/model_renderer.py` | This pack, the 52 nearest the app can place and project |
| **Border indicators**: blinker and blind spot bars on the border band's outer edges. | `onroad/augmented_road_view.py` | This pack |
| **The torque bar**: the comma four's, four times as big. | `onroad/hud_renderer.py`, `mici/onroad/torque_bar.py` | This pack |
| Hide the HUD above a speed (`dp_ui_hide_hud_speed_kph`): the header shade, speed, set speed, experimental button, torque bar and driver monitoring icon. | `onroad/augmented_road_view.py`, `onroad/hud_renderer.py` | This pack (`hide`, the `header` part included), on the comma 3X design. |
| Its own wheel icon in the experimental mode button. | `onroad/exp_button.py` | This pack: dragonpilot's own picture (below, with its attribution). |
| Display mode, screen timeouts, the comma 3's light sensor. | `ui_state.py` | Skipped: not on the screen. |

None of dragonpilot's onroad text is translated: it translates its settings (13 languages, through gettext and its
own `dragonpilot_<language>.po`), but the lead stats and radar tracks are numbers with English units (`kph`, `mph`,
`m`, `ft`, `ID:`, `dV:`). The pack draws the same text.

## What it shows

Every layer and hidden part waits for `screen == 'comma3x'`.

- **The rainbow path** (`_update_rainbow_gradient`): `pathFill` with sixteen stops, each colour an expression of the
  stop's place and the rainbow's phase (`rgba()` of the hue, HSV to RGB with `abs` and `clamp`), at dragonpilot's
  alpha of 128. The phase turns as dragonpilot's does, `max(0.01, vEgo) / 20` a second, worked out in the overlay
  (`integrate(max(0.01, car.vEgo)) / 20`), so it moves every frame the app draws. The stops are dragonpilot's own
  samples (hue `3k / 19` plus the phase at `k / 19` of the view from its bottom, k 0 to 15: from the bottom up to
  4/19 of the view from its top, above where the path reaches), each channel truncated by `rgba()` as dragonpilot's
  `uint8` cast truncates.
- **Lead stats**: under each of the two leads (`"pin": {"lead": 1}` and `{"lead": 2}`), its speed
  (`lead.vRel + car.vEgo`, in kph or mph) and distance (m or ft), and under 5 s, `lead.distance / car.vEgo` in
  seconds, as dragonpilot works it out (the time at the car's own speed); only while openpilot controls the speed
  (`longControl`), as dragonpilot draws its lead chevrons. All from the app's own `lead.*`, `lead2.*` and `car.*`.
  The first line's top is the chevron's height below it (`sz`, `clamp(750 / (lead.distance / 3 + 30), 15, 30) * 2.35`
  px), the second 40 px below that, each centred on the chevron. dragonpilot keeps its chevron, and so its text, on the
  screen (`x` from 0 to the width less `sz / 2`, `y` at most the height less `0.6 sz`, in screen pixels, 30 px outside
  its content rect): the group's `x` and `y` move it from the pin's point (`pin.x`, `pin.y`) to the clamped
  one, `clamp(pin.x, -30 / 2100, (2070 - sz / 2) / 2100) - pin.x` and `min(pin.y, (990 - 0.6 sz) / 1020) - pin.y`.
- **Radar tracks**: dragonpilot draws every point that projects inside its clip region, however far or wide (no
  limit of its own). export.py sends the 52 nearest the app can draw as a list (`{"id", "d", "y", "v"}`): it leaves
  out a point behind the car (the app projects nothing behind the camera, where dragonpilot's projection would mirror
  it) and one over 250 m ahead or 20 m to a side (the car pin keeps its point to that range, so the app would draw it
  at the range's edge, in the wrong place); the app leaves out the rest that aren't on its view, as dragonpilot's clip
  does. One `group` repeats over the list
  (`"repeat": {"over": "ext.tracks", "max": 52}`), pinned to the road in the car's frame at each point
  (`"pin": {"car": ["item.d", "-item.y"]}`, `yRel` being to the left), with dragonpilot's red dot and its four lines as
  one text with line breaks (two layers a track). Drawn under the road (`"slot": "underRoad"`), as dragonpilot draws
  its tracks first, under its lane lines, path (its 50 % rainbow tints them) and lead chevrons. Sent while the
  SubMaster calls `liveTracks` valid, however old, as dragonpilot draws them (`sm.valid`), and to 4 places, so the
  feet and mph the overlay works out are dragonpilot's to 2.
- **Text**: dragonpilot's onroad text is Inter Medium (`FontWeight.NORMAL`) at raylib size S, an em of 0.9585 S.
  The pack's is `"font": "inter"`, `medium`, at that em (38.34 px for 40, 76.68 for 80), placed by Inter's own
  metrics, so each text's `y` is dragonpilot's `draw_text_ex` position with nothing added; a track's lines are
  `"lineHeight": 1.0433` ems apart, dragonpilot's 40 px.
- **Other view shapes**: on a road view of another shape than the comma's 2100:1020 the pack draws in dragonpilot's
  px as the app scales the comma 3X's screen to fit (`min(width / 2160, height / 1080)`), the same length across and
  down: 2100 px wide and taller on a narrower view (the 16:9 preview's 2100 x 1155), 1020 tall and wider on a wider
  one. The lead stats and a track's box keep their px (the text its 15 px from the dot), the stats are clamped 30 px
  past the content's edges as dragonpilot clamps its chevrons, and the torque bar is centred 32 px right of the
  content's middle and placed from its bottom.
- **Border indicators**: a `group` pinned to the comma 3X's border band (`"pin": {"hud": "border"}`), with two
  `rect`s where dragonpilot draws them, as wide as the band (`-hud.border.x / hud.border.width` of the band's box),
  from four bands below its top to four above its bottom. Each blinks by dragonpilot's own count
  (`_update_dp_indicator_side_state`), with `toggle()`:
  `toggle((L ? 1 : 0) * (1 + floor(since(L) / 50)), blinker && blindspot ? 5 : 10, blinker ? null : blindspot)`, `L`
  being the blinker or the blind spot. That is its 20 Hz count from when either came on, the first frame 1; the bar
  flips where the count reaches a multiple of the pace at the time (a quarter second with both, else half a second),
  so the count runs on across a pace change and from a blind spot into a blinker, as dragonpilot's does; a blind spot
  alone sets it lit, and neither dark. A blind spot shows yellow, a blinker alone green. `since()` steps every frame,
  so it sees the light go off. From the car's own blinkers (`carState`, sent by export.py: the app's `blinker.*`
  includes openpilot's lane change blinker, which dragonpilot's bars don't show) and the app's `blindspot.*`.
- **The torque bar**: two `arc`s, the background and the torque from the top toward its side, and the centre dot
  under half, with dragonpilot's sizes (radius 4800 px, 12.7 degrees, 56 to 224 px thick, 88 to 104 px from the
  bottom; at least dragonpilot's 1e-3 degrees, so no torque is a 56 px pill) and round ends: dragonpilot's
  `arc_bar_pts` adds 28 px end caps with 28 px corners beyond its span, which on the 56 px bar below half torque are a
  half circle, as the app's round caps are; thicker, each end is drawn short by how much longer the round cap is than
  28 px, so its length matches. Its colours: a gradient across the screen from 30 px
  right of the bar's centre (dragonpilot's start, placed from its content rect's left twice) to 65 % of the way from
  there to the background bar's corner on the torque's side, white turning orange at its start and yellow at its end
  past 0.75 of the torque, blended in HSV as dragonpilot's `blend_colors` (`rgba()` of raylib's `ColorFromHSV`),
  opaque, while engaged (expression stops and coordinates: one arc, its gradient turned toward the torque's side); a
  faint white otherwise. It fades in and out as dragonpilot's: the fade
  (`smooth(ext.torqueShown, 123.3)`) scales both bars' span from the centre (the background's, once past 12.5°, as
  dragonpilot's `arc_bar_pts` cache keeps it settled: the first arc of its last 0.1° bucket, 12.553° at 20 fps, not
  12.7°) and the background's, the dot's
  and the faint line's alphas (dragonpilot's `int(255 × alpha × fade)`, the dot's 0xE5 at full), while the engaged
  line stays opaque. The torque is `-carOutput.actuatorsOutput.torque`, eased as dragonpilot's filter does
  (`smooth(ext.torque, 123.3)`: its `FirstOrderFilter` of 0.1 s at 20 fps, a third of the way each frame, is a time
  constant of 123.3 ms); not for a car that steers by angle (`torqueCar`), faded out while dragonpilot's status is
  disengaged, ALKA's included (`torqueShown`), and not while the HUD is hidden (not drawn at all above the hide
  speed, as dragonpilot skips its whole HUD there). dragonpilot steps both filters only while it draws the bar, in
  `TorqueBar.render()`, so above the hide speed they hold: export.py sends `torque` and `torqueShown` (the fade's
  target, 1 or 0) `null` there, the bar is drawn only while `ext.torque` isn't null, so each call is then only
  stepped, and a stepped-only `smooth()` of null keeps its value (the app's "When a remembering call steps"; a
  `smooth()` of null that's drawn would forget it). Below the hide speed each steps every frame, as dragonpilot's do.
  Drawn after the design's HUD (`"slot": "overHud"`), as dragonpilot draws it last in its HUD.
- **Hide the HUD above a speed**: export.py sends `dp_ui_hide_hud_speed_kph` in m/s (`hideHudSpeed`, 0 when off), and
  the overlay hides the design's `header` (its top shade), `speed`, `setSpeed`, `wheel` and `driverMonitor`
  while `car.vEgo` is over it. The app's alerts stay, as dragonpilot's do.

`build-overlay.py` writes `overlay.json` from dragonpilot's pixel numbers (its 2100 × 1020 content rect, the road
view inside its border band, as the app's): run it after changing it or export.py's `TRACK_SLOTS`, which it reads. It
shares `fork_ui.py`, beside the examples, with the BluePilot pack's: `FirstOrderFilter` as `smooth()` and
`blend_colors`.

## Where the format falls short

The format draws most of it as dragonpilot does: the tracks are under the road (`underRoad`) and 52 of them fit (four
lines in one text), the text is Inter at dragonpilot's metrics, the lead stats keep to dragonpilot's clamps (`pin.x`,
`pin.y`) and its 500 px clip, hiding the HUD takes the header shade, the border bars blink frame for frame across pace
changes (`toggle()`), and the torque bar draws over the HUD (`overHud`). Where it still falls short:

| Gap | What it costs this pack |
| --- | --- |
| A repeat's copies each count their layers toward the 128, and a car pin reaches 250 m ahead and 20 m to a side. | dragonpilot draws every `liveTracks` point that projects on its view, however far or wide; the pack the 52 nearest within the pin's reach (two layers a track; 56 would fill the 128), more than the radars openpilot supports send. A point past 250 m or wider than 20 m that dragonpilot's view still shows (a wide one far ahead) isn't drawn. |
| An arc's stroke ends round, flat or square, with no corner radius, and one arc has one cap. | Below half torque, at 56 px thick, dragonpilot's ends (flat with 28 px corners) are half circles, and the pack's round caps draw them exactly. Above half torque (up to 224 px thick) dragonpilot's ends stay flat with 28 px corners, while the pack's are half circles of half the thickness, shortened so their length matches: rounder, cutting up to about 84 px off each outer and inner corner at full torque. Flat caps (`"cap": "butt"`) would be at most 11.6 px off at each corner there, but square below half torque, the common case; a cap that changes with the torque would need two arcs whose filters stop while one is hidden. |
| An arc's radius is at most twice its box's height, and a group at most twice its parent. | The torque bar's 4800 px circle is drawn in two nested groups, a box four road views tall. It works; it isn't obvious. |
| Positions are fractions of the app's road view, whose shape isn't the comma's. | dragonpilot's pixel layout is stretched to the phone's road view: the torque bar keeps its place, not its proportions. |
| `toggle()` counts on the app's frame clock. | The border bars blink on dragonpilot's 20 Hz count, up to the phase of the comma's own frame clock (under 50 ms). |
| No language in expressions, and no strings per language in overlay.json. | Not needed here (dragonpilot's onroad text is English), but a pack whose text should be translated has to send it from export.py, translated by the fork's own `tr()`: in the comma's language, not the phone's. |
| No name says whether the button is engageable, and a pressed button isn't one. | dragonpilot's wheel icon is at 180 / 255 while its button isn't engageable or is pressed: export.py sends `engageable` (selfdriveState's, as exp_button.py reads it); the pressed state (a touch on the comma's screen) isn't drawn. |

## dragonpilot's wheel icon

Outside experimental mode dragonpilot's experimental-mode button shows its own wheel icon, a wheel with dragonpilot's
wordmark round it (`selfdrive/ui/onroad/exp_button.py`). The pack draws it there: the design's `wheel` is hidden while
it shows, and a group pinned to the button's rectangle (`"pin": {"hud": "wheel"}`) draws the button as exp_button.py
does, its 192 px circle black at 166 / 255 and the 144 px icon at its centre in white, at 180 / 255 while the button
isn't engageable (export.py's `engageable`), else opaque. In experimental mode dragonpilot shows openpilot's
experimental icon, which is the design's own, so the pack draws nothing then. Above the hide-HUD speed the whole
button is hidden, as dragonpilot hides its HUD.

The picture (overlay.json's `images.wheel`) is dragonpilot's `dragonpilot/selfdrive/assets/icons/chffr_wheel.png`
(0.11.1, 3e8edb7e) as dragonpilot's UI loads it: its 266 px PNG resized to 144 px by raylib's `image_resize`
(`gui_app.texture`), so the pixels the pack draws on the comma 3X's scale are the comma's. It's kept in overlay.json,
as the SDK holds text alone; build-overlay.py keeps it, and `build-overlay.py --wheel PNG` replaces it. Made with
raylib's Python binding (`pyray`), from a dragonpilot checkout:

```python
import pyray as rl
image = rl.load_image("dragonpilot/selfdrive/assets/icons/chffr_wheel.png")
rl.image_resize(image, 144, 144)
rl.export_image(image, "chffr_wheel-144.png")  # then optimised losslessly
```

**Attribution: © Rick Lan / dragonpilot, used under dragonpilot's LICENSE.md** (Copyright (c) 2019, Rick Lan), which
permits use for non-commercial purposes with its notice kept, and needs the copyright holder's written permission for
commercial use. CommaView is free but accepts donations, so permission was asked of the author on 2026-11-12: until
he gives it, its use here is pending, and the icon is to be removed (or `build-overlay.py --wheel PNG` used to swap in
CommaView's own) if he refuses. The rest of this pack is MIT, as its manifest says; the icon is under dragonpilot's
licence, not the pack's.

## Preview

The store's pictures of the pack, one for each design (they travel in the official bundle, not in the public SDK's
copy of this example, which holds text files only), each 1280 × 720 and drawn by CommaView's pack previewer, the pack
studio's renderer:

| File | Design |
| --- | --- |
| `preview.png` | the default, for a design without its own: the comma 3X picture |
| `preview-comma3x.png` | comma 3X (`--design comma3x`) |
| `preview-comma4.png` | comma four (`--design comma4`): the design alone, as the pack draws nothing there |

`preview.png` and `preview-comma3x.png` are the pack on the app's comma 3X design at 3 s into the studio's sample
drive, drawn as dragonpilot (`--fork dragonpilot`: the sample drive reports sunnypilot, so without it the HUD would be
sunnypilot's), with this block standing in for export.py's:

```json
{"rainbow": true, "leadStats": true, "blinker": {"left": false, "right": false}, "hideHudSpeed": 0.0, "torqueCar": true, "torqueShown": 1.0, "torque": 0.4, "torqueEngaged": true, "engageable": true, "tracks": [{"id": 3, "d": 18.0, "y": 3.1, "v": 0.4}]}
```

The previewer's options for it: `--design comma3x --fork dragonpilot --preview-at 3`, with the sample drive as `--drive`
and that block as `--ext`.

Drawn from it, it shows the rainbow path, one radar track (its red dot and its four lines in
Inter, under the path as dragonpilot draws its tracks) and dragonpilot's torque arc at its 4x scale, filled 0.4 of the
way right with its centre dot. The sample drive has no lead chevron (no openpilot longitudinal), so no lead stats, and
no blinker, so no border bars. The HUD is dragonpilot's own, which is openpilot's: MAX, the speed and the
experimental-mode button with dragonpilot's own wheel icon, with no speed-limit sign, Smart Cruise chips or road name (the sample drive's are
sunnypilot's, which `--fork dragonpilot` leaves out), in the engaged border's green (the drive has no ALKA).

`preview-comma4.png` is the same block at the same moment with `--design comma4`: the pack draws only on the comma 3X
design's parts, so it shows that design as it is with the pack installed, nothing added, rather than leave the store
showing the comma 3X picture to someone whose Live View draws the comma four's.

From 0.2.9 the pack is for dragonpilot's own look alone: its manifest's `designs` is `["comma3x", "comma4"]`, the
app's designs that match dragonpilot's screen, so the app never draws it on CommaView's own design, and it has no
`preview-commaview.png` (the store says it doesn't draw there).

## Check it

```
tools/check-pack.py examples/dragonpilot-hud \
  --module dragonpilot.selfdrive.ui.dashy_qr --attr dp_ui_lead=3 --attr dp_ui_rainbow=true --attr dp_ui_hide_hud_speed_ms=0 \
  --service 'liveTracks={"points": [{"trackId": 3, "dRel": 18.0, "yRel": 3.1, "vRel": 0.4}]}' \
  --service 'carOutput={"actuatorsOutput": {"torque": -0.4}}'
```

On a comma: dragonpilot 0.11.1 on a comma 3X, with Rainbow path and Display Lead Stats (All) on in its settings,
a car with radar for the tracks (straight road and curve), a drive with the blinker and a car in the blind spot, and
Hide HUD above a speed set; Live View on the app's comma 3X design, and on another design (nothing drawn).
