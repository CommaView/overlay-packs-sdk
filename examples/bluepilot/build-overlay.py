#!/usr/bin/env python3
"""
Writes overlay.json for the BluePilot pack: what BluePilot (BluePilotDev/bluepilot, bp-7.0 at 773f7f1d) draws on its
onroad screens, with the numbers of its own UI (paths under selfdrive/ui/bp/), which draws them in pixels: the comma
3X's 2100 x 1020 content rect (its 2160 x 1080 screen less the 30 px border band, the app's comma 3X road view) and
the comma four's 476 x 240 content rect beside its 60 px ball panel (the app's comma four road view, its screen 536 x
240). Each is turned here into fractions of the box its layer sits in. Overlay level 3: export.py sends both screens'
figures and each layer draws on the design on screen (`screen`).

  python3 examples/bluepilot/build-overlay.py    (rewrites overlay.json beside it)

Text is Inter, as raylib draws it: a raylib size S is a line box 1.16 S tall (FONT_SCALE), an em of 0.9585 S, so a
top-anchored text at `"y": pos` and `"size": EM * S` (both over the box's height) is BluePilot's draw_text_ex at pos;
anchored at its centre, BluePilot's line box centred there.
"""

import base64
import importlib
import importlib.util
import io
import json
import math
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
# The examples' fork_ui.py beside this pack: FirstOrderFilter and blend_colors as overlay expressions, shared with the
# dragonpilot-hud pack's build. Loaded from its file, sys.path left as it was.
_spec = importlib.util.spec_from_file_location("fork_ui", HERE.parent / "fork_ui.py")
assert _spec is not None and _spec.loader is not None
fork_ui = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(fork_ui)
DT_COMMA_3X = fork_ui.DT_COMMA_3X
DT_COMMA_4 = fork_ui.DT_COMMA_4
blend_from_white = fork_ui.blend_from_white
filter_ms = fork_ui.filter_ms

# raylib's Inter: the em and the line box per raylib size, and the baseline below the line's top.
EM = 1.16 * 2816 / 3408
LINE = 1.16
BASELINE = EM * 2728 / 2816
# The arched gauges' texts go through rl.draw_text_pro, which openpilot doesn't scale (only draw_text_ex is patched):
# their glyphs are a raylib size S unscaled (an em of 0.8263 S, the baseline 0.8005 S under the line's top), but placed
# with measure_text_cached's scaled sizes, their origin half of a 1.16 S line and of the scaled width. So the line's
# top sits 0.58 S outward of the point, a whole text's middle 0.069 of its scaled width back from it, and the
# per-character mode and reason have each glyph's 16 % of its scaled-out advance between them.
PRO_EM = 2816 / 3408
PRO_DOWN = 2728 / 3408 - LINE / 2
PRO_BACK = (1 - 1 / 1.16) / 2
# The comma 3X's content rect and the comma four's, px.
W3, H3 = 2100.0, 1020.0
W4, H4 = 476.0, 240.0
COMMA_3X = "screen == 'comma3x'"
COMMA_4 = "screen == 'comma4'"
# The road view in BluePilot's px, as the app lays the design out on a view of another shape: it scales the comma's
# screen to fit (min(width / 2160, height / 1080) on the comma 3X, min(width / 476, height / 240) on the comma four's
# content), so one px is the same length across and down, and the view is WPX x HPX of them: 2100 x 1020 on the comma
# 3X's own shape, 2100 wide and taller on a narrower one (the 16:9 preview's 2100 x 1155), 1020 tall and wider on a
# wider one. Lengths across are px over WPX and lengths down px over HPX, so every element keeps BluePilot's
# proportions (text in its box) at any shape; a position is placed from the edge or the middle BluePilot places it from.
WPX = f"max({W3:g}, {H3:g} * view.aspect)"
HPX = f"max({H3:g}, {W3:g} / view.aspect)"
W4PX = f"max({W4:g}, {H4:g} * view.aspect)"
H4PX = f"max({H4:g}, {W4:g} / view.aspect)"
Layer = dict[str, Any]


def r(value: float, digits: int = 6) -> float:
  return round(value, digits)


# ---------------------------------------------------------------- shared expressions
# The blind-spot pulse (a 3 s sine from 0.3 to 1), steady under reduceMotion.
PULSE = "(reduceMotion ? 1 : 0.65 + 0.35 * sin(integrate(1) * 120))"


def blindspot_filter(side: str, dt: float) -> str:
  # BlindspotRenderer's alpha filter (rc 0.15 s, stepped every UI frame of dt). BluePilot returns before stepping it
  # while ShowBlindspotOverlay is off or carState isn't valid (ext.show.blindspot false), so it's fed null then: the
  # edges' layers aren't drawn then either, so the call is only stepped, and a stepped-only smooth() of null holds
  # (keeps its value, steps nothing), as the fork's filter does while it isn't updated.
  return f"smooth(ext.show.blindspot ? (blindspot.{side} ? 1 : 0) : null, {filter_ms(0.15, dt):g})"


BALL_TOP = (
  "=status == 'disengaged' || status == 'unknown' ? '#323232' : status == 'override' ? '#FFFFFF' : "
  "ext.confidence > 0.5 ? '#00FFCC' : ext.confidence > 0.2 ? '#FFC800' : '#FF0015'"
)
BALL_BOTTOM = (
  "=status == 'disengaged' || status == 'unknown' ? '#0D0D0D' : status == 'override' ? '#525252' : "
  "ext.confidence > 0.5 ? '#00FF26' : ext.confidence > 0.2 ? '#FF7300' : '#FF0059'"
)
BALL_FILL = {"linear": [0, 0, 0, 1], "stops": [[0, BALL_TOP], [1, BALL_BOTTOM]]}
MADS = "status == 'lat_only' || status == 'long_only'"


def edges(reach: Any, dt: float) -> dict:
  # BlindspotRenderer's two edges as one gradient across the box: red at int(255 x 0.75 x its filter x its pulse) from
  # each side, fading linearly to nothing over `reach` of the box's width; its filters stepped at the screen's frame
  # time dt, and a side drawn only while its filter is over 0.01.
  def edge(side: str) -> str:
    alpha = blindspot_filter(side, dt)
    return f"={alpha} > 0.01 ? rgba(255, 0, 0, floor(191.25 * {alpha} * {PULSE}) / 255) : '#FF000000'"

  return {
    "linear": [0, 0, 1, 0],
    "stops": [
      [0, edge("left")],
      [reach, "#FF000000"],
      [f"1 - {reach}" if isinstance(reach, str) else r(1 - reach), "#FF000000"],
      [1, edge("right")],
    ],
  }


def beam(alpha: str) -> str:
  return f"=status == 'lat_only' ? '#00C8C8{alpha}' : '#961CA8{alpha}'"


def on_black(alpha: int) -> str:
  # The beam's colour at alpha (of 255) over black, opaque; black while MADS isn't steering or braking alone.
  def over(rgb: tuple) -> str:
    return "#" + "".join(f"{round(c * alpha / 255):02X}" for c in rgb)

  return f"={MADS} ? (status == 'lat_only' ? '{over((0, 200, 200))}' : '{over((150, 28, 168))}') : '#000000'"


def text(source: str, x: float, y: float, size: float, weight: str, color: Any, anchor: str = "top", **extra) -> Layer:
  return {
    "type": "text",
    "text": source,
    "x": x,
    "y": y,
    "anchor": anchor,
    "size": size,
    "font": "inter",
    "weight": weight,
    "color": color,
    **extra,
  }


# ---------------------------------------------------------------- hide, inset, style
def hide() -> list:
  return [
    {"part": "speed", "when": f"ext.brakeLights && {COMMA_3X} && !ext.hideSpeed"},
    {"part": "confidenceBall", "when": COMMA_4},
    # BPHideOnroadBorder: the comma 3X's band, and the comma four's rounded corners.
    {"part": "border", "when": "ext.hideBorder"},
    {"part": "laneLines", "when": COMMA_3X},
    # BluePilot's road edges (ModelRendererBP): drawn by the pack's ribbons.
    {"part": "roadEdges", "when": COMMA_3X},
    # With the radar lead overlay on BluePilot draws no lead chevron ("handled by the Metric renderer"); with it off,
    # its own (leads).
    {"part": "leads", "when": f"{COMMA_3X} && ext.leadOverlay != null"},
    # While a hybrid gauge shows BluePilot draws no torque arc: the torque is the strip on the gauges.
    {"part": "torqueBar", "when": f"{COMMA_3X} && (ext.g3x.s != null || ext.arch.s != null)"},
  ]


def style() -> list:
  return [
    # The comma four's wheel red while braking, at its own fade (mici hud_renderer_bp.py: Color(255, 60, 60, alpha)).
    {"part": "wheel", "tint": "#FF3C3C", "when": f"ext.brakeLights && {COMMA_4}"},
    # BPAnimateSteeringWheel: turned by -steeringAngleDeg on both, held still with it off (the experimental-mode icon
    # never turns).
    {"part": "wheel", "turn": "ext.animateWheel ? -car.steeringAngle : 0"},
  ]


INSET = {"left": r(120 / W3), "when": f"{COMMA_3X} && ext.show.ball"}


# ---------------------------------------------------------------- road layers (comma 3X): model_renderer_bp.py
def lane_color(i: int) -> str:
  # _get_ll_color: the neutral blue in Minimal Driving View unless engaged, black disengaged, the outer lines white,
  # the current ones in the status colour times np.interp(prob, [0, 0.5, 1], [0.4, 0.7, 1]) (white with
  # BPDisableLaneLineStatusColor).
  if i in (0, 3):
    return "=ext.hideCamera && status != 'engaged' ? '#B9CDE1' : status == 'disengaged' ? '#000000' : '#FFFFFF'"
  brightness = f"(0.4 + 0.6 * lane.{i}.prob)"
  return (
    "=ext.hideCamera && status != 'engaged' ? '#B9CDE1' : status == 'disengaged' ? '#000000' : "
    f"ext.laneWhite ? '#FFFFFF' : status == 'engaged' ? mixColor('#000000', '#00FF50', {brightness}) : "
    f"status == 'override' ? mixColor('#000000', '#919B95', {brightness}) : '#000000'"
  )


