#!/usr/bin/env python3
"""
Checks an overlay pack on this machine before it goes on a comma or a phone (docs/extensions.md), and makes the
one-file bundle (.cvpack) the app installs and my.commaview.com takes.

  tools/check-pack.py PACK_DIR|PACK.cvpack [--attr name=value ...] [--module dotted.name ...]
                                 [--service name=JSON ...] [--frames N] [--expect STATE] [--bundle OUT.cvpack]
                                 [--publish-check]

overlay.json first, as the app reads it (CommaView's docs/overlay-packs.md): every layer one the app draws (pathFill,
pathChevrons, pathLine, ribbon, badge, text, rect, circle, line, polygon, arc, path, edgeGlow, image, group,
backdrop), every field in range, every expression and text template one the app can read, every outline's SVG path
data, every picture a PNG it can draw, every font of the pack's own a TrueType font it can draw (its structure checked
table by table, as every reader checks it, with the standard library alone), every group's pin one it can place, a
design's name, and no field a layer doesn't take. A pack is level 3 or 4 ("level": 4, CommaView's
docs/overlay-packs.md, Levels): one of a lower level, or without one (level 1), is refused for that alone, as the app and
the catalog refuse it, and level 4's additions (Inter's other weights, the pack's own fonts) are refused at level 3.
overlay.json is at most 192 KiB besides its fonts, and one over 416 KiB isn't read. The app refuses a pack with any of
that wrong, whole; here you hear of every problem at once. Warnings (a name the app doesn't know, a date pattern
letter that prints as is) don't fail the check.

Then the runtime half: it loads the pack through the overlay pack host (commaview_pack_host.py), the very code the
comma runs packs with, the way the comma's UI would, against a stand-in UI state: engaged, 10 m/s, a radar lead 32.5 m
ahead, with the attributes you set (--attr rainbow_path=true), the services' messages you give (--service
carrotMan='{"nRoadLimitSpeed": 60}') and the fork modules you say the UI has loaded (--module ..., empty). It runs N
frames and prints the pack's state, its last payload and the time each frame took, and exits 1 if the pack wasn't
--expect's state (active: running and sending something). The host's limit for one frame is judged on the frame's CPU
time, as other programs on this machine can stall a frame (a frame over it in wall time alone is a warning: the comma
would turn the pack off); its budget over frames on wall time, as on the comma. It can't stand in for the fork's own code: a pack that calls
the fork's functions is only really tested on a comma (or against the fork's checkout, with PYTHONPATH pointing there
and --module naming what to import).

A standalone pack (overlay.json "standalone": true, a manifest without "runtime") is the app's alone: nothing runs
on the comma, so only its manifest and overlay are checked, and its bundle has no "export".

A pack may carry a preview, preview.png in its folder: one still of Live View with it drawn, which the store shows
(the store's "Preview image" rules, docs/extensions.md, The preview). It's checked by the catalog's rules, with its
messages: a PNG, 8-bit RGB or RGBA, one frame (no APNG), 16:9, 320 x 180 to 1280 x 720, at most 256 KiB, and one that
decodes. In a bundle it's the root member "preview": "data:image/png;base64,...". It may also carry a preview for each
design the app draws packs on, the overlay's screen ids comma3x, comma4 and commaview: preview-<design>.png beside
preview.png (preview-comma4.png), each by the same rules, its problems naming its file ("preview-comma4.png is 4:3
..."). In a bundle they're the root member "previews": {"comma3x": "data:image/png;base64,...", "comma4": "..."},
written in that order, each one's problems said for its design as the catalog says them ("preview for comma4:
preview.png is 4:3 ..."); a key that's no design, or a "previews" that's no object, is refused, and so is a
preview-<name>.png whose name is no design. preview.png stays the default, for any design without its own; the app's install and the comma
never read either.

manifest.forks, the forks a pack is for, is optional; when it's there it's held to the catalog's rule (at most 16
lowercase fork ids, none twice). An official pack, one of CommaView's own in examples/ with the author
"CommaView" exactly, must name at least one, each a fork CommaView lists. Any pack whose
author is "CommaView" exactly, a folder anywhere or a .cvpack, is held to those rules, so a folder and its bundle are
judged alike.

A .cvpack is checked against the bundle's rules (the same the comma's control API holds it to, and its preview the
catalog's) and then like a folder. --bundle writes the pack as a .cvpack once every check passes, the folder's
previews in it when there are any, and prints its SHA-256: the digest the app sends with it. Unpacked (a .cvpack
checked), they're written back out as the folder's files. A bundle over 512 KiB with its previews is refused saying
whether smaller previews, or none, would bring it under, and which to make smaller: the largest first, as the catalog
says it. With --publish-check, --bundle or a .cvpack input, the runtime sees only the files the comma installs
from the bundle. --publish-check also prints a submission checklist without uploading anything.
"""

from __future__ import annotations

import argparse
import base64
import contextlib
import contextvars
import binascii
import hashlib
import importlib
import importlib.util
import io
import itertools
import json
import math
import re
import shutil
import struct
import sys
import tempfile
import time
import types
import zlib
from functools import cache
from pathlib import Path
from typing import Any, NamedTuple

REPO_ROOT = Path(__file__).resolve().parents[1]
# The overlay pack host: the comma runs packs with this module (its exporter carries it word for word).
PACK_HOST = REPO_ROOT / "tools" / "commaview_pack_host.py"

# The bundle's rules (the comma's control API's, and my.commaview.com's).
MAX_BUNDLE_BYTES = 512 * 1024
MAX_EXPORT_BYTES = 256 * 1024
MAX_MANIFEST_BYTES = 16 * 1024
# The comma's JSON reader (its control API's): containers nested at most this deep.
COMMA_MAX_JSON_DEPTH = 64
ID_RE = re.compile(r"[a-z0-9][a-z0-9-]{0,31}")
VERSION_RE = re.compile(r"[0-9A-Za-z.+-]{1,32}")
# manifest.forks, the forks a pack is for (my.commaview.com's catalog rule): at most 16 lowercase fork ids, none twice.
FORK_ID_RE = re.compile(r"[a-z0-9-]{1,40}")
MAX_FORKS = 16
# An official pack: one of CommaView's own, in examples/ with exactly this author. Only CommaView publishes it,
# and the catalog offers it to commas on its forks.
OFFICIAL_AUTHOR = "CommaView"
# The forks CommaView lists, by their flavor: CommaView writes its table of them into LISTED_FORKS with each
# sync of the SDK.
LISTED_FORKS = REPO_ROOT / "tools" / "listed-forks.json"
TRANSFORMER: Path | None = None


def _no_duplicates(pairs):
  result = {}
  for key, value in pairs:
    if key in result:
      raise ValueError(f"{key!r} appears twice in one object")
    result[key] = value
  return result


def _strict_json(data: bytes):
  # As the comma reads it: UTF-8, no member twice, no NaN or Infinity.
  def constant(name):
    raise ValueError(f"{name} isn't JSON")

  try:
    return json.loads(data.decode("utf-8"), object_pairs_hook=_no_duplicates, parse_constant=constant)
  except RecursionError:
    raise ValueError("is nested too deeply to read") from None


def _is_one(value) -> bool:
  # An integer 1, as the app reads cvpack, sdk and format: it doesn't take 1.0.
  return type(value) is int and value == 1


# ---- overlay.json, as the app reads it (its overlay pack reader; docs/overlay-packs.md): the road layers (the
# path's, and ribbons), badges and text with live values, shapes (outlines from SVG path data, glows), edge glows,
# pictures, groups and road pins, standalone packs and packs that are designs of their own. The app's conformance
# cases, which CommaView runs against this checker, keep the two alike.

OVERLAY_FORMAT = 1
# The overlay levels check-pack reads, the app's OverlayPack.MIN_LEVEL and OverlayPack.LEVEL (docs/overlay-packs.md,
# Levels): the least and the most. A pack says its level ("level"; without one it was level 1); one below the least is
# refused (level_refused), as the app and the catalog refuse it, and one above the most until check-pack reads it.
# Levels 1 and 2 are read no more: every field, function, name, value and part before level 4 is level 3's. What level 4
# added (Inter's other weights, a pack's own fonts) is
# refused in a level-3 pack, each saying to give the pack "level": 4.
OVERLAY_MIN_LEVEL = 3
OVERLAY_LEVEL = 4


def level_refused(level: int) -> str:
  """What a pack below OVERLAY_MIN_LEVEL is told: the app's OverlayPack.olderLevel and the catalog's LEVEL_REFUSED."""
  return (
    f"level {level}: CommaView reads packs of level {OVERLAY_MIN_LEVEL} and {OVERLAY_LEVEL}; "
    f'give the pack "level": {OVERLAY_LEVEL}'
  )


# What a pack whose level isn't a whole number is told (the app's OverlayPack.LEVEL_NOT_WHOLE).
LEVEL_NOT_WHOLE = f'level must be a whole number: give the pack "level": {OVERLAY_LEVEL}'
# overlay.json's UTF-8 besides its fonts (the file's bytes less each `fonts` value's characters), checked once it parses;
# a file over OVERLAY_MAX_FILE_BYTES isn't parsed at all.
OVERLAY_MAX_BYTES = 192 * 1024
OVERLAY_MAX_FILE_BYTES = 416 * 1024
# A pack's own fonts (level 4's `fonts`): how many, each one's TrueType bytes, theirs together, and their glyphs.
FONTS_MAX = 4
FONT_MAX_BYTES = 96 * 1024
FONTS_MAX_BYTES = 160 * 1024
FONT_PREFIX = "data:font/ttf;base64,"
FONT_MAX_GLYPHS = 4096
# The tables a pack's font must have, and the only ones the app reads of it (PackFonts.sanitize).
FONT_TABLES = ("cmap", "glyf", "head", "hhea", "hmtx", "loca", "maxp", "name", "OS/2", "post")
# Layers at the top, and in each group.
OVERLAY_MAX_LAYERS = 24
# Layers in all, groups' included; groups inside groups.
OVERLAY_MAX_NODES = 128
OVERLAY_MAX_DEPTH = 4
POLYGON_MAX_POINTS = 64
# overlay.json's pictures: how many, their PNG bytes together, and their pixels a side.
IMAGES_MAX = 8
IMAGES_MAX_BYTES = 96 * 1024
IMAGE_MAX_SIDE = 1024
IMAGE_PREFIX = "data:image/png;base64,"
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
BADGE_MAX_TEXT = 48
# hide's entries, a gradient's stops, a repeated group's copies, and what's drawn of a text along an arc.
HIDE_MAX = 16
STOPS_MAX = 16
REPEAT_MAX = 64
ARC_MAX_TEXT = 32
# The design's parts: its HUD's, which a pack can hide and a group can sit on, and its road's, which a pack
# can hide too, as can "hud" (every HUD part). The app's alerts and connection notices are never among them.
HUD_PARTS = (
  "speed",
  "setSpeed",
  "speedLimit",
  "wheel",
  "driverMonitor",
  "confidenceBall",
  "torqueBar",
  "border",
  "turnSignals",
  "turnSignalLeft",
  "turnSignalRight",
)
ROAD_PARTS = ("path", "laneLines", "roadEdges", "leads")
# The comma 3X's top shade (a part to hide and to pin to) and the whole screen the design draws (a part to pin to, never
# hidden). A group can be pinned to PIN_PARTS (OverlayPack.PIN_PARTS).
HEADER = "header"
SCREEN = "screen"
PIN_PARTS = HUD_PARTS + (HEADER, SCREEN)
# A group's pins on the road (its point in the road view, which pin.x and pin.y read); a hud pin's is a part.
ROAD_PINS = ("path", "lead", "car")
HIDE_PARTS = ROAD_PARTS + HUD_PARTS + (HEADER, "hud")
# The design's parts a pack can style (overlay.json's style), and its entries at most.
STYLE_PARTS = ("wheel",)
STYLE_MAX = 4
STYLE_KEYS = ("part", "tint", "turn", "when")
INSET_SIDES = ("left", "right", "top", "bottom")
INSET = (0, 0.4)
# A pack that's a design of its own: its name, in characters.
DESIGN_MAX_NAME = 32
# A text with live values (PackTemplate): its source, its placeholders, and what's drawn of it once filled (longer
# is cut).
TEMPLATE_MAX_SOURCE = 512
TEMPLATE_MAX_PLACEHOLDERS = 16
TEMPLATE_MAX_DRAWN = 64
EXPRESSION_MAX_LENGTH = 512
EXPRESSION_MAX_TOKENS = 256
EXPRESSION_MAX_DEPTH = 32
# A path layer's SVG path data (PackPathData): its length, and its drawing commands (each repeat of an implicit one
# counted).
PATH_DATA_MAX_LENGTH = 2048
PATH_DATA_MAX_COMMANDS = 256
PATH_DATA_COMMANDS = "MmLlHhVvCcSsQqTtAaZz"
# What each command reads: n a number, f an arc's flag (0 or 1).
_PATH_DATA_ARGUMENTS = {"M": "nn", "L": "nn", "H": "n", "V": "n", "C": "nnnnnn", "S": "nnnn", "Q": "nnnn", "T": "nn"}
_PATH_DATA_ARGUMENTS.update({"A": "nnnffnn", "Z": ""})
_OPERATORS = ("&&", "||", "==", "!=", "<=", ">=", "<", ">", "!", "+", "-", "*", "/", "%", "(", ")", "?", ":", ",")
# What an expression can call, and how many arguments each takes (PackExpression's FUNCTIONS, then those that
# remember from frame to frame, its STATEFUL, then count: in its order).
FUNCTIONS = {
  "min": (2, 8),
  "max": (2, 8),
  "abs": (1, 1),
  "clamp": (3, 3),
  "floor": (1, 1),
  "ceil": (1, 1),
  "round": (1, 2),
  "sqrt": (1, 1),
  "sin": (1, 1),
  "cos": (1, 1),
  "rgba": (3, 4),
  "pick": (3, 33),
  "mix": (3, 3),
  "mixColor": (3, 3),
  "smoothstep": (3, 3),
  "ease": (1, 1),
  "easeIn": (1, 1),
  "easeInOut": (1, 1),
  "textWidth": (2, 5),
  "since": (1, 1),
  "previous": (1, 1),
  "hold": (2, 2),
  "smooth": (2, 2),
  "integrate": (1, 2),
  "toggle": (2, 3),
  "count": (1, 1),
}
# textWidth's weights and fonts (PackTextWidth's WEIGHTS and FONTS), the default first: one written as text is checked
# as the pack loads. textWidth isn't evaluated here (check-pack evaluates no expression), so the app's glyph tables
# aren't needed.
# The names the app gives an expression (OverlayPackFrames.scope); ext.<anything> is the pack's own block.
# Level 4: path.right.<metres>, how far right the model's path is a whole number of metres (0-250) ahead.
PATH_RIGHT = re.compile(r"path\.right\.(?:0|[1-9][0-9]?|1[0-9][0-9]|2[0-4][0-9]|250)")

KNOWN_NAMES = frozenset(
  {
    "engaged",
    "status",
    "car.vEgo",
    "car.aEgo",
    "car.standstill",
    "car.speedValid",
    "metric",
    "clock",
    "speed",
    "speedUnit",
    "lead.distance",
    "lead.speed",
    "lead.vRel",
    "lead.yRel",
    "lead.gap",
    "lead.present",
    "lead2.present",
    "lead2.distance",
    "lead2.speed",
    "lead2.vRel",
    "lead2.yRel",
    "lead2.gap",
    "setSpeed",
    "speedLimit",
    "speedLimitOver",
    "steer.torque",
    "experimental",
    "longControl",
    "laneChange",
    "prompt",
    "signStyle",
    "alert",
    "alert.text1",
    "alert.text2",
    "alert.severity",
    "alert.size",
    "blinker.left",
    "blinker.right",
    "blindspot.left",
    "blindspot.right",
    "dm.awareness",
    "dm.level",
    # Level 4's round (read at level 3 too, as names aren't checked as a pack loads): carState's gearShifter by name.
    "car.gear",
    # And the app's theme in effect ('light' or 'dark'); path.right.<metres> is below (PATH_RIGHT).
    "theme",
    "dm.rhd",
    "lane.0.prob",
    "lane.1.prob",
    "lane.2.prob",
    "lane.3.prob",
    "edge.0.std",
    "edge.1.std",
    "path.length",
    "model.accel",
    "view.aspect",
    "reduceMotion",
    "design",
    # The design's measures, a repeated group's element (item.<field>, as ext.<field> is the block) and index, and
    # where a road-pinned group's point is.
    "screen",
    "device",
    "device.cpuTemp",
    "device.gpuTemp",
    "fork",
    "odometer",
    "car.steeringAngle",
    "dm.face",
    "dm.pitch",
    "dm.yaw",
    "hud.borderWidth",
    "item",
    "index",
    "pin.x",
    "pin.y",
    *(f"hud.{part}.{side}" for part in HUD_PARTS + (HEADER, SCREEN) for side in ("x", "y", "width", "height")),
  }
)
NUMBER_FORMATS = frozenset({"0", "0.0", "0.00", "int"})
TEXT_FORMATS = frozenset({"upper", "lower"})
DATE_LETTERS = frozenset({"yyyy", "yy", "MM", "M", "dd", "d", "HH", "H", "hh", "h", "mm", "m", "ss", "s", "a", "EEE"})
DATE_PATTERN_LETTERS = "yMdHhmsaE"
ANCHORS = frozenset({"topLeft", "topRight", "bottomLeft", "bottomRight", "top", "bottom", "center"})
FONTS = ("sans", "mono", "condensed", "inter")
# The weights sans and mono have (and every font at level 3), and Inter's at level 4, lightest first.
WEIGHTS = ("medium", "semibold", "bold")
INTER_WEIGHTS = ("thin", "extralight", "light", "regular", "medium", "semibold", "bold", "extrabold", "black")
# What a ribbon runs along, and its highest index there (none along the path).
RIBBON_ALONG = {"path": None, "laneLine": 3, "roadEdge": 1}
EDGE_SIDES = ("left", "right", "top", "bottom")
OVERLAY_FIELDS = (
  "format",
  "id",
  "level",
  "layers",
  "standalone",
  "images",
  "design",
  "hide",
  "inset",
  "style",
  "fonts",
)
# What came with level 4 at the top of overlay.json.
LEVEL_4_FIELDS = ("fonts",)


class _Pack(NamedTuple):
  """What reading a name of a font or a weight depends on: the pack's level and its own fonts' names."""

  level: int
  fonts: tuple[str, ...]


# The pack being read (overlay_problems sets it): an expression read outside one is read as in a level-4 pack without
# fonts of its own.
_NO_PACK = _Pack(OVERLAY_LEVEL, ())
_PACK: contextvars.ContextVar[_Pack] = contextvars.ContextVar("pack", default=_NO_PACK)


def _known_fonts() -> tuple[tuple[str, ...], str]:
  """The fonts a text (or textWidth) may name in the pack being read, and how they're listed in an error."""
  pack = _PACK.get()
  listed = ", ".join(FONTS)
  if pack.level < 4 or not pack.fonts:
    return FONTS, listed
  return FONTS + pack.fonts, f"{listed}, or the pack's fonts ({', '.join(pack.fonts)})"


