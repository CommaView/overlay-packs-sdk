#!/usr/bin/env python3
"""
Writes overlay.json for the dragonpilot-hud pack: dragonpilot's comma 3X onroad additions, with the numbers of its
own UI (dragonpilot 0.11.1: selfdrive/ui/onroad/model_renderer.py, augmented_road_view.py, hud_renderer.py and the
comma four's mici/onroad/torque_bar.py at scale 4), which draws them in pixels of its 2100 x 1020 road view (its content rect), turned
into fractions of each layer's box (on a view of another shape, of WPX x HPX px, as the app scales the screen). The rainbow's sixteen stops are written here, not by hand. Overlay level 3: every
layer draws on the app's comma 3X design alone (`screen`), the screen dragonpilot adds them to; the pack puts
the radar tracks under the road (`slot`), sets the text in Inter with line breaks, clamps the lead stats as
dragonpilot clamps its chevrons (`pin.x`, `pin.y`), hides the header with the HUD, blinks the border bars by
dragonpilot's own count (`toggle`) and draws the torque bar over the HUD (`overHud`).

  python3 examples/dragonpilot-hud/build-overlay.py    (rewrites overlay.json beside it)
"""

import base64
import importlib.util
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
# The examples' fork_ui.py beside this pack: FirstOrderFilter and blend_colors as overlay expressions, shared with the
# BluePilot pack's build. Loaded from its file, sys.path left as it was.
_spec = importlib.util.spec_from_file_location("fork_ui", HERE.parent / "fork_ui.py")
assert _spec is not None and _spec.loader is not None
fork_ui = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(fork_ui)
DT_COMMA_3X = fork_ui.DT_COMMA_3X
blend_from_white = fork_ui.blend_from_white
filter_ms = fork_ui.filter_ms


def _export_constant(name: str) -> int:
  """A number export.py defines, read from it so the two can't disagree."""
  match = re.search(rf"^{name} = (\d+)", (HERE / "export.py").read_text(), re.M)
  assert match, f"export.py defines no {name}"
  return int(match.group(1))


# dragonpilot's comma 3X road view in pixels: its content rect, the 2160 x 1080 screen less the border band
# (UI_BORDER_SIZE) each side, where it draws the model and the HUD, as the app's road view is inside its band.
W, H = 2100.0, 1020.0
UI_BORDER_SIZE = 30.0
# The road view in dragonpilot's px as the app lays the comma 3X design out on a view of another shape: it scales the
# comma's screen to fit (min(width / 2160, height / 1080)), so a px is as long across as down and the view is WPX x HPX
# of them (2100 x 1020 on the comma 3X's shape; 2100 wide and taller on a narrower view, the 16:9 preview's 2100 x
# 1155; 1020 tall and wider on a wider one). Lengths across are px over WPX, down px over HPX, so text keeps its
# proportions to what's drawn round it, and a position is placed from the edge or the middle dragonpilot places it from.
WPX = f"max({W:g}, {H:g} * view.aspect)"
HPX = f"max({H:g}, {W:g} / view.aspect)"
TRACK_SLOTS = _export_constant("TRACK_SLOTS")  # how many points export.py sends: the repeat's max
STOPS = 16  # the most a pathFill's gradient takes
RAINBOW_SAMPLES = 20  # dragonpilot's DP_RAINBOW_GRADIENT_SAMPLES: its colours at k / 19 of the view from its bottom
COMMA_3X = "screen == 'comma3x'"
# dragonpilot's "hide HUD above a speed" (dp_ui_hide_hud_speed_kph): its header shade, speed, set speed, experimental
# button, torque bar and driver monitoring icon go above it (hud_renderer.py:109-128, augmented_road_view.py:97-107).
HUD_FAST = "ext.hideHudSpeed > 0 && car.vEgo > ext.hideHudSpeed"
HUD_HIDDEN = f"{COMMA_3X} && {HUD_FAST}"
# Its phase: max(0.01, vEgo) / fps / 20 a UI frame, so max(0.01, vEgo) / 20 a second, from the drive's start.
PHASE = "(integrate(max(0.01, car.vEgo)) / 20)"
# dragonpilot's text: draw_text_ex in Inter Medium (FontWeight.NORMAL) at raylib size S is drawn at S x 1.16
# (FONT_SCALE) from its atlas: an em of 1.16 x 2816 / (2728 + 680) = 0.9585 S (the app's Comma3XFont.EM_PER_SIZE).
# Level 3's `"font": "inter"` is placed by Inter's own metrics, so a top-anchored line's top is raylib's pos: a fork's
# draw_text_ex(..., pos, S) is "y": pos, "size": TEXT_EM x S, with nothing moved.
TEXT_EM = 1.16 * 2816 / 3408
INTER = {"font": "inter", "weight": "medium"}
# dragonpilot's FirstOrderFilter(rc 0.1, dt 1 / 20): a third of the way each 50 ms frame, so a time constant of
# 50 / ln(1.5) ms for the app's smooth(), whose ease is exp(-dt / ms) (fork_ui.filter_ms).
FILTER_MS = filter_ms(0.1, DT_COMMA_3X)