def lane(i: int, glow: bool = False) -> Layer:
  # LANE_LINE_WIDTH 0.05 m x prob either side (Minimal Driving View: 0.075 for the current lane's, 0.09 the outer).
  minimal = "0.075" if i in (1, 2) else "0.09"
  width = f"(ext.hideCamera ? {minimal} : 0.05) * lane.{i}.prob"
  alpha = f"clamp(lane.{i}.prob * 0.8, 0.3, 0.8)" + ("" if i in (1, 2) else " * 0.4")
  layer: Layer = {
    "type": "ribbon",
    "along": "laneLine",
    "index": i,
    "when": f"{COMMA_3X} && lane.{i}.prob >= 0.4",
    "from": f"-{width}",
    "to": width,
    "color": lane_color(i),
    "opacity": alpha,
    # BluePilot draws its lane lines and road edges before its path.
    "underPath": True,
  }
  if glow:
    # _draw_lane_glow_effects: the line grown by 12 px (_expand_polygon) at 0.12 of its alpha.
    layer.update({"opacity": f"{alpha} * 0.12", "outset": r(12 / H3, 5)})
  return layer


def road_edge(i: int, glow: bool = False) -> Layer:
  # ROAD_EDGE_WIDTH 0.05 m either side (0.075 in Minimal Driving View), red at 0.6 of 1 - std; its glow 18 px wider
  # at 0.08, drawn from 0.3.
  certainty = f"clamp(1 - edge.{i}.std, 0, 1)"
  layer: Layer = {
    "type": "ribbon",
    "along": "roadEdge",
    "index": i,
    "when": COMMA_3X,
    "from": "-(ext.hideCamera ? 0.075 : 0.05)",
    "to": "ext.hideCamera ? 0.075 : 0.05",
    "color": "#FF0000",
    "opacity": f"{certainty} * 0.6",
    "underPath": True,
  }
  if glow:
    layer.update({"opacity": f"{certainty} >= 0.3 ? {certainty} * 0.08 : 0", "outset": r(18 / H3, 5)})
  return layer


# _draw_path_edges: the 4 px line across the path's far end (rl.draw_line_ex), in the status colour (white with
# BPDisableLaneLineStatusColor unless disengaged); the path as far as ModelRenderer draws it: the model's reach (10-100
# m), short of a lead at 2 d - min(0.7 d, 10). Its 4 px ribbons down both sides go through draw_polygon's triangle strip
# wound back-facing, and raylib culls back faces (rlgl's GL_CULL_FACE, counter-clockwise front), so they never show:
# BluePilot's own screen, rendered headless, has the far line alone, and both ribbons with culling off.
PATH_EDGE = (
  "=status == 'disengaged' ? '#000000' : ext.laneWhite ? '#FFFFFF' : status == 'engaged' ? '#00FF50' : "
  "status == 'override' ? '#919B95' : '#000000'"
)
PATH_END = (
  "min(clamp(path.length, 10, 100), lead.present ? max(0, 2 * lead.distance - min(0.7 * lead.distance, 10)) : 250)"
)


def road() -> list:
  return [
    # Minimal Driving View (cameraview_bp.py): the camera black under the road. Never on CommaView's design, for an
    # app from before manifest.designs (its lanes aren't drawn there, so the road would be black alone).
    {"type": "backdrop", "when": "ext.hideCamera && screen != 'commaview'", "fill": "#000000"},
    *(lane(i) for i in range(4)),
    # _draw_lane_glow_effects: every line's glow, the outer ones' at most 0.04 alpha.
    *(lane(i, glow=True) for i in range(4)),
    road_edge(0),
    road_edge(1),
    road_edge(0, glow=True),
    road_edge(1, glow=True),
    {
      "type": "pathLine",
      "when": COMMA_3X,
      "distance": PATH_END,
      "halfWidthMeters": 0.9,
      "thickness": r(4 / H3, 5),
      "color": PATH_EDGE,
    },
  ]


# ---------------------------------------------------------------- lead overlay and chevrons (comma 3X): model_renderer_bp.py, chevron_metrics_bp.py
G = "ext.leadGeo"
A = "ext.leadAlpha"
# ModelRendererBP._update_lead_vehicle keeps the chevron's point on the screen: x = clip(point.x, 0, rect.width - sz /
# 2), y = min(point.y, rect.height - 0.6 sz), in screen px against the content rect's size, so in the content's px x
# from -30 to 2070 - sz / 2 (export.py's lo and hi, leads() clamps it) and y at most 990 - 0.6 sz (as the dragonpilot
# pack's chevrons). sz is export.py's, at the smoothed distance. A group on the road moves from its pin's point to that
# one by pin.x and pin.y.
CHEVRON_Y = f"min(pin.y, 1 - (30 + 0.6 * item.sz) / {HPX})"
CHEVRON = "item.chevron"
ROW = "!item.chevron"
# A text's own box, px wide, centred on where it's drawn (its x is a fixed fraction of a box, so a text placed by an
# expression is in a group of its own).
TEXT_BOX = 1000.0
# The lead texts' size: an em of raylib's size over its line box, the height of the groups they're in.
LEAD_SIZE = r(EM / LINE)