def _known_weights() -> tuple[str, ...]:
  """The weights a text (or textWidth) may name in the pack being read: level 3's three, or Inter's nine."""
  return WEIGHTS if _PACK.get().level < 4 else INTER_WEIGHTS


# The layers that take a slot (where a top-level layer draws), its values, and a stroke's caps.
SLOT_TYPES = frozenset({"text", "rect", "circle", "line", "polygon", "path", "arc", "image", "edgeGlow", "group"})
SLOTS = ("underRoad", "overHud")
CAPS = ("round", "butt", "square")
PAINT_FIELDS = {"fill", "stroke", "strokeWidth"}
# Every layer the app draws (in the app's order) and its fields. Every layer but the path's may have an opacity, and
# every shape a glow.
LAYER_FIELDS = {
  "pathFill": {"gradient"},
  "pathChevrons": {"color", "acceleration"},
  "pathLine": {"distance", "halfWidthMeters", "thickness", "color", "glow"},
  "ribbon": {"along", "index", "from", "to", "start", "end", "color", "gradient", "fade", "dash", "opacity", "space"}
  | {"underPath", "outset"},
  "badge": {"text", "x", "y", "width", "height", "fill", "textColor", "opacity"},
  "text": {"text", "x", "y", "anchor", "size", "color", "outline", "background", "font", "opacity"}
  | {"weight", "tracking", "maxWidth", "wrap", "padding", "radius", "arc", "inside", "lineHeight"},
  "rect": {"x", "y", "width", "height", "radius", "opacity", "glow"} | PAINT_FIELDS,
  "circle": {"cx", "cy", "r", "opacity", "glow"} | PAINT_FIELDS,
  "line": {"x1", "y1", "x2", "y2", "stroke", "strokeWidth", "opacity", "glow", "cap"},
  "polygon": {"points", "opacity", "glow"} | PAINT_FIELDS,
  "arc": {"cx", "cy", "r", "start", "sweep", "opacity", "glow", "cap"} | PAINT_FIELDS,
  "path": {"d", "evenOdd", "opacity", "glow", "cap"} | PAINT_FIELDS,
  "edgeGlow": {"color", "reach", "sides", "opacity"},
  "image": {"image", "x", "y", "width", "height", "opacity", "tint"},
  "group": {"x", "y", "width", "height", "rotation", "anchor", "pin", "layers", "opacity", "aspect", "repeat"},
  "backdrop": {"fill", "opacity"},
}
for _kind in SLOT_TYPES:
  LAYER_FIELDS[_kind] = LAYER_FIELDS[_kind] | {"slot"}
# A shape's gradient in place of a colour: {"linear": [x1, y1, x2, y2] | "radial": [cx, cy, r], "stops": [...]}.
GRADIENT_KEYS = frozenset({"linear", "radial", "stops"})
GLOW_KEYS = ("color", "radius", "dx", "dy")
UNIT = (0, 1)
OPACITY = (0, 1)
# A group's box kept to this width over height.
ASPECT = (0.1, 10)
# The layers drawn on the path, which take their colours' alpha rather than an opacity; and those drawn on the road,
# which can't be inside a group.
PATH_TYPES = frozenset({"pathFill", "pathChevrons", "pathLine"})
ROAD_TYPES = PATH_TYPES | {"ribbon"}
# A shape's numbers (a number in range, or an expression in a string). Where things go: their box is 0-1, a little
# past it is allowed (a shape that runs off an edge).
POSITION = (-1, 2)
SIZE = (0, 2)
# Radii, stroke widths: fractions of the box's height.
LENGTH = (0, 1)
ANGLE = (-720, 720)
# Metres right of the path's (or a line's) centre: a path pin's offset, a ribbon's sides; and metres ahead.
OFFSET = (-10, 10)
AHEAD = (0, 250)
# A pinned group's nudge in fractions of the road view, and its size in metres.
PIN_NUDGE = (-1, 1)
PIN_METRES = (0.05, 50)
# A ribbon's dashes, on and off, in metres.
DASH = (0.1, 50)
# An edge glow's reach, of its box's shorter side; a shape's glow's radius and offsets, of its box's height.
REACH = (0.01, 0.5)
GLOW_RADIUS = (0, 0.5)
GLOW_OFFSET = (-0.5, 0.5)
# A text's letter spacing (ems), its widths (of its box's width: maxWidth, wrap's), its background's padding and
# corners (ems), and the lines it wraps to.
TRACKING = (-0.1, 0.5)
WRAP_WIDTH = (0.01, 2)
EMS = (0, 2)
WRAP_MAX_LINES = 6
# A text's arc, and what a text along one can't take.
ARC_KEYS = ("cx", "cy", "r", "at")
NOT_WITH_ARC = ("x", "y", "anchor", "wrap", "background", "padding", "radius")
# A car pin's point: metres ahead of the front axle, and to its right.
CAR_AHEAD = (-5, 250)
CAR_RIGHT = (-20, 20)
# A ribbon's outset (of the road view's height), and a text's lines' spacing (ems).
OUTSET = (0, 0.05)
# 3.0, not 3: its range's message is the app's ("from 0.8 to 3.0", as Kotlin prints 3f).
LINE_HEIGHT = (0.8, 3.0)


def _is_space(c: str) -> bool:
  # As the app's Char.isWhitespace(): Python's isspace() but for U+0085.
  return c.isspace() and c != "\x85"


def _blank(text: str) -> bool:
  return all(_is_space(c) for c in text)


def _trim(text: str) -> str:
  start, end = 0, len(text)
  while start < end and _is_space(text[start]):
    start += 1
  while end > start and _is_space(text[end - 1]):
    end -= 1
  return text[start:end]


def _utf16_length(text: str) -> int:
  # A text's length as the app's String.length counts it, in UTF-16 units: a character past U+FFFF is two.
  return len(text.encode("utf-16-le", "surrogatepass")) // 2


def _code_points(text: str) -> int:
  # Characters as a person counts them, as the app does (OverlayPack.codePoints): an emoji is one.
  # Python joins an escaped pair into one character already; a pair left apart counts once, an unpaired half once.
  return len(text) - sum(
    1 for a, b in zip(text, text[1:], strict=False) if "\ud800" <= a <= "\udbff" and "\udc00" <= b <= "\udfff"
  )


def _shown(value) -> str:
  # A value as an error shows it, as the app's do: text as it is, anything else as JSON.
  if isinstance(value, str):
    return value
  try:
    return json.dumps(value)
  except (ValueError, RecursionError):
    return "(a value too big to show)"


def _f32(value: float) -> float:
  # [value] as a Float holds it (the app reads every number into one), infinite past a Float's range.
  try:
    return struct.unpack("<f", struct.pack("<f", value))[0]
  except OverflowError:
    return math.copysign(math.inf, value)


def _float(value) -> float | None:
  """A JSON number as the app reads it, into a Float; None for anything else, and for one past a Float's range."""
  if type(value) not in (int, float):
    return None
  try:
    number = _f32(float(value))  # float(): an integer past a double's range (10**400) is no number
  except OverflowError:
    return None
  return number if math.isfinite(number) else None


def _in(number: float | None, bounds: tuple) -> bool:
  # Whether [number] (a _float) is in [bounds], their ends Floats as the app's are.
  return number is not None and _f32(bounds[0]) <= number <= _f32(bounds[1])


class ExpressionError(ValueError):
  pass


def _said(error: Exception) -> str:
  # A parse error's message after where it is, as the app's said(): a space before it, or none before one that starts
  # with ':' (textWidth's "layers[0].width: textWidth's font 'serif' isn't one of ...").
  message = str(error)
  return message if message.startswith(":") else f" {message}"


# What a part of an expression is, where it matters: a literal text (its content), or anything else.
_NOT_TEXT = object()


def _expression_tokens(source: str) -> list[str]:
  tokens: list[str] = []
  i = 0
  while i < len(source):
    c = source[i]
    if _is_space(c):
      i += 1
    elif c in "'\"":
      end = source.find(c, i + 1)
      if end < 0:
        raise ExpressionError("unclosed string")
      tokens.append("'" + source[i + 1 : end])
      i = end + 1
    elif c.isdecimal() or (c == "." and source[i + 1 : i + 2].isdecimal()):
      start = i
      while i < len(source) and (source[i].isdecimal() or source[i] == "."):
        i += 1
      tokens.append(source[start:i])
    elif c.isalpha() or c == "_":
      start = i
      while i < len(source) and (source[i].isalpha() or source[i].isdecimal() or source[i] in "_."):
        i += 1
      name = source[start:i]
      if name.endswith(".") or ".." in name:
        raise ExpressionError(f"bad name '{name}'")
      tokens.append(name)
    else:
      op = next((op for op in _OPERATORS if source.startswith(op, i)), None)
      if op is None:
        raise ExpressionError(f"unexpected '{c}'")
      tokens.append(op)
      i += len(op)
    if len(tokens) > EXPRESSION_MAX_TOKENS:
      raise ExpressionError(f"has more than {EXPRESSION_MAX_TOKENS} parts")
  return tokens


def expression_names(source: str) -> list[str]:
  """The names [source] reads, if the app can parse it as an expression (PackExpression's grammar: literals, names,
  ! - * / % + -, comparisons, && ||, cond ? a : b, parentheses and FUNCTIONS' calls); else raises ExpressionError."""
  if _blank(source):
    raise ExpressionError("is empty")
  if _utf16_length(source) > EXPRESSION_MAX_LENGTH:
    raise ExpressionError(f"is longer than {EXPRESSION_MAX_LENGTH} characters")
  tokens = _expression_tokens(source)
  names: list[str] = []
  at = 0
  depth = 0

  def peek():
    return tokens[at] if at < len(tokens) else None

  def take(*ops):
    nonlocal at
    if peek() in ops:
      at += 1
      return tokens[at - 1]
    return None

  # Each part returns what it is where that matters: a literal text's content (textWidth's weight and font are
  # checked when they're one), else _NOT_TEXT.
  def nested(fn):
    nonlocal depth
    depth += 1
    if depth > EXPRESSION_MAX_DEPTH:
      raise ExpressionError("nested too deeply")
    result = fn()
    depth -= 1
    return result

  def conditional():
    def body():
      result = or_()
      if not take("?"):
        return result
      conditional()
      if not take(":"):
        raise ExpressionError("'?' without its ':'")
      conditional()
      return _NOT_TEXT

    return nested(body)

  def or_():
    result = and_()
    while take("||"):
      and_()
      result = _NOT_TEXT
    return result

  def and_():
    result = comparison()
    while take("&&"):
      comparison()
      result = _NOT_TEXT
    return result

  def comparison():
    result = sum_()
    if take("==", "!=", "<", "<=", ">", ">="):
      sum_()
      result = _NOT_TEXT
    return result

  def sum_():
    result = product()
    while take("+", "-"):
      product()
      result = _NOT_TEXT
    return result

  def product():
    result = unary()
    while take("*", "/", "%"):
      unary()
      result = _NOT_TEXT
    return result

  def unary():
    def body():
      if take("!", "-"):
        unary()
        return _NOT_TEXT
      return primary()

    return nested(body)

  def primary():
    nonlocal at
    token = peek()
    if token is None:
      raise ExpressionError("ends too soon")
    at += 1
    if token == "(":
      result = conditional()
      if not take(")"):
        raise ExpressionError("missing ')'")
      return result
    if token.startswith("'"):
      return token[1:]
    if token in ("true", "false", "null"):
      pass
    elif token[0].isdecimal() or token[0] == ".":
      # The app reads a number's digits as ASCII alone.
      try:
        value = float(token) if token.isascii() else math.nan
      except ValueError:
        value = math.nan
      if not math.isfinite(value):
        raise ExpressionError(f"bad number '{token}'")
    elif (token[0].isalpha() or token[0] == "_") and peek() == "(":
      call(token)
    elif token[0].isalpha() or token[0] == "_":
      names.append(token)
    else:
      raise ExpressionError(f"unexpected '{token}'")
    return _NOT_TEXT

  def call(name):
    if name not in FUNCTIONS:
      raise ExpressionError(f"has no function '{name}' ({', '.join(FUNCTIONS)})")
    take("(")
    arguments = []
    if not take(")"):
      while True:
        arguments.append(conditional())
        if not take(","):
          break
      if not take(")"):
        raise ExpressionError(f"missing ')' after {name}'s arguments")
    count = len(arguments)
    low, high = FUNCTIONS[name]
    if not low <= count <= high:
      wanted = f"{low}" if low == high else f"{low}-{high}"
      raise ExpressionError(f"{name} takes {wanted} arguments, not {count}")
    if name == "textWidth":
      # A weight or a font given as text is checked as the pack loads: a typo would only ever measure null.
      # At level 4 any of Inter's weights (one a font hasn't measures null; a pack's font takes any), and a pack's
      # own font too.
      fonts, listed_fonts = _known_fonts()
      weights = _known_weights()
      for index, what, known, listed in ((2, "weight", weights, ", ".join(weights)), (3, "font", fonts, listed_fonts)):
        text = arguments[index] if index < count else _NOT_TEXT
        if isinstance(text, str) and text not in known:
          raise ExpressionError(f": textWidth's {what} '{text}' isn't one of {listed}")

  conditional()
  if at != len(tokens):
    raise ExpressionError(f"unexpected '{tokens[at]}'")
  return names


def _date_pattern_problems(pattern: str) -> tuple[list[str], list[str]]:
  """([errors], [warnings]) of a date:<pattern>, as the app reads it: runs of y M d H h m s a E are fields,
  '...' is literal text ('' a quote), any other letter is a mistake (quote it: 'T'), anything else prints as is."""
  errors: list[str] = []
  warnings: list[str] = []
  i = 0
  while i < len(pattern):
    c = pattern[i]
    if c == "'":
      end = pattern.find("'", i + 1)
      if end < 0:
        errors.append("date pattern has an unclosed quote")
        break
      i = end + 1
    elif c in DATE_PATTERN_LETTERS:
      j = i
      while j < len(pattern) and pattern[j] == c:
        j += 1
      if pattern[i:j] not in DATE_LETTERS:
        warnings.append(
          f"date pattern field '{pattern[i:j]}' isn't one of {' '.join(sorted(DATE_LETTERS))}: "
          "the app pads the value to its length"
        )
      i = j
    elif c.isalpha():
      errors.append(f"date pattern letter '{c}' isn't one of yyyy MM dd HH hh mm ss a EEE (quote literal text: 'T')")
      i += 1
    else:
      i += 1
  return errors, warnings


def template_problems(text: str) -> tuple[list[str], list[str], list[str], bool]:
  """([errors], [warnings], [names], whether it has a placeholder) of a badge's or text layer's text with {expr}
  and {expr|format} placeholders, read as the app's PackTemplate reads it."""
  errors: list[str] = []
  warnings: list[str] = []
  names: list[str] = []
  if _utf16_length(text) > TEMPLATE_MAX_SOURCE:
    return [f"is longer than {TEMPLATE_MAX_SOURCE} characters"], [], [], False
  placeholders = 0
  i = 0
  while i < len(text):
    c = text[i]
    if c in "{}" and text[i + 1 : i + 2] == c:
      i += 2
    elif c == "}":
      errors.append("has a '}' without its '{' (write '}}' for one)")
      break
    elif c == "{":
      end = text.find("}", i + 1)
      if end < 0:
        errors.append("has a '{' without its '}'")
        break
      placeholders += 1
      inside = text[i + 1 : end]
      # The format follows the placeholder's first '|' (so an expression in a placeholder can't use '||').
      source, bar, fmt = inside.partition("|")
      if "||" in inside:
        warnings.append(
          f"placeholder {{{inside}}}: the format starts at the first '|', so '||' can't be used in a "
          "placeholder (use the layer's when)"
        )
      try:
        names.extend(expression_names(source))
      except ExpressionError as e:
        errors.append(f"placeholder {{{inside}}}: the expression{_said(e)}")
      fmt = _trim(fmt)
      if bar and fmt.startswith("date:"):
        date_errors, date_warnings = _date_pattern_problems(fmt[5:])
        errors.extend(f"placeholder {{{inside}}}: {error}" for error in date_errors)
        warnings.extend(f"placeholder {{{inside}}}: {warning}" for warning in date_warnings)
      elif bar and fmt not in NUMBER_FORMATS | TEXT_FORMATS:
        errors.append(
          f"placeholder {{{inside}}}: format '{fmt}' isn't one of 0, 0.0, 0.00, int, upper, lower, date:<pattern>"
        )
      i = end + 1
    else:
      i += 1
  if placeholders > TEMPLATE_MAX_PLACEHOLDERS:
    errors.append(f"has more than {TEMPLATE_MAX_PLACEHOLDERS} values")
  return errors, warnings, names, placeholders > 0


class PathDataError(ValueError):
  pass


def path_data_problem(data: str) -> str | None:
  """What's wrong with a path layer's `d` as the app's PackPathData reads it, None when nothing is: SVG path data
  that starts with a move, its commands M L H V C S Q T A Z (upper case absolute, lower case relative), numbers as SVG
  writes them ("-.5", "1e-3"), an arc's flags 0 or 1, at most PATH_DATA_MAX_LENGTH characters and
  PATH_DATA_MAX_COMMANDS commands."""
  try:
    _read_path_data(data)
  except PathDataError as e:
    return str(e)
  return None


def _read_path_data(data: str) -> None:
  if _blank(data):
    raise PathDataError("is empty")
  if _utf16_length(data) > PATH_DATA_MAX_LENGTH:
    raise PathDataError(f"is longer than {PATH_DATA_MAX_LENGTH} characters")
  at = 0

  def where(index: int) -> int:
    # Where the app says it is: from 1, in UTF-16 units.
    return _utf16_length(data[:index]) + 1

  def skip_separators() -> None:
    nonlocal at
    while at < len(data) and (_is_space(data[at]) or data[at] == ","):
      at += 1

  def digits() -> int:
    nonlocal at
    start = at
    while at < len(data) and data[at].isdecimal():
      at += 1
    return at - start

  def number() -> None:
    nonlocal at
    skip_separators()
    start = at
    if at < len(data) and data[at] in "+-":
      at += 1
    count = digits()
    if at < len(data) and data[at] == ".":
      at += 1
      count += digits()
    if count > 0 and at < len(data) and data[at] in "eE":
      mark = at
      at += 1
      if at < len(data) and data[at] in "+-":
        at += 1
      if digits() == 0:
        at = mark
    if count == 0:
      found = f"'{data[start]}' at {where(start)}" if start < len(data) else "the end"
      raise PathDataError(f"has {found} where a number was wanted")
    # Read into a Float, its digits ASCII alone.
    text = data[start:at]
    if not text.isascii() or not math.isfinite(_f32(float(text))):
      raise PathDataError(f"has a number out of range at {where(start)}")

  def flag() -> None:
    nonlocal at
    skip_separators()
    if at >= len(data):
      raise PathDataError("ends where an arc's flag (0 or 1) was wanted")
    if data[at] not in "01":
      raise PathDataError(f"has '{data[at]}' at {where(at)} where an arc's flag (0 or 1) was wanted")
    at += 1

  skip_separators()
  if at < len(data) and data[at] not in "Mm":
    raise PathDataError("must start with M or m")
  command = " "
  commands = 0
  while True:
    skip_separators()
    if at >= len(data):
      break
    c = data[at]
    if c.isalpha():
      if c not in PATH_DATA_COMMANDS:
        raise PathDataError(f"has no command '{c}' at {where(at)} ({' '.join(PATH_DATA_COMMANDS)})")
      command = c
      at += 1
    elif command in " Zz":
      raise PathDataError(f"has '{c}' at {where(at)} where a command was wanted")
    commands += 1
    if commands > PATH_DATA_MAX_COMMANDS:
      raise PathDataError(f"has more than {PATH_DATA_MAX_COMMANDS} commands")
    for kind in _PATH_DATA_ARGUMENTS[command.upper()]:
      if kind == "n":
        number()
      else:
        flag()
    # A move's further pairs are lines.
    command = {"M": "L", "m": "l"}.get(command, command)