def r4(value: float) -> float:
  return round(value, 4)


def r6(value: float) -> float:
  return round(value, 6)


def rainbow() -> dict:
  """
  dragonpilot's rainbow path: 20 hues at k / 19 of the road view's height from its bottom, three times round the
  colour wheel (hue 3k / 19 + the phase), at alpha 128, turning with the car's speed as dragonpilot turns it (PHASE),
  its shader blending between them. A pathFill's gradient runs down the road view (0 its top) as dragonpilot's runs
  over its content rect, so the stops are dragonpilot's own samples, the sixteen a pathFill takes: k 0 to 15, from the
  view's bottom up to 4/19 of it from the top, above where the path's far end reaches (a crest's or a phone's
  included). Each channel is truncated, as dragonpilot's uint8 cast is (rgba() truncates).
  """
  stops = []
  for k in reversed(range(STOPS)):
    position = 1 - k / (RAINBOW_SAMPLES - 1)
    hue = f"((3 * {k} / {RAINBOW_SAMPLES - 1} + {PHASE}) % 1)"
    red = f"255 * clamp(abs({hue} * 6 - 3) - 1, 0, 1)"
    green = f"255 * clamp(2 - abs({hue} * 6 - 2), 0, 1)"
    blue = f"255 * clamp(2 - abs({hue} * 6 - 4), 0, 1)"
    stops.append([r6(position), f"=rgba({red}, {green}, {blue}, 0.5)"])
  return {"type": "pathFill", "when": f"{COMMA_3X} && ext.rainbow", "gradient": stops}


def borders() -> dict:
  """
  dragonpilot's border indicators: on each side a bar UI_BORDER_SIZE wide on the border band's outer edge, from 4
  bands below its top to 4 above its bottom. Blind spot alone: solid yellow. Blinker: green, off and on every half
  second from when it came on; with the blind spot too, yellow, every quarter second. Pinned to the comma 3X's band,
  the rectangle round the road view; the band's thickness there is how far its edge is outside the view.
  """
  thick_x = "(-hud.border.x / hud.border.width)"
  thick_y = "(hud.borderWidth / hud.border.height)"

  def bar(side: str) -> dict:
    # The car's own signal, as dragonpilot reads carState (the app's blinker.* includes openpilot's lane change's).
    blinker, blindspot = f"ext.blinker.{side}", f"blindspot.{side}"
    either = f"({blinker} || {blindspot})"
    # dragonpilot's _update_dp_indicator_side_state (augmented_road_view.py:243-275), as level 3's toggle() has it: its
    # count of 20 Hz frames from when either came on, the first as 1 (1 + floor(since / 50 ms)), 0 while neither is;
    # its show state flips where the count reaches a multiple of the pace at the time (5 with both, else 10), so the
    # count runs on across a pace change and from a blind spot into a blinker; with a blind spot alone it's set lit, with
    # neither dark. since() steps every frame, so it sees either go off.
    lit = (
      f"toggle(({either} ? 1 : 0) * (1 + floor(since({either}) / 50)), {blinker} && {blindspot} ? 5 : 10,"
      f" {blinker} ? null : {blindspot})"
    )
    return {
      "type": "rect",
      "when": lit,
      "x": 0 if side == "left" else f"1 - {thick_x}",
      "y": f"4 * {thick_y}",
      "width": thick_x,
      "height": f"1 - 8 * {thick_y}",
      "fill": f"={blindspot} ? '#FFFF00' : '#00FF00'",
    }

  # Always drawn on the comma 3X design: dragonpilot's border indicators have no setting.
  return {
    "type": "group",
    "when": COMMA_3X,
    "pin": {"hud": "border"},
    "layers": [bar("left"), bar("right")],
  }