def leads() -> Layer:
  """
  Each lead export.py sends, in BluePilot's order (the first lead's, then the second's over it), pinned to the road
  where ModelRendererBP places it: its smoothed dRel ahead and yRel to the left (export.py's d and y; right = -yRel
  as the lead's own pin has it). One repeated group draws either, by what export.py sends:

  - With the radar lead overlay on (its default), ChevronMetricsBP's row. The group is the content's width and the
    row's height (gap + 40 + the box), its top at the triangle's apex (up close, at the boxes' top): every y and
    length is px of that height, every x px of the view's width in those px (WPX: 2100 on the comma 3X's own shape).
    The first and last boxes' texts are in one group from the row's left pad to its right pad (the first's anchored at
    its left, the last's at its right), the middle one's in a group of its own, and each group's drop shadow in a copy of it 2 px down and right: 2 px at every overlay size.
  - With it off, and openpilot longitudinal, BluePilot's own chevron (_draw_lead_indicator): its glow, 1.55 sz either
    side of its base sz + sz / 10 under the point and its apex sz / 10 over it, in (0, 134, 233) for radar or (218,
    202, 37) for vision, and over it the chevron, 1.25 sz either side of its base sz under the point, (0, 100, 200) or
    (201, 34, 49) at the fill's alpha; in a box the road view's size, its top centred on the clamped point (x px of
    WPX, y of 1020).
  """
  k = "item"
  tw = [f"textWidth({k}.texts.{i}, {G}.em, 'semibold', 'inter')" for i in range(3)]
  width = [f"({w} + 2 * {G}.pad)" for w in tw]
  row = f"(textWidth({k}.all, {G}.em, 'semibold', 'inter') + 6 * {G}.pad + 2 * {G}.sp)"
  # Each box's centre from the row's: the first's, the middle's (after the first and a gap), the last's.
  centre = [
    f"{width[0]} / 2 - {row} / 2",
    f"{width[0]} + {G}.sp + {width[1]} / 2 - {row} / 2",
    f"{row} / 2 - {width[2]} / 2",
  ]
  # The triangle's height: 40 px on BluePilot 7.0, max(72, int(128 x size)) on 7.1 (export.py's chevH).
  hg = f"({G}.gap + {G}.chevH + {G}.bh)"
  # The boxes' top: chevH under the triangle's base, gap px under the apex; up close, the row's top.
  top = f"({k}.close ? 0 : {G}.gap + {G}.chevH)"
  border = f"={k}.radar ? rgba(0, 100, 200, {A}) : rgba(201, 34, 49, {A})"
  layers: list = []
  for i in range(3):
    # The box, its text + 2 pad wide, round 0.2 (raylib's 0.1 of its shorter side), its border outside it.
    layers.append(
      {
        "type": "rect",
        "when": ROW,
        "x": f"0.5 + ({centre[i]} - ({width[i]} + {G}.bw) / 2) / {WPX}",
        "y": f"({top} - {G}.bw / 2) / {hg}",
        "width": f"({width[i]} + {G}.bw) / {WPX}",
        "height": f"({G}.bh + {G}.bw) / {hg}",
        "radius": f"(0.1 * min({width[i]}, {G}.bh) + {G}.bw / 2) / {hg}",
        "fill": f"=rgba(40, 40, 40, 0.862745 * {A})",
        "stroke": border,
        "strokeWidth": f"{G}.bw / {hg}",
      }
    )

  def texts(dx: float, color: str) -> list:
    # The text at each box's pad, Inter SemiBold, its line's top at the box's top + pad; the shadow 2 px down and right.
    shift = f" + {dx:g}" if dx else ""
    y = f"({top} + {G}.pad{shift}) / {hg}"
    return [
      {
        "type": "group",
        "when": ROW,
        "x": f"0.5 + (-{row} / 2 + {G}.pad{shift}) / {WPX}",
        "y": y,
        "width": f"({row} - 2 * {G}.pad) / {WPX}",
        "height": f"{G}.line / {hg}",
        "layers": [
          text(f"{{{k}.texts.0}}", 0, 0, LEAD_SIZE, "semibold", color, anchor="topLeft"),
          text(f"{{{k}.texts.2}}", 1, 0, LEAD_SIZE, "semibold", color, anchor="topRight"),
        ],
      },
      {
        "type": "group",
        "when": ROW,
        "x": f"0.5 + ({centre[1]}{shift} - {TEXT_BOX / 2:g}) / {WPX}",
        "y": y,
        "width": f"{TEXT_BOX:g} / {WPX}",
        "height": f"{G}.line / {hg}",
        "layers": [text(f"{{{k}.texts.1}}", 0.5, 0, LEAD_SIZE, "semibold", color)],
      },
    ]

  layers += texts(2, f"=rgba(0, 0, 0, 0.784314 * {A})")
  layers += texts(0, f"=rgba(255, 255, 255, {A})")
  # The triangle as wide as the middle box: its apex chevH above a base gap px over the boxes (up close, under them,
  # pointing down), filled in the border's colour and outlined in the glow's, round at its corners. BluePilot 7.0 winds
  # the close-range triangle backwards, so raylib culls its fill and only its outline shows; 7.1 (the symbol's, icon > 0)
  # fills it.
  left = f"0.5 + ({width[0]} + {G}.sp - {row} / 2) / {WPX}"
  base = f"({k}.close ? ({G}.bh + {G}.gap) / {hg} : {G}.chevH / {hg})"
  layers.append(
    {
      "type": "polygon",
      "when": ROW,
      "points": [
        [f"{left} + {width[1]} / (2 * {WPX})", f"{k}.close ? 1 : 0"],
        [left, base],
        [f"{left} + {width[1]} / {WPX}", base],
      ],
      "fill": f"={k}.close && {G}.icon == 0 ? '#00000000' : {border[1:]}",
      "stroke": f"={k}.radar ? '#0086E9' : '#DACA25'",
      "strokeWidth": f"{G}.bw / {hg}",
    }
  )

  # BluePilot 7.1's source symbol (chevron_metrics_bp.py: img_radar.png turned 90 degrees, img_vision.png, each loaded
  # at 128 px), icon px square, centred on the triangle's centroid: two thirds of chevH down from the apex (up close, a
  # third under the base), radar's iconDy toward the apex; faded with the overlay.
  def symbol(name: str, radar: bool) -> Layer:
    up, down = (f" - {G}.iconDy", f" + {G}.iconDy") if radar else ("", "")
    cy = f"({k}.close ? {G}.bh + {G}.gap + {G}.chevH / 3{down} : 2 * {G}.chevH / 3{up})"
    return {
      "type": "image",
      "when": f"{ROW} && {G}.icon > 0 && {'' if radar else '!'}{k}.radar",
      "image": name,
      "x": f"0.5 + ({centre[1]} - {G}.icon / 2) / {WPX}",
      "y": f"({cy} - {G}.icon / 2) / {hg}",
      "width": f"{G}.icon / {WPX}",
      "height": f"{G}.icon / {hg}",
      "opacity": A,
    }

  layers += [symbol("radar", True), symbol("vision", False)]

  def tri(half: float, below: float, above: float) -> list:
    return [
      [f"0.5 + {half:g} * {k}.sz / {WPX}", f"{below:g} * {k}.sz / {HPX}"],
      [0.5, f"-{above:g} * {k}.sz / {HPX}" if above else 0],
      [f"0.5 - {half:g} * {k}.sz / {WPX}", f"{below:g} * {k}.sz / {HPX}"],
    ]

  layers += [
    {"type": "polygon", "when": CHEVRON, "points": tri(1.55, 1.1, 0.1), "fill": f"={k}.radar ? '#0086E9' : '#DACA25'"},
    {
      "type": "polygon",
      "when": CHEVRON,
      "points": tri(1.25, 1, 0),
      "fill": f"={k}.radar ? rgba(0, 100, 200, {k}.fill) : rgba(201, 34, 49, {k}.fill)",
    },
  ]
  # Where the group's middle sits across, one clamp for each kind export.py sends (its item's cx, k, lo, hi and
  # boxes), in px of the view's width: clamp(P, R / 2 + lo, WPX - R / 2 - hi), R the row's width (textWidth of its
  # texts + boxes: 6 pads and 2 gaps; nothing for a chevron, whose texts are empty) and P where it'd sit unclamped.
  # - A chevron: its point, kept from 30 px left of the content to 30 + sz / 2 short of its right (_update_lead_vehicle).
  # - BluePilot 7.0's row: centred on the point (up close on rect.width / 2, content x 1020: cx 30), kept from 20 px
  #   left of the content to 50 px short of its right (7.0 clamps in screen px against the content's width). Its
  #   margins are inside the chevron's (row / 2 - 10 > -30 and 50 + row / 2 > 30 + sz / 2 px at every overlay size), so
  #   the point's own clamp changes nothing there and the row clamps pin.x itself.
  # - BluePilot 7.1's: its middle box on the point (k 0.5: the row's middle (first - last) / 2 of the text widths left
  #   of the middle box's), up close centred on the content (cx 0), kept 20 px inside it either side (rect.x added).
  #   7.1's point can't reach the content's edges either: the row's clamp is the one that bites.
  # Up close, each lead's while its own point is on the view, its top at content y 320. The chevrons on the comma 3X
  # design alone, as the design's leads they stand in for, the row there too (manifest.designs keeps the pack off
  # CommaView's design, and its overlay draws nothing there either, for an app from before them).
  span = f"(textWidth({k}.all, {G}.em, 'semibold', 'inter') + {k}.boxes)"
  unclamped = f"{k}.close ? {WPX} / 2 - {k}.cx : pin.x * {WPX} - {k}.k * ({tw[0]} - {tw[2]})"
  across = f"clamp({unclamped}, {span} / 2 + {k}.lo, {WPX} - {span} / 2 - {k}.hi) / {WPX}"
  return {
    "type": "group",
    "when": f"{CHEVRON} ? {COMMA_3X} && longControl : {COMMA_3X} && {k}.radar != null",
    "repeat": {"over": "ext.leads", "max": 2},
    "pin": {"car": [f"{k}.d", f"-{k}.y"]},
    "anchor": "top",
    "x": f"{across} - pin.x",
    "y": f"{CHEVRON} ? {CHEVRON_Y} - pin.y : {k}.close ? 320 / {HPX} - pin.y : {CHEVRON_Y} - pin.y - {G}.gap / {HPX}",
    "width": 1,
    "height": f"{CHEVRON} ? 1 : {hg} / {HPX}",
    "layers": layers,
  }


# ---------------------------------------------------------------- confidence ball strip (comma 3X), and the rest under the HUD
def under_hud() -> Layer:
  # The strip from the content's top to its bottom, 120 px wide (augmented_road_view_bp.py:164-181), at any road view's
  # shape: 120 px of WPX across and the view's height, the ball's 50 px radius px of HPX, at x 70 of the strip. Its cy,
  # (1 - n) of the content's height + 50 px. The HUD's inset, a number (not an expression), is 120 px of 2100: the
  # strip's width wherever the view is 2100 px wide (the comma 3X's shape and any narrower), wider on a wider view.
  ball3x = {
    "type": "group",
    "when": f"{COMMA_3X} && ext.show.ball",
    "x": 0,
    "y": 0,
    "width": f"120 / {WPX}",
    "height": 1,
    "layers": [
      {
        "type": "rect",
        "x": 0,
        "y": 0,
        "width": 1,
        "height": 1,
        "fill": {"linear": [0, 0, 1, 0], "stops": [[0, "#14141478"], [1, "#14141400"]]},
      },
      # draw_mads_beam from x 15, 105 wide in thirds of 35: in, solid, and out over width - 35 = 70 px (to x 155).
      {
        "type": "rect",
        "when": MADS,
        "x": r(15 / 120),
        "y": 0,
        "width": r(140 / 120),
        "height": 1,
        "fill": {
          "linear": [0, 0, 1, 0],
          "stops": [[0, beam("00")], [0.25, beam("96")], [0.5, beam("96")], [1, beam("00")]],
        },
      },
      {
        "type": "circle",
        "cx": r(70 / 120),
        "cy": f"1 - clamp((ext.confidence + 0.5) / 1.5, 0, 1) + 50 / {HPX}",
        "r": f"50 / {HPX}",
        "fill": BALL_FILL,
      },
    ],
  }
  shown_edges = f"ext.show.blindspot && {COMMA_3X}"
  return {
    "type": "group",
    "layers": [
      ball3x,
      # BlindspotRenderer: linear from 0.75 at each edge to 0 over 250 px, over the ball strip and under the HUD (the
      # comma four's are on its whole screen, below); both edges one rect.
      {
        "type": "rect",
        "when": shown_edges,
        "x": 0,
        "y": 0,
        "width": 1,
        "height": 1,
        "fill": edges(f"250 / {WPX}", DT_COMMA_3X),
      },
    ],
  }


# ---------------------------------------------------------------- comma 3X gauges (flat): augmented_road_view_bp.py
X = "ext.g3x"
# The battery's box width (px): 155 s and its SoC in Inter Bold at BluePilot's size; 0 without a battery. Every x and
# width export.py sends is a + b x this.
BGW = f"({X}.socEm != null ? 155 * {X}.s + textWidth(ext.battery.socText, {X}.socEm, 'bold', 'inter') : 0)"
GL = f"{X}.glow"
INF = f"({X}.border != null ? 1 : 0)"
# torque_bar_renderer_bp.py's two filters, both stepped every comma 3X UI frame (1/20 s, augmented_road_view_bp.py's
# update()) whether or not a strip shows: the alpha (rc 0.15 s) toward 1 unless disengaged or MADS braking alone (the
# app's 'unknown' too: BluePilot starts disengaged and has no such status), and the torque (rc 0.2 s) toward
# TorqueBarStateBP's target, which is 0 while it isn't steering, so it eases to 0 and back where smooth() of a null
# would start again at the next value.
STRIP_A = (
  f"smooth(status != 'disengaged' && status != 'long_only' && status != 'unknown' ? 1 : 0, "
  f"{filter_ms(0.15, DT_COMMA_3X):g})"
)
T = f"smooth(steer.torque != null ? steer.torque : 0, {filter_ms(0.2, DT_COMMA_3X):g})"
D = f"({T} < 0 ? -1 : 1)"
# Whether BluePilot colours it as active (engaged or steering alone), 1 or 0.
ACTIVE = "(status == 'engaged' || status == 'lat_only' ? 1 : 0)"
# The torque strips' fill: while active, blend_colors from white to (255, 200, 0) over the last quarter of the torque
# (high_blend, max(0, |torque| - 0.75) x 4), in HSV and opaque (fork_ui.blend_from_white), whatever the white's 0.9 x
# the fade asked for; otherwise white at int(255 x 0.35 x the fade). BluePilot's alphas are int()s: the floor, as a
# fraction rgba() takes. Picked by mixColor's 0 or 1.
HIGH_BLEND = f"max(0, abs({T}) * 4 - 3)"
STRIP_FILL = (
  f"=mixColor(rgba(255, 255, 255, floor(255 * 0.35 * {STRIP_A}) / 255), "
  f"{blend_from_white(0.7843136, HIGH_BLEND)}, {ACTIVE})"
)