def _color_ok(value) -> bool:
  return isinstance(value, str) and re.fullmatch(r"#([0-9A-Fa-f]{6}|[0-9A-Fa-f]{8})", value) is not None


def png_data_url_size(url):
  """(width, height, PNG bytes) of a "data:image/png;base64,..." URL, as the app's PackImage reads it: strict
  base64 (padded, nothing but its alphabet), a PNG's signature and its IHDR first, at most 1024 px a side. Else
  None."""
  if not isinstance(url, str) or not url.startswith(IMAGE_PREFIX):
    return None
  text = url[len(IMAGE_PREFIX) :]
  try:
    png = base64.b64decode(text, validate=True)
  except (binascii.Error, ValueError):
    return None
  # Kotlin's decoder wants the padding and zero pad bits: only base64 that encodes back the same.
  if base64.b64encode(png).decode("ascii") != text:
    return None
  if len(png) < 24 or png[:8] != PNG_SIGNATURE or png[12:16] != b"IHDR":
    return None
  width, height = struct.unpack(">ii", png[16:24])
  if not (1 <= width <= IMAGE_MAX_SIDE and 1 <= height <= IMAGE_MAX_SIDE):
    return None
  return width, height, len(png)


def _image_problems(overlay: dict, errors: list) -> set:
  """The names of overlay.json's pictures (its `images`), problems added to [errors]."""
  if "images" not in overlay:
    return set()
  images = overlay["images"]
  if not isinstance(images, dict):
    errors.append("images must be an object of names to PNG data URLs")
    return set()
  if len(images) > IMAGES_MAX:
    errors.append(f"at most {IMAGES_MAX} images")
  total = 0
  names = set()
  for name, url in list(images.items())[:IMAGES_MAX]:
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,32}", name):
      errors.append(f"images.{name}: a name is 1-32 of a-z, A-Z, 0-9, - and _")
    size = png_data_url_size(url)
    if size is None:
      errors.append(f'images.{name} must be a PNG of at most {IMAGE_MAX_SIDE} px a side, as "{IMAGE_PREFIX}..."')
      continue
    total += size[2]
    names.add(name)
  if total > IMAGES_MAX_BYTES:
    errors.append(f"images are over {IMAGES_MAX_BYTES // 1024} KiB of PNG together")
  return names


class _FontError(ValueError):
  """What's wrong with a pack's font, said after its place (fonts.<name>)."""


def truetype_problem(font: bytes) -> str | None:
  """What's wrong with a pack's font as every reader checks it (CommaView's PackFonts: the same 11 steps, in order),
  None when nothing is: TrueType
  outlines, a table directory inside the file, the tables the app reads, every glyph within its bounds, a Unicode cmap,
  a licence that allows embedding and says what it is. Checksums aren't checked."""
  try:
    _check_truetype(font)
  except _FontError as e:
    return str(e)
  return None


def _u16(data: bytes, at: int) -> int:
  return struct.unpack_from(">H", data, at)[0]


def _i16(data: bytes, at: int) -> int:
  return struct.unpack_from(">h", data, at)[0]


def _u32(data: bytes, at: int) -> int:
  return struct.unpack_from(">I", data, at)[0]


def _broken(tag: str, why: str) -> _FontError:
  return _FontError(f"has a broken '{tag}' table ({why})")


def _check_truetype(font: bytes) -> None:
  # 1. TrueType outlines: not CFF ('OTTO'), a collection ('ttcf') or WOFF.
  if len(font) < 12 or font[:4] not in (b"\x00\x01\x00\x00", b"true"):
    raise _FontError("isn't a TrueType font (CFF outlines, collections and WOFF aren't taken)")
  # 2. The table directory: 1-64 records inside the file, no tag twice.
  count = _u16(font, 4)
  if not 1 <= count <= 64:
    raise _FontError(f"has {count} tables (1-64)")
  if 12 + 16 * count > len(font):
    raise _FontError("is cut short (its table directory)")
  tables: dict[str, bytes] = {}
  for index in range(count):
    record = 12 + 16 * index
    tag = font[record : record + 4].decode("latin-1")
    offset, length = _u32(font, record + 8), _u32(font, record + 12)
    if offset + length > len(font):
      raise _FontError(f"is cut short (its '{tag}' table)")
    if tag in tables:
      raise _FontError(f"has its '{tag}' table twice")
    tables[tag] = font[offset : offset + length]
  # 3. The tables the app reads.
  for tag in FONT_TABLES:
    if tag not in tables:
      raise _FontError(f"lacks its '{tag}' table")
  # 4. head.
  head = tables["head"]
  if len(head) < 54:
    raise _broken("head", "under 54 bytes")
  if _u32(head, 12) != 0x5F0F3CF5:
    raise _broken("head", "its magic number")
  if not 16 <= _u16(head, 18) <= 16384:
    raise _broken("head", f"unitsPerEm {_u16(head, 18)}, not 16-16384")
  long_loca = _i16(head, 50)
  if long_loca not in (0, 1):
    raise _broken("head", f"indexToLocFormat {long_loca}, not 0 or 1")
  # 5. maxp.
  maxp = tables["maxp"]
  if len(maxp) < 6:
    raise _broken("maxp", "under 6 bytes")
  glyphs = _u16(maxp, 4)
  if not 1 <= glyphs <= FONT_MAX_GLYPHS:
    raise _FontError(f"has {glyphs} glyphs (at most {FONT_MAX_GLYPHS})" if glyphs else "has no glyphs")
  # 6. hhea and hmtx.
  hhea = tables["hhea"]
  if len(hhea) < 36:
    raise _broken("hhea", "under 36 bytes")
  metrics = _u16(hhea, 34)
  if not 1 <= metrics <= glyphs:
    raise _broken("hhea", f"numberOfHMetrics {metrics}, not 1-{glyphs}")
  if len(tables["hmtx"]) < 4 * metrics + 2 * (glyphs - metrics):
    raise _broken("hmtx", "too short for its glyphs")
  # 7. loca: numGlyphs + 1 offsets, never decreasing, the last within glyf.
  loca, glyf = tables["loca"], tables["glyf"]
  if len(loca) < (glyphs + 1) * (4 if long_loca else 2):
    raise _broken("loca", "too short for its glyphs")
  if long_loca:
    offsets = list(struct.unpack_from(f">{glyphs + 1}I", loca))
  else:
    offsets = [2 * offset for offset in struct.unpack_from(f">{glyphs + 1}H", loca)]
  if any(later < earlier for earlier, later in itertools.pairwise(offsets)):
    raise _broken("loca", "its offsets go back")
  if offsets[-1] > len(glyf):
    raise _broken("loca", "past the end of 'glyf'")
  # 8. Each glyph within its bounds.
  for index in range(glyphs):
    _check_glyph(glyf[offsets[index] : offsets[index + 1]], index, glyphs)
  # 9. A Unicode cmap, format 12 or 4.
  _check_cmap(tables["cmap"])
  # 10. OS/2: a licence that allows embedding.
  os2 = tables["OS/2"]
  if len(os2) < 10:
    raise _broken("OS/2", "under 10 bytes")
  if _u16(os2, 8) & 0x0002:
    raise _FontError("its licence doesn't allow embedding (OS/2 fsType)")
  # 11. name: a licence description (name ID 13) in the table.
  _check_licence(tables["name"])


def _check_glyph(glyph: bytes, index: int, glyphs: int) -> None:
  """Glyph [index]'s bytes (glyf from its loca offset to the next): empty, a simple glyph or a composite whose parts and
  instructions fit, each component a glyph of the font's [glyphs]."""
  if not glyph:
    return
  short = _FontError(f"glyph {index} is cut short")
  if len(glyph) < 10:
    raise short
  contours = _i16(glyph, 0)
  if contours < -1:
    raise _FontError(f"glyph {index} is broken ({contours} contours)")
  if contours >= 0:
    end = 10 + 2 * contours + 2
    if end > len(glyph) or end + _u16(glyph, end - 2) > len(glyph):
      raise short
    return
  at = 10
  components = 0
  more = True
  flags = 0
  while more:
    if components == 64:
      raise _FontError(f"glyph {index} has more than 64 components")
    if at + 4 > len(glyph):
      raise short
    flags, component = _u16(glyph, at), _u16(glyph, at + 2)
    if component >= glyphs:
      raise _FontError(f"glyph {index} is made of glyph {component}, which the font hasn't")
    at += 4 + (4 if flags & 0x0001 else 2)
    at += 2 if flags & 0x0008 else 4 if flags & 0x0040 else 8 if flags & 0x0080 else 0
    if at > len(glyph):
      raise short
    components += 1
    more = bool(flags & 0x0020)
  if flags & 0x0100:
    if at + 2 > len(glyph) or at + 2 + _u16(glyph, at) > len(glyph):
      raise short


def _check_cmap(cmap: bytes) -> None:
  """A Unicode cmap (platform 0, or 3 with encoding 1 or 10): the first record whose subtable is format 12, else the
  first of format 4, its subtable within the table."""
  if len(cmap) < 4 or 4 + 8 * _u16(cmap, 2) > len(cmap):
    raise _broken("cmap", "cut short")
  found: dict[int, int] = {}
  for index in range(_u16(cmap, 2)):
    record = 4 + 8 * index
    platform, encoding, offset = _u16(cmap, record), _u16(cmap, record + 2), _u32(cmap, record + 4)
    if not (platform == 0 or (platform == 3 and encoding in (1, 10))) or offset + 2 > len(cmap):
      continue
    found.setdefault(_u16(cmap, offset), offset)
  if 12 in found:
    offset = found[12]
    if offset + 16 > len(cmap):
      raise _broken("cmap", "its format 12 subtable is cut short")
    length, groups = _u32(cmap, offset + 4), _u32(cmap, offset + 12)
    if offset + length > len(cmap) or groups > 65536 or 16 + 12 * groups > length:
      raise _broken("cmap", "its format 12 subtable is cut short")
  elif 4 in found:
    offset = found[4]
    if offset + 8 > len(cmap):
      raise _broken("cmap", "its format 4 subtable is cut short")
    length, segments_x2 = _u16(cmap, offset + 2), _u16(cmap, offset + 6)
    if length < 16 or offset + length > len(cmap) or segments_x2 % 2 or not segments_x2:
      raise _broken("cmap", "its format 4 subtable is cut short")
    if 16 + 4 * segments_x2 > length:
      raise _broken("cmap", "its format 4 subtable is cut short")
  else:
    raise _FontError("has no Unicode cmap (format 4 or 12)")


def _check_licence(name: bytes) -> None:
  if len(name) < 6 or 6 + 12 * _u16(name, 2) > len(name):
    raise _broken("name", "cut short")
  strings = _u16(name, 4)
  for index in range(_u16(name, 2)):
    record = 6 + 12 * index
    name_id, length, offset = _u16(name, record + 6), _u16(name, record + 8), _u16(name, record + 10)
    if name_id == 13 and length > 0 and strings + offset + length <= len(name):
      return
  raise _FontError("doesn't say its licence (name ID 13)")


def font_data_url_bytes(url) -> bytes | None:
  """A "data:font/ttf;base64,..." URL's bytes, as the app reads it: strict base64 (padded, nothing but its alphabet,
  zero pad bits). Else None."""
  if not isinstance(url, str) or not url.startswith(FONT_PREFIX):
    return None
  text = url[len(FONT_PREFIX) :]
  try:
    font = base64.b64decode(text, validate=True)
  except (binascii.Error, ValueError):
    return None
  if base64.b64encode(font).decode("ascii") != text:
    return None
  return font


def _font_problems(overlay: dict, errors: list) -> tuple[str, ...]:
  """The names of overlay.json's own fonts (level 4's `fonts`), each well named, problems added to [errors]."""
  if "fonts" not in overlay:
    return ()
  fonts = overlay["fonts"]
  if not isinstance(fonts, dict) or not 1 <= len(fonts) <= FONTS_MAX:
    errors.append(f'fonts must be an object of 1-{FONTS_MAX} names to TrueType fonts as "{FONT_PREFIX}..."')
    if not isinstance(fonts, dict):
      return ()
  names = []
  total = 0
  for name, url in list(fonts.items())[:FONTS_MAX]:
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,32}", name):
      errors.append(f"fonts.{name}: a name is 1-32 of a-z, A-Z, 0-9, - and _")
    elif name in FONTS:
      errors.append(f"fonts.{name}: {', '.join(FONTS[:-1])} and {FONTS[-1]} are the app's own fonts")
    else:
      names.append(name)
    font = font_data_url_bytes(url)
    if font is None:
      errors.append(f'fonts.{name} must be a TrueType font as "{FONT_PREFIX}..."')
      continue
    total += len(font)
    if len(font) > FONT_MAX_BYTES:
      errors.append(f"fonts.{name} is over {FONT_MAX_BYTES // 1024} KiB")
      continue
    problem = truetype_problem(font)
    if problem is not None:
      # "fonts.display lacks its 'cmap' table", "fonts.display: glyph 12 is cut short".
      errors.append(f"fonts.{name}{': ' if problem.startswith(('its ', 'glyph ')) else ' '}{problem}")
  if total > FONTS_MAX_BYTES:
    errors.append(f"fonts are over {FONTS_MAX_BYTES // 1024} KiB together")
  return tuple(names)


def overlay_size_problem(size: int, overlay) -> str | None:
  """What's wrong with an overlay.json of [size] bytes (parsed: [overlay]) for its size, None when nothing is: at most
  OVERLAY_MAX_BYTES of UTF-8 besides its fonts (each `fonts` value's characters, all ASCII, taken off)."""
  fonts = overlay.get("fonts") if isinstance(overlay, dict) else None
  in_fonts = sum(len(url) for url in fonts.values() if isinstance(url, str)) if isinstance(fonts, dict) else 0
  if size - in_fonts > OVERLAY_MAX_BYTES:
    return f"over {OVERLAY_MAX_BYTES // 1024} KiB" + (" besides its fonts" if in_fonts else "")
  return None


class OverlayProblems(tuple):
  """overlay_problems' ([errors], [warnings], [names its expressions read]), and [layers_in_all]: the layers the reader
  counted toward OVERLAY_MAX_NODES (groups' included, a repeated group's as many times as it may draw, style's too)."""

  layers_in_all: int

  def __new__(cls, errors: list, warnings: list, names: list, layers_in_all: int = 0):
    problems = super().__new__(cls, (errors, warnings, names))
    problems.layers_in_all = layers_in_all
    return problems


def overlay_problems(overlay, manifest_id=None) -> OverlayProblems:
  """([errors], [warnings], [names its expressions read]) of an overlay.json (parsed), as the app reads it, with the
  layers it counted in all (OverlayProblems.layers_in_all)."""
  if not isinstance(overlay, dict):
    return OverlayProblems(["overlay.json isn't a JSON object"], [], [])
  errors: list[str] = []
  warnings: list[str] = []
  names = _Names()
  # Its level first, and one check-pack doesn't read is refused for that alone, as the app and the catalog refuse it:
  # below level 3 (without one, level 1), and a newer one because what its fields mean isn't this reader's to guess.
  level = overlay.get("level", 1)
  if type(level) is not int:
    return OverlayProblems([LEVEL_NOT_WHOLE], [], [])
  if level > OVERLAY_LEVEL:
    return OverlayProblems(
      [f"level {level}: this pack needs a newer reader (check-pack reads up to level {OVERLAY_LEVEL})"], [], []
    )
  if level < OVERLAY_MIN_LEVEL:
    return OverlayProblems([level_refused(level)], [], [])
  # Its own fonts (level 4) before its layers, which may name them.
  token = _PACK.set(_Pack(level, ()))
  try:
    return _read_overlay(overlay, manifest_id, level, errors, warnings, names)
  finally:
    _PACK.reset(token)


def _id_mismatch(manifest_id) -> str:
  message = "overlay.id must be manifest.id"
  if isinstance(manifest_id, str) and ID_RE.fullmatch(manifest_id):
    return f'{message}. Set the overlay "id" to "{manifest_id}" to match the manifest.'
  return message


def _read_overlay(overlay: dict, manifest_id, level: int, errors: list, warnings: list, names) -> OverlayProblems:
  """overlay_problems for an overlay of a [level] check-pack reads, with _PACK set for it."""
  if not (type(overlay.get("format")) is int and overlay.get("format") == OVERLAY_FORMAT):
    errors.append(f"format must be {OVERLAY_FORMAT}")
  ext_id = overlay.get("id")
  if not isinstance(ext_id, str) or not ID_RE.fullmatch(ext_id):
    errors.append("id must be 1-32 of a-z, 0-9 and -, not starting with -")
  elif manifest_id is not None and ext_id != manifest_id:
    errors.append(_id_mismatch(manifest_id))
  if "standalone" in overlay and not isinstance(overlay["standalone"], bool):
    errors.append("standalone must be true or false")
  fields = OVERLAY_FIELDS if level >= 4 else tuple(key for key in OVERLAY_FIELDS if key not in LEVEL_4_FIELDS)
  for key in overlay:
    if key in LEVEL_4_FIELDS and level < 4:
      errors.append(f'{key} isn\'t a field of overlay.json at level {level} (give the pack "level": 4)')
    elif key not in fields:
      errors.append(f"{_shown(key)} isn't a field of overlay.json ({', '.join(fields)})")
  layers = overlay.get("layers")
  if not isinstance(layers, list) or not layers:
    errors.append("layers must be a non-empty list")
    layers = []
  if len(layers) > OVERLAY_MAX_LAYERS:
    errors.append(f"at most {OVERLAY_MAX_LAYERS} layers")
  images = _image_problems(overlay, errors)
  if level >= 4:
    _PACK.set(_Pack(level, _font_problems(overlay, errors)))
  # Layers read so far, groups' included (a repeated group's counted as many times as it may draw), and backdrops.
  nodes = [0, 0]
  for index, layer in enumerate(layers[:OVERLAY_MAX_LAYERS]):
    _LayerReader(f"layers[{index}]", layer, errors, warnings, names, images, 0, nodes).read()
  if "hide" in overlay:
    _hide_problems(overlay["hide"], errors, names)
  if "inset" in overlay:
    _inset_problems(overlay["inset"], errors, names)
  if "style" in overlay:
    _style_problems(overlay["style"], errors, warnings, names, images, nodes)
  if nodes[0] > OVERLAY_MAX_NODES:
    errors.append(f"at most {OVERLAY_MAX_NODES} layers in all, groups' included (this has {nodes[0]})")
  if "design" in overlay:
    # A design of its own, offered under its name (docs/overlay-packs.md, A pack as a design).
    design = overlay["design"]
    name = design.get("name") if isinstance(design, dict) else None
    if (
      not isinstance(name, str)
      or _blank(name)
      or _code_points(name) > DESIGN_MAX_NAME
      or any(key != "name" for key in design)
    ):
      errors.append(f'design must be {{"name": "<1-{DESIGN_MAX_NAME} characters>"}}')
  return OverlayProblems(errors, warnings, names, nodes[0])