def torque_gradient(torque: str, alpha: str, thickness: str, side: str) -> dict:
  """
  The torque line's colours (torque_bar.py): a gradient across the screen from 30 px right of the bar's centre to 65%
  of the way from there to the background bar's end on the torque's side (dragonpilot's start, cx / width of its
  content rect, is placed from the rect's left again: its 30 px), white turning orange at its start and yellow at its
  end past 0.75 of the torque, while engaged (as dragonpilot's shader draws it); a faint white otherwise. An arc's
  gradient runs across its circle's box (its colours and coordinates as expressions), 2 x (4800 + thickness / 2)
  px wide with the bar's centre at 0.5; the background bar's end is its corner's farthest point, (4772 + thickness) x
  sin(its half span) + 28 px from the centre. `side` (1 right, -1 left) turns it toward the torque.
  """
  box = f"(2 * (4800 + {thickness} / 2))"
  reach = f"((4772 + {thickness}) * sin(6.35 * {alpha}) + 28)"
  blend = f"clamp((abs({torque}) - 0.75) * 4, 0, 1)"
  engaged = "(ext.torqueEngaged ? 1 : 0)"

  def colour(hue: float) -> str:
    # dragonpilot's blend_colors (fork_ui.blend_from_white): white to the colour in HSV, opaque, truncated on the
    # comma. hue is the colour's green / 255 as raylib's float32 works it out, so the full blend truncates as on the
    # comma (115 and 199); 2 and 10 blends in 40,000 still land a channel one off. Not engaged, white at 0.35 of the
    # fade's alpha, picked by mixColor's 0 or 1.
    blended = blend_from_white(hue, blend)
    faint = f"rgba(255, 255, 255, floor(255 * 0.35 * {alpha}) / 255)"
    return f"=mixColor({faint}, {blended}, {engaged})"

  return {
    "linear": [f"0.5 + 30 / {box}", 0, f"0.5 + (30 + {side} * 0.65 * {reach}) / {box}", 0],
    "stops": [
      # dragonpilot's shader runs a horizontal gradient from its end point: the orange (hue 27.06 degrees, 115 / 255
      # of 60) at the start, the yellow (47.06, 200 / 255) at the 65 % point (the app's Sp3XTorqueBarTest records the
      # same).
      [0, colour(0.4509804)],
      [1, colour(0.7843136)],
    ],
  }