def lin(triple: str) -> str:
  # export.py's x or width: a px + b x the battery's box + c x the content's width.
  return f"({triple}.0 + {triple}.1 * {BGW} + {triple}.2 * {WPX})"


# The gauges' group is twice the content round it (gauges()), the content WPX x HPX px (WPX, HPX): a content x in px
# is x / (2 WPX) + 0.25 of it, a width w / (2 WPX), a length down / (2 HPX), and a y export.py sends (px from the top of
# a 1020 px content, the gauges placed from its bottom) is y - 1020 from the content's bottom.
def gx(px: str) -> str:
  return f"0.25 + ({px}) / (2 * {WPX})"


def gw(px: str) -> str:
  return f"({px}) / (2 * {WPX})"


def gy(px: str) -> str:
  return f"({px}) / (2 * {HPX})"


def gyb(px: str) -> str:
  return f"0.5 + ({px} - {H3:g}) / (2 * {HPX})"


def strip() -> Layer:
  ws = lin(f"{X}.strip.2")

  def strip_x(c: float) -> str:
    # The fill's edge: from the centre out to |torque| of the half, its outer end rounded 5.5 px, kept off the far side.
    return f"0.5 + {D} * max(0, abs({T}) / 2 - {r(c)} * 5.5 / {ws})"

  arc = [
    (1, 0),
    (0.5, r(0.5 - 0.5 * 0.866025)),
    (r(1 - 0.866025), 0.25),
    (0, 0.5),
    (r(1 - 0.866025), 0.75),
    (0.5, r(0.5 + 0.5 * 0.866025)),
    (1, 1),
  ]
  return {
    "type": "group",
    "when": f"{STRIP_A} >= 0.01 && {X}.strip.1 != null",
    "x": gx(lin(f"{X}.strip.0")),
    "y": gyb(f"{X}.strip.1"),
    "width": gw(ws),
    "height": gy("11"),
    "layers": [
      {
        "type": "rect",
        "x": 0,
        "y": 0,
        "width": 1,
        "height": 1,
        "radius": 0.5,
        "fill": f"=rgba(52, 73, 94, floor(140 * max({STRIP_A}, 0.4)) / 255)",
      },
      {
        "type": "polygon",
        "when": f"abs({T}) > 0.005",
        "points": [[0.5, 0]] + [[strip_x(c), y] for c, y in arc] + [[0.5, 1]],
        "fill": STRIP_FILL,
      },
      {
        "type": "rect",
        "x": f"0.5 - 0.75 / {ws}",
        "y": r(1 / 11),
        "width": f"1.5 / {ws}",
        "height": r(9 / 11),
        "fill": f"=rgba(200, 200, 200, floor(140 * {STRIP_A}) / 255)",
      },
      {
        "type": "rect",
        "x": f"4 / {ws}",
        "y": r(10.5 / 11),
        "width": f"1 - 8 / {ws}",
        "height": r(1 / 11),
        "fill": f"=rgba(100, 100, 100, floor(80 * {STRIP_A}) / 255)",
      },
    ],
  }


def battery() -> Layer:
  # hybrid_battery_gauge.py at gauge size 1 (s = 90 / 176): the group is its background's left part, to where the %
  # starts (140 s wide), and its background's height (100 s + 2 int(53 s)) tall. Text sizes are size 1's (size 2's
  # int() rounding is within 3 %).
  s1 = 90 / 176
  va, soc = int(53 * s1), int(48 * s1)
  bgh = 100 * s1 + 2 * va
  s, bh = f"{X}.s", f"{X}.bh"
  th = f"max(1, 3 * {s})"
  return {
    "type": "group",
    "when": f"{X}.bat.1 != null",
    "x": gx(lin(f"{X}.bat.0")),
    "y": gyb(f"{X}.bat.1"),
    "width": gw(f"140 * {s}"),
    "height": gy(bh),
    "layers": [
      # The body, its outline outside it as raylib's: a centred stroke on the body grown by half of it, the grown
      # part of its fill under the opaque stroke.
      {
        "type": "rect",
        "x": f"(15 * {s} - {th} / 2) / (140 * {s})",
        "y": f"(15 * {s} - {th} / 2) / {bh}",
        "width": f"(90 * {s} + {th}) / (140 * {s})",
        "height": f"(50 * {s} + {th}) / {bh}",
        "radius": f"(7.5 * {s} + {th} / 2) / {bh}",
        "fill": "#282828DC",
        "stroke": "#C8C8C8",
        "strokeWidth": f"{th} / {bh}",
      },
      # The charge inside the body, clear of the outline.
      {
        "type": "rect",
        "when": f"{X}.fillW > 0",
        "x": r(15 / 140),
        "y": f"15 * {s} / {bh}",
        "width": f"{X}.fillW / (140 * {s})",
        "height": f"50 * {s} / {bh}",
        "radius": f"0.15 * min({X}.fillW, 50 * {s}) / {bh}",
        "fill": "=ext.battery.soc < 20 ? '#C86464' : ext.battery.soc < 50 ? '#C8C864' : '#64C864'",
      },
      {
        "type": "rect",
        "x": f"(105 * {s} - {th} / 2) / (140 * {s})",
        "y": f"(30 * {s} - {th} / 2) / {bh}",
        "width": f"(20 * {s} + {th}) / (140 * {s})",
        "height": f"(20 * {s} + {th}) / {bh}",
        "radius": f"(5 * {s} + {th} / 2) / {bh}",
        "fill": "#282828DC",
        "stroke": "#C8C8C8",
        "strokeWidth": f"{th} / {bh}",
      },
      # The % centred on the body's height, 15 s right of the terminal; the volts 8 s under the body, the amps a line
      # (int(53 s) + 12 s) under them.
      text(
        "{ext.battery.socText}",
        1,
        r((15 * s1 + (50 * s1 - soc * LINE) / 2) / bgh),
        r(soc * EM / bgh),
        "bold",
        "#FFFFFF",
        anchor="topLeft",
      ),
      text(
        "{ext.battery.voltsText}",
        r(15 / 140),
        r(73 * s1 / bgh),
        r(va * EM / bgh),
        "medium",
        "#FFFFFF",
        anchor="topLeft",
      ),
      text(
        "{ext.battery.ampsText}",
        r(15 / 140),
        r((73 * s1 + va + 12 * s1) / bgh),
        r(va * EM / bgh),
        "medium",
        "=ext.battery.amps > 0 ? '#64FF64' : ext.battery.amps < 0 ? '#FF6464' : '#FFFFFF'",
        anchor="topLeft",
      ),
    ],
  }


PW, PH, BB = lin(f"{X}.pf.2"), f"{X}.pf.3", f"{X}.barH"
BW = f"({PW} - 16)"
V = "ext.flow.smooth"
THR = "ext.flow.threshold"
EV = "(ext.flow.ev && ext.flow.threshold > 0)"
TX = f"({EV} ? 0.5 - {THR} / 2 : 0)"
TW = f"({EV} ? {THR} : 1)"
PROX = f"min((abs({V}) / {THR} - 0.8) / 0.2, 1)"


def marker_path(size: int, major: bool) -> Layer:
  # The scale's ticks at the track's top and bottom: 8 px at +-50 %, 4 px at +-25 and +-75 %, 1 px wide.
  bh = 34 if size == 1 else 48
  h = 8 if major else 4
  xs = (0.25, 0.75) if major else (0.125, 0.375, 0.625, 0.875)
  parts = []
  for x in xs:
    parts.append(f"M{x} 0 V{r(h / bh)}")
    parts.append(f"M{x} {r(1 - h / bh)} V1")
  return {
    "type": "path",
    "when": f"!ext.flow.ev && {X}.size == {size}",
    "d": " ".join(parts),
    "stroke": "#ECF0F1C8" if major else "#C8C8C896",
    "strokeWidth": r(1 / bh),
    "cap": "butt",
  }


def bracket(side: int, bottom: bool) -> Layer:
  bx = f"0.5 {'+' if side > 0 else '-'} {THR} / 2"

  # The two 3 px butt-ended lines of each corner as one outline: along the bar's edge 1 px in, toward the centre
  # int(12 k) px, and down (or up) it to int(8 k) px; in px of the bar, as fractions of it.
  def px(dx) -> str:
    if dx == 0:
      return bx
    return f"{bx} {'-' if str(dx).startswith('-') else '+'} {str(dx).lstrip('-')} / {BW}"

  def py(y) -> str:
    if bottom:
      return f"1 - {y} / {BB}" if not str(y).startswith("-") else f"1 + {str(y).lstrip('-')} / {BB}"
    return f"{y} / {BB}"

  reach = "ext.flow.bracket.0" if side < 0 else "-ext.flow.bracket.0"
  pts = [
    [px(reach), py(-0.5)],
    [px(0), py(-0.5)],
    [px(0), py(1)],
    [px(1.5 * side), py(1)],
    [px(1.5 * side), py("ext.flow.bracket.1")],
    [px(-1.5 * side), py("ext.flow.bracket.1")],
    [px(-1.5 * side), py(2.5)],
    [px(reach), py(2.5)],
  ]
  return {
    "type": "polygon",
    "when": EV,
    "points": pts,
    "fill": f"=abs({V}) / {THR} < 0.8 ? '#F39C12C8' : "
    f"rgba(243 - 43 * {PROX}, 156 - 156 * {PROX}, 18, (200 + 55 * {PROX}) / 255)",
  }