def _hide_problems(hide, errors: list, names: list) -> None:
  """overlay.json's hide: 1-16 entries, each a part's name (HIDE_PARTS) or {"part": ..., "when": ...}. Any
  other name ("alerts", "notices") is a mistake, told the names."""
  if not isinstance(hide, list) or not 1 <= len(hide) <= HIDE_MAX:
    errors.append(
      f'hide must be a list of 1-{HIDE_MAX} parts, each a part\'s name or {{"part": "<name>", "when": "<expression>"}}'
    )
  if not isinstance(hide, list):
    return

  def part(name, at: str) -> None:
    if not (isinstance(name, str) and name in HIDE_PARTS):
      errors.append(
        f"{at} '{name if isinstance(name, str) else ''}' isn't a part a pack can hide ({', '.join(HIDE_PARTS)})"
      )

  for index, entry in enumerate(hide[:HIDE_MAX]):
    at = f"hide[{index}]"
    if isinstance(entry, str):
      part(entry, at)
    elif isinstance(entry, dict):
      part(entry.get("part"), f"{at}.part")
      when = entry.get("when")
      if not isinstance(when, str):
        errors.append(f"{at}.when must be an expression in a string")
      else:
        try:
          names.extend(expression_names(when))
        except ExpressionError as e:
          errors.append(f"{at}.when{_said(e)}")
      if any(key not in ("part", "when") for key in entry):
        errors.append(f"{at} takes part and when")
    else:
      errors.append(f'{at} must be a part\'s name or {{"part": "<name>", "when": "<expression>"}}')


def _style_problems(style, errors: list, warnings: list, names, images: set, nodes: list) -> None:
  """overlay.json's style: 1-4 entries, each {"part": "wheel", "tint": ..., "turn": ..., "when": ...}, with a
  tint (a colour, or "=" and an expression), a turn (degrees clockwise, -720 to 720, a number or an expression) or both,
  and optionally when, as hide's."""
  if not isinstance(style, list) or not 1 <= len(style) <= STYLE_MAX or any(not isinstance(e, dict) for e in style):
    errors.append(
      f'style must be a list of 1-{STYLE_MAX} entries, each {{"part": "wheel", "tint": …, "turn": …, "when": …}}'
    )
  if not isinstance(style, list):
    return
  for index, entry in enumerate(style[:STYLE_MAX]):
    if not isinstance(entry, dict):
      continue
    at = f"style[{index}]"
    if any(key not in STYLE_KEYS for key in entry):
      errors.append(f"{at} takes {', '.join(STYLE_KEYS[:-1])} and {STYLE_KEYS[-1]}")
    part = entry.get("part")
    if not (isinstance(part, str) and part in STYLE_PARTS):
      # As the app names it: '' with no part, 'null' only for an explicit JSON null.
      given = _content(part) if "part" in entry else ""
      errors.append(f"{at}.part '{given}' isn't a part a pack can style ({', '.join(STYLE_PARTS)})")
    if "tint" not in entry and "turn" not in entry:
      errors.append(f"{at} needs a tint, a turn or both")
    reader = _LayerReader(at, entry, errors, warnings, names, images, 0, nodes)
    reader.color_value("tint")
    if "turn" in entry:
      reader.value("turn", ANGLE)
    reader.expression("when", required=False)


def _content(value) -> str:
  # A value as the app's JsonPrimitive.content shows it in an error: text as it is, a number, true, false or null as JSON
  # writes it, and nothing for an object or a list.
  if isinstance(value, str):
    return value
  if value is None:
    return "null"
  if isinstance(value, (dict, list)):
    return ""
  return _shown(value)


def _inset_problems(inset, errors: list, names: list) -> None:
  """overlay.json's inset: {"left", "right", "top", "bottom"}, each a number 0-0.4, never an expression, and
  optionally "when", an expression: the inset applies only while it's true."""
  if not isinstance(inset, dict):
    errors.append(
      f'inset must be {{"left": ..., "right": ..., "top": ..., "bottom": ..., "when": ...}}, each side 0-{INSET[1]}'
    )
    return
  if any(key not in INSET_SIDES and key != "when" for key in inset):
    errors.append("inset takes left, right, top, bottom and when")
  for side in INSET_SIDES:
    if side in inset and not _in(_float(inset[side]), INSET):
      errors.append(f"inset.{side} must be a number from {INSET[0]} to {INSET[1]}")
  if "when" in inset:
    when = inset["when"]
    if not isinstance(when, str):
      errors.append("inset.when must be an expression in a string")
    else:
      try:
        names.extend(expression_names(when))
      except ExpressionError as e:
        errors.append(f"inset.when{_said(e)}")


class _Names(list):
  """The names an overlay's expressions read, in order; [outside] those read outside a repeated group's copies, where
  `item` and `index` are always null, and [unpinned] those read outside a group on the road, where `pin.x` and
  `pin.y` are. A repeated group's own fields are read in its copies, its repeat.over isn't; a group on the road's own
  fields and its layers see its point, its when and its pin's own fields don't (PackSteps' outer and inner)."""

  def __init__(self):
    super().__init__()
    self.outside: list[str] = []
    self.unpinned: list[str] = []

  def add(self, found, outside: bool, unpinned: bool) -> None:
    found = list(found)
    super().extend(found)
    if outside:
      self.outside.extend(found)
    if unpinned:
      self.unpinned.extend(found)

  def extend(self, found) -> None:
    self.add(found, outside=True, unpinned=True)

  def copies(self) -> _ScopedNames:
    """Where a repeated group's copies add their names: to this list, not to its outside."""
    return _ScopedNames(self, outside=False, unpinned=True)

  def pinned(self) -> _ScopedNames:
    """Where a group on the road's own fields and its layers add their names: to this list, not to its unpinned."""
    return _ScopedNames(self, outside=True, unpinned=False)


class _ScopedNames:
  """Where names read in a repeated group's copies or on a group on the road go: to [names], and to its outside or
  unpinned only where they're read there."""

  def __init__(self, names: _Names, outside: bool, unpinned: bool):
    self.names, self.outside, self.unpinned = names, outside, unpinned

  def extend(self, found) -> None:
    self.names.add(found, self.outside, self.unpinned)

  def copies(self) -> _ScopedNames:
    return _ScopedNames(self.names, outside=False, unpinned=self.unpinned)

  def pinned(self) -> _ScopedNames:
    return _ScopedNames(self.names, outside=self.outside, unpinned=False)