def torque_bar() -> dict:
  """
  The comma four's torque bar, which dragonpilot draws on the comma 3X four times as big: an arc of a circle 4800 px
  in radius, centred 8 px x 4 right of the view's middle and below its bottom, 12.7 degrees wide around the top, its
  thickness 56 to 224 px and its offset from the bottom 88 to 104 px as the torque grows past half; the torque from
  the top to either side, its colours a gradient (torque_gradient); a grey dot at the centre under half. It fades in and
  out as dragonpilot's _torque_line_alpha_filter does: both bars' span grows from the centre with it, and the
  background's, the dot's and the faint line's alphas follow it, while the engaged line stays opaque. The arc is too big
  for one box (an arc's radius is at most twice its box's height), so it's drawn in a box 4 road views tall: a group
  2 views tall holding one twice its height. Drawn after the design's HUD (level 3's `overHud`), as dragonpilot draws
  it last in its HUD (hud_renderer.py:127-128).
  """
  box = f"(4 * {HPX})"  # the inner group's height in px: 4 views
  # dragonpilot steps both filters only in TorqueBar.render(), which its HUD skips above dp_ui_hide_hud_speed (and
  # runs only for a torque car). export.py sends both inputs null then, and the group is drawn only while ext.torque
  # isn't (its `when`), so each call is then only stepped, and a stepped-only smooth() of null holds: it keeps its value
  # and steps nothing, as dragonpilot's filters do while they aren't updated. (A smooth(null) that's reached would
  # answer null and forget, so the input is never null while the group is drawn.)
  torque = f"smooth(ext.torque, {FILTER_MS:g})"  # its _torque_filter
  # Its _torque_line_alpha_filter, toward 1 while dragonpilot's status isn't disengaged (export.py's 1 or 0).
  alpha = f"smooth(ext.torqueShown, {FILTER_MS:g})"
  over_half = f"clamp((abs({torque}) - 0.5) * 2, 0, 1)"
  thickness = f"(56 + 168 * {over_half})"
  offset = f"(88 + 16 * {over_half})"
  cx = f"0.5 + {8 * 4} / {WPX}"
  cy = f"0.25 + (4800 - {offset}) / {box}"
  radius = f"(4800 + {thickness} / 2) / {box}"
  arc = {"type": "arc", "cx": cx, "cy": cy, "r": radius, "strokeWidth": f"{thickness} / {box}"}
  # dragonpilot's arc_bar_pts runs its bar over its span and then 28 px further at each end (its end caps, which its
  # span leaves out: flat, with 28 px rounded corners). Below half torque the bar is 56 px thick, so those corners make
  # each end a half circle: the app's round caps (half the thickness long), exactly. Thicker, each end is drawn short
  # by the round cap's excess over 28 px, in degrees of the circle, so its length still matches (its corners rounder).
  cap = f"(({thickness} / 2 - 28) / (4800 + {thickness} / 2) * 57.2958)"
  side = f"({torque} < 0 ? -1 : 1)"
  engaged = "(ext.torqueEngaged ? 1 : 0)"
  # The background's span as dragonpilot's comma 3X draws it once it has faded in: arc_bar_pts is behind a quantized
  # cache (torque_bar.py quantized_lru_cache: angles to 0.1 degrees) that keeps the first arc asked for each key, so a
  # settled bar is the one first drawn in its last bucket (its span past 12.5 degrees), the fade's at the 11th 20 fps
  # frame: 12.7 x (1 - (2/3)^11) = 12.553 degrees, not 12.7. While it fades it's the fade's own (within a bucket).
  settled = 12.7 * (1 - (2 / 3) ** 11)
  span = f"(12.7 * {alpha} > 12.5 ? {settled:.4f} : 12.7 * {alpha})"
  # dragonpilot's alphas are int(255 x a x the fade): the floor, as a fraction rgba() takes (its alpha rounds).
  background = f"({engaged} * (0.25 + 0.25 * {over_half}) + (1 - {engaged}) * 0.15)"
  return {
    "type": "group",
    # For a car that steers by torque; above the hide speed not drawn at all, as dragonpilot skips its whole HUD there.
    "when": f"{COMMA_3X} && ext.torqueCar && !({HUD_FAST}) && ext.torque != null",
    "slot": "overHud",
    "height": 2,
    "layers": [
      {
        "type": "group",
        "height": 2,
        "layers": [
          {
            **arc,
            # 12.7 degrees times the fade (as the cache keeps it settled), about the top; at least dragonpilot's 1e-3
            # degrees.
            "start": f"-90 - {span} / 2 + {cap}",
            "sweep": f"max(0.001, {span} - 2 * {cap})",
            "stroke": f"=rgba(255, 255, 255, floor(255 * {background} * {alpha}) / 255)",
          },
          {
            **arc,
            # One arc, toward the torque's side (its gradient's coordinates as expressions). Each smooth() steps
            # every frame dragonpilot steps it (held otherwise, above) and eases as dragonpilot's one filter does. Its
            # far end drawn short by the cap's excess, and its start that much past the top, so with its cap it starts
            # 28 px past the centre as dragonpilot's does.
            # Its span is half the background's (the fade's) times the torque, at least dragonpilot's 1e-3 degrees: at
            # no torque a 56 px pill.
            "start": f"-90 + {side} * {cap}",
            "sweep": f"{side} * max(0.001, 6.35 * {alpha} * min(abs({torque}), 1) - 2 * {cap})",
            "stroke": torque_gradient(torque, alpha, thickness, side),
          },
          {
            "type": "circle",
            "when": f"abs({torque}) < 0.5",
            "cx": cx,
            "cy": f"0.25 - {88 + 28} / {box}",
            "r": f"20 / {box}",
            "fill": f"=rgba(182, 182, 182, floor(255 * 0.9 * {alpha}) / 255)",
          },
        ],
      }
    ],
  }