def flow_text(size: int) -> Layer:
  # Bold, its line box centred in the text area under the bar (bar_ratio 0.4), shrunk to fit the width less 20 px.
  h, font = (125, 28) if size == 1 else (160, 32)
  bar = int(h * 0.4)
  width = W3 * (0.32 if size == 1 else 0.38) * 0.92
  return text(
    "{ext.flow.text}",
    0.5,
    r((bar + (h - bar) / 2) / h),
    r(font * EM / h),
    "bold",
    "#ECF0F1DC",
    anchor="center",
    when=f"ext.flow.text != '' && {X}.size == {size}",
    maxWidth=r((width - 20) / width, 3),
  )


def flow() -> Layer:
  return {
    "type": "group",
    "when": f"{X}.pf.1 != null",
    "x": gx(lin(f"{X}.pf.0")),
    "y": gyb(f"{X}.pf.1"),
    "width": gw(PW),
    "height": gy(PH),
    "layers": [
      {
        "type": "group",
        "x": f"8 / {PW}",
        "y": f"8 / {PH}",
        "width": f"1 - 16 / {PW}",
        "height": f"{BB} / {PH}",
        "layers": [
          # The track (narrowed to the threshold in electric drive), its 1.5 px outline outside it as raylib's.
          {
            "type": "rect",
            "x": f"{TX} - 0.75 / {BW}",
            "y": f"-0.75 / {BB}",
            "width": f"{TW} + 1.5 / {BW}",
            "height": f"1 + 1.5 / {BB}",
            "radius": f"(min(1, 28 / {BB}) * min({TW} * {BW}, {BB}) / 2 + 0.75) / {BB}",
            "fill": "#34495EC8",
            "stroke": "#BDC3C778",
            "strokeWidth": f"1.5 / {BB}",
          },
          {
            "type": "rect",
            "x": f"{TX} + 2 / {BW}",
            "y": f"2 / {BB}",
            "width": f"{TW} - 4 / {BW}",
            "height": f"1 - 4 / {BB}",
            "radius": f"min(1, 26 / ({BB} - 4)) * min({TW} * {BW} - 4, {BB} - 4) / 2 / {BB}",
            "fill": "#00000028",
          },
          {
            "type": "rect",
            "when": f"abs({V}) > 0.005",
            "x": f"0.5 - abs({V}) / 2",
            "y": 0,
            "width": f"abs({V})",
            "height": 1,
            "radius": f"min(min(1, 28 / {BB}) * {BB} / 2, abs({V}) * {BW} / 2) / {BB}",
            "fill": f"={V} < 0 ? '#00DC50' : ext.flow.ev ? '#1E90FF' : "
            f"mixColor('#C8C8C8', '#FF8C00', clamp((abs({V}) - 0.33) / 0.67, 0, 1))",
          },
          # Its highlight, over the fill alone: 2 px down, half the bar's height less 2.
          {
            "type": "rect",
            "when": f"abs({V}) > 0.005",
            "x": f"0.5 - abs({V}) / 2",
            "y": f"2 / {BB}",
            "width": f"abs({V})",
            "height": f"(floor({BB} / 2) - 2) / {BB}",
            "radius": f"min(1, 28 / {BB}) * min(abs({V}) * {BW}, floor({BB} / 2) - 2) / 2 / {BB}",
            "fill": "#FFFFFF1E",
          },
          {
            "type": "rect",
            "x": f"0.5 - 1 / {BW}",
            "y": f"1 / {BB}",
            "width": f"2 / {BW}",
            "height": f"1 - 2 / {BB}",
            "fill": "#ECF0F1B4",
          },
          marker_path(1, False),
          marker_path(1, True),
          marker_path(2, False),
          marker_path(2, True),
          bracket(-1, False),
          bracket(-1, True),
          bracket(1, False),
          bracket(1, True),
        ],
      },
      flow_text(1),
      flow_text(2),
    ],
  }


# ---------------------------------------------------------------- comma 3X gauges (arched): powerflow_gauge_arched.py
# One circle for the power flow's arch and the battery's segment left of it, its centre 8 px right of the content's
# middle and 1020 + 3263 s px down (3300 s - 24 s - 100 s + 87 s below the content's bottom), at s 0.75 or 1. In px at
# s = 1, each over the box it's drawn in: a square of 4000 s px round that centre (turned 2 degrees while the battery
# shows), and one of 2000 s for the texts (a text's size is at least 0.015 of its box).
ARCH = "ext.arch"
ARCH_CX, ARCH_CY = 1058.0, 3263.0
SQUARE = 4000.0
MID_R = 3400 + 30
OUTER_R, INNER_R = 3460.0, 3400.0
TEXT_R = MID_R + 30 - 95
PF_START, PF_END = -97.5, -82.5
BAT_START = PF_START - 3.75
# The 2 px borders' #C8C8C8 under the power flow's band (#141414 at 200 / 255), as raylib blends it.
BORDER_UNDER_BAND = "#" + f"{round(200 + (20 - 200) * 200 / 255):02X}" * 3
# The arched torque strip's middle radius (12 px, 2 px over the outer edge) and, with the battery, its centre: the
# turned top (-88) less a tenth of the power flow's span (-89.5), here in the unturned square, so + 2 is BluePilot's.
STRIP_R = OUTER_R + 2 + 12 / 2
STRIP_CENTRE = -89.5
# The background band: from the outer edge to 18 px under the texts (51 px), its middle radius and its width.
BAND_BOTTOM = TEXT_R - 51 / 2 - 18
BAND_R, BAND_W = (OUTER_R + BAND_BOTTOM) / 2, OUTER_R - BAND_BOTTOM


def baseline_point(x: float, y: float, angle: float, size: float) -> tuple[float, float]:
  # A text drawn rotated (angle + 90) by draw_text_pro with its origin at (x, y) round the circle's centre: where its
  # baseline's middle is, as a radius and an angle (the app sets a text along an arc by its baseline's middle).
  down = PRO_DOWN
  bx = x - down * size * math.cos(math.radians(angle))
  by = y - down * size * math.sin(math.radians(angle))
  return math.hypot(bx, by), math.degrees(math.atan2(by, bx))