class _LayerReader:
  """One layer of overlay.json read as the app's OverlayPackReader.LayerReader reads it, [depth] groups down; [nodes]
  is the layers read so far and the backdrops, [in_repeat] whether it's inside a repeated group."""

  def __init__(self, where, layer, errors, warnings, names, images, depth, nodes, in_repeat=False):
    self.where, self.layer, self.errors, self.warnings, self.names = where, layer, errors, warnings, names
    self.images, self.depth, self.nodes, self.in_repeat = images, depth, nodes, in_repeat

  def sub(self, where: str, obj: dict) -> _LayerReader:
    """A reader of a part of this layer (a pin, a glow) whose problems are this layer's."""
    return _LayerReader(where, obj, self.errors, self.warnings, self.names, self.images, self.depth, self.nodes)

  def read(self) -> None:
    where, layer, errors = self.where, self.layer, self.errors
    if not isinstance(layer, dict):
      errors.append(f"{where} isn't an object")
      return
    self.nodes[0] += 1
    # A repeated group's own fields, its when first, are read in each copy; its repeat.over isn't (_group).
    self.outer_names = self.names
    if layer.get("type") == "group" and "repeat" in layer and hasattr(self.names, "copies"):
      self.names = self.names.copies()
    self.expression("when", required=False)
    # A group on the road sees its point as pin.x and pin.y in its own fields and its layers', its when and its
    # pin's own fields aside (PackHudBuilder.node: the pin's point is found in its parent's scope).
    self.unpinned_names = self.names
    if (
      layer.get("type") == "group"
      and isinstance(layer.get("pin"), dict)
      and any(key in layer["pin"] for key in ROAD_PINS)
      and hasattr(self.names, "pinned")
    ):
      self.names = self.names.pinned()
    kind = layer.get("type")
    name = kind if isinstance(kind, str) else ""
    if self.depth > 0 and name in ROAD_TYPES:
      errors.append(f"{where}.type '{name}' draws on the road, so it can't be inside a group")
      return
    if self.depth > 0 and name == "backdrop":
      errors.append(f"{where}.type 'backdrop' fills the road view, so it can't be inside a group")
      return
    # Every layer but the path's may fade (an opacity on the path's is a field it doesn't take, below).
    if name not in PATH_TYPES and "opacity" in layer:
      self.value("opacity", OPACITY)
    if name not in LAYER_FIELDS:
      errors.append(f"{where}.type '{_shown(kind)}' isn't a layer the app draws ({', '.join(LAYER_FIELDS)})")
      return
    # Every field is one the layer takes: anything else is a mistake (a typo, another layer's).
    fields = LAYER_FIELDS[name] | {"type", "when"}
    for key in layer:
      if key not in fields:
        article = "an" if name[0].lower() in "aeiou" else "a"
        errors.append(f"{where}.{_shown(key)} isn't a field of {article} {name} ({', '.join(sorted(fields))})")
    # Where a top-level layer draws.
    self.slot = None
    if "slot" in layer and name in SLOT_TYPES:
      if self.depth > 0:
        errors.append(f"{where}.slot: only a top-level layer takes a slot")
      elif layer["slot"] in SLOTS:
        self.slot = layer["slot"]
      else:
        errors.append(f"{where}.slot '{_content(layer['slot'])}' isn't one of {', '.join(SLOTS)}")
    getattr(self, "_" + name)()

  # ---- the fields

  def expression(self, key, required) -> bool:
    if key not in self.layer and not required:
      return False
    value = self.layer.get(key)
    if not isinstance(value, str):
      self.errors.append(f"{self.where}.{key} must be an expression in a string")
      return False
    try:
      self.names.extend(expression_names(value))
    except ExpressionError as e:
      self.errors.append(f"{self.where}.{key}{_said(e)}")
      return False
    return True

  def number(self, key, bounds, default=None):
    """A field that's a number alone (the road layers', badges' and text's): one in [bounds]."""
    if key not in self.layer and default is not None:
      return default
    value = _float(self.layer.get(key))
    if not _in(value, bounds):
      self.errors.append(f"{self.where}.{key} must be a number from {bounds[0]} to {bounds[1]}")
      return default if default is not None else bounds[0]
    return value

  def value(self, key, bounds, default=None) -> None:
    """A shape's number: one in [bounds], or an expression in a string (its value kept to [bounds] as drawn); without
    a [default], it must be there."""
    if key not in self.layer and default is not None:
      return
    self._value(self.layer.get(key), key, bounds)

  def _value(self, element, key, bounds) -> None:
    if isinstance(element, str):
      try:
        self.names.extend(expression_names(element))
      except ExpressionError as e:
        self.errors.append(f"{self.where}.{key}{_said(e)}")
      return
    if not _in(_float(element), bounds):
      self.errors.append(
        f"{self.where}.{key} must be a number from {bounds[0]} to {bounds[1]}, or an expression in a string"
      )

  def numbers(self, key, count, bounds) -> bool:
    """Whether the field is a list of [count] numbers (each a number alone) in [bounds]."""
    value = self.layer.get(key)
    numbers = [_float(n) for n in value] if isinstance(value, list) else []
    return len(numbers) == count and all(_in(n, bounds) for n in numbers)

  def color_text(self, text) -> bool:
    """Whether a gradient stop's colour is one: "#RRGGBB[AA]", or "=" and an expression (whose error is added)."""
    if isinstance(text, str) and text.startswith("="):
      try:
        self.names.extend(expression_names(text[1:]))
        return True
      except ExpressionError as e:
        self.errors.append(f"{self.where}: '{text}'{_said(e)}")
        return False
    return _color_ok(text)

  def stops(self, key) -> None:
    """A road layer's gradient: 2-16 [position 0-1, colour] pairs in order, each colour "#RRGGBB[AA]" or "=" and an
    expression giving one."""
    self.read_stops(self.layer.get(key), key)

  def read_stops(self, stops, key: str) -> bool:
    """Whether a gradient's stops at [key] are right: 2-16 of them, each [position, colour], the positions 0-1 and in
    order. A position may be an expression in a string (put in order as drawn), and so may a colour ("=" and an
    expression). Each problem is added."""
    shaped = isinstance(stops, list) and 2 <= len(stops) <= STOPS_MAX
    gated = False
    last = -math.inf
    for index, stop in enumerate(stops if isinstance(stops, list) else []):
      pair = stop if isinstance(stop, list) else []
      position = pair[0] if pair else None
      color = pair[1] if len(pair) > 1 else None
      at = None
      position_ok = False
      if isinstance(position, str):
        position_ok = True
        try:
          self.names.extend(expression_names(position))
        except ExpressionError as e:
          gated = True
          self.errors.append(f"{self.where}.{key}[{index}]{_said(e)}")
      else:
        at = _float(position)
        position_ok = _in(at, UNIT)
      color_ok = False
      if isinstance(color, str) and color.startswith("="):
        color_ok = True
        if not self.color_text(color):
          # Its expression doesn't parse, and has said why: the stops' shape is right.
          gated = True
      else:
        color_ok = _color_ok(color)
      # Positions given as numbers are in order; one an expression gives is put in order as it's drawn.
      if position_ok and at is not None:
        if at < last:
          shaped = False
        else:
          last = at
      if len(pair) != 2 or not position_ok or not color_ok:
        shaped = False
    if not shaped:
      self.errors.append(
        f'{self.where}.{key} must be 2-{STOPS_MAX} [position 0-1 or an expression, "#RRGGBBAA" or "=expression"] '
        "pairs in order"
      )
    return shaped and not gated

  def paint_gradient(self, key, value: dict) -> bool:
    """A shape's gradient across its own bounds (PackGradient): linear or radial, 2-16 stops in order; their colours
    and positions, and its coordinates, may be expressions."""
    where = f"{self.where}.{key}"
    radial = "radial" in value
    ok = True
    if ("radial" in value) == ("linear" in value) or any(k not in GRADIENT_KEYS for k in value):
      self.errors.append(
        f'{where}: a gradient is {{"linear": [x1, y1, x2, y2], "stops": [...]}} or '
        '{"radial": [cx, cy, r], "stops": [...]}'
      )
      ok = False
    else:
      kind = "radial" if radial else "linear"
      geometry = value[kind]
      wanted = 3 if radial else 4
      items = geometry if isinstance(geometry, list) else []
      shaped = len(items) == wanted
      # A coordinate may be an expression in a string (its value kept to the range as drawn).
      for index, item in enumerate(items):
        bounds = SIZE if radial and index == 2 else POSITION
        if isinstance(item, str):
          try:
            self.names.extend(expression_names(item))
          except ExpressionError as e:
            ok = False
            self.errors.append(f"{where}.{kind}[{index}]{_said(e)}")
        elif not _in(_float(item), bounds):
          shaped = False
      if not shaped:
        self.errors.append(
          f"{where}.{kind} must be {wanted} numbers from {POSITION[0]} to {POSITION[1]}"
          + (f" (r from {SIZE[0]} to {SIZE[1]})" if radial else "")
          + ", or expressions in strings"
        )
        ok = False
    stops_ok = self.read_stops(value.get("stops"), f"{key}.stops")
    return ok and stops_ok

  def color_value(self, key, gradient=False) -> bool:
    """A colour: "#RRGGBB[AA]", or "=" and an expression giving one, or (where [gradient]) a gradient. False when
    it's missing or wrong."""
    if key not in self.layer:
      return False
    value = self.layer[key]
    if gradient and isinstance(value, dict):
      return self.paint_gradient(key, value)
    if isinstance(value, str) and value.startswith("="):
      try:
        self.names.extend(expression_names(value[1:]))
        return True
      except ExpressionError as e:
        self.errors.append(f"{self.where}.{key}{_said(e)}")
        return False
    if _color_ok(value):
      return True
    self.errors.append(
      f'{self.where}.{key} must be a colour, "#RRGGBB" or "#RRGGBBAA", or "=" and an expression giving one'
    )
    return False

  def required_color(self, key) -> None:
    """A colour that must be there: as color_value's (a colour or "=" and an expression)."""
    if key not in self.layer:
      self.errors.append(
        f'{self.where}.{key} must be a colour, "#RRGGBB" or "#RRGGBBAA", or "=" and an expression giving one'
      )
    else:
      self.color_value(key)

  def paint(self) -> None:
    self.color_value("fill", gradient=True)
    self.color_value("stroke", gradient=True)
    if "fill" not in self.layer and "stroke" not in self.layer:
      self.errors.append(f"{self.where} needs a fill, a stroke or both")
    self.value("strokeWidth", LENGTH, default=0.006)

  def glow(self) -> None:
    """A shape's glow: {"color": ..., "radius": 0-0.5, "dx": -0.5-0.5, "dy": -0.5-0.5}, a blurred copy under it."""
    if "glow" not in self.layer:
      return
    glow = self.layer["glow"]
    if not isinstance(glow, dict):
      self.errors.append(f'{self.where}.glow must be {{"color": ..., "radius": ...}}')
      return
    sub = self.sub(f"{self.where}.glow", glow)
    sub.required_color("color")
    sub.value("radius", GLOW_RADIUS)
    sub.value("dx", GLOW_OFFSET, default=0)
    sub.value("dy", GLOW_OFFSET, default=0)
    if any(key not in GLOW_KEYS for key in glow):
      self.errors.append(f"{self.where}.glow takes {', '.join(GLOW_KEYS[:-1])} and {GLOW_KEYS[-1]}")

  def flag(self, key) -> None:
    """A true-or-false field, false without one."""
    if key in self.layer and not isinstance(self.layer[key], bool):
      self.errors.append(f"{self.where}.{key} must be true or false")

  def cap(self) -> None:
    """A line's, arc's or path's stroke ends: round (the default), butt or square."""
    if "cap" in self.layer and self.layer["cap"] not in CAPS:
      self.errors.append(f"{self.where}.cap '{_content(self.layer['cap'])}' isn't one of {', '.join(CAPS)}")

  def anchor(self) -> None:
    if "anchor" in self.layer and (not isinstance(self.layer["anchor"], str) or self.layer["anchor"] not in ANCHORS):
      self.errors.append(f"{self.where}.anchor must be one of {', '.join(sorted(ANCHORS))}")

  def template(self, kind) -> bool | None:
    """Reads the layer's text; whether it has placeholders (None when it isn't text)."""
    text = self.layer.get("text")
    where = self.where
    if not isinstance(text, str) or not text:
      self.errors.append(f"{where}.text must be 1-{BADGE_MAX_TEXT} characters of text")
      return None
    found_errors, found_warnings, found_names, dynamic = template_problems(text)
    self.errors.extend(f"{where}.text {error}" for error in found_errors)
    self.warnings.extend(f"{where}.text: {warning}" for warning in found_warnings)
    self.names.extend(found_names)
    if not dynamic and _code_points(text) > BADGE_MAX_TEXT:
      self.errors.append(f"{where}.text must be 1-{BADGE_MAX_TEXT} characters")
    elif dynamic and kind == "badge" and _code_points(text) > BADGE_MAX_TEXT:
      self.warnings.append(
        f"{where}.text: a badge fits about {BADGE_MAX_TEXT} characters; the app draws at most "
        f"{TEMPLATE_MAX_DRAWN} filled"
      )
    return dynamic

  # ---- the layers

  def _pathFill(self) -> None:
    self.stops("gradient")

  def _pathChevrons(self) -> None:
    self.required_color("color")
    self.expression("acceleration", required=False)

  def _pathLine(self) -> None:
    self.expression("distance", required=True)
    self.number("halfWidthMeters", (0.05, 3), default=0.85)
    self.number("thickness", (0.001, 0.05), default=0.007)
    self.required_color("color")
    self.color_value("glow")

  def _ribbon(self) -> None:
    """A band along the model's path, a lane line or a road edge, drawn on the road."""
    layer, where, errors = self.layer, self.where, self.errors
    along = layer.get("along") if isinstance(layer.get("along"), str) else ""
    if along not in RIBBON_ALONG:
      errors.append(f"{where}.along '{along}' isn't one of {', '.join(RIBBON_ALONG)}")
      along = "path"
    if "index" in layer:
      most = RIBBON_ALONG[along]
      index = layer["index"]
      if most is None:
        errors.append(f"{where}.index is for a laneLine or roadEdge")
      elif type(index) is not int or not 0 <= index <= most:
        errors.append(f"{where}.index must be 0-{most}")
    has_color, has_gradient = "color" in layer, "gradient" in layer
    if has_color == has_gradient:
      errors.append(f"{where} needs a color or a gradient, not both")
    if "dash" in layer and not self.numbers("dash", 2, DASH):
      errors.append(f"{where}.dash must be [on, off] metres, each {DASH[0]} to {DASH[1]}")
    self.value("from", OFFSET, default=0)
    self.value("to", OFFSET, default=0)
    self.value("start", AHEAD, default=0)
    self.value("end", AHEAD, default=0)
    if has_color:
      self.required_color("color")
    elif has_gradient:
      self.stops("gradient")
    self.number("fade", UNIT, default=0)
    # What its gradient runs along: its length, or down the road view.
    if "space" in layer:
      space = layer["space"]
      if space not in ("length", "view"):
        errors.append(f"{where}.space '{space if isinstance(space, str) else ''}' isn't one of length, view")
      if not has_gradient:
        errors.append(f"{where}.space is for a ribbon's gradient")
    # Drawn before the path, and each side moved outward on screen (a fraction of the road view's height).
    self.flag("underPath")
    if "outset" in layer:
      self.value("outset", OUTSET)

  def _badge(self) -> None:
    self.template("badge")
    # In a group, placed as its shapes are (a little past its box); on the road view, inside it.
    bounds = POSITION if self.depth else UNIT
    x, y = self.number("x", bounds), self.number("y", bounds)
    # In a group a badge can fill its box; on the road view it's a label's size.
    width = self.number("width", (0.02, 1 if self.depth else 0.8))
    height = self.number("height", (0.02, 1 if self.depth else 0.15))
    self.required_color("fill")
    self.required_color("textColor")
    # As the app adds them, in Floats.
    if not self.depth and (_f32(x + width) > 1 or _f32(y + height) > 1):
      self.errors.append(f"{self.where} must fit inside the road view")

  def _text(self) -> None:
    layer, where, errors = self.layer, self.where, self.errors
    fonts, listed = _known_fonts()
    font = layer.get("font", "sans")
    if not isinstance(font, str) or font not in fonts:
      errors.append(f"{where}.font '{font if isinstance(font, str) else ''}' isn't one of {listed}")
      font = "sans"
    # Absent: the font's own (condensed's semibold, the others' medium). Given, one of the names ("" or a number isn't):
    # at level 3 medium, semibold or bold; at level 4 Inter's nine, sans and mono keeping the three. A pack's own font
    # is one face, with no weight.
    weight = layer.get("weight")
    level = _PACK.get().level
    if font not in FONTS:
      if "weight" in layer:
        errors.append(f"{where}.weight: a pack's own font has one weight; give each weight a name of its own in fonts")
      weight = None
    elif "weight" in layer and weight not in INTER_WEIGHTS:
      errors.append(f"{where}.weight '{_shown(weight)}' isn't one of {', '.join(_known_weights())}")
      weight = "medium"
    elif weight is not None and weight not in WEIGHTS:
      if level < 4:
        errors.append(f"{where}.weight '{weight}' needs \"level\": 4")
      elif font in ("sans", "mono"):
        errors.append(f"{where}.weight '{weight}' is inter's only (sans and mono take {', '.join(WEIGHTS)})")
    if font == "condensed" and weight not in (None, "semibold"):
      errors.append(f"{where}.weight: condensed is semibold only")
    if "wrap" in layer:
      wrap = layer["wrap"]
      width = _float(wrap.get("width")) if isinstance(wrap, dict) else None
      lines = wrap.get("lines") if isinstance(wrap, dict) else None
      if (
        not isinstance(wrap, dict)
        or any(key not in ("width", "lines") for key in wrap)
        or not _in(width, WRAP_WIDTH)
        or type(lines) is not int
        or not 1 <= lines <= WRAP_MAX_LINES
      ):
        errors.append(f'{where}.wrap must be {{"width": {WRAP_WIDTH[0]}-{WRAP_WIDTH[1]}, "lines": 1-{WRAP_MAX_LINES}}}')
    if "padding" in layer and not self.numbers("padding", 2, EMS):
      errors.append(f"{where}.padding must be [x, y] ems, each {EMS[0]} to {EMS[1]}")
    # Along a circle: in place of x, y and anchor, and without a box's wrap, background, padding or radius.
    on_arc = "arc" in layer
    if on_arc:
      arc = layer["arc"]
      if not isinstance(arc, dict):
        errors.append(f'{where}.arc must be {{"cx": ..., "cy": ..., "r": ..., "at": degrees}}')
      else:
        sub = self.sub(f"{where}.arc", arc)
        if any(key not in ARC_KEYS for key in arc):
          errors.append(f"{where}.arc takes cx, cy, r and at")
        sub.value("cx", POSITION)
        sub.value("cy", POSITION)
        sub.value("r", SIZE)
        sub.value("at", ANGLE, default=0)
      for key in NOT_WITH_ARC:
        if key in layer:
          errors.append(f"{where}.{key} can't be used with arc")
    self.flag("inside")
    if "inside" in layer and not on_arc:
      errors.append(f"{where}.inside is for text along an arc")
    dynamic = self.template("text")
    text = layer.get("text")
    if on_arc and dynamic is False:
      if _code_points(text) > ARC_MAX_TEXT:
        errors.append(f"{where}.text must be 1-{ARC_MAX_TEXT} characters along an arc")
    # A line feed starts a new line, which can't be set along an arc.
    if isinstance(text, str) and "\n" in text and on_arc:
      errors.append(f"{where}.text: a line break can't be set along an arc")
    bounds = POSITION if self.depth else UNIT
    if not on_arc:
      self.number("x", bounds)
      self.number("y", bounds)
      self.anchor()
    # Of its box's height: a group's box can be small.
    self.number("size", (0.015, 1 if self.depth else 0.12))
    self.required_color("color")
    self.color_value("outline")
    self.color_value("background")
    self.number("tracking", TRACKING, default=0)
    if "maxWidth" in layer:
      self.number("maxWidth", WRAP_WIDTH)
    self.number("radius", EMS, default=0)
    # Its lines' spacing in ems: for line breaks and wrap alike.
    self.number("lineHeight", LINE_HEIGHT, default=1.2)

  def _rect(self) -> None:
    for key, bounds in (("x", POSITION), ("y", POSITION), ("width", SIZE), ("height", SIZE)):
      self.value(key, bounds)
    self.value("radius", LENGTH, default=0)
    self.paint()
    self.glow()

  def _circle(self) -> None:
    self.value("cx", POSITION)
    self.value("cy", POSITION)
    self.value("r", SIZE)
    self.paint()
    self.glow()

  def _line(self) -> None:
    for key in ("x1", "y1", "x2", "y2"):
      self.value(key, POSITION)
    if not self.color_value("stroke", gradient=True) and "stroke" not in self.layer:
      self.errors.append(f"{self.where}.stroke must be a colour or a gradient")
    self.value("strokeWidth", LENGTH, default=0.006)
    self.glow()
    self.cap()

  def _polygon(self) -> None:
    points = self.layer.get("points")
    if not isinstance(points, list) or not 3 <= len(points) <= POLYGON_MAX_POINTS:
      self.errors.append(f"{self.where}.points must be 3-{POLYGON_MAX_POINTS} [x, y] pairs")
    else:
      for index, point in enumerate(points):
        if not isinstance(point, list) or len(point) != 2:
          self.errors.append(f"{self.where}.points[{index}] must be [x, y]")
          continue
        self._value(point[0], f"points[{index}][0]", POSITION)
        self._value(point[1], f"points[{index}][1]", POSITION)
    self.paint()
    self.glow()

  def _arc(self) -> None:
    self.value("cx", POSITION)
    self.value("cy", POSITION)
    self.value("r", SIZE)
    self.value("start", ANGLE, default=0)
    self.value("sweep", ANGLE)
    self.paint()
    self.glow()
    self.cap()

  def _path(self) -> None:
    """Any outline, from SVG path data in fractions of its box."""
    data = self.layer.get("d")
    if not isinstance(data, str):
      self.errors.append(f"{self.where}.d must be SVG path data in a string")
    elif (problem := path_data_problem(data)) is not None:
      self.errors.append(f"{self.where}.d {problem}")
    self.paint()
    self.flag("evenOdd")
    self.glow()
    self.cap()

  def _edgeGlow(self) -> None:
    """A glow inward from its box's sides."""
    self.required_color("color")
    self.value("reach", REACH)
    if "sides" not in self.layer:
      return
    sides = self.layer["sides"]
    if isinstance(sides, str) and sides in ("all", "sides", "ends"):
      return
    if (
      isinstance(sides, list) and sides and all(side in EDGE_SIDES for side in sides) and len(set(sides)) == len(sides)
    ):
      return
    self.errors.append(f'{self.where}.sides must be "all", "sides", "ends" or a list of {", ".join(EDGE_SIDES)}')

  def _image(self) -> None:
    name = self.layer.get("image")
    name = name if isinstance(name, str) else ""
    if name not in self.images:
      self.errors.append(f"{self.where}.image '{name}' isn't one of the pack's images")
    for key, bounds in (("x", POSITION), ("y", POSITION), ("width", SIZE), ("height", SIZE)):
      self.value(key, bounds)
    self.color_value("tint")

  def _group(self) -> None:
    where, layer, errors = self.where, self.layer, self.errors
    if self.depth >= OVERLAY_MAX_DEPTH:
      errors.append(f"{where}: groups go at most {OVERLAY_MAX_DEPTH} deep")
      return
    pinned = False
    on_part = False
    pin = layer.get("pin")
    # The pin's own fields are read in the group's parent's scope: no pin.x or pin.y there.
    outside_pin = self.sub(where, layer)
    outside_pin.names = self.unpinned_names
    if "pin" in layer:
      if not isinstance(pin, dict):
        errors.append(f"{where}.pin must be an object")
      elif "lead" in pin:
        pinned = True
        self.lead(pin)
      elif "path" in pin:
        sub = self.sub(f"{where}.pin", pin)
        sub.names = self.unpinned_names
        pinned = sub.expression("path", required=True)
        sub.value("offset", OFFSET, default=0)
        if any(key not in ("path", "offset", "size") for key in pin):
          errors.append(f"{where}.pin takes path, offset and size")
      # A point by the car, and a part of the design.
      elif "car" in pin:
        if any(key not in ("car", "size") for key in pin):
          errors.append(f"{where}.pin takes car and size")
        point = pin["car"]
        if not isinstance(point, list) or len(point) != 2:
          errors.append(
            f"{where}.pin.car must be [ahead, right] in metres, ahead {CAR_AHEAD[0]} to {CAR_AHEAD[1]} "
            f"and right {CAR_RIGHT[0]} to {CAR_RIGHT[1]}, numbers or expressions"
          )
        else:
          pinned = True
          outside_pin._value(point[0], "pin.car[0]", CAR_AHEAD)
          outside_pin._value(point[1], "pin.car[1]", CAR_RIGHT)
      elif "hud" in pin:
        if any(key != "hud" for key in pin):
          errors.append(f"{where}.pin takes only hud")
        part = pin["hud"]
        if not (isinstance(part, str) and part in PIN_PARTS):
          errors.append(
            f"{where}.pin.hud '{part if isinstance(part, str) else ''}' isn't a part a group can sit on "
            f"({', '.join(PIN_PARTS)})"
          )
        else:
          pinned = on_part = True
      else:
        errors.append(
          f'{where}.pin must be {{"path": "distance", "offset": metres}}, {{"lead": true|1|2}}, '
          '{"car": [ahead, right]} or {"hud": "<part>"}'
        )
    if pinned and self.depth > 0:
      errors.append(f"{where}.pin: only a top-level group {'sits on a part' if on_part else 'sits on the road'}")
    if on_part and self.slot == "underRoad":
      errors.append(f"{where}.slot 'underRoad': a group on a part draws over it, so it can't go under the road")
    # A road pin: the box sits on its point, nudged in fractions of the road view. On a part, it's placed in the part's
    # rectangle, as a group is in its parent's box.
    on_road = pinned and not on_part
    # A pinned group's size in metres at its point (it grows as the point comes closer), in place of width and height.
    sized = False
    if isinstance(pin, dict) and "size" in pin:
      sized = self.sub(f"{where}.pin", pin).numbers("size", 2, PIN_METRES)
      if not sized:
        errors.append(f"{where}.pin.size must be [width, height] in metres, each {PIN_METRES[0]} to {PIN_METRES[1]}")
    # Drawn for each element of an array; its layers count as many times as it may draw.
    repeat_max = None
    if "repeat" in layer:
      repeat = layer["repeat"]
      over_reader = self.sub(f"{where}.repeat", repeat) if isinstance(repeat, dict) else None
      if over_reader is not None:
        over_reader.names = self.outer_names
      over = over_reader is not None and over_reader.expression("over", required=True)
      most = repeat.get("max") if isinstance(repeat, dict) else None
      if (
        not isinstance(repeat, dict)
        or not over
        or type(most) is not int
        or not 1 <= most <= REPEAT_MAX
        or any(key not in ("over", "max") for key in repeat)
      ):
        errors.append(f'{where}.repeat must be {{"over": "<expression>", "max": 1-{REPEAT_MAX}}}')
      else:
        repeat_max = most
      if self.in_repeat:
        errors.append(f"{where}.repeat: repeats don't nest")
    children = layer.get("layers")
    if not isinstance(children, list) or not 1 <= len(children) <= OVERLAY_MAX_LAYERS:
      errors.append(f"{where}.layers must be a list of 1-{OVERLAY_MAX_LAYERS} layers")
    before = self.nodes[0]
    for index, child in enumerate(children[:OVERLAY_MAX_LAYERS] if isinstance(children, list) else []):
      _LayerReader(
        f"{where}.layers[{index}]",
        child,
        errors,
        self.warnings,
        self.names,
        self.images,
        self.depth + 1,
        self.nodes,
        self.in_repeat or "repeat" in layer,
      ).read()
    if repeat_max is not None:
      self.nodes[0] += (self.nodes[0] - before) * (repeat_max - 1)
    self.value("x", PIN_NUDGE if on_road else POSITION, default=0)
    self.value("y", PIN_NUDGE if on_road else POSITION, default=0)
    self.value("width", SIZE, default=None if on_road and not sized else 1)
    self.value("height", SIZE, default=None if on_road and not sized else 1)
    self.value("rotation", ANGLE, default=0)
    if "aspect" in layer:
      self.value("aspect", ASPECT)
    self.anchor()

  def lead(self, pin: dict) -> None:
    """A group's {"lead": true} or {"lead": 1} (the lead car), or {"lead": 2} (the second)."""
    lead = pin["lead"]
    which = None
    if lead is True or lead == "true":
      which = 1
    elif type(lead) is int and lead in (1, 2):
      which = lead
    if which is None or any(key not in ("lead", "size") for key in pin):
      self.errors.append(f"{self.where}.pin.lead must be true, 1 or 2, with only a size beside it")

  def _backdrop(self) -> None:
    """Over the camera and under every road layer: a fill (a colour, a gradient or "=" and an expression)
    across the whole road view, at most one per pack."""
    self.nodes[1] += 1
    if self.nodes[1] > 1:
      self.errors.append(f"{self.where}: a pack has at most one backdrop")
    if "fill" not in self.layer:
      self.errors.append(f'{self.where}.fill must be a colour, a gradient, or "=" and an expression giving one')
    else:
      self.color_value("fill", gradient=True)


# A pack's preview (the store's "Preview image" rules, docs/extensions.md, The preview): preview.png in its folder, a
# root member "preview": "data:image/png;base64,..." in its bundle. Read as the catalog reads it at submission
# (my.commaview.com's preview check), with the same messages: keep the two in step. The app never refuses a pack for
# its preview; the catalog and this checker do.
PREVIEW_FILE = "preview.png"
# The designs a pack may have a preview of its own for (the catalog's PREVIEW_DESIGNS, types.ts): the overlay's
# screen ids, in this order. preview-<design>.png in its folder, a member of the root member "previews" in its bundle
# ({"comma4": "data:image/png;base64,..."}); "preview" stays the default, for any design without its own.
PREVIEW_DESIGNS = ("comma3x", "comma4", "commaview")
_DESIGN_PREVIEW_FILE = re.compile(r"preview-(.*)\.png", re.DOTALL)
PREVIEW_PREFIX = IMAGE_PREFIX
PREVIEW_MAX_BYTES = 256 * 1024
PREVIEW_MIN = (320, 180)
PREVIEW_MAX = (1280, 720)
# Standard base64, padded, as a data URI writes it.
_PREVIEW_BASE64 = re.compile(r"[A-Za-z0-9+/]*={0,2}")
_CHUNK_TYPE = re.compile(rb"[A-Za-z]{4}")
# The chunks of an animated PNG: an APNG's first frame alone would be a still, but it isn't one frame.
_ANIMATION_CHUNKS = frozenset({b"acTL", b"fcTL", b"fdAT"})
# Channels by colour type: the two a preview may be (RGB, RGBA).
_PREVIEW_CHANNELS = {2: 3, 6: 4}
# Adam7's passes: each one's first column and row, and its steps across and down.
_ADAM7 = ((0, 0, 8, 8), (4, 0, 8, 8), (0, 4, 4, 8), (2, 0, 4, 4), (0, 2, 2, 4), (1, 0, 2, 2), (0, 1, 1, 2))