def lead_stats(lead: str, pin) -> dict:
  """
  dragonpilot's lead stats: under the lead's chevron, its speed and distance in 40 px text ("54 kph | 32.5 m"), and
  below it in 80 px the time to reach it at the car's speed, while that's under 5 s; under each of the two leads it
  draws, and only while openpilot controls the speed, as its lead chevrons. Each line is centred on the chevron's x, the
  first's top the chevron's height (its sz, clip(750 / (d / 3 + 30), 15, 30) x 2.35 px) below the chevron's y, the
  second's 40 px below that, in Inter Medium at raylib 40 and 80 px (TEXT_EM).

  dragonpilot keeps the chevron on the screen: x = clip(point.x, 0, rect.width - sz / 2), y = min(point.y,
  rect.height - 0.6 sz) (model_renderer.py:275-277), with the point in screen pixels and the rect its content rect, 30 px
  in: so in the content rect's pixels, the road view's here, x from -30 to 2070 - sz / 2 and y at most 990 - 0.6 sz.
  The group's x and y move it from the pin's point (level 3's pin.x, pin.y) to that clamped one.
  """
  height = 140.0
  sz = f"(clamp(750 / ({lead}.distance / 3 + 30), 15, 30) * 2.35)"
  x = f"clamp(pin.x, -{UI_BORDER_SIZE:g} / {WPX}, 1 - ({UI_BORDER_SIZE:g} + {sz} / 2) / {WPX}) - pin.x"
  y = f"min(pin.y, 1 - ({UI_BORDER_SIZE:g} + 0.6 * {sz}) / {HPX}) - pin.y + {sz} / {HPX}"
  speed = f"({lead}.vRel + car.vEgo) * (metric ? 3.6 : 2.237)"
  distance = f"{lead}.distance * (metric ? 1 : 3.28084)"
  return {
    "type": "group",
    "when": f"{COMMA_3X} && ext.leadStats && longControl",
    "pin": {"lead": pin},
    "anchor": "top",
    "x": x,
    "y": y,
    "width": f"1080 / {WPX}",
    "height": f"{height:g} / {HPX}",
    "layers": [
      {
        "type": "text",
        "text": f"{{{speed}|0}} {{metric ? 'kph' : 'mph'}} | {{{distance}|0.0}} {{metric ? 'm' : 'ft'}}",
        "x": 0.5,
        "y": 0,
        "anchor": "top",
        "size": r4(TEXT_EM * 40 / height),
        **INTER,
        "color": "#FFFFFF",
      },
      {
        "type": "text",
        "when": f"car.vEgo > 0 && {lead}.distance / car.vEgo < 5",
        "text": f"{{{lead}.distance / car.vEgo|0.0}}s",
        "x": 0.5,
        "y": r4(40 / height),
        "anchor": "top",
        "size": r4(TEXT_EM * 80 / height),
        **INTER,
        "color": "#FFFFFF",
      },
    ],
  }