def arched() -> Layer:
  def frac(px: float) -> float:
    return r(px / SQUARE)

  def past(radius: float) -> str:
    # arc_bar_pts runs a bar 7 px (not scaled) past each end of its span, flat with 7 px rounded corners: in degrees
    # at the bar's middle radius, which is radius x s px.
    return f"{r(math.degrees(7 / radius), 6)} / {ARCH}.s"

  def oval(radius: float) -> tuple[float, float, float, float]:
    # An arc's box for its gradient, as the app lays it: its circle's oval, cx +- r and cy +- r (no stroke width).
    return 0.5 - radius / SQUARE, 0.5 - radius / SQUARE, 0.5 + radius / SQUARE, 0.5 + radius / SQUARE

  def at_junction(radius: float, stops: list[tuple[float, str]], box: tuple | None = None) -> dict:
    # A stroke that changes at the battery's and the power flow's meeting (the radial line at PF_START): a linear
    # gradient along the tangent there, 200 px long with its middle on that line at `radius`, in fractions of the box
    # the app lays it over (an arc's oval, a path's points' bounds; left, top, right, bottom in the square).
    # arc_bar_pts' flat ends run parallel to the radial line 7 px from it, so a stop `px` (unscaled) along the tangent
    # from it, 0.5 + px / 200 / s, is where those ends are. The first stop's colour runs from 0 and the last's to 1.
    left, top, right, bottom = box or oval(radius)
    a = math.radians(PF_START)
    x0, y0 = 0.5 + radius * math.cos(a) / SQUARE, 0.5 + radius * math.sin(a) / SQUARE
    ux, uy = -math.sin(a) * 100 / SQUARE, math.cos(a) * 100 / SQUARE

    def fx(x: float) -> float:
      return r((x - left) / (right - left), 7)

    def fy(y: float) -> float:
      return r((y - top) / (bottom - top), 7)

    return {
      "linear": [fx(x0 - ux), fy(y0 - uy), fx(x0 + ux), fy(y0 + uy)],
      "stops": [
        [0, stops[0][1]],
        *([f"0.5 + {r(px / 200, 6)} / {ARCH}.s", color] for px, color in stops),
        [1, stops[-1][1]],
      ],
    }

  def arc_bounds(radii: tuple, start: float, end: float) -> tuple[float, float, float, float]:
    # The bounds the app lays a path's gradient over: its points', an SVG arc's as the cubic curve it becomes (one
    # under 90 degrees: its ends and control points 4/3 tan(sweep / 4) of the radius along their tangents).
    xs, ys = [], []
    a1, a2 = math.radians(start), math.radians(end)
    k = 4 / 3 * math.tan((a2 - a1) / 4)
    for radius in radii:
      for ux, uy in (
        (math.cos(a1), math.sin(a1)),
        (math.cos(a1) - k * math.sin(a1), math.sin(a1) + k * math.cos(a1)),
        (math.cos(a2) + k * math.sin(a2), math.sin(a2) - k * math.cos(a2)),
        (math.cos(a2), math.sin(a2)),
      ):
        xs.append(0.5 + radius * ux / SQUARE)
        ys.append(0.5 + radius * uy / SQUARE)
    return min(xs), min(ys), max(xs), max(ys)

  def point(radius: float, angle: float) -> str:
    a = math.radians(angle)
    return f"{r(0.5 + radius * math.cos(a) / SQUARE, 7)} {r(0.5 + radius * math.sin(a) / SQUARE, 7)}"

  def borders(start: float, end: float) -> list:
    # The 2 px borders along the outer and inner edge, from start to end clockwise (SVG arcs in the square).
    return [
      f"M{point(radius, start)} A{frac(radius)} {frac(radius)} 0 0 1 {point(radius, end)}"
      for radius in (OUTER_R, INNER_R)
    ]

  # The ticks every 10 %, 6 px in from the outer and the inner edge, 2 px, with the power flow's borders: one path.
  ticks = borders(PF_START, PF_END)
  for k in range(11):
    for r0, r1 in ((OUTER_R, OUTER_R - 6), (INNER_R, INNER_R + 6)):
      ticks.append(f"M{point(r0, PF_START + 1.5 * k)} L{point(r1, PF_START + 1.5 * k)}")
  # Texts: in the 2000 s square, sizes at s = 1 (int(51 s) at 0.75 is within 0.7 %).
  half = SQUARE / 2

  def along(
    source: str, radius: float, at: Any, size: float, color: Any, when: str, tracking: float | None = None
  ) -> Layer:
    layer = {
      "type": "text",
      "when": when,
      "text": source,
      "arc": {"cx": 0.5, "cy": 0.5, "r": r(radius / half), "at": at},
      "size": r(size * PRO_EM / half),
      "font": "inter",
      "weight": "bold",
      "color": color,
    }
    if tracking is not None:
      layer["tracking"] = tracking
    return layer

  # The mode's and reason's glyphs, each set at the start of its scaled advance: 16 % of a glyph's unscaled advance
  # after it. As one tracking (a number), the one that fits every text Ford's cluster sends (opendbc's
  # carstate_ext.py, the advances of BluePilot's Inter-Bold.fnt): 0.0838 em, each text's ends within 3 px.
  spread = 0.0838

  def back(name: str, em: float, radius: float) -> str:
    # How far, in degrees, a whole text's middle sits back from its point at s = 1 (int(51 s) at 0.75 within 0.7 %).
    return f"textWidth({name}, {r(em * EM, 4)}, 'bold', 'inter') * {r(PRO_BACK * math.degrees(1) / radius, 9)}"

  font = 51
  pf_r = TEXT_R - PRO_DOWN * font
  # The SoC: its line centred 15 px outside the bar's middle at the segment's middle, then 22 px down the screen; the
  # volts and amps (int(51 s x 0.9)) side by side 5 s apart along its tangent, centred 30.6 px inside the text radius
  # at that angle and 15 px up the screen. The screen's down is the turned frame's turned back 2 degrees.
  bat_mid = (BAT_START + PF_START) / 2
  turn = math.radians(-2)

  def screen_offset(dy: float) -> tuple[float, float]:
    return -dy * math.sin(turn), dy * math.cos(turn)

  ox, oy = screen_offset(22)
  soc_r, soc_at = baseline_point(
    (MID_R + 15) * math.cos(math.radians(bat_mid)) + ox,
    (MID_R + 15) * math.sin(math.radians(bat_mid)) + oy,
    bat_mid,
    font,
  )
  va_font = int(51 * 0.9)
  ox, oy = screen_offset(-15)
  va_r, va_at = baseline_point(
    (TEXT_R - font * 0.6) * math.cos(math.radians(bat_mid)) + ox,
    (TEXT_R - font * 0.6) * math.sin(math.radians(bat_mid)) + oy,
    bat_mid,
    va_font,
  )
  volts = f"textWidth(ext.battery.voltsText, {ARCH}.vaEm, 'bold', 'inter')"
  amps = f"textWidth(ext.battery.ampsAbsText, {ARCH}.vaEm, 'bold', 'inter')"
  per_px = f"{r(math.degrees(1) / va_r, 9)} / {ARCH}.s"
  battery_on = f"{ARCH}.battery"
  return {
    "type": "group",
    "when": f"{ARCH}.s != null",
    # A square of 4000 s px (WPX across, HPX down) whatever the view's shape, centred 8 px right of the content's
    # middle, its top 1263 s px below the content's bottom.
    "x": f"0.5 + ({ARCH_CX - W3 / 2:g} - {half:g} * {ARCH}.s) / (2 * {WPX})",
    "y": f"0.5 + {ARCH_CY - half:g} * {ARCH}.s / (2 * {HPX})",
    "width": f"{SQUARE:g} * {ARCH}.s / (2 * {WPX})",
    "height": f"{SQUARE:g} * {ARCH}.s / (2 * {HPX})",
    "rotation": f"{ARCH}.rot",
    "layers": [
      # _render_gauges_arched's order: the torque strip, then the battery's gauge (its band, borders and fill), then
      # the power flow's (its band, borders, ticks and bar). The power flow's band, run 7 px past its start, is over the
      # battery's end: the bands' overlap and the battery's fill there are darker in their gradients.
      # With sunnypilot's TorqueBar, render_strip_arched: a 12 px track 2 px over the outer edge over the whole arch,
      # and the torque from its centre (with the battery, the turned top less a tick: -89.5 degrees, so 9.75 degrees
      # to the left end and 9 to the right; alone, the top and 7.5 each way), coloured as the flat strip's. Round
      # caps: arc_bar_pts' 7 px corners are half its 12 s px (9 at s 0.75), a half circle past each end.
      {
        "type": "arc",
        "when": f"{STRIP_A} >= 0.01 && {ARCH}.strip",
        "cx": 0.5,
        "cy": 0.5,
        "r": frac(STRIP_R),
        "start": f"{ARCH}.battery ? {BAT_START} : {PF_START}",
        "sweep": f"{ARCH}.battery ? {PF_END - BAT_START} : {PF_END - PF_START}",
        "stroke": f"=rgba(52, 73, 94, floor(180 * max({STRIP_A}, 0.4)) / 255)",
        "strokeWidth": frac(12),
      },
      {
        "type": "arc",
        "when": f"{STRIP_A} >= 0.01 && abs({T}) > 0.005 && {ARCH}.strip",
        "cx": 0.5,
        "cy": 0.5,
        "r": frac(STRIP_R),
        "start": f"{ARCH}.battery ? {STRIP_CENTRE - 2:g} : -90",
        "sweep": f"{T} * ({T} < 0 ? ({ARCH}.battery ? {STRIP_CENTRE - 2 - BAT_START:g} : 7.5) : ({ARCH}.battery ? {PF_END - STRIP_CENTRE + 2:g} : 7.5))",
        "stroke": STRIP_FILL,
        "strokeWidth": frac(12),
      },
      # The bands, from the arch's top to 18 px under its texts: arc_bar_pts' polygons, the battery's to its segment's
      # end and the power flow's from its start, each 7 px past its ends, so they overlap 14 px across the meeting
      # (#141414C8 over itself: #141414F3). One arc, the overlap in its gradient (at_junction).
      {
        "type": "arc",
        "cx": 0.5,
        "cy": 0.5,
        "r": frac(BAND_R),
        "start": f"({battery_on} ? {BAT_START} : {PF_START}) - {past(BAND_R)}",
        "sweep": f"({battery_on} ? {PF_END - BAT_START} : {PF_END - PF_START}) + 2 * {past(BAND_R)}",
        "stroke": at_junction(
          BAND_R,
          [
            (-7, "#141414C8"),
            (-7, f"={battery_on} ? '#141414F3' : '#141414C8'"),
            (7, f"={battery_on} ? '#141414F3' : '#141414C8'"),
            (7, "#141414C8"),
          ],
        ),
        "strokeWidth": frac(BAND_W),
        "cap": "butt",
      },
      # The battery segment's borders, their last 7 px under the power flow's band, drawn after them (#C8C8C8 with
      # #141414C8 over it: #3B3B3B).
      {
        "type": "path",
        "when": battery_on,
        "d": " ".join(borders(BAT_START, PF_START)),
        "stroke": at_junction(
          MID_R,
          [(-7, "#C8C8C8"), (-7, BORDER_UNDER_BAND)],
          arc_bounds((OUTER_R, INNER_R), BAT_START, PF_START),
        ),
        "strokeWidth": frac(2),
        "cap": "butt",
      },
      # The battery's fill to its animated charge: arc_bar_pts from 7 px into its segment, so with the 7 px it runs
      # back it starts at the segment's start, and ends 7 px past the charge's angle; past 7 px before the meeting
      # under the power flow's band (its colour mixed 200 / 255 toward #141414), as BluePilot draws that band after.
      {
        "type": "arc",
        "when": f"{battery_on} && ext.battery.fill > 0.5",
        "cx": 0.5,
        "cy": 0.5,
        "r": frac(MID_R),
        "start": BAT_START,
        "sweep": f"(3.75 - {past(MID_R)}) * ext.battery.fill / 100 + 2 * {past(MID_R)}",
        "stroke": at_junction(
          MID_R,
          [
            (-7, "=ext.battery.soc < 20 ? '#C86464' : ext.battery.soc < 50 ? '#C8C864' : '#64C864'"),
            (
              -7,
              "=mixColor(ext.battery.soc < 20 ? '#C86464' : ext.battery.soc < 50 ? '#C8C864' : '#64C864', '#141414', 0.784314)",
            ),
          ],
        ),
        "strokeWidth": frac(40),
        "cap": "butt",
      },
      {"type": "path", "d": " ".join(ticks), "stroke": "#C8C8C8", "strokeWidth": frac(2), "cap": "butt"},
      # The power flow from the top: regen left in green, demand right in blue, 40 px, run 7 px past both ends.
      {
        "type": "arc",
        "when": "abs(ext.flow.value) >= 0.01",
        "cx": 0.5,
        "cy": 0.5,
        "r": frac(MID_R),
        "start": f"-90 - (ext.flow.value < 0 ? -1 : 1) * {past(MID_R)}",
        "sweep": f"{PF_END + 90:g} * clamp(ext.flow.value, -1, 1) + (ext.flow.value < 0 ? -2 : 2) * {past(MID_R)}",
        "stroke": "=ext.flow.value < 0 ? '#64FF64' : '#6496FF'",
        "strokeWidth": frac(40),
        "cap": "butt",
      },
      {
        "type": "group",
        "x": 0.25,
        "y": 0.25,
        "width": 0.5,
        "height": 0.5,
        "layers": [
          # The mode centred on the left half's middle, why the engine is on on the right's.
          along("{ext.flow.mode}", pf_r, (PF_START - 90) / 2, font, "#FFFFFF", "ext.flow.mode != ''", spread),
          along("{ext.flow.reason}", pf_r, (PF_END - 90) / 2, font, "#FFFFFF", "ext.flow.reason != ''", spread),
          along(
            "{ext.battery.socText}",
            soc_r,
            f"{r(soc_at, 4)} - {back('ext.battery.socText', font, soc_r)}",
            font,
            "#FFFFFF",
            battery_on,
          ),
          along(
            "{ext.battery.voltsText}",
            va_r,
            f"{r(va_at, 4)} - ({ARCH}.gap + {amps}) / 2 * {per_px} - {back('ext.battery.voltsText', va_font, va_r)}",
            va_font,
            "#FFFFFF",
            battery_on,
          ),
          along(
            "{ext.battery.ampsAbsText}",
            va_r,
            f"{r(va_at, 4)} + ({volts} + {ARCH}.gap) / 2 * {per_px} - {back('ext.battery.ampsAbsText', va_font, va_r)}",
            va_font,
            "=ext.battery.amps > 0 ? '#64FF64' : ext.battery.amps < 0 ? '#FF6464' : '#FFFFFF'",
            battery_on,
          ),
        ],
      },
    ],
  }