def _kib(size: int) -> str:
  """[size] bytes in KiB to one place, as JavaScript's toFixed(1) writes it (a half rounds up)."""
  tenths = (size * 10 + 512) // 1024
  return f"{tenths // 10}.{tenths % 10}"


def _sixteen_nine(width: int) -> int:
  """The height 16:9 gives [width], rounded as JavaScript's Math.round rounds (a half up)."""
  return (width * 9 + 8) // 16


def _preview_sub_images(width: int, height: int, interlaced: bool) -> list[tuple[int, int]]:
  """The images a PNG's rows come in, width by height: the whole one, or each Adam7 pass (an empty one is none)."""
  if not interlaced:
    return [(width, height)]
  return [(-(-(width - x0) // dx), -(-(height - y0) // dy)) for x0, y0, dx, dy in _ADAM7]


def _preview_rows_ok(data: bytes, images: list[tuple[int, int]], channels: int) -> bool:
  """Whether [data], inflated image data, is exactly the rows [images] need (each a filter byte and its pixels) and
  each row's filter is one PNG has (0 to 4)."""
  at = 0
  for w, h in images:
    if not w or not h:
      continue
    stride = 1 + w * channels
    for _ in range(h):
      if at >= len(data) or data[at] > 4:
        return False
      at += stride
  return at == len(data)


def _inflate_exactly(data: bytes, expected: int) -> bytes | None:
  """[data], a zlib stream, inflated, or None when it isn't one or holds more than [expected] bytes (never inflating
  past that)."""
  try:
    inflater = zlib.decompressobj()
    out = inflater.decompress(data, expected)
    if not inflater.eof:
      # At [expected] bytes zlib stops short: what's left must be the stream's end, with nothing more in it.
      if inflater.decompress(inflater.unconsumed_tail, 1) or not inflater.eof:
        return None
  except zlib.error:
    return None
  return out


def preview_png_problems(png: bytes, file: str = PREVIEW_FILE) -> list[str]:
  """[png]'s problems as a pack's preview, from its bytes: [] when it's fine (preview.ts pngProblems). [file] is the
  file a problem names: preview.png, as the catalog names any preview, or a folder's preview-<design>.png."""
  if len(png) > PREVIEW_MAX_BYTES:
    return [f"{file} is {_kib(len(png))} KiB: at most 256 KiB."]
  if len(png) < len(PNG_SIGNATURE) + 25 or png[:8] != PNG_SIGNATURE:
    return [f"{'preview' if file == PREVIEW_FILE else file} isn't a PNG: it must be a PNG image."]

  def broken(why: str) -> list[str]:
    return [f"{file} can't be read: {why}."]

  at = 8
  ihdr = None
  idat: list[bytes] = []
  idat_done = False
  ended = False
  while at < len(png):
    if ended:
      return broken("it has bytes after its IEND chunk")
    if at + 12 > len(png):
      return broken("a chunk is cut short")
    (length,) = struct.unpack_from(">I", png, at)
    type_bytes = png[at + 4 : at + 8]
    if not _CHUNK_TYPE.fullmatch(type_bytes):
      return broken("a chunk has no valid type")
    kind = type_bytes.decode("latin-1")
    if length > 0x7FFFFFFF or at + 12 + length > len(png):
      return broken(f"its {kind} chunk is cut short")
    data = png[at + 8 : at + 8 + length]
    if binascii.crc32(png[at + 4 : at + 8 + length]) != struct.unpack_from(">I", png, at + 8 + length)[0]:
      return broken(f"its {kind} chunk's CRC is wrong")
    if ihdr is None and kind != "IHDR":
      return broken("it must start with its IHDR chunk")
    if type_bytes in _ANIMATION_CHUNKS:
      return [f"{file} is animated (an APNG): it must be one still frame."]
    if kind == "IHDR":
      if ihdr is not None:
        return broken("it has two IHDR chunks")
      if length != 13:
        return broken("its IHDR chunk is the wrong size")
      ihdr = data
    elif kind == "IDAT":
      if idat_done:
        return broken("its IDAT chunks are apart")
      idat.append(data)
    elif kind == "IEND":
      ended = True
    elif kind != "PLTE" and not type_bytes[0] & 0x20:
      # A critical chunk PNG doesn't define: a decoder must refuse it.
      return broken(f"it has a critical chunk PNG doesn't define ({kind})")
    if idat and kind != "IDAT":
      idat_done = True
    at += 12 + length
  if not ended:
    return broken("it has no IEND chunk")
  if not idat or ihdr is None:
    return broken("it has no image data (IDAT)")

  width, height, depth, colour, compression, filtering, interlace = struct.unpack(">IIBBBBB", ihdr)
  if not width or not height or width > 0x7FFFFFFF or height > 0x7FFFFFFF:
    return broken("its size is out of range")
  channels = _PREVIEW_CHANNELS.get(colour)
  if depth != 8 or not channels:
    return [f"{file} must be 8-bit RGB or RGBA (no palette, greyscale or 16-bit)."]
  if compression != 0 or filtering != 0 or interlace not in (0, 1):
    return broken("its IHDR names a method PNG lacks")

  problems = []
  if width > PREVIEW_MAX[0] or height > PREVIEW_MAX[1]:
    problems.append(f"{file} is {width} × {height}: at most {PREVIEW_MAX[0]} × {PREVIEW_MAX[1]}.")
  elif width < PREVIEW_MIN[0] or height < PREVIEW_MIN[1]:
    problems.append(f"{file} is {width} × {height}: at least {PREVIEW_MIN[0]} × {PREVIEW_MIN[1]}.")
  if height != _sixteen_nine(width):
    d = math.gcd(width, height)
    # Its own width, kept within the limits.
    w = min(PREVIEW_MAX[0], max(PREVIEW_MIN[0], width))
    problems.append(
      f"{file} is {width // d}:{height // d} ({width} × {height}): make it 16:9, as {w} × {_sixteen_nine(w)}."
    )
  # Only a size it may be is inflated, so what's inflated is bounded (at most about 3.7 MB).
  if problems:
    return problems

  images = _preview_sub_images(width, height, interlace == 1)
  expected = sum(h * (1 + w * channels) for w, h in images if w and h)
  pixels = _inflate_exactly(b"".join(idat), expected)
  if pixels is None:
    return broken("its image data doesn't decode to its size")
  if not _preview_rows_ok(pixels, images, channels):
    return broken("its image data doesn't decode to its size, or a row has a filter PNG lacks")
  return []


def preview_png(value, member: str = "preview", file: str = PREVIEW_FILE) -> tuple[bytes | None, list[str]]:
  """A bundle's "preview" member read: (its PNG, []) when it passes, else (None, every problem) (preview.ts
  readPreview). The member must be a string of exactly "data:image/png;base64," and standard, padded base64.
  [member] is its name as a problem says it ("previews.comma4" for a design's), and [file] the PNG's (preview.png,
  as the catalog says it for every preview, or a folder's preview-<design>.png)."""
  if not isinstance(value, str) or not value.startswith(PREVIEW_PREFIX):
    return None, [f'"{member}" must be a PNG as a data URI: "{PREVIEW_PREFIX}…".']
  text = value[len(PREVIEW_PREFIX) :]
  if not text or len(text) % 4 != 0 or not _PREVIEW_BASE64.fullmatch(text):
    return None, [f'"{member}" isn\'t valid base64 after "{PREVIEW_PREFIX}".']
  # Measured before it's decoded: a long one is refused without decoding it.
  size = len(text) // 4 * 3 - (2 if text.endswith("==") else 1 if text.endswith("=") else 0)
  if size > PREVIEW_MAX_BYTES:
    return None, [f"{file} is {_kib(size)} KiB: at most 256 KiB."]
  png = base64.b64decode(text)
  problems = preview_png_problems(png, file)
  return (None, problems) if problems else (png, [])


def preview_problems(value) -> list[str]:
  """What's wrong with a bundle's "preview" member: [] when nothing is."""
  return preview_png(value)[1]


def preview_data_url(png: bytes) -> str:
  return PREVIEW_PREFIX + base64.b64encode(png).decode("ascii")


def read_preview_file(path: Path) -> tuple[bytes | None, list[str]]:
  """A folder's preview.png or preview-<design>.png: (its bytes, []), or (None, why not, naming the file), measured
  before it's read (one over 256 KiB is refused unread). Raises OSError when it can't be read."""
  size = path.stat().st_size
  if size > PREVIEW_MAX_BYTES:
    return None, [f"{path.name} is {_kib(size)} KiB: at most 256 KiB."]
  return preview_png(preview_data_url(path.read_bytes()), file=path.name)


def read_folder_previews(folder: Path) -> tuple[list[tuple[str | None, Path, bytes]], list[str]]:
  """A folder's previews read: ([(its design, None for preview.png; its file; its PNG)] for each that passes, every
  problem), preview.png first, then each design's preview-<design>.png in PREVIEW_DESIGNS' order. A problem names its
  file; a file that can't be read is one, as is a preview-<name>.png for no design."""
  files: list[tuple[str | None, Path]] = []
  default = folder / PREVIEW_FILE
  if default.exists() or default.is_symlink():
    files.append((None, default))
  designs, problems = design_preview_files(folder)
  files += list(designs.items())
  read: list[tuple[str | None, Path, bytes]] = []
  found: list[str] = []
  for design, path in files:
    try:
      png, said = read_preview_file(path)
    except OSError as e:
      png, said = None, [f"{path.name}: {e.strerror or e}"]
    found += said
    if png is not None:
      read.append((design, path, png))
  return read, found + problems


def _listed(parts) -> str:
  """The parts of a sentence as one, as the catalog says them (types.ts listed): "a", "a and b", "a, b and c"."""
  parts = list(parts)
  return "".join(parts) if len(parts) < 2 else f"{', '.join(parts[:-1])} and {parts[-1]}"


def _shown_key(key: str) -> str:
  """A key as a problem names it, as the catalog does (the account service's shownKey, which its preview check
  uses): quoted as JSON (JSON.stringify's, a lone surrogate escaped), cut
  short past 64 characters."""
  text = key[:64] + "…" if len(key) > 64 else key
  return re.sub(r"[\ud800-\udfff]", lambda m: f"\\u{ord(m.group()):04x}", json.dumps(text, ensure_ascii=False))


def _js_entries(obj: dict) -> list:
  """[obj]'s members in the order JavaScript's Object.entries gives them, as the catalog reads them: the keys that
  are array indices first, from the lowest, then the rest as they're written."""
  index = [k for k in obj if re.fullmatch(r"0|[1-9][0-9]*", k) and int(k) < 2**32 - 1]
  ordered = sorted(index, key=int) + [k for k in obj if k not in index]
  return [(k, obj[k]) for k in ordered]


def design_preview(design: str) -> str:
  """A design's preview as a problem names it (preview.ts designPreview): "preview for comma4"."""
  return f"preview for {design}"


def not_a_design(key: str) -> str:
  """The refusal of a "previews" key that's no design (preview.ts notADesign)."""
  return f'"previews" has {_shown_key(key)}, which is no design: a preview may be for {_listed(PREVIEW_DESIGNS)}.'


def read_previews(value) -> tuple[dict[str, bytes], list[str]]:
  """A bundle's "previews" member read (preview.ts readPreviews): ({design: its PNG} for each that passes, every
  problem). It must be an object of a design (PREVIEW_DESIGNS) to that design's preview, each read as "preview" is;
  each of a design's problems is said for it ("preview for comma4: preview.png is 4:3 ..."), and a key that's no
  design is refused."""
  if not isinstance(value, dict):
    return {}, [f'"previews" must be an object of a design ({_listed(PREVIEW_DESIGNS)}) to its PNG as a data URI.']
  previews: dict[str, bytes] = {}
  problems: list[str] = []
  for design, member in _js_entries(value):
    if design not in PREVIEW_DESIGNS:
      problems.append(not_a_design(design))
      continue
    png, found = preview_png(member, f"previews.{design}")
    if png is not None:
      previews[design] = png
    problems.extend(f"{design_preview(design)}: {problem}" for problem in found)
  return previews, problems


def previews_problems(value) -> list[str]:
  """What's wrong with a bundle's "previews" member: [] when nothing is."""
  return read_previews(value)[1]


def design_preview_files(folder: Path) -> tuple[dict[str, Path], list[str]]:
  """A folder's designs' previews, preview-<design>.png, by design in PREVIEW_DESIGNS' order, and the problem of
  each preview-<name>.png whose name is no design (or of a folder that can't be listed)."""
  found: dict[str, Path] = {}
  problems: list[str] = []
  try:
    names = sorted(path.name for path in folder.iterdir())
  except OSError as e:
    return {}, [f"can't list the pack's folder for its designs' previews: {e.strerror or e}"]
  for name in names:
    match = _DESIGN_PREVIEW_FILE.fullmatch(name)
    if not match:
      continue
    if match.group(1) in PREVIEW_DESIGNS:
      found[match.group(1)] = folder / name
    else:
      problems.append(
        f"{name} is for no design: a preview may be for {_listed(PREVIEW_DESIGNS)} "
        f"({_listed(design_preview_file(d) for d in PREVIEW_DESIGNS)})."
      )
  return {design: found[design] for design in PREVIEW_DESIGNS if design in found}, problems


def design_preview_file(design: str) -> str:
  return f"preview-{design}.png"


def is_official(manifest: dict) -> bool:
  """Whether a pack is held to the official rules: by CommaView itself, the one author the catalog takes an official
  pack from. Its author alone says so, wherever its folder is and whether it's a folder or a bundle, so a folder and
  the bundle written from it are always judged alike (CommaView publishes only its examples' official packs)."""
  return manifest.get("author") == OFFICIAL_AUTHOR


@cache
def listed_flavors() -> tuple[str, ...] | None:
  """The listed forks' ids (the transformer's LISTED_FLAVORS, or LISTED_FORKS where there's no transformer), None
  where this checkout has neither."""
  if TRANSFORMER is None or not TRANSFORMER.is_file():
    if not LISTED_FORKS.is_file():
      return None
    forks = json.loads(LISTED_FORKS.read_text())
    if not isinstance(forks, list) or not all(isinstance(fork, str) for fork in forks):
      raise ValueError("must be a list of fork ids")
    return tuple(forks)
  spec = importlib.util.spec_from_file_location("commaview_transformer_check", TRANSFORMER)
  assert spec is not None and spec.loader is not None
  module = importlib.util.module_from_spec(spec)
  spec.loader.exec_module(module)
  return tuple(module.LISTED_FLAVORS)


def designs_problems(manifest: dict) -> list[str]:
  """The errors of manifest.designs, the app's designs the pack draws on (PREVIEW_DESIGNS: comma3x, comma4,
  commaview). Optional: without it a pack draws on every design. When it's there, the catalog's rule (types.ts
  readDesigns): a list of at least one of them, none twice. The app skips a pack whose designs leave out the design
  on screen (a pack shown as its own design, overlay.json's "design", is drawn whatever it says); the comma never
  reads it."""
  if "designs" not in manifest:
    return []
  designs = manifest["designs"]
  rule = f"manifest.designs must be a list of the designs the pack draws on, from {_listed(PREVIEW_DESIGNS)}: at least one, none twice."
  if (
    not isinstance(designs, list)
    or not designs
    or any(not isinstance(design, str) or design not in PREVIEW_DESIGNS for design in designs)
    or len(set(designs)) != len(designs)
  ):
    return [rule]
  return []


def manifest_designs(manifest: dict) -> tuple[str, ...]:
  """The designs [manifest] draws on, in PREVIEW_DESIGNS' order: every design without manifest.designs (or with one
  that breaks its rule, which designs_problems says)."""
  if "designs" not in manifest or designs_problems(manifest):
    return PREVIEW_DESIGNS
  return tuple(design for design in PREVIEW_DESIGNS if design in manifest["designs"])


def undrawn_preview_problems(manifest: dict, designs_with_previews, bundle: bool = False) -> list[str]:
  """A preview for a design the pack doesn't draw on (manifest.designs leaves it out): the store would show it a
  picture of a screen it never draws on. [bundle]: said of the bundle's "previews", else of the folder's files."""
  drawn = manifest_designs(manifest)
  if drawn == PREVIEW_DESIGNS:
    return []
  why = f"a design the pack doesn't draw on (manifest.designs: {_listed(drawn)})"
  return [
    (f'"previews" has "{design}", {why}.' if bundle else f"{design_preview_file(design)} is for {design}, {why}.")
    for design in PREVIEW_DESIGNS
    if design in designs_with_previews and design not in drawn
  ]


def forks_problems(manifest: dict, official: bool, listed: bool = True) -> tuple[list[str], list[str]]:
  """The errors and warnings of manifest.forks, the forks the pack is for. Optional, but when it's there the catalog
  holds it to its rule: a list of at most 16 lowercase fork ids, none twice. An official pack must name at least one,
  each a fork CommaView lists; a community pack naming one that isn't listed is only warned of. [listed] False skips
  that last look (a community pack's errors never depend on it)."""
  if "forks" not in manifest:
    return (
      ['an official pack names the forks it\'s for: give the manifest "forks", e.g. ["bluepilot"]'] if official else []
    ), []
  forks = manifest["forks"]
  rule = f"manifest.forks must be a list of at most {MAX_FORKS} fork ids, each 1-40 of a-z, 0-9 and '-', none twice"
  if not isinstance(forks, list) or len(forks) > MAX_FORKS:
    return [rule], []
  errors = []
  if any(not isinstance(fork, str) or not FORK_ID_RE.fullmatch(fork) for fork in forks):
    errors.append(rule)
  elif len(set(forks)) != len(forks):
    errors.append(f"{rule}: {', '.join(sorted({fork for fork in forks if forks.count(fork) > 1}))} twice")
  if official and not forks:
    errors.append("an official pack's manifest.forks names at least one fork")
  if errors or not (listed or official):
    return errors, []
  try:
    flavors = listed_flavors()
  except ValueError as e:  # LISTED_FORKS isn't JSON, or isn't a list of ids (json's errors are ValueErrors too)
    message = f"manifest.forks can't be checked against the listed forks: {LISTED_FORKS.name} {e}"
    return ([message], []) if official else ([], [message])
  if flavors is None:
    message = "manifest.forks can't be checked against the listed forks: this checkout has no table of them"
    return ([message], []) if official else ([], [message])
  unlisted = [fork for fork in forks if fork not in flavors]
  if not unlisted:
    return [], []
  message = f"manifest.forks: {', '.join(unlisted)} isn't a fork CommaView lists ({', '.join(flavors)})"
  return ([message], []) if official else ([], [message])


def is_standalone(manifest: dict, overlay) -> bool:
  return isinstance(overlay, dict) and overlay.get("standalone") is True


def pack_shape_errors(manifest: dict, overlay, has_export: bool) -> list:
  """What's wrong with which halves a pack has: a standalone pack has no runtime half, any other pack has one."""
  runtime = "runtime" in manifest
  if is_standalone(manifest, overlay):
    errors = []
    if runtime:
      errors.append('a standalone pack (overlay "standalone": true) has no runtime: take "runtime" out of the manifest')
    if has_export:
      errors.append(
        'a standalone pack\'s export.py would never run: remove it, or give the manifest a "runtime" and '
        'the overlay "standalone": false'
      )
    return errors
  if not runtime:
    return [
      (
        "manifest.runtime is missing: a pack with a runtime half names it, and one drawn by the app alone says "
        'so in overlay.json ("standalone": true)'
      )
    ]
  if not isinstance(manifest.get("runtime"), dict):
    return ["manifest.runtime must be an object"]
  if not has_export:
    return ["export.py is missing"]
  return []


def bundle_errors(bundle, manifest_text: str | None = None) -> list:
  """What keeps [bundle] (a .cvpack, parsed) from being installed or submitted, [] when nothing does. [manifest_text]:
  the manifest's text in the bundle as it is, which the comma measures; without it, as write_bundle writes it. A
  "preview" is held to the catalog's rules, its problems last (as the catalog says them), and then "previews", each
  design's; the app's install and the comma never read them."""
  errors = _install_errors(bundle, manifest_text)
  # The catalog's rule for manifest.forks (the comma never reads it).
  if isinstance(bundle, dict) and isinstance(bundle.get("manifest"), dict):
    errors.extend(forks_problems(bundle["manifest"], official=False, listed=False)[0])
    # The catalog's rule for manifest.designs, and no preview for a design it leaves out.
    errors.extend(designs_problems(bundle["manifest"]))
    if isinstance(bundle.get("previews"), dict):
      errors.extend(undrawn_preview_problems(bundle["manifest"], bundle["previews"], bundle=True))
  if isinstance(bundle, dict) and "preview" in bundle:
    errors.extend(preview_problems(bundle["preview"]))
  if isinstance(bundle, dict) and "previews" in bundle:
    errors.extend(previews_problems(bundle["previews"]))
  return errors


def _install_errors(bundle, manifest_text: str | None) -> list:
  """What keeps [bundle] from being installed: bundle_errors without the previews ("preview" and "previews")."""
  if not isinstance(bundle, dict):
    return ["the bundle must be a JSON object"]
  errors = []
  if not _is_one(bundle.get("cvpack")):
    errors.append("cvpack must be 1")
  manifest = bundle.get("manifest")
  overlay = bundle.get("overlay")
  source = bundle.get("export")
  if not isinstance(manifest, dict):
    errors.append("manifest must be an object")
    manifest = {}
  if not _is_one(manifest.get("sdk")):
    errors.append("manifest.sdk must be 1")
  ext_id = manifest.get("id")
  if not isinstance(ext_id, str) or not ID_RE.fullmatch(ext_id):
    errors.append("manifest.id must be 1-32 of a-z, 0-9 and '-', not starting with '-'")
  version = manifest.get("version")
  if not isinstance(version, str) or not VERSION_RE.fullmatch(version):
    errors.append("manifest.version must be 1-32 of 0-9, A-Z, a-z, '.', '+' and '-'")
  name = manifest.get("name")
  if not isinstance(name, str) or not 1 <= len(name) <= 64:
    errors.append("manifest.name must be 1-64 characters")
  # The comma writes the manifest's text in the bundle as it is, with a newline, and holds that to 16 KiB.
  if manifest_text is None:
    manifest_text = _bundle_manifest_text(manifest)
  if len(manifest_text.encode("utf-8", "backslashreplace")) + 1 > MAX_MANIFEST_BYTES:
    errors.append("manifest is over 16 KiB")
  runtime = manifest.get("runtime")
  if isinstance(runtime, dict) and "entry" in runtime and runtime["entry"] != "export.py":
    errors.append("manifest.runtime.entry must be export.py (or left out) in a bundle")
  standalone = is_standalone(manifest, overlay)
  if "runtime" in manifest:
    if not isinstance(source, str) or not source.strip():
      errors.append("export must be a string (export.py's source)")
    elif len(source.encode("utf-8", "surrogatepass")) > MAX_EXPORT_BYTES:
      errors.append("export is over 256 KiB")
  elif "export" in bundle:
    # The app refuses it: a standalone pack has nothing to run on the comma.
    errors.append("export is only for a pack with a runtime: add manifest.runtime, or leave export out")
  if not isinstance(overlay, dict):
    errors.append("overlay must be an object")
    return errors
  if overlay.get("id") != ext_id:
    errors.append(_id_mismatch(ext_id))
  if standalone and "runtime" in manifest:
    errors.append('a standalone pack (overlay "standalone": true) has no runtime: take "runtime" out of the manifest')
  if not standalone and "runtime" not in manifest:
    errors.append(
      "manifest.runtime is missing: a pack with a runtime half names it, and one drawn by the app alone "
      'says so in overlay.json ("standalone": true)'
    )
  # Written compactly, as the app reads the overlay out of a bundle: its fonts aside, and whole not past what the app
  # parses.
  overlay_size = len(_json_bytes(overlay))
  if overlay_size > OVERLAY_MAX_FILE_BYTES:
    errors.append(f"overlay is over {OVERLAY_MAX_FILE_BYTES // 1024} KiB")
  elif (size_problem := overlay_size_problem(overlay_size, overlay)) is not None:
    errors.append(f"overlay is {size_problem}")
  overlay_errors, _, _ = overlay_problems(overlay)
  errors.extend(f"overlay: {error}" for error in overlay_errors)
  if "runtime" in manifest:
    # The comma reads the whole bundle: held to its JSON reader's rules too.
    errors.extend(_comma_json_problems(bundle))
  return errors


def _comma_json_problems(value) -> list:
  """What the comma's JSON reader (its control API's) refuses that Python's reads: containers nested past 64, and
  a lone surrogate (an escape like \\ud800 that's half a character) in any text. The first found."""
  stack = [(value, 1)]
  while stack:
    item, depth = stack.pop()
    # Any value, a number or text too: the comma reads none past its depth.
    if depth > COMMA_MAX_JSON_DEPTH:
      return [f"the bundle is nested past {COMMA_MAX_JSON_DEPTH} levels, which the comma refuses"]
    if isinstance(item, (dict, list)):
      members = item.items() if isinstance(item, dict) else enumerate(item)
      for key, member in members:
        if isinstance(key, str):
          stack.append((key, depth))  # a member's name is read at its object's depth
        stack.append((member, depth + 1))
    elif isinstance(item, str) and any("\ud800" <= c <= "\udfff" for c in item):
      return ["the bundle holds a lone surrogate (half a character), which the comma refuses"]
    elif isinstance(item, float) and not math.isfinite(item):
      # A literal past a double (1e999) reads as infinity here; the comma refuses it.
      return ["the bundle holds a number past what a double holds, which the comma refuses"]
  return []


def too_big(size: int, rest: int | None) -> str:
  """What to say of a bundle of [size] bytes, over 512 KiB, in the catalog's words (bundle.ts readBundle): [rest] is
  its size without its preview (None without one). When leaving the preview out would bring it under, the catalog
  says to export a smaller one, and this says how large one fits; otherwise the preview isn't what to make smaller."""
  if rest is None or rest > MAX_BUNDLE_BYTES:
    message = f"A .cvpack is at most 512 KiB; this is {size} bytes."
    if rest is not None:
      message += f" Without its preview it's still {-(-rest // 1024)} KiB: make the pack smaller."
    return message
  message = f"A .cvpack is at most 512 KiB; this is {-(-size // 1024)} KiB with its preview: export a smaller preview."
  # The PNG a preview member can hold in what's left, written as write_bundle writes one.
  member = len(f',\n  "preview": "{PREVIEW_PREFIX}"'.encode())
  room = min(PREVIEW_MAX_BYTES, max(0, MAX_BUNDLE_BYTES - rest - member) // 4 * 3)
  without = f"Without it the bundle is {-(-rest // 1024)} KiB"
  if room < 1024:
    return f"{message} {without}, which leaves no room for one: leave {PREVIEW_FILE} out."
  return f"{message} {without}, which leaves room for a {PREVIEW_FILE} of up to {room // 1024} KiB; or leave it out."


# A bundle's preview as too_big_previews weighs it: its design (None for "preview"), the bytes its member takes up,
# and its base64's length.
_Image = tuple[str | None, int, int]


def too_big_previews(size: int, images: list[_Image], without, keys: list[str] | None = None) -> str:
  """What to say of a bundle of [size] bytes, over 512 KiB, with its previews [images], in the catalog's words
  (bundle.ts tooBig). [without](n) is its size without the n largest. When leaving out the largest would bring it
  under, the catalog names it, else as many of the largest as it takes; otherwise its size alone, and this says
  what's left without them. "preview" alone is said as too_big says it; one design's preview alone likewise, with
  how large one fits. [keys]: the refusals of "previews" keys that are no design, said after it."""
  # Largest first; of two alike, "preview" first and then the designs as written (a stable sort, as the catalog's).
  images = sorted(images, key=lambda image: -image[1])
  tail = "".join(f"; {key}" for key in keys or [])
  if not images:
    return too_big(size, None) + tail
  if len(images) == 1 and images[0][0] is None:
    return too_big(size, without(1)) + tail
  fits = next((n for n in range(1, len(images) + 1) if without(n) <= MAX_BUNDLE_BYTES), None)
  if fits is None:
    what = "previews" if len(images) > 1 else design_preview(str(images[0][0]))
    return (
      f"A .cvpack is at most 512 KiB; this is {size} bytes. Without its {what} it's still "
      f"{-(-without(len(images)) // 1024)} KiB: make the pack smaller.{tail}"
    )
  too = f"A .cvpack is at most 512 KiB; this is {-(-size // 1024)} KiB"
  if len(images) == 1:
    design = str(images[0][0])
    what = design_preview(design)
    message = f"{too} with its {what}: export a smaller {what}."
    # The PNG it can be: its base64 in place of this one's, the rest as it is.
    room = min(PREVIEW_MAX_BYTES, max(0, MAX_BUNDLE_BYTES - (size - images[0][2])) // 4 * 3)
    rest = f"Without it the bundle is {-(-without(1) // 1024)} KiB"
    file = design_preview_file(design)
    if room < 1024:
      return f"{message} {rest}, which leaves no room for one: leave {file} out.{tail}"
    return f"{message} {rest}, which leaves room for a {file} of up to {room // 1024} KiB; or leave it out.{tail}"

  def name(design: str | None) -> str:
    return 'the default preview ("preview")' if design is None else f"the {design_preview(design)}"

  which = [name(image[0]) for image in images[:fits]]
  if fits == 1:
    advice = f"export {which[0]} smaller, the largest."
  elif fits == len(images):
    advice = f"export each of them smaller ({_listed(which)})."
  else:
    advice = f"export {_listed(which)} smaller, the largest."
  return f"{too} with its {len(images)} previews: {advice}{tail}"


def _base64_length(value: str) -> int:
  return len(value) - len(PREVIEW_PREFIX) if value.startswith(PREVIEW_PREFIX) else len(value)


def _read_too_big(data: bytes) -> str:
  """too_big_previews for a .cvpack's bytes as they are: without its previews, less each member as the catalog counts
  it (its key and its value written compactly, at most what it takes up)."""
  try:
    bundle = _strict_json(data)
  except ValueError:
    return too_big(len(data), None)
  if not isinstance(bundle, dict):
    return too_big(len(data), None)

  def member(key: str, value: str) -> int:
    text = f"{json.dumps(key, ensure_ascii=False)}:{json.dumps(value, ensure_ascii=False)}"
    return len(text.encode("utf-8", "surrogatepass"))

  images: list[_Image] = []
  keys: list[str] = []
  if isinstance(bundle.get("preview"), str):
    images.append((None, member("preview", bundle["preview"]), _base64_length(bundle["preview"])))
  if isinstance(bundle.get("previews"), dict):
    for design, value in _js_entries(bundle["previews"]):
      if design not in PREVIEW_DESIGNS:
        keys.append(not_a_design(design))
      elif isinstance(value, str):
        images.append((design, member(design, value), _base64_length(value)))
  ordered = sorted(images, key=lambda image: -image[1])
  return too_big_previews(len(data), images, lambda n: len(data) - sum(image[1] for image in ordered[:n]), keys)


def read_bundle(path: Path):
  """A .cvpack's parsed bundle, or raises ValueError with what's wrong."""
  return _parse_bundle(path.read_bytes())


def _parse_bundle(data: bytes) -> dict:
  if len(data) > MAX_BUNDLE_BYTES:
    raise ValueError(_read_too_big(data))
  try:
    bundle = _strict_json(data)
  except ValueError as e:
    raise ValueError(f"the bundle isn't JSON: {e}") from None
  errors = bundle_errors(bundle, _member_texts(data.decode("utf-8")).get("manifest"))
  if errors:
    raise ValueError("; ".join(errors))
  return bundle


def _member_texts(text: str) -> dict:
  """Each member of the JSON object [text] (already read strictly) as its value's text exactly, by name."""
  decoder = json.JSONDecoder()

  def skip(i: int) -> int:
    while i < len(text) and text[i] in " \t\n\r":
      i += 1
    return i

  texts = {}
  i = skip(skip(0) + 1)  # past the {
  while i < len(text) and text[i] != "}":
    name, i = decoder.raw_decode(text, i)
    i = skip(skip(i) + 1)  # past the :
    _, end = decoder.raw_decode(text, i)
    texts[name] = text[i:end]
    i = skip(end)
    if text.startswith(",", i):
      i = skip(i + 1)
  return texts


def _bundle_manifest_text(manifest) -> str:
  """[manifest] as write_bundle writes it in a bundle: indented 2, one level in."""
  return json.dumps(manifest, ensure_ascii=False, indent=2).replace("\n", "\n  ")


def _json_bytes(value) -> bytes:
  """[value] as compact UTF-8 JSON (as a bundle's overlay is measured and unpacked), a lone surrogate (text a JSON
  escape can hold, but UTF-8 can't) written as its escape."""
  return json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8", "backslashreplace")


def _overlay_name(manifest: dict) -> str:
  """A single filename, safe to restore alongside the author's other pack files."""
  name = manifest.get("overlay", "overlay.json")
  if (
    not isinstance(name, str)
    or not name
    or name.endswith((".", " "))
    or re.search(r"[/\\:\x00]", name)
    or re.fullmatch(r"(con|prn|aux|nul|com[1-9]|lpt[1-9])(\..*)?", name, re.I)
  ):
    raise ValueError("manifest.overlay must name a file in the pack's folder")
  lower = name.casefold()
  if lower in ("manifest.json", "export.py", PREVIEW_FILE) or _DESIGN_PREVIEW_FILE.fullmatch(lower):
    raise ValueError("manifest.overlay must be separate from the manifest, export.py and previews")
  return name


def unpack_bundle(bundle: dict, root: Path) -> Path:
  """Restore the author's folder, including the source overlay filename and previews, for checking and repacking."""
  overlay_name = _overlay_name(bundle["manifest"])
  folder = root / bundle["manifest"]["id"]
  folder.mkdir(parents=True)
  (folder / "manifest.json").write_bytes(_json_bytes(bundle["manifest"]))
  if not is_standalone(bundle["manifest"], bundle["overlay"]):
    (folder / "export.py").write_bytes(bundle["export"].encode("utf-8", "backslashreplace"))
  with (folder / overlay_name).open("xb") as overlay:
    overlay.write(_json_bytes(bundle["overlay"]))
  if "preview" in bundle:
    # The comma never writes it: this is the pack's folder as its author keeps it. Packed again, the preview is
    # written as standard base64, so a preview whose base64 had nonzero pad bits (which the catalog's reader takes)
    # comes back in its standard form; and the bundle is written as write_bundle writes one. Only a bundle
    # check-pack wrote comes back byte for byte, with the same digest.
    (folder / PREVIEW_FILE).write_bytes(base64.b64decode(bundle["preview"][len(PREVIEW_PREFIX) :]))
  # Each design's the same way, as preview-<design>.png (read_bundle has held its keys to the designs).
  for design, value in (bundle.get("previews") or {}).items():
    (folder / design_preview_file(design)).write_bytes(base64.b64decode(value[len(PREVIEW_PREFIX) :]))
  return folder


def pack_bundle(folder: Path, manifest: dict) -> dict:
  """The bundle of the pack in [folder], or raises ValueError with what keeps it from being one."""
  runtime = manifest.get("runtime")
  entry = runtime.get("entry", "export.py") if isinstance(runtime, dict) else "export.py"
  if entry != "export.py":
    raise ValueError("a bundle carries export.py: runtime.entry must be export.py (or left out)")
  overlay_name = _overlay_name(manifest)
  try:
    overlay = _strict_json((folder / overlay_name).read_bytes())
  except (OSError, ValueError) as e:
    raise ValueError(f"{overlay_name}: {e}") from None
  if is_standalone(manifest, overlay):
    # The app's alone: no export.py travels with it (the comma's control API refuses one without).
    bundle = {"cvpack": 1, "manifest": manifest, "overlay": overlay}
  else:
    try:
      source = (folder / "export.py").read_bytes().decode("utf-8")
    except (OSError, ValueError) as e:
      raise ValueError(f"export.py: {e}") from None
    bundle = {"cvpack": 1, "manifest": manifest, "export": source, "overlay": overlay}
  # preview.png and each design's preview-<design>.png, in PREVIEW_DESIGNS' order. Written as standard base64: a bundle
  # unpacked and packed again has its previews' text in this form, whatever form it came in (unpack_bundle).
  read, preview_errors = read_folder_previews(folder)
  previews: dict[str, str] = {}
  for design, _, png in read:
    if design is None:
      bundle["preview"] = preview_data_url(png)
    else:
      previews[design] = preview_data_url(png)
  if previews:
    bundle["previews"] = previews
  # The previews' problems last, as bundle_errors (and the catalog) says them.
  errors = bundle_errors(bundle) + preview_errors
  if errors:
    raise ValueError("; ".join(errors))
  size = len(bundle_bytes(bundle))
  if size > MAX_BUNDLE_BYTES:
    raise ValueError(_written_too_big(bundle, size))
  return bundle


def bundle_bytes(bundle: dict) -> bytes:
  """[bundle] as write_bundle writes it."""
  return (json.dumps(bundle, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode("utf-8")


def _without_previews(bundle: dict, previews: list[str | None]) -> dict:
  """[bundle] without [previews] (None for "preview"), and without "previews" when none of it is left."""
  out = {k: v for k, v in bundle.items() if not (k == "preview" and None in previews)}
  if isinstance(bundle.get("previews"), dict):
    rest = {d: v for d, v in bundle["previews"].items() if d not in previews}
    if rest:
      out["previews"] = rest
    else:
      out.pop("previews")
  return out


def _written_too_big(bundle: dict, size: int) -> str:
  """too_big_previews for [bundle] as write_bundle writes it ([size] bytes): each preview weighed by what leaving it
  out takes off, and the bundle without the largest written again."""
  images: list[_Image] = []
  if "preview" in bundle:
    images.append(
      (None, size - len(bundle_bytes(_without_previews(bundle, [None]))), _base64_length(bundle["preview"]))
    )
  for design, value in (bundle.get("previews") or {}).items():
    images.append((design, size - len(bundle_bytes(_without_previews(bundle, [design]))), _base64_length(value)))
  ordered = [image[0] for image in sorted(images, key=lambda image: -image[1])]
  return too_big_previews(size, images, lambda n: len(bundle_bytes(_without_previews(bundle, ordered[:n]))))


def write_bundle(bundle: dict, out: Path) -> str:
  data = bundle_bytes(bundle)
  if len(data) > MAX_BUNDLE_BYTES:
    raise ValueError(_written_too_big(bundle, len(data)))
  out.write_bytes(data)
  return hashlib.sha256(data).hexdigest()


class _SubMaster:
  def __init__(self, values, now):
    self.values = values
    self.recv_frame = dict.fromkeys(values, 10)
    self.recv_time = dict.fromkeys(values, now)
    self.logMonoTime = dict.fromkeys(values, 1000)
    self.valid = dict.fromkeys(values, True)
    self.alive = dict.fromkeys(values, True)
    self.updated = dict.fromkeys(values, True)

  def __getitem__(self, key):
    return self.values[key]


def _value(text: str):
  try:
    return json.loads(text)
  except ValueError:
    return text


def _namespace(value):
  """JSON as the attribute objects a cereal message reads like."""
  if isinstance(value, dict):
    return types.SimpleNamespace(**{key: _namespace(item) for key, item in value.items()})
  if isinstance(value, list):
    return [_namespace(item) for item in value]
  return value


def _ui_state(attrs: dict, services: dict):
  values = {
    "selfdriveState": types.SimpleNamespace(experimentalMode=False, enabled=True),
    "carState": types.SimpleNamespace(vEgo=10.0, aEgo=0.0),
    "deviceState": types.SimpleNamespace(started=True, deviceType="tizi"),
    "modelV2": types.SimpleNamespace(),
    "radarState": types.SimpleNamespace(
      leadOne=types.SimpleNamespace(status=True, dRel=32.5, vLead=8.0, radar=True),
      leadTwo=types.SimpleNamespace(status=False, dRel=0.0, vLead=0.0, radar=False),
    ),
    "pandaStates": [],
    "liveCalibration": types.SimpleNamespace(
      rpyCalib=[0, 0, 0], height=[1.22], calStatus=2, calPerc=100, wideFromDeviceEuler=[0, 0, 0]
    ),
  }
  values.update({name: _namespace(value) for name, value in services.items()})
  ui = types.SimpleNamespace(
    sm=_SubMaster(values, time.monotonic()),
    started=True,
    ignition=True,
    status="engaged",
    is_metric=True,
    started_frame=1,
    started_time=0.0,
    CP=types.SimpleNamespace(maxLateralAccel=3.0),
    params=None,
  )
  for name, value in attrs.items():
    setattr(ui, name, value)
  return ui


def main() -> int:
  # What a pack says is printed back (a layer's type, an image's name): text UTF-8 can't hold escaped, not a traceback.
  if isinstance(sys.stdout, io.TextIOWrapper):
    sys.stdout.reconfigure(errors="backslashreplace")
  parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
  parser.add_argument("pack", type=Path, help="the pack's folder, or a .cvpack")
  parser.add_argument(
    "--attr", action="append", default=[], metavar="NAME=VALUE", help="a ui_state attribute (JSON value)"
  )
  parser.add_argument(
    "--module", action="append", default=[], help="a fork module the UI has loaded (imported if it can be, else empty)"
  )
  parser.add_argument(
    "--service",
    action="append",
    default=[],
    metavar="NAME=JSON",
    help="a service's latest message, as a JSON object (replaces the stand-in's)",
  )
  parser.add_argument("--frames", type=int, default=120)
  parser.add_argument(
    "--expect",
    choices=("active", "inactive", "disabled"),
    default="active",
    help="the state the pack should end in (disabled: a pack that tests the runtime's limits)",
  )
  parser.add_argument(
    "--bundle", type=Path, metavar="OUT.cvpack", help="write the pack as a .cvpack once the checks pass"
  )
  parser.add_argument(
    "--publish-check",
    action="store_true",
    help="validate the complete bundle in memory and print a submission checklist (runs a runtime pack's Python)",
  )
  args = parser.parse_args()
  if args.publish_check and (args.expect != "active" or args.frames < 1):
    parser.error("--publish-check needs --expect active and at least one frame")
  try:
    args.services = {}
    for item in args.service:
      name, _, text = item.partition("=")
      value = _strict_json(text.encode())
      if not isinstance(value, dict):
        raise ValueError("isn't a JSON object")
      args.services[name] = value
  except ValueError as e:
    print(f"FAIL --service {item}: {e}")
    return 1

  with tempfile.TemporaryDirectory() as unpacked:
    if args.pack.is_file():
      try:
        data = args.pack.read_bytes()
        bundle = _parse_bundle(data)
        pack = unpack_bundle(bundle, Path(unpacked))
      except (OSError, ValueError) as e:
        print(f"FAIL {args.pack}: {e}")
        return 1
      print(
        f"bundle   {args.pack}: {bundle['manifest']['id']} {bundle['manifest']['version']}, "
        f"sha256 {hashlib.sha256(data).hexdigest()}"
      )
      return check(pack, args, (bundle, data))
    return check(args.pack, args)


def name_warnings(names: list, standalone: bool) -> list[str]:
  """What's worth saying of the names an overlay's expressions read: one the app doesn't give reads as null, a pack's
  block is always null in a standalone pack, and `ext` alone is the whole block (an object, so true while the comma
  sends it), where one of its fields was likely meant."""
  warnings = []
  # Without a reader's record of where each was read (a plain list), none is taken as outside a repeat or a road pin.
  outside = frozenset(getattr(names, "outside", ()))
  unpinned = frozenset(getattr(names, "unpinned", ()))
  for name in dict.fromkeys(names):
    if name == "ext":
      warnings.append(
        "'ext' is always null in a standalone pack (nothing on the comma sends it)"
        if standalone
        else "'ext' is the pack's whole block: an object, true while the comma sends it; test one of its fields "
        "(ext.<field>)"
      )
    elif not name.startswith(("ext.", "item.")) and name not in KNOWN_NAMES and not PATH_RIGHT.fullmatch(name):
      warnings.append(
        f"'{name}' isn't a name the app gives an expression (ext.*, {', '.join(sorted(KNOWN_NAMES))}): it reads as null"
      )
    elif (name == "index" or name == "item" or name.startswith("item.")) and name in outside:
      warnings.append(f"'{name}' is always null outside a repeated group (a group's \"repeat\" gives its copies it)")
    elif name in ("pin.x", "pin.y") and name in unpinned:
      warnings.append(
        f"'{name}' is always null outside a group on the road (a group pinned to the path, a lead or the car gives "
        "its own fields and its layers its point, not its when or its pin's)"
      )
    elif name.startswith("ext.") and standalone:
      warnings.append(f"'{name}' is always null in a standalone pack (nothing on the comma sends it)")
  return warnings


def check_overlay(pack: Path, manifest: dict):
  """The pack's overlay.json, checked as the app reads it (problems printed); None when the app would refuse it."""
  try:
    overlay_name = _overlay_name(manifest)
  except ValueError as e:
    print(f"FAIL {e}")
    return None
  path = pack / overlay_name
  try:
    data = path.read_bytes()
    # One past what the app parses isn't read; one that parses is held to its size besides its fonts.
    if len(data) > OVERLAY_MAX_FILE_BYTES:
      raise ValueError(f"over {OVERLAY_MAX_FILE_BYTES // 1024} KiB")
    overlay = _strict_json(data)
  except (OSError, ValueError) as e:
    print(f"FAIL {overlay_name}: {e}")
    return None
  problems = overlay_problems(overlay, manifest.get("id"))
  errors, warnings, names = problems
  size_problem = overlay_size_problem(len(data), overlay)
  if size_problem is not None:
    errors = [size_problem, *errors]
  for warning in warnings:
    print(f"warning  {overlay_name}: {warning}")
  for warning in name_warnings(names, is_standalone(manifest, overlay)):
    print(f"warning  {overlay_name}: {warning}")
  for error in errors:
    print(f"FAIL {overlay_name}: {error}")
  if errors:
    return None
  layers = overlay["layers"]
  total = problems.layers_in_all
  print(
    f"overlay  {len(layers)} layer(s)"
    + (f", {total} in all (of {OVERLAY_MAX_NODES})" if total != len(layers) else "")
    + f": {', '.join(layer['type'] for layer in layers)}"
    + (" (standalone)" if is_standalone(manifest, overlay) else "")
  )
  return overlay, names


def check(pack: Path, args, original: tuple[dict, bytes] | None = None) -> int:
  manifest_path = pack / "manifest.json"
  try:
    manifest = _strict_json(manifest_path.read_bytes())
  except (OSError, ValueError) as e:
    print(f"FAIL {manifest_path}: {e}")
    return 1
  if not isinstance(manifest, dict):
    print(f"FAIL {manifest_path}: isn't a JSON object")
    return 1
  ext_id = manifest.get("id")
  if ext_id != pack.resolve().name:
    print(f"FAIL the folder must be named for the pack's id ({ext_id!r}), not {pack.resolve().name!r}")
    return 1
  checked = check_overlay(pack, manifest)
  if checked is None:
    return 1
  overlay, names = checked
  standalone = is_standalone(manifest, overlay)
  shape = pack_shape_errors(manifest, overlay, (pack / "export.py").exists())
  for error in shape:
    print(f"FAIL {error}")
  if shape:
    return 1
  official = is_official(manifest)
  fork_errors, fork_warnings = forks_problems(manifest, official)
  for warning in fork_warnings:
    print(f"warning  {warning}")
  for error in fork_errors:
    print(f"FAIL {error}")
  if fork_errors:
    return 1
  if "forks" in manifest:
    print(f"forks    {', '.join(manifest['forks']) or 'none named'}" + (" (official)" if official else ""))
  design_errors = designs_problems(manifest) + undrawn_preview_problems(manifest, design_preview_files(pack)[0])
  for error in design_errors:
    print(f"FAIL {error}")
  if design_errors:
    return 1
  print(f"designs  {', '.join(manifest_designs(manifest))}" + ("" if "designs" in manifest else " (every design)"))
  if not check_preview(pack):
    return 1
  bundle, data = original if original is not None else (None, None)
  if args.bundle is not None or (args.publish_check and bundle is None):
    # The bundle's rules first: no point running a pack that can't be installed.
    try:
      bundle = pack_bundle(pack, manifest)
      data = bundle_bytes(bundle)
    except ValueError as e:
      print(f"FAIL can't bundle: {e}")
      return 1

  if standalone:
    print("runtime  none: a standalone pack is drawn by the app alone, and nothing of it runs on the comma")
  elif check_runtime(pack, ext_id, args, names, data) != 0:
    return 1
  if bundle is not None and args.bundle is not None:
    try:
      digest = write_bundle(bundle, args.bundle)
    except (OSError, ValueError) as e:
      print(f"FAIL can't write {args.bundle}: {e}")
      return 1
    print(f"bundle   {args.bundle} ({args.bundle.stat().st_size} bytes), sha256 {digest}")
  if args.publish_check and bundle is not None:
    publish_checklist(bundle, args.bundle is not None or args.pack.is_file())
  print("OK")
  return 0


def publish_checklist(bundle: dict, has_file: bool) -> None:
  """Separate local checks from author decisions and catalog review."""
  manifest = bundle["manifest"]
  print("Submission checklist (local only)")
  print(f"[x] Manifest, overlay level {bundle['overlay']['level']} and bundle limits checked.")
  if "export" in bundle:
    print("[x] Python produced a payload on simulated data.")
    print("[ ] Review export.py and verify required services on each target fork.")
  if "preview" in bundle or "previews" in bundle:
    print("[x] Included previews passed the image checks.")
  else:
    print("[ ] Optional: add a 16:9 preview.png (640 x 360 RGB PNG, up to 256 KiB).")
  for key in ("author", "description", "license"):
    value = manifest.get(key)
    if not isinstance(value, str) or not value.strip():
      print(f"[ ] Recommended: fill in manifest.{key}.")
  print("[ ] Confirm authorship, license, description and version. Replace example content.")
  print("[ ] Review warnings and test the HUD on your target designs with missing data.")
  if not has_file:
    print("[ ] Run again with --bundle OUT.cvpack to save the checked pack.")
  if is_official(manifest):
    print("[ ] Official pack: use the official publishing process.")
  else:
    print("[ ] With pack access, submit the .cvpack at https://my.commaview.com/packs for manual review.")


def check_preview(pack: Path) -> bool:
  """Checks the folder's preview.png and each design's preview-<design>.png, those it has, by the catalog's rules,
  and says what it found."""
  read, problems = read_folder_previews(pack)
  for design, path, png in read:
    width, height = struct.unpack_from(">II", png, 16)
    shown = "" if design is None else f" ({design})"
    print(f"preview  {path.name}{shown}: {width} × {height}, {_kib(len(png))} KiB")
  default = pack / PREVIEW_FILE
  if not (default.exists() or default.is_symlink()):
    if any(design is not None for design, _, _ in read) or design_preview_files(pack)[0]:
      # Only designs' previews: a design without its own has none, there being no default.
      print(f"preview  no default ({PREVIEW_FILE} in the pack's folder adds one, for a design without its own)")
    else:
      print(f"preview  none ({PREVIEW_FILE} in the pack's folder adds one)")
  for problem in problems:
    print(f"FAIL {problem}")
  return not problems


def load_pack_host() -> Any:
  """The overlay pack host (PACK_HOST), loaded as a module of its own: the comma's exporter carries the same text."""
  spec = importlib.util.spec_from_file_location("commaview_pack_host", PACK_HOST)
  assert spec is not None and spec.loader is not None
  module = importlib.util.module_from_spec(spec)
  spec.loader.exec_module(module)
  return module


def check_runtime(pack: Path, ext_id: str, args, names: list, data: bytes | None = None) -> int:
  for name in args.module:
    try:
      importlib.import_module(name)
    except Exception:
      sys.modules[name] = types.ModuleType(name)
  sys.modules.setdefault("opendbc", types.ModuleType("opendbc"))
  car: Any = types.ModuleType("opendbc.car")
  car.ACCELERATION_DUE_TO_GRAVITY = 9.81
  sys.modules.setdefault("opendbc.car", car)

  # A relative read must not find source-only files when launched inside the project.
  with tempfile.TemporaryDirectory() as root, contextlib.chdir(root) if data is not None else contextlib.nullcontext():
    folder = Path(root) / ext_id
    if data is None:
      shutil.copytree(pack, folder)
    else:
      # Match the comma's filenames and exact JSON text. Store previews and other source files stay out.
      members = _member_texts(data.decode("utf-8"))
      folder.mkdir()
      for key in ("manifest", "overlay"):
        (folder / f"{key}.json").write_bytes((members[key] + "\n").encode("utf-8"))
      (folder / "export.py").write_bytes(json.loads(members["export"]).encode("utf-8"))
    # A pack being checked isn't signed yet: this folder allows unreviewed packs, as a developer's comma would.
    (Path(root) / ".allow-unreviewed").write_text("")
    host_module = load_pack_host()
    # The packs' folder read as the comma's exporter reads its own, with PackHost in the exporter's place.
    try:
      extensions = host_module._Extensions(host_module.PackHost(), folder=root, off_file=str(Path(root) / "off"))
    except Exception as e:  # the exporter logs it and runs no pack: said so here
      print(f"FAIL the pack host couldn't read the pack: {type(e).__name__}: {e}")
      return 1
    if not extensions.packs:
      print("FAIL the pack host found no pack (is manifest.json's id the folder's name?)")
      return 1
    # The host's limit for one frame (COMMAVIEW_EXTENSION_HARD_LIMIT_NS) is judged here on the frame's CPU time, not
    # its wall time as the comma judges it. This machine shares its cores with whatever else runs (a build, the other
    # checks): one frame the scheduler gave the core away in for 20 ms would turn off a pack that did nothing slow.
    # A pack slow in itself is slow in CPU too, so it's still turned off, with the host's own _disable. The budget
    # over frames (COMMAVIEW_EXTENSION_FRAME_BUDGET_NS for COMMAVIEW_EXTENSION_SLOW_FRAMES in a row) stays on wall
    # time, so a pack that waits (sleeps, blocks) every frame is still turned off, and one stall can't make 30 frames
    # in a row. What that misses, a pack that waits over 20 ms in a single frame, which the comma turns off, is
    # reported as a warning naming the frame's wall and CPU times, never a failure: load can't fail a check.
    hard_limit_ns = host_module.COMMAVIEW_EXTENSION_HARD_LIMIT_NS
    host_module.COMMAVIEW_EXTENSION_HARD_LIMIT_NS = 1 << 62
    (checked,) = [entry for entry in extensions.packs if entry.id == ext_id]
    # Loaded as at the first offroad frame (a pack never loads onroad), then run for the frames asked for.
    extensions.load_pending()
    ui = _ui_state({name: _value(value) for name, value in (item.split("=", 1) for item in args.attr)}, args.services)
    durations = []
    waits = []  # (frame, wall ns, CPU ns) of frames over the hard limit in wall time alone
    payload = None
    for frame in range(1, args.frames + 1):
      ui.sm.recv_time = {key: time.monotonic() for key in ui.sm.recv_time}
      started = time.monotonic_ns()
      cpu_started = time.thread_time_ns()
      extensions.observe(ui)
      payload = extensions.payloads(ui).get(ext_id, payload)
      cpu_ns = time.thread_time_ns() - cpu_started
      wall_ns = time.monotonic_ns() - started
      durations.append(wall_ns)
      if checked.state == "active" and cpu_ns > hard_limit_ns:
        extensions._disable(checked, f"took {cpu_ns / 1e6:.1f} ms of CPU in one frame")
      elif checked.state == "active" and wall_ns > hard_limit_ns:
        waits.append((frame, wall_ns, cpu_ns))
    status = extensions.statuses()[ext_id]
    durations.sort()
    print(f"state    {status['state']}" + (f" ({status['reason']})" if status.get("reason") else ""))
    print(f"payload  {json.dumps(payload)}")
    if durations:
      print(
        f"frame    median {durations[len(durations) // 2] / 1e6:.3f} ms, worst {durations[-1] / 1e6:.3f} ms "
        f"(budget {host_module.COMMAVIEW_EXTENSION_FRAME_BUDGET_NS / 1e6:.0f} ms)"
      )
    for frame, wall_ns, cpu_ns in waits[:3]:
      print(
        f"warning  frame {frame} took {wall_ns / 1e6:.1f} ms wall, {cpu_ns / 1e6:.1f} ms CPU: waiting, not computing; "
        f"on a comma a frame over {hard_limit_ns / 1e6:.0f} ms turns the pack off"
      )
    if len(waits) > 3:
      print(f"warning  and {len(waits) - 3} more frames like it")
    if isinstance(payload, dict):
      for name in sorted({name.split(".")[1] for name in names if name.startswith("ext.")} - set(payload)):
        print(f"warning  overlay.json reads ext.{name}, which the last payload didn't have: it reads as null")
    if status["state"] != args.expect:
      print(f"FAIL the pack is {status['state']}, not {args.expect}")
      return 1
    if args.expect == "active" and payload is None:
      print("FAIL the pack never sent a payload")
      return 1
  return 0


if __name__ == "__main__":
  sys.exit(main())