def tracks() -> dict:
  """
  dragonpilot's radar tracks: at each point a red dot of 10 px and to its right four lines of 40 px text 40 px apart,
  the first's top 20 px above it: its id, distance, lateral offset and relative speed, in metres and m/s or feet and
  mph (model_renderer.py:549-596). The four lines are one text with line breaks, in Inter Medium at raylib
  40 px (TEXT_EM), lineHeight 40 px of its em, so each track is two layers. A group repeated for each point export.py
  sends, pinned to the road at the point in the car's frame: dRel ahead, yRel to the left (dragonpilot maps
  it at -yRel, right of the car), as dragonpilot places it; drawn under the road (`underRoad`), as dragonpilot
  draws its tracks first, under its lane lines, path and lead chevrons (model_renderer.py:150-159).
  """
  width, height = 324.0, 184.0
  length = "(metric ? 1 : 3.28084)"
  lines = [
    "ID: {item.id|int}",
    f"d: {{item.d * {length}|0.00}} {{metric ? 'm' : 'ft'}}",
    f"y: {{item.y * {length}|0.00}} {{metric ? 'm' : 'ft'}}",
    "dV: {item.v * (metric ? 1 : 2.23694)|0.00} {metric ? 'm/s' : 'mph'}",
  ]
  return {
    "type": "group",
    # export.py sends no tracks while the setting doesn't show them.
    "when": COMMA_3X,
    "slot": "underRoad",
    "repeat": {"over": "ext.tracks", "max": TRACK_SLOTS},
    "pin": {"car": ["item.d", "-item.y"]},
    "anchor": "topLeft",
    "y": f"-20 / {HPX}",
    "width": f"{width:g} / {WPX}",
    "height": f"{height:g} / {HPX}",
    "layers": [
      {"type": "circle", "cx": 0, "cy": r4(20 / height), "r": r4(10 / height), "fill": "#FF0000C8"},
      {
        "type": "text",
        "text": "\n".join(lines),
        "x": r4(15 / width),
        "y": 0,
        "anchor": "topLeft",
        "size": r4(TEXT_EM * 40 / height),
        **INTER,
        "lineHeight": r4(1 / TEXT_EM),
        "color": "#FFFFFF",
      },
    ],
  }


# dragonpilot's wheel icon (dragonpilot/selfdrive/assets/icons/chffr_wheel.png, © Rick Lan / dragonpilot, used under
# dragonpilot's LICENSE.md), as exp_button.py loads it: gui_app.texture resizes the 266 px PNG to its 144 px
# wheel_icon_size with raylib's image_resize, so its pixels are the comma's (the README says how it's made). Kept in
# overlay.json (the SDK holds text alone); `--wheel PNG` puts another in its place.
# dragonpilot's experimental-mode button out of experimental mode (exp_button.py _render): a 192 px button, its circle
# black at 166 / 255, the wheel (144 px) at its centre in white, at 180 / 255 while it isn't engageable
# (selfdriveState's engageable or enabled; export.py's engageable) or pressed, else opaque. In experimental mode it's
# openpilot's experimental icon, the design's own. The design's wheel is hidden while this shows.
WHEEL_SHOWN = f"{COMMA_3X} && !experimental && !({HUD_FAST})"


def wheel() -> dict:
  return {
    "type": "group",
    "when": WHEEL_SHOWN,
    "pin": {"hud": "wheel"},
    "aspect": 1,
    "anchor": "center",
    "layers": [
      {"type": "circle", "cx": 0.5, "cy": 0.5, "r": 0.5, "fill": "#000000A6"},
      {
        "type": "image",
        "image": "wheel",
        "x": r4((192 - 144) / 2 / 192),
        "y": r4((192 - 144) / 2 / 192),
        "width": r4(144 / 192),
        "height": r4(144 / 192),
        "opacity": f"ext.engageable == false ? {r4(180 / 255)} : 1",
      },
    ],
  }


def wheel_image() -> str:
  # --wheel PNG: that picture; otherwise the one overlay.json already has.
  if "--wheel" in sys.argv:
    png = Path(sys.argv[sys.argv.index("--wheel") + 1]).read_bytes()
    assert png.startswith(b"\x89PNG"), "--wheel takes a PNG"
    return "data:image/png;base64," + base64.b64encode(png).decode()
  return json.loads((HERE / "overlay.json").read_text())["images"]["wheel"]


def overlay() -> dict:
  return {
    "format": 1,
    "level": 3,
    "id": "dragonpilot-hud",
    "images": {"wheel": wheel_image()},
    # The header (level 3) with the rest: dragonpilot's hidden HUD takes its top shade too. The design's wheel also
    # while dragonpilot's own shows in its place (wheel()).
    "hide": [{"part": part, "when": HUD_HIDDEN} for part in ("header", "speed", "setSpeed", "driverMonitor")]
    + [{"part": "wheel", "when": f"{HUD_HIDDEN} || {WHEEL_SHOWN}"}],
    "layers": [
      rainbow(),
      tracks(),
      lead_stats("lead", 1),
      lead_stats("lead2", 2),
      borders(),
      torque_bar(),
      wheel(),
    ],
  }


if __name__ == "__main__":
  (HERE / "overlay.json").write_text(json.dumps(overlay(), indent=1) + "\n")