def gauges() -> Layer:
  box = f"{X}.box"
  bx, by, bw, bh = lin(f"{box}.0"), f"{box}.1", lin(f"{box}.2"), f"{box}.3"
  return {
    "type": "group",
    "when": f"{COMMA_3X} && ({X}.s != null || {ARCH}.s != null)",
    # Over the HUD and the driver-monitor icon, as BluePilot draws them after both.
    "slot": "overHud",
    # Twice the content's size, round it (x from -0.5): the arch's 4000 px square fits in it (a box at most twice its
    # parent's), so px are of 2 WPX across and 2 HPX down (gx, gw, gy, gyb).
    "x": -0.5,
    "y": 0,
    "width": 2,
    "height": 2,
    "layers": [
      {
        "type": "rect",
        "when": f"{X}.s != null",
        "x": gx(f"{bx} - {GL}"),
        "y": gyb(f"{by} - {GL}"),
        "width": gw(f"{bw} + 2 * {GL}"),
        "height": gy(f"{bh} + 2 * {GL}"),
        "radius": gy(f"0.15 * min({bw} + 2 * {GL}, {bh} + 2 * {GL})"),
        "fill": "#1414141E",
      },
      # The container, its 2 px border (the power flow's mode colour) outside it as raylib's.
      {
        "type": "rect",
        "when": f"{X}.s != null",
        "x": gx(f"{bx} - {INF}"),
        "y": gyb(f"{by} - {INF}"),
        "width": gw(f"{bw} + 2 * {INF}"),
        "height": gy(f"{bh} + 2 * {INF}"),
        "radius": gy(f"0.15 * min({bw}, {bh}) + {INF}"),
        "fill": "#14141464",
        "stroke": f"={X}.border",
        "strokeWidth": gy("2"),
      },
      strip(),
      battery(),
      flow(),
      arched(),
    ],
  }


# ---------------------------------------------------------------- comma four edge bar and ring (its HUD, over the wheel)
BAR_BOX = 50.0  # px of the content: the bar's 20 and the ring's centre (46 px in) inside it


def bar_and_ring() -> Layer:
  k = r(20 / BAR_BOX)

  def ticks(dy: float) -> str:
    # Fractions of the bar, which runs the view's height: on a view taller than 476:240 the rows spread with it (SVG
    # path data takes no expressions), as the bar's 0.6 does.
    out = []
    for i in range(20):
      y = r((12 * i + 0.5 + dy) / H4)
      out.append(f"M0 {y} H{r(5 / BAR_BOX)} M{r(15 / BAR_BOX)} {y} H{k}")
    return " ".join(out)

  bar = "!ext.flow.ring"
  demand = "0.6 - 0.6 * max(ext.flow.value, 0)"
  regen = "0.6 + 0.4 * max(-ext.flow.value, 0)"
  fill = "=ext.flow.value > 0 ? '#6496FF' : '#64FF64'"
  centre_end = r(0.6 + 2 / H4)
  scale = "min(view.aspect / 476, 1 / 240)"
  return {
    "type": "group",
    "when": f"ext.flow.value != null && {COMMA_4}",
    "slot": "overHud",
    "x": 0,
    "y": 0,
    "width": f"{BAR_BOX:g} / {W4PX}",
    "height": 1,
    "layers": [
      # powerflow_gauge.py's bar up the left edge: 20 px, demand above 0.6 of the height, regen below.
      # Its #00000064 track with demand up from 0.6 in opaque blue, regen down from it in opaque green and the 2 px
      # white centre line at 0.6: one rect, each between hard stops (all opaque, so what's under them doesn't show, as
      # on the comma; the ticks over the line are white on white either way). A stop before the one ahead is moved
      # up to it, so a regen shorter than the line ends under it.
      {
        "type": "rect",
        "when": bar,
        "x": 0,
        "y": 0,
        "width": k,
        "height": 1,
        "fill": {
          "linear": [0, 0, 0, 1],
          "stops": [
            [0, "#00000064"],
            [demand, "#00000064"],
            [demand, fill],
            [0.6, fill],
            [0.6, "#FFFFFF"],
            [centre_end, "#FFFFFF"],
            [centre_end, fill],
            [regen, fill],
            [regen, "#00000064"],
            [1, "#00000064"],
          ],
        },
      },
      # Twenty rows of 5 px ticks at each side, every 12 px, each with a shadow row above it.
      {"type": "path", "when": bar, "d": ticks(0), "stroke": "#FFFFFF96", "strokeWidth": r(1 / H4), "cap": "butt"},
      {
        "type": "path",
        "when": bar,
        "d": ticks(-1) + f" M0 {r(146.5 / H4)} H{k}",
        "stroke": "#00000096",
        "strokeWidth": r(1 / H4),
        "cap": "butt",
      },
      # FordPrefHybridPowerFlowAlternate: 50 spokes, 6 px wide, from 23 to 45 px round BluePilot's 50 px wheel at
      # (21, 240 - 14 - 50), regen from the bottom through the left, demand through the right, drawn while i / 49 < |v|
      # (the first at any): an arc square at its ends, 3 px past the end spokes' middles (5.06 degrees at 34 px). Placed
      # as the app scales the comma four's HUD (min(width / 476, height / 240)), where the design's wheel fades away.
      {
        "type": "arc",
        "when": "ext.flow.ring && ext.flow.value != 0",
        "cx": r(46 / BAR_BOX),
        "cy": f"1 - 39 * {scale}",
        "r": f"34 * {scale}",
        "start": "ext.flow.value < 0 ? 84.94 : 95.06",
        "sweep": "(ext.flow.value < 0 ? 1 : -1) * (180 * (ceil(49 * min(abs(ext.flow.value), 1)) - 1) / 49 + 10.12)",
        "stroke": "=ext.flow.value < 0 ? '#64FF64' : '#6496FF'",
        "strokeWidth": f"22 * {scale}",
        "cap": "butt",
      },
    ],
  }


# ---------------------------------------------------------------- comma four: over its whole screen
def mx(x: str) -> str:
  return f"({x} - hud.screen.x) / hud.screen.width"


def my(y: str) -> str:
  return f"({y} - hud.screen.y) / hud.screen.height"


def comp_geo(size: int, unit_off: int) -> tuple[float, float, float]:
  # complication.py: the value's line centred at 0.66 of the content's height (its shadow), the coloured copy 3 px up
  # and left; the unit's shadow at the coloured value's top + its line - unit_off, its colour 3 px up and left. Tops in
  # px from 0.66 of the content's height (a fraction, so on any view's height), the em in px.
  shadow_top = -size * LINE / 2
  colour_top = shadow_top - 3
  unit_top = colour_top + size * LINE - unit_off
  return size * EM, shadow_top, unit_top


K12, K3, K4 = comp_geo(68, 15), comp_geo(55, 8), comp_geo(50, 10)
KIND = "ext.complication.kind"


def by_kind(i: int, shift: float = 0) -> str:
  # px, by the complication's kind.
  return f"pick({KIND}, 3, {r(K3[i] + shift, 4)}, 4, {r(K4[i] + shift, 4)}, {r(K12[i] + shift, 4)})"


# The complication's px across, from its content's right edge (complication.py: x = rect.width - 80 - 5), and down, from
# 0.66 of its height, as road view fractions for mx and my: WPX4 x HPX4 px on any view's shape.
def cx4(px: float) -> str:
  return f"1 - {r(px, 4):g} / {W4PX}"


def cy4(px: str) -> str:
  return f"0.66 + {px} / {H4PX}"


