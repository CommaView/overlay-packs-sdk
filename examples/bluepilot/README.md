# BluePilot (official pack)

CommaView lists this pack as an official pack in the app's overlay pack catalog, offered to commas running BluePilot.

CommaView lists BluePilot (`BluePilotDev/bluepilot`) but its runtime exports
only what BluePilot shares with sunnypilot. This pack brings what BluePilot adds to sunnypilot's onroad screen, read
the way BluePilot's own widgets read it (written against `bp-7.0` at `773f7f1d`, and for BluePilot 7.1, `bp-current` at
`e2032cfd` on openpilot v0.11.3, from 0.2.9: see [BluePilot 7.1](#bluepilot-71)). Every element follows the BluePilot
setting that turns it on, so the app shows what the driver chose on the comma.

It runs only on BluePilot (`requiresModules`: `openpilot.selfdrive.ui.bp.onroad.blindspot_renderer`, which both of
BluePilot's road views import). Its overlay is level 3. export.py sends both of BluePilot's screens' figures, and
overlay.json draws the comma 3X's or the comma four's by the design on screen (`screen`), which isn't always the
comma's own; on CommaView's design it draws nothing (its manifest's `designs`, and its layers too, for an app from
before them). `build-overlay.py` writes `overlay.json` from BluePilot's
pixel numbers (the comma 3X's 2100 × 1020 content rect, the comma four's 476 × 240 beside its 60 px panel): edit
that, not the JSON (`python3 examples/bluepilot/build-overlay.py`). It shares `fork_ui.py`, beside the
examples, with dragonpilot-hud's: openpilot's `FirstOrderFilter` as `smooth()`'s time constant and `blend_colors`.

## Every element BluePilot adds or changes, and what this pack does with it

BluePilot changes no sunnypilot onroad file: it swaps its own `*BP` classes in from `selfdrive/ui/layouts/main.py`
(comma 3X) and `selfdrive/ui/mici/layouts/main.py` (comma four). Paths below are under `selfdrive/ui/bp/`.

| Element | Device | BluePilot's files | Shows | Decision |
| --- | --- | --- | --- | --- |
| Hybrid battery gauge | 3X | `onroad/hybrid_battery_gauge.py` (flat), `onroad/hybrid_battery_gauge_arched.py` | A battery outline filled to `carStateBP.hybridBattery.socActual` (red < 20 %, yellow < 50 %, green), the %, volts and signed amps (green charging, red drawing). `FordPrefHybridBatteryStatus`, `FordPrefHybridDriveGaugeSize`. | **Pack**, on the comma 3X design, over the HUD and the driver-monitor icon as BluePilot draws it (`"slot": "overHud"`), laid out as `_render_gauges` lays it out: export.py works out its place at `FordPrefHybridDriveGaugeSize` (90/176 or 125/176 of its natural size), beside the driver-monitor icon (60 px higher with sunnypilot's Developer UI at the bottom, `DevUIInfo` 1 or 3) and moved right with the HUD while the confidence-ball strip shows, each x and width as a + b × the battery's box width, which overlay.json measures as BluePilot does (its % in Inter Bold, `textWidth`). Its background box and glow, the body with its outline outside it and its hollow terminal, the fill from BluePilot's animated charge (from 50 %, about 5 s behind on the comma 3X, stepped as BluePilot's: once a UI frame while the flat battery shows; the arched battery's its own, twice a frame while it shows and once while it's hidden), the % to the right of the terminal and the volts over the amps, in Inter at BluePilot's weights. Beside the power flow bar both sit in one container centred on the screen. With `FordPrefGaugeStyle` 1 and the power flow on, the arched style: its segment at the arch's left end, its fill, its % and its volts and unsigned amps set along the arch. |
| Power flow gauge | both | `onroad/power_flow_gauge.py`, `onroad/powerflow_gauge_arched.py`, `mici/onroad/powerflow_gauge.py` | `carStateBP.hybridDrive`: demand / regen as a centre-zero bar (3X, with the power flow mode and why the engine is on), a bar up the left edge (comma four); in electric drive, brackets at the demand that starts the engine. `FordPrefHybridPowerFlow`, `FordPrefHybridDriveGaugeSize`. | **Pack**. The comma 3X's flat bar on the comma 3X design (not CommaView's, whose cluster is there), over the HUD (`overHud`): 0.32 or 0.38 of the width, 0.85 of that with sunnypilot's Developer UI at the right (`DevUIInfo` 2 or 3) and 0.92 of that beside the ball strip, 125 or 160 px, centred on the driver-monitor icon, in a container 8 px round it with its 2 px border in the mode colour; its value filtered as BluePilot's (rc 0.05 s, a step every UI frame at BluePilot's frame rate), regen green below -0.01 and the fill only above 0.005; the track narrowed to the threshold in electric drive, its inset shadow and outline; the highlight over the fill alone; the scale ticks at its top and bottom, square-ended; BluePilot's corner brackets, swelling toward 1.3 near the threshold (its bounce filter stepped every UI frame) and turning red past 80 % of it. With `FordPrefGaugeStyle` 1, BluePilot's arch (`powerflow_gauge_arched.py`): its band, borders and ticks round a 3400 px circle, the flow from its top, the mode and why the engine is on along it, at 0.75 or 1 by the gauge size and turned 2° with the battery beside it. The comma four's edge bar, 20 px with its ticks and its shadowed centre line (the track, the fill and the white line one rect, between hard gradient stops), or with `FordPrefHybridPowerFlowAlternate` its ring round where BluePilot's 50 px wheel sits (fixed, as BluePilot's: the design's wheel fades and slides away), its spokes' ends square and drawn in BluePilot's 49 steps; both over the wheel and the torque bar (`overHud`), as BluePilot draws them in its HUD. |
| Brake lights | both | `onroad/hud_renderer_bp.py` (`_brakes_on`), `mici/onroad/hud_renderer_bp.py` | The current speed (3X) or the wheel (comma four) turns red while `carStateBP.brakeLightStatus.brakeLightsOn`. `ShowBrakeStatus`. | **Pack**: on the comma 3X design the design's speed is hidden and the pack draws it in red in its place (`hide`, `"pin": {"hud": "speed"}`) at BluePilot's sizes and places in Inter, its unit with BluePilot's 2 px drop shadow; on the comma four's, the design's own wheel tinted (255, 60, 60) at its own fade, its critical wheel too (`style`'s `tint`). |
| Lateral mode letter | both | `_draw_lateral_control_overlay` in both HUDs | "A" blue (angle), "C" orange (curvature), "OP" grey on a light disc over the wheel, from `controllerStateBP.activeLateralMode` (Ford cars only). `BpShowLateralControl`. | **Pack**, pinned to the design's wheel (`"pin": {"hud": "wheel"}`): the disc and the letter in Inter Bold at BluePilot's sizes (0.4 of the comma 3X's button, 0.65 of the comma four's wheel), the letter's line centred on it and never shrunk ("OP" runs past its disc, as BluePilot's). The comma four's tap to switch modes isn't (gap 3). |
| Confidence ball and MADS beam | both | `mici/onroad/confidence_ball_bp.py` | A ball whose height is the model's confidence (`modelV2.meta.disengagePredictions`, the stock ball's filter), green / amber / red, white on override; a cyan or purple beam while MADS steers or brakes alone. Left strip on the 3X (`BPShowConfidenceBall`), right panel on the comma four (always). | **Pack**: the 3X's 120 px strip with its 50 px ball at x 70 and the beam's thirds as BluePilot draws them (its fade out to x 155), under the HUD as BluePilot's; on the comma four design it replaces the design's own ball on its panel (`hide`), the ball at the panel's right edge and the beam half faded there, drawn after the blind-spot edges over the whole screen, as BluePilot's. BluePilot also moves the 3X HUD right 120 px to make room, and so does the pack while the strip shows (`inset` with a `when`). |
| Blind spot screen edges | both | `onroad/blindspot_renderer.py` | Red from the left or right edge while `carState.left/rightBlindspot`, 0.75 fading linearly to nothing, pulsing every 3 s. `ShowBlindspotOverlay`. | **Pack**, from the app's own `blindspot.left/right`: a linear gradient 250 px into the comma 3X's content, under its HUD; and on the comma four 125 px into each side of its whole screen (`"pin": {"hud": "screen"}`), the right one over the ball panel and under the ball, over the border and the corners, as BluePilot draws them. Each side's fade as BluePilot's filter (rc 0.15 s) at the screen's frame rate (173.8 ms on the comma 3X at 20 fps, 158.2 on the comma four at 60), its alpha in BluePilot's whole steps of 255 (`int()`), and nothing once its filter is at or under 0.01, as BluePilot draws none. While the setting is off or carState isn't valid BluePilot returns before drawing them or stepping their filters, so the pack sends `show.blindspot` false then and feeds each filter `null` (a `smooth()` only stepped, its layer not drawn, holds on a null). |
| Radar lead overlay | 3X | `onroad/chevron_metrics_bp.py`, `onroad/model_renderer_bp.py` | Under the lead, three boxes (distance, speed, time gap), outlined blue for a radar lead and red for a vision one, a triangle pointing at it; under 100 ft (until 125 ft) at the top of the road, pointing down; the second lead's too where it's more than 3 m from the first. `FordPrefShowRadarLeadOverlay`, `FordPrefRadarOverlaySize`. | **Pack**, both leads, one group repeated over export.py's list in BluePilot's order and pinned to the road where ModelRendererBP places each lead (`"pin": {"car": ["item.d", "-item.y"]}`: its distance and offset smoothed as BluePilot's, rc 0.4 s and 0.5 s, from each lead's first value), at `FordPrefRadarOverlaySize` (0.6, 1 or 1.5): each box its text + 2 × 12 px wide as BluePilot measures it (`textWidth` in Inter SemiBold), 15 px apart, the row centred on the chevron's point (on 7.1 its middle box on it, with the taller triangle and the lead's source symbol: [BluePilot 7.1](#bluepilot-71)), which is kept on the screen as `_update_lead_vehicle` keeps it (x up to the content's width less sz / 2, y up to its height less 0.6 sz, `pin.x` and `pin.y`), and the row within BluePilot's margins; BluePilot's semibold text with its drop shadow 2 px down and right at every overlay size, the outline outside the box, the triangle as wide as the middle box with its outline in the glow colour; up close every lead's at BluePilot's place at the top, the second's drawn over the first's, each with its own triangle and colour; faded in over 0.5 s as BluePilot's (+0.1 a UI frame), the fade, the close-range layout and the places held while ModelRendererBP doesn't draw leads (`radarState` not valid, no model or calibration this drive, or the overlay off without openpilot longitudinal). The design's lead chevron is hidden while the overlay is on: BluePilot draws none then. |
| Lead chevron colours, smoothing and size | 3X | `onroad/model_renderer_bp.py` | With the overlay off (and openpilot longitudinal, as ModelRenderer's): each lead's chevron, its glow (0, 134, 233) and fill (0, 100, 200) for radar, (218, 202, 37) and (201, 34, 49) for vision, at the smoothed place, sized by the overlay's size and kept on the screen. | **Pack**: with the overlay off the design's leads are hidden and BluePilot's drawn in the same repeated group (`_draw_lead_indicator`: the glow 1.55 sz either side and sz / 10 past the chevron, the chevron 1.25 sz either side, its fill's alpha from the smoothed distance and speed). With the overlay on (its default) BluePilot draws none, and nor does the pack. |
| Complication | comma four | `mici/onroad/complication.py` | Lower right: the lead's speed (orange slower, green faster) under a small red chevron, the speed, the lead's distance or the time to the lead, fading over 3 s after the lead goes. `mici_complication`. | **Pack**, over the comma four's border and corners as BluePilot draws it (on the `screen`), at BluePilot's place and sizes by kind (68, 55 or 50 px in Inter Bold, the unit 24), each over a copy in `#000000B4` 3 px down and right, and the lead speed's chevron. |
| Lane lines, road edges, path edges | 3X | `onroad/model_renderer_bp.py` | Wider lanes; inner lanes green engaged, grey on override, black disengaged, with glows; wider, fainter road edges; new path edges in the status colour. `BPDisableLaneLineStatusColor`. | **Pack**, on the comma 3X design: the design's lane lines and road edges hidden and BluePilot's drawn along each, under the path as BluePilot draws them (`"underPath": true`). The lane lines 0.05 m × probability either side from 0.4 probability (in Minimal Driving View 0.075 m for the current lane's lines and 0.09 m for the outer ones), the current lanes in the status colour brightened by probability (white with `BPDisableLaneLineStatusColor`, a neutral blue in Minimal Driving View), the outer ones white, every lane line's 12 px glow at 0.12 of its alpha (the outer ones' at most 0.04); the road edges 0.05 m either side (0.075 in Minimal Driving View), red at 0.6 of the model's certainty, with their 18 px glows at 0.08 (`outset`, in pixels); the path's 4 px line across its far end in the status colour, as far as the path reaches. BluePilot also makes 4 px ribbons down the path's sides, but draws them wound back-facing, and raylib culls back faces: they never show on its screen (rendered headless, they appear only with culling off), so the pack draws none. |
| Path smoothing | 3X | `onroad/model_renderer_bp.py` | Gaussian and temporal smoothing of the projected path. | **App**: the app's comma 3X design smooths BluePilot's path as BluePilot does (CommaView's `BluepilotPath`): the polygon's y through the same 5-point Gaussian, so its sides bend where it narrows; the 0.3 temporal damping is left out (a steady path settles to the same). |
| Rainbow lanes and BluePilot's rainbow path | both | `bluepilot/ui/lib/bp_shaders.py` | A GLSL rainbow on the inner lanes (`BPRainbowLines`) and on sunnypilot's RainbowMode path. | **Skip**: the app already draws sunnypilot's rainbow path; the rainbow lanes could be drawn (gap 2) but the pack's layers are spent. |
| Steering wheel | both | `onroad/exp_button_bp.py`, `mici/onroad/hud_renderer_bp.py` | The wheel turns with `steeringAngleDeg` (`BPAnimateSteeringWheel`), in the comma 3X's or comma four's icon (`BPSteeringWheelIconStyle`), or a theme's. | **Pack** for the turn: the design's wheel turned by `-car.steeringAngle` with `BPAnimateSteeringWheel` (on by default), held still with it off, on both designs (`style`'s `turn`; the experimental-mode icon never turns). The icon style and a theme's wheel: the design's own (gap 1). |
| Driver monitoring icon style | both | `onroad/driver_state_bp.py`, `lib/dm_icon_style.py` | Either device's DM icon on either. `BPDMStylingChoice`. | **Skip**: the app's own icon (gap 1). |
| Set speed in the theme's accent | comma four | `mici/onroad/hud_renderer_bp.py` | | **Skip** (gap 1). |
| Torque bar | both | `onroad/torque_bar_renderer_bp.py`, `torque_bar_state_bp.py`, `mici/onroad/torque_bar_bp.py` | Sunnypilot's torque bar, smoother; while a hybrid gauge shows, an 11 px strip at the top of the gauges' container in its place, or with the arched gauges a 12 px strip along the top of the arch. `TorqueBar`. | **Pack** for the strips: while a hybrid gauge shows the design's arc is hidden (`hide` `torqueBar`) and, with sunnypilot's `TorqueBar` on, BluePilot's strip drawn from the app's `steer.torque`, over the HUD (filtered as BluePilot's, rc 0.2 s, easing to 0 and back while it isn't steering, its fade rc 0.15 s unless disengaged or braking alone, each `FirstOrderFilter` a step every 1/20 s comma 3X frame as `smooth()`'s time constant: 224.1 and 173.8 ms; while engaged opaque white turning yellow over the last quarter, as `blend_colors` mixes in HSV, otherwise white at 0.35 of the fade; the tracks, tick and divider at BluePilot's `int()` alphas): flat at the top of the container with its centre tick and divider; arched (`render_strip_arched`), its round-ended track 2 px over the arch from the battery's end to the power flow's, the torque from the turned top less a tick (9.75 degrees to the left end, 9 to the right), or with the power flow alone from the top, 7.5 each way. Otherwise the design's arc, which the app draws as BluePilot's own for BluePilot. |
| Informational alerts as a pill | 3X | `onroad/alert_renderer_bp.py` | | **Skip**: packs are kept away from alerts, on purpose. |
| Minimal Driving View, hidden border | both | `onroad/cameraview_bp.py`, the road views | `BPHideCameraView` paints the camera black; `BPHideOnroadBorder`. | **Pack**: a black `backdrop` while `BPHideCameraView` is on, and the design's `border` hidden while `BPHideOnroadBorder` is: the comma 3X's band and the comma four's rounded corners. |
| Theme packs and scenes | both | `lib/theme_pack.py`, `lib/theme_scene.py`, `lib/theme_scene_assets.py` | 11 seasonal colour packs for the path, lanes, lead and wheel, a sky, and scenes with particles, decor, a mascot and fireworks. | **Skip**: cosmetic, and beyond the picture and layer limits (gap 4). |
| 8-Bit "Rad Racer" | both | `onroad/rad_racer_*.py`, `mici/onroad/rad_racer_mici.py` | A pixel-art road, skyline and cars; on the 3X a purple cluster in place of the HUD. | **Skip**: a design of its own (`"design"`) could start it, but its sprites and scrolling road need more than the format has (gap 4). |
| Controls debug panel, comma four lateral debug | both | `bluepilot/ui/widgets/debug/`, `mici/onroad/lateral_debug_mici.py` | Graphs of steering and longitudinal control, an angle-factor stepper. | **Skip**: tuning tools that write params; not for the app. |

Nothing here needs native code in the exporter: what a driver gets from BluePilot's screen (its gauges, the lead
overlay, the lateral mode, the brake lights) the pack can draw, and what it can't is BluePilot's restyling of
elements the app already draws its own way.

## BluePilot 7.1

BluePilot 7.1 (`bp-current` at `e2032cfd`) is built on openpilot v0.11.3 with sunnypilot's HUD. Its onroad widgets
are 7.0's but for the lead overlay and what it reads, and 0.2.8 drew no lead there (it sent `leads: []`), so the
app's comma 3X design showed no lead boxes and no time gap for it. From 0.2.9 the pack draws both releases' leads:

- **What it reads.** openpilot 0.11's radarState names a lead's flag `present` (7.0's `status`) and its calibration
  `extrinsicsCalibration` (7.0's `liveCalibration`). export.py reads whichever the comma's schema and UI have, as
  ModelRendererBP does.
- **Its lead overlay** (`chevron_metrics_bp.py`), when BluePilot's ChevronMetricsBP is 7.1's (it loads the symbols'
  textures in `__init__`; where the UI hasn't loaded it, a lead with `present`): the triangle `max(72, int(128 ×
  size))` px tall (7.0's 40), with the lead's source symbol in it, BluePilot's own `img_radar.png` (turned 90°) or
  `img_vision.png`, `min(78 × size, 0.6 × the triangle)` px on its centroid, 6 × size px toward the apex for radar,
  faded with the overlay; the row placed with its middle box and triangle on the lead and kept 20 px inside the
  content (7.0 centres the row and clamps it in screen px), up close centred on the content (7.0: 30 px left of it);
  and the close-range triangle filled (7.0 winds it backwards, so raylib culls its fill and draws the outline alone,
  as the pack now draws it for 7.0).
- **Its smoothing.** With the overlay on, a vision lead's place follows it sideways through rc 0.2 s
  (`VISION_OVERLAY_LATERAL_SMOOTHING_S`; 7.0 and radar leads 0.5 s): ModelRendererBP's value where the UI loaded it,
  else 0.2 s wherever the release is 7.1's (the comma four's UI, which doesn't load it).
- **Changed for 7.0 too.** Up close, 0.2.8 filled 7.0's triangle; from 0.2.9 it's the outline alone, as BluePilot 7.0
  draws it (its fill wound backwards and culled).

Not drawn: 7.1's model-path colour (`CustomModelPathColor`, BluePilot 6.0's path colours brought back; "Stock" by
default), as the path is the app's.

### The radar and vision symbols

`img_radar.png` and `img_vision.png` are the BluePilot authors' artwork (`bluepilot/assets/images/` in
BluePilotDev/bluepilot), used under BluePilot's repository licences: its `LICENSE` (comma's MIT) and its `LICENSE.md`
(sunnypilot's Custom MIT, which asks for written permission for commercial, for-profit or closed-source use). Neither
says which covers the images, and this pack's own MIT licence doesn't cover them. LICENSE.md asks that a
redistribution keep its notice and this acknowledgment: "This software is licensed under a custom license requiring
permission for use."; and that a project using it visibly mention: "This project uses software from Haibin Wen and
SUNNYPILOT LLC and is licensed under a custom license requiring permission for use."

**Not to be published until BluePilot's authors have given permission.** Publishing the pack stays with CommaView's
owner.

They're kept in overlay.json as BluePilot draws them: loaded at 128 px and the radar one turned (`python3
build-overlay.py --radar img_radar.png --vision img_vision.png` puts them in; without the flags it keeps
overlay.json's).

## What the pack format gives it, and its gaps

The pack uses the format's parts that put it in BluePilot's layout: hiding and pinning to the design's parts (the
brake-red speed, the lateral letter on the wheel, the comma four's ball, the lead chevron, the road edges and the torque
arc hidden where BluePilot draws its own), the design on screen (`screen`), Minimal Driving View (a backdrop), the
hidden border, the second lead's pin, the ball's colours as expression stops, the HUD moved over for the ball strip
only while it shows (an `inset` with a `when`) and BluePilot's lane lines and road edges along the model's; and:

- **Order.** The comma 3X's gauges and torque strip draw over the HUD and the driver-monitor icon, and the comma four's
  edge bar and ring over its wheel and torque bar (`"slot": "overHud"`); the comma four's blind-spot edges cover its
  whole screen, the ball panel and corners included, with the complication over its border and the ball over the
  edges (`"pin": {"hud": "screen"}`); the lane lines and road edges draw under the path (`"underPath": true`). What
  BluePilot draws under its HUD (the lead overlay, the comma 3X's ball strip and blind-spot edges) stays there.
- **The design's own wheel.** The comma four's wheel is tinted red while braking at its own fade, in place of a ring
  round it, and the wheel turns with `BPAnimateSteeringWheel` on both designs and holds still with it off (`style`).
  `BPHideOnroadBorder` hides the comma four's rounded corners too (`border`).
- **Pixel widths.** BluePilot's 4 px line across the path's far end, its 12 px lane glows
  and 18 px road-edge glows (`outset`); the comma four ring's square spoke ends and the bars' ticks (`cap`).
- **Text.** Every text is Inter at BluePilot's weights and raylib's metrics (`"font": "inter"`), its sizes and tops
  BluePilot's; the lead boxes are their text + 24 px, 15 px apart, the row centred and kept within BluePilot's
  margins (`textWidth`, `pin.x`, `pin.y`), and the battery's box is as wide as its % (`textWidth`), so export.py
  measures nothing. The drop shadows are their 2 or 3 px exactly, the lead boxes' at every overlay size (each shadow
  in a copy of its text's group, 2 px down and right).
- **The arched gauges** (`FordPrefGaugeStyle` 1), in the layers the rest saved: the power flow's arch, the battery's
  segment, their texts set along it and the torque strip over it.

The 128 layers are all used, freed where a merge draws the same: the lead overlay's two rows and BluePilot's chevrons
are one repeated group (its first and last boxes' texts in one group, anchored at its two ends), each blind-spot pair
one rect whose gradient has a stop for each edge, the comma four's bar track, fill and centre line one rect between
hard gradient stops, its ball panel and beam one rect (the beam's colours over black), the battery's body and its
outline one rect, the arch's borders in its ticks' path, and the gauges' group itself the box the arch needs.

What's left:

1. **Restyling the app's own elements.** A pack can hide a part and draw its own, as this one does BluePilot's lead
   chevron with the overlay off, but a theme's set speed, its DM icon style and its wheel icons aren't drawn: the 128
   layers are spent, first on what BluePilot draws with its default settings, then on what its settings turn on.
2. **BluePilot's rainbow lanes.** Possible as a ribbon whose 16 expression stops run down the view (`"space":
   "view"`), piecewise-linear where BluePilot's shader is per pixel; not drawn, for want of layers.
3. **Display only.** The comma four's tap on the letter switches BluePilot's lateral mode; packs can't take input,
   by design.
4. **Limits for skins.** 8 pictures and 96 KiB of PNG, 128 layers, no sprite sheets or particles: BluePilot's
   theme packs and Rad Racer don't fit.
5. **Alerts, by policy.** The app's alerts stay over everything a pack draws. BluePilot draws its comma four edges,
   complication, letter, bar and ring over its alerts; the comma four's alert covers its whole road view, so during
   one the pack's `overHud` layers and the letter aren't drawn and its `screen` group draws only outside the road
   view (the ball panel). The app's comma 3X alerts don't move over for the ball strip, as BluePilot's do.
6. **Not exact, without a format change:**
   - BluePilot tapers its glows with the line's width on screen (`_expand_polygon` scales the 12 or 18 px by the
     line's local width over its widest); the pack's are 12 and 18 px all the way, so wider than BluePilot's toward
     the horizon.
   - Where no hybrid gauge shows, the app draws BluePilot's own torque arc (lower than sunnypilot's and filtered
     slower) for BluePilot, as the design's `torqueBar`; an app before that draws sunnypilot's.
   - Text sizes are size 1's at the other gauge sizes (within 3 % for the flat battery, 0.7 % for the arched gauges,
     BluePilot's `int()` rounding). The power flow text shrinks smoothly to fit, where BluePilot steps a pixel at a
     time.
   - On a road view of another shape than the comma's 2100:1020, the pack draws in BluePilot's px as the app scales
     the comma's screen to fit (`min(width / 2160, height / 1080)`, the comma four's `min(width / 476, height /
     240)`), the same length across and down: the view is 2100 px wide and taller on a narrower view (the 16:9
     preview's 2100 x 1155), 1020 tall and wider on a wider one. Each element keeps BluePilot's proportions (the lead
     boxes, the gauges' text in their boxes, the arch's square, the ball strip's 120 px, the complication's 80 px) and
     is placed from the edge or the middle BluePilot places it from: the gauges and the arch from the content's
     bottom, the power flow bar 0.32 of its width, the complication from its right. Not followed: the HUD's inset
     (a number: 120 px of 2100, more on a wider view), the road's px widths (the path's edges and end line, the
     lines' glows: numbers of 1020, as the road's layers don't read `view.aspect`) and the comma four's
     power-flow bar's ticks (they spread with a taller bar).
   - The arched gauges' texts are at raylib's unscaled size, as BluePilot's `rl.draw_text_pro` draws them (openpilot
     scales only `draw_text_ex` by its 1.16), placed from the scaled measures as BluePilot places them. The mode's and
     reason's characters are spread by one tracking, 0.0838 em, where BluePilot spreads each by 16 % of its own
     advance: within 3 px at each end for every text Ford's cluster sends. The %, volts and amps are set along the
     arch where BluePilot turns each as one straight text.
   - The arched gauges' bands, power flow bar and battery fill are `arc_bar_pts`' bars: 7 px past each end of their
     span, as here, but with 7 px rounded corners where the pack's are square. Its two bands, the power flow's drawn
     after the battery's fill and borders, are one arc here, darker in a hard-stopped gradient where BluePilot's
     overlap, and the fill's and the borders' last 7 px darkened as the power flow's band covers them.
   - The ring's spokes are an arc square at its ends 3 px past the end spokes' middles: at its inner and outer edges
     about 1.5 px off.
   - The leads are placed at export.py's smoothed distance and offset, sent up to 20 times a second, so the overlay
     and chevrons move in those steps (BluePilot's comma 3X draws at 20 frames a second too); the car pin
     interpolates the road's height there between the path's points, where ModelRendererBP takes the z of the point at
     or before the lead (`_get_path_length_idx`): a few px apart on a steep grade.
   - The last box's text is set from the box's right pad (anchored at its group's end), BluePilot's from its left
     pad: the same place while the text is as wide as `textWidth` measures it, as Inter's raylib advances are.
   - Sunnypilot's elements BluePilot doesn't draw (on the comma 3X its bottom fade with `TorqueBar` and its
     ChevronInfo text; on the comma four its blind-spot icons, the wheel's slide on a blind spot, and the bottom fade
     while disengaged) the app leaves out for BluePilot too; an app before that draws them.
   - On a design that isn't BluePilot's (CommaView's) the letter's disc is a plain box round it, not the gradient
     disc.

## What needs a test in a Ford

None of it has run on a comma. In a Ford hybrid on BluePilot `bp-7.0`, and again on 7.1 (`bp-current`), with the
settings on:

- the battery and power flow figures against the comma's gauges (charging and drawing, regen, electric drive with
  the engine-start brackets swelling near the threshold), on both devices; on the comma 3X each gauge alone and both
  in their shared container, at both of `FordPrefHybridDriveGaugeSize`'s sizes, with the ball strip and without, and
  with sunnypilot's `TorqueBar` (the strip at the top of the container, the design's arc gone), and with
  sunnypilot's Developer UI at the bottom, the right and both (`DevUIInfo`: the gauges higher, the bar narrower);
- the battery's fill rising from 50 % at the start of a drive, the bar easing and the brackets bouncing, as
  BluePilot's do (stepped every UI frame on the comma, at its 20 or 60 frames a second);
- with the brake lights: the comma 3X design's red speed in the design's place, its unit's shadow, the comma four's red
  wheel; the A / C / OP letter on the design's wheel as the car changes lateral mode; the wheel turning with the
  steering, and still with `BPAnimateSteeringWheel` off;
- the confidence ball against the comma's, engaged and with MADS steering alone; the blind spot edges, the comma
  four's across its border, corners and ball panel, under its ball;
- the lead overlay's figures, its boxes against the comma's (their widths are Inter's advances in BluePilot's font
  atlas, as the app's `textWidth` has them), following the lead as smoothly as BluePilot's, kept inside the screen
  near its edges and at its bottom, its radar / vision outline, its close-range layout with both leads' rows (the
  second's over the first's), the second lead's overlay and each of `FordPrefRadarOverlaySize`'s sizes with its text
  shadow; on 7.1 the taller triangle with the radar or vision symbol, the middle box on the lead, a vision lead
  following sideways faster, and the close-range triangle filled (on 7.0 its outline alone); no lead chevron while
  it's on; with it off and openpilot longitudinal, BluePilot's radar / vision chevrons
  for both leads, solid as a lead closes; the comma four's complication at each kind;
- with `FordPrefGaugeStyle` 1, the arched gauges against the comma's, with the battery and without, at both sizes,
  and with `TorqueBar` the torque strip along the arch;
- Minimal Driving View (`BPHideCameraView`) blacks the app's camera out under the road and widens the lane lines and
  road edges, and `BPHideOnroadBorder` hides the comma 3X design's border and the comma four's rounded corners;
- the lane lines' colours (engaged, override, disengaged, `BPDisableLaneLineStatusColor`) and the lane lines' and road
  edges' widths and glows against BluePilot's, with and without Minimal Driving View, under the path; the path's
  edges in the status colour, ending where BluePilot's path ends;
- with `BPShowConfidenceBall`, the comma 3X design's HUD moving over for the ball strip, and the battery gauge with
  it, clear of the driver-monitor icon;
- each on the app's comma 3X, comma four and CommaView designs, whichever comma it is;
- that Live View's Details report the pack `active`, and that BluePilot's screen keeps its frame rate.

## Preview

The store's pictures of the pack, one for each design it draws on (they travel in the official bundle, not in the
public SDK's copy of this example, which holds text files only), each drawn by CommaView's pack previewer, the pack
studio's renderer:

| File | Design | Size |
| --- | --- | --- |
| `preview.png` | the default, for a design without its own: the comma 3X picture | 1280 × 720 |
| `preview-comma3x.png` | comma 3X (`--design comma3x`) | 960 × 540 |
| `preview-comma4.png` | comma four (`--design comma4`) | 960 × 540 |

The designs' own are 960 × 540 (`--size 960x540`) so the bundle stays within 512 KiB with all three.

From 0.2.8 the pack is for BluePilot's own look alone: its manifest's `designs` is `["comma3x", "comma4"]`, the app's
designs that match BluePilot's screen, so the app draws it there and never on CommaView's own design (which drew the
radar lead overlay, the BRAKE pill and the lateral letter on it until 0.2.7: its overlay draws none of them there now
either, for an app from before `designs`), and it has no `preview-commaview.png`.

`preview.png` and `preview-comma3x.png` are the pack on the app's comma 3X design at 3 s into the studio's sample
drive (sunnypilot's `TorqueBar` off, its default), drawn as BluePilot (`--fork bluepilot`: the sample drive reports sunnypilot), with this block standing in for
export.py's:

```json
{"show": {"ball": true, "blindspot": true}, "battery": {"soc": 63.0, "socText": "63%", "voltsText": "272V", "amps": -12.0, "ampsText": "-12A", "ampsAbsText": "12A", "fill": 61.22}, "flow": {"value": 0.42, "smooth": 0.42, "threshold": 0.6, "ev": false, "hybrid": true, "text": "Hybrid Drive", "mode": "Hybrid Drive", "reason": "", "bracket": [12, 8], "border": "#6495EDB4", "ring": false}, "g3x": {"size": 1, "s": 0.511364, "glow": 4, "border": "#6495EDB4", "strip": null, "bat": [[-5.0, -0.5, 0.3528], 841.43], "pf": [[5.0, 0.5, 0.3528], 831.5, [0, 0, 0.2944], 125], "socEm": 23.0039, "bh": 105.14, "fillW": 28, "barH": 34, "box": [[-13.0, -0.5, 0.3528], 823.5, [26, 1, 0.2944], 141]}, "arch": null, "brakeLights": true, "clusterSpeed": 38, "animateWheel": true, "lateral": "C", "confidence": 0.81, "leadOverlay": true, "leads": [{"chevron": false, "texts": ["32 m", "36 km/h", "3.2 s"], "all": "32 m36 km/h3.2 s", "radar": true, "close": false, "d": 31.5, "y": -0.35, "sz": 43.52, "k": 0.0, "cx": 30.0, "lo": -10.0, "hi": 50.0, "boxes": 102}], "leadAlpha": 1.0, "leadGeo": {"bh": 93.6, "bw": 6, "gap": 4.0, "em": 57.5099, "line": 69.6, "pad": 12, "sp": 15, "chevH": 40, "icon": 0, "iconDy": 6.0}, "complication": null, "hideSpeed": false, "hideCamera": false, "hideBorder": false, "laneWhite": false}
```

(export.py's block for those figures, about 10 s into a drive: the battery's fill is still catching up from 50 %; the
lead where the drive has it, 31.5 m ahead and 0.35 m to the right; its overlay BluePilot 7.0's.)
The previewer's options for it: `--design comma3x --fork bluepilot --preview-at 3`, with the sample drive as `--drive`
and that block as `--ext`.

Drawn from this block, it shows the hybrid battery gauge (its % beside its outline, the volts over
the amps) and the power flow bar in their shared container, centred on the driver-monitor icon, the radar lead
overlay's three boxes and triangle, the confidence ball strip from the top of the road view to its bottom (the HUD
moved over for it), the brake lights' red speed in the design's place and the C letter on the wheel. BluePilot's line
across the path's far end is in the status colour, its path smoothed as BluePilot's. The rest of the HUD is sunnypilot's as BluePilot keeps it (its
speed-limit sign, Smart Cruise chips and road name, from the drive), without sunnypilot's lead metrics or bottom fade.
With `TorqueBar` on BluePilot draws no bottom fade and no arc while a gauge shows (its strip tops the gauges'
container), and the app draws it so for BluePilot.

`preview-comma4.png` is the same block at the same moment of the same drive, drawn with `--design comma4 --fork
bluepilot --preview-at 3`. It shows the comma four's figures: the power flow bar up the left edge, the design's wheel
tinted red for the brake lights with the C letter on it, and BluePilot's confidence ball on the panel in place of the
design's (the block has no complication, so the lower-right one isn't drawn).

The store shows each design's picture to anyone whose Live View draws that design, and says the pack doesn't draw on
CommaView's design to anyone whose Live View draws that one.

## Check it

```
tools/check-pack.py examples/bluepilot \
  --module openpilot.selfdrive.ui.bp.onroad.blindspot_renderer \
  --service 'carStateBP={"hybridDrive":{"dataAvailable":true,"throttleDemandPercent":51,"powerFlowMode":"Idle"},"hybridBattery":{"dataAvailable":true,"socActual":63,"voltActual":272,"ampsActual":-12}}' \
  --service 'controllerStateBP={"activeLateralMode":"curvature"}'
```

The checker can't set BluePilot's params, so the gauges and the letter stay off there; CommaView's own tests
of the pack turn them on. They also hold export.py's gauge layout (flat and arched,
with the Developer UI), its filters (each stepped as often a UI frame as BluePilot's widget steps it, at BluePilot's frame rate, the arched battery's its own, and held while it isn't), the leads' smoothed places,
the lead overlay's sizes, close-range rows, second lead and fade, BluePilot's chevrons with the overlay off,
overlay.json's sizes, order, slots and pixel widths to BluePilot's, and that overlay.json is what build-overlay.py
writes.