def screen_four() -> Layer:
  alpha = "ext.complication.alpha"
  shown = "ext.complication.text != null"
  centre = 45.0  # 80 + 5 - 40: the complication's middle, px from the content's right
  unit_em = 24 * EM

  def value(dx: float, color: str) -> Layer:
    # The value in a box its em tall and 80 px wide: the shadow's, and the coloured copy's 3 px up and left of it (a
    # group each: the em is the kind's, so 3 px isn't one fraction of it). Each fades on its own, as BluePilot's
    # colours carry the fade.
    return {
      "type": "group",
      "when": shown,
      "x": mx(cx4(centre + 40 - dx)),
      "y": my(cy4(by_kind(1, dx))),
      "width": f"80 / {W4PX} / hud.screen.width",
      "height": f"{by_kind(0)} / {H4PX} / hud.screen.height",
      "layers": [text("{ext.complication.text}", 0.5, 0, 1, "bold", color, opacity=alpha)],
    }

  return {
    "type": "group",
    "when": COMMA_4,
    "pin": {"hud": "screen"},
    "layers": [
      # BlindspotRenderer on the comma four's whole screen (its 60 px ball panel included), 125 px of 476 each side,
      # over the HUD, its border and the corners; both edges one rect.
      {
        "type": "rect",
        "when": "ext.show.blindspot",
        "x": 0,
        "y": 0,
        "width": 1,
        "height": 1,
        "fill": edges(f"125 / {W4PX} / hud.screen.width", DT_COMMA_4),
      },
      # The complication (mici_complication), after the border and the edges: its value (68, 55 or 50 px by kind)
      # and its 24 px unit, each over a copy of it in #000000B4 3 px down and right of it, centred on x 431.
      value(0, "#000000B4"),
      value(-3, "=ext.complication.color"),
      {
        "type": "group",
        "when": shown,
        "x": mx(cx4(centre + 40)),
        "y": my(cy4(by_kind(2))),
        "width": f"80 / {W4PX} / hud.screen.width",
        "height": f"{r(unit_em, 4):g} / {H4PX} / hud.screen.height",
        "layers": [
          text("{ext.complication.unit}", 0.5, 0, 1, "bold", "#000000B4", opacity=alpha),
          text(
            "{ext.complication.unit}",
            r(0.5 - 3 / 80),
            r(-3 / unit_em),
            1,
            "bold",
            "=ext.complication.color",
            opacity=alpha,
          ),
        ],
      },
      # The lead speed's red chevron: 25 px either side, 20 tall, its apex 10 px over the coloured value's top.
      {
        "type": "polygon",
        "when": f"{shown} && {KIND} == 1",
        "opacity": alpha,
        "points": [
          [mx(cx4(centre - 25)), my(cy4(f"{r(K12[1] - 3 + 10, 4):g}"))],
          [mx(cx4(centre)), my(cy4(f"{r(K12[1] - 3 - 10, 4):g}"))],
          [mx(cx4(centre + 25)), my(cy4(f"{r(K12[1] - 3 + 10, 4):g}"))],
        ],
        "fill": "#C9223196",
      },
      # BluePilot's confidence ball in place of the design's, on its panel, over the edges: the panel black, the MADS
      # beam over its 60 px in thirds of 20 (in, solid, and out over 40 px, so half faded at the panel's edge), the
      # ball 24 px, its right edge on the panel's.
      {
        "type": "group",
        "x": mx("hud.confidenceBall.x"),
        "y": my("hud.confidenceBall.y"),
        "width": "hud.confidenceBall.width / hud.screen.width",
        "height": "hud.confidenceBall.height / hud.screen.height",
        "layers": [
          # The panel black, the beam over it while MADS steers or brakes alone: one opaque rect, the beam's colours
          # as they come out over black.
          {
            "type": "rect",
            "x": 0,
            "y": 0,
            "width": 1,
            "height": 1,
            "fill": {
              "linear": [0, 0, 1, 0],
              "stops": [[0, "#000000"], [r(1 / 3), on_black(150)], [r(2 / 3), on_black(150)], [1, on_black(75)]],
            },
          },
          {
            "type": "circle",
            "cx": "1 - 0.1 * hud.confidenceBall.height / (hud.confidenceBall.width * view.aspect)",
            "cy": "1 - clamp((ext.confidence + 0.5) / 1.5, 0, 1) + 0.1",
            "r": "0.1",
            "fill": BALL_FILL,
          },
        ],
      },
    ],
  }


# ---------------------------------------------------------------- the wheel's letter (both) and the red speed (comma 3X)
def wheel() -> Layer:
  # text_size = int(wheel * 0.4) on the comma 3X's 192 px button, int(wheel * 0.65) on the comma four's 50 px wheel,
  # the disc its radius (half of it), the letter's line centred on it: in a box 1 (comma 3X) or 32/50 over 76/192 of
  # the wheel (comma four), so one disc and one letter are both.
  k = (32 / 50) / (76 / 192)
  return {
    "type": "group",
    "when": f"ext.lateral != null && ({COMMA_3X} || {COMMA_4} && status != 'disengaged')",
    "pin": {"hud": "wheel"},
    "x": f"{COMMA_4} ? {r((1 - k) / 2)} : 0",
    "y": f"{COMMA_4} ? {r((1 - k) / 2)} : 0",
    "width": f"{COMMA_4} ? {r(k)} : 1",
    "height": f"{COMMA_4} ? {r(k)} : 1",
    "aspect": 1,
    "anchor": "center",
    "layers": [
      {
        "type": "circle",
        "cx": 0.5,
        "cy": 0.5,
        "r": r(38 / 192),
        "fill": {"linear": [0, 0, 0, 1], "stops": [[0, "#FAFAFAC8"], [1, "#C8C8C8C8"]]},
      },
      text(
        "{ext.lateral}",
        0.5,
        0.5,
        r(76 * EM / 192),
        "bold",
        "=pick(ext.lateral, 'A', '#3264FFDC', 'C', '#FFA500DC', '#646464DC')",
        anchor="center",
      ),
    ],
  }


# px: the red speed's group, centred on the design's, so the unit's 2 px shadow is a fixed fraction of it (narrower than
# the part, which is at least its unit's width, so within its 2; text isn't held to its group's box).
SPEED_BOX = 200.0


def speed() -> Layer:
  # hud_renderer_bp.py: raylib 176 bold, its line centred at screen y 180; the unit medium 66 centred at 290, with a
  # 2 px drop shadow. The part's rectangle is from the number's line top to the unit's line bottom.
  top = 180 - 176 * LINE / 2
  hs = 290 + 66 * LINE / 2 - top
  unit_top = 290 - 66 * LINE / 2 - top
  return {
    "type": "group",
    "when": f"ext.brakeLights && {COMMA_3X} && !ext.hideSpeed",
    "pin": {"hud": "speed"},
    "x": f"0.5 - {SPEED_BOX / 2:g} / {WPX} / hud.speed.width",
    "width": f"{SPEED_BOX:g} / {WPX} / hud.speed.width",
    "layers": [
      text("{ext.clusterSpeed}", 0.5, 0, r(176 * EM / hs), "bold", "#FF3C3C"),
      text("{speedUnit}", r(0.5 + 2 / SPEED_BOX), r((unit_top + 2) / hs), r(66 * EM / hs), "medium", "#00000096"),
      text("{speedUnit}", 0.5, r(unit_top / hs), r(66 * EM / hs), "medium", "#FFFFFFC8"),
    ],
  }


# BluePilot 7.1's lead source symbols (bluepilot/assets/images/img_radar.png and img_vision.png in
# BluePilotDev/bluepilot): the BluePilot authors' artwork, used under BluePilot's repository licences (its LICENSE,
# comma's MIT, and its LICENSE.md, sunnypilot's Custom MIT; neither says which covers the images). LICENSE.md asks that
# redistribution keep its notice and "This software is licensed under a custom license requiring permission for use.",
# and that a project using it visibly say "This project uses software from Haibin Wen and SUNNYPILOT LLC and is licensed
# under a custom license requiring permission for use." The README credits them; the pack isn't published with them
# until BluePilot's authors have given permission. They're kept in overlay.json (the SDK holds text alone) as BluePilot
# draws them: loaded at 128 px (gui_app.texture's rl.image_resize) and the radar one turned 90 degrees clockwise
# (draw_texture_pro's rotation). `--radar PNG` and `--vision PNG` take BluePilot's own files (with Pillow); otherwise
# the ones overlay.json already has.
SYMBOL_SIDE = 128


def images() -> dict:
  out = {}
  for name in ("radar", "vision"):
    flag = f"--{name}"
    if flag not in sys.argv:
      out[name] = json.loads((HERE / "overlay.json").read_text())["images"][name]
      continue
    # Pillow only for this: the build otherwise needs nothing beyond Python.
    Image = importlib.import_module("PIL.Image")
    picture = Image.open(sys.argv[sys.argv.index(flag) + 1]).convert("RGBA")
    picture = picture.resize((SYMBOL_SIDE, SYMBOL_SIDE), Image.Resampling.BICUBIC)
    if name == "radar":
      picture = picture.transpose(Image.Transpose.ROTATE_270)
    data = io.BytesIO()
    picture.save(data, "PNG", optimize=True)
    out[name] = "data:image/png;base64," + base64.b64encode(data.getvalue()).decode()
  return out


def overlay() -> dict:
  return {
    "format": 1,
    "level": 3,
    "id": "bluepilot",
    "hide": hide(),
    "inset": INSET,
    "style": style(),
    "images": images(),
    "layers": [
      *road(),
      # In the model pass, under the ball strip, the edges and the HUD.
      leads(),
      under_hud(),
      # The rest after the HUD, in BluePilot's order: the comma 3X's speed and letter, then its gauges; the comma four's
      # letter, its bar or ring, then over its border its edges, its complication and its ball.
      speed(),
      wheel(),
      gauges(),
      bar_and_ring(),
      screen_four(),
    ],
  }


if __name__ == "__main__":
  (HERE / "overlay.json").write_text(json.dumps(overlay(), indent=1, ensure_ascii=False) + "\n")
