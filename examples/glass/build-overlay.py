#!/usr/bin/env python3
"""
Writes overlay.json for Glass, an onroad screen of its own (a pack as a design: CommaView's docs/overlay-packs.md),
inspired by an electric car's instrument screen. The camera is left as it is; down the left a card in the app's theme
(white in the light theme, black in the dark: `theme`) holds the gauges (P R N D, the speed large and its unit, the
wheel with the set speed, the speed-limit sign, the turn signals) and the car view: the road curving with openpilot's
path (`path.right.<metres>`), its lines passing as the car drives and the lane's own turning blue while openpilot
steers, a car-wide blue band ahead of your car up to the lead, your car from behind with its glass roof, openpilot's
leads with how far the nearest is, and a car in either blind spot in red. Nothing runs on the comma (standalone), so it
draws on every fork.

It's level 4: `car.gear`, `theme` and `path.right.*`.
Every layer draws only while Glass is the design (`design`): added over another design it draws nothing, as that design
has its own HUD.

  python3 examples/glass/build-overlay.py    # writes overlay.json beside it
"""

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent

BLUE = "#3E6AE1"
RED = "#E8453C"
AMBER = "#F2A93B"
GREEN = "#3BD16F"
INK = "#1D1D1F"

LIGHT = "theme == 'light'"


def themed(light: str, dark: str) -> str:
  """A colour for each theme."""
  return f"={LIGHT} ? '{light}' : '{dark}'"


CARD = themed("#F7F8FAF2", "#0B0C0EEB")
FG = themed("#171A20", "#FFFFFF")
FG2 = themed("#5C5E62", "#C9CCD2")
GEAR_DIM = themed("#A2A7AF", "#FFFFFF59")
VIEW = themed("#E6E8EB", "#141619")
ROAD_NEAR = themed("#CDD1D6", "#30333A")
ROAD_FAR = themed("#DCDFE300", "#1A1C2000")
LINE = themed("#FFFFFF", "#D9DCE0")
LEAD_BODY = themed("#9EA3AB", "#B9BDC4")
LEAD_GLASS = themed("#5A616B", "#5A616B")
EGO_BODY = themed("#FFFFFF", "#ECEEF1")

# The status's colour: blue while openpilot steers, amber while the driver overrides, else quiet.
STATUS = (
  f"=pick(status, 'engaged', '{BLUE}', 'lat_only', '{BLUE}', 'override', '{AMBER}', {LIGHT} ? '#A2A7AF' : '#FFFFFF59')"
)


def text(value: str, x, y, size, anchor: str = "topLeft", weight: str = "medium", color: str = FG, **more) -> dict:
  return {
    "type": "text",
    "text": value,
    "x": x,
    "y": y,
    "anchor": anchor,
    "size": size,
    "color": color,
    "font": "inter",
    "weight": weight,
    **more,
  }


def wheel(color: str) -> list[dict]:
  """The steering wheel icon in a square box: rim, its bar and its column, and the hub."""
  stroke = {"stroke": color, "strokeWidth": 0.12}
  return [
    {"type": "circle", "cx": 0.5, "cy": 0.5, "r": 0.4, **stroke},
    {"type": "path", "d": "M0.12 0.48 Q0.5 0.31 0.88 0.48", **stroke},
    {"type": "line", "x1": 0.5, "y1": 0.56, "x2": 0.5, "y2": 0.88, "stroke": color, "strokeWidth": 0.12},
    {"type": "circle", "cx": 0.5, "cy": 0.53, "r": 0.1, "fill": color},
  ]


# ---- The gauges ----------------------------------------------------------------------------------------------------

GEARS = [
  ("P", "car.gear == 'park'"),
  ("R", "car.gear == 'reverse'"),
  ("N", "car.gear == 'neutral'"),
  ("D", "car.gear != 'park' && car.gear != 'reverse' && car.gear != 'neutral' && car.gear != 'unknown'"),
]


def gear_row() -> dict:
  return {
    "type": "group",
    "when": "car.gear != null",
    "x": 0.08,
    "y": 0.03,
    "width": 0.34,
    "height": 0.04,
    "layers": [
      text(letter, 0.25 * i, 0.0, 0.85, weight="semibold", color=f"={lit} ? ({FG[1:]}) : ({GEAR_DIM[1:]})")
      for i, (letter, lit) in enumerate(GEARS)
    ],
  }


def speed_limit() -> list[dict]:
  """The speed-limit sign of the car's region: a US or Canadian rectangle, else a round one with a red ring."""
  return [
    {
      "type": "group",
      "when": "signStyle == 'mutcd' || signStyle == 'canada'",
      "aspect": 0.8,
      "anchor": "center",
      "layers": [
        {
          "type": "rect",
          "x": 0.03,
          "y": 0.02,
          "width": 0.94,
          "height": 0.96,
          "radius": 0.12,
          "fill": "#FFFFFF",
          "stroke": "#9CA0A6",
          "strokeWidth": 0.035,
        },
        {
          "type": "rect",
          "x": 0.1,
          "y": 0.08,
          "width": 0.8,
          "height": 0.84,
          "radius": 0.08,
          "stroke": INK,
          "strokeWidth": 0.03,
        },
        text("SPEED", 0.5, 0.15, 0.14, anchor="top", weight="semibold", color=INK, tracking=0.02),
        text("LIMIT", 0.5, 0.3, 0.14, anchor="top", weight="semibold", color=INK, tracking=0.02),
        text("{speedLimit|0}", 0.5, 0.67, 0.42, anchor="center", weight="semibold", color=INK),
      ],
    },
    {
      "type": "group",
      "when": "signStyle != 'mutcd' && signStyle != 'canada'",
      "aspect": 1,
      "anchor": "center",
      "layers": [
        {"type": "circle", "cx": 0.5, "cy": 0.5, "r": 0.44, "fill": "#FFFFFF", "stroke": RED, "strokeWidth": 0.12},
        text("{speedLimit|0}", 0.5, 0.52, 0.4, anchor="center", weight="semibold", color=INK),
      ],
    },
  ]


def arrow(side: str) -> dict:
  """A turn signal's green arrow beside the speed, blinking while it's on."""
  d = (
    "M0.92 0.36 L0.46 0.36 L0.46 0.12 L0.06 0.5 L0.46 0.88 L0.46 0.64 L0.92 0.64 Z"
    if side == "left"
    else "M0.08 0.36 L0.54 0.36 L0.54 0.12 L0.94 0.5 L0.54 0.88 L0.54 0.64 L0.08 0.64 Z"
  )
  return {
    "type": "group",
    "when": f"blinker.{side}",
    "x": 0.05 if side == "left" else 0.83,
    "y": 0.13,
    "width": 0.12,
    "height": 0.06,
    "aspect": 1,
    "anchor": "center",
    "opacity": f"reduceMotion || since(blinker.{side}) % 800 < 450 ? 1 : 0.25",
    "layers": [{"type": "path", "d": d, "fill": GREEN}],
  }


def gauges() -> list[dict]:
  """The card's top: the gear, the speed and its unit, the turn signals, the wheel and set speed, and the sign."""
  return [
    gear_row(),
    text("{speed|0}", 0.5, 0.075, 0.15, anchor="top", weight="regular", tracking=-0.03),
    text("{speedUnit|upper}", 0.5, 0.235, 0.026, anchor="top", weight="semibold", tracking=0.12, color=FG2),
    arrow("left"),
    arrow("right"),
    {
      "type": "group",
      "when": "status != 'disengaged' && status != 'unknown'",
      "x": 0.09,
      "y": 0.29,
      "width": 0.14,
      "height": 0.07,
      "aspect": 1,
      "anchor": "center",
      "layers": wheel(STATUS),
    },
    text("{setSpeed|0}", 0.27, 0.297, 0.05, weight="medium", when="setSpeed != null"),
    {
      "type": "group",
      "when": "speedLimit != null",
      "x": 0.66,
      "y": 0.275,
      "width": 0.24,
      "height": 0.1,
      "layers": speed_limit(),
    },
  ]


# ---- The car view ---------------------------------------------------------------------------------------------------
# A road drawn in perspective in its own box. A point d metres ahead is at t(d) down the box (EGO_T at your car, its top
# far ahead), its scale s(t) running from FAR at the top to NEAR at the bottom; m metres right of your car's line it's
# at x = 0.5 + m / 3.7 * LANE * s(t). The road curves as openpilot's path does: m grows by CURVE * d * d (a constant
# curvature, from the path 30 m ahead).

TOP, BOTTOM = 0.08, 0.98
LANE = 0.26
FAR, NEAR = 0.24, 1.0
EGO_T = 0.8
CURVE = "((path.right.30 - path.right.0) / 900)"


def t(d) -> str:
  """The t of a point [d] metres ahead (negative: behind, down to the box's bottom)."""
  return f"({EGO_T} - {EGO_T} * ({d}) / (({d}) + 22) * 1.275)"


def y_of(tt: str) -> str:
  return f"({TOP} + {round(BOTTOM - TOP, 3)} * {tt})"


def s_of(tt: str) -> str:
  return f"({FAR} + {round(NEAR - FAR, 3)} * {tt})"


def x_of(m: str, tt: str) -> str:
  return f"(0.5 + ({m}) * {round(LANE / 3.7, 5)} * {s_of(tt)})"


def road_point(lateral: float, d, half: float = 0.0) -> list[str]:
  """The point [lateral] metres right of your car's line (plus [half] metres) [d] metres ahead, on the curving road."""
  tt = t(d)
  m = f"{lateral + half} + {CURVE} * ({d}) * ({d})"
  return [x_of(m, tt), y_of(tt)]


SAMPLES = [0, 6, 13, 22, 34, 50, 80]


def strip(lateral: float, half: float, samples=SAMPLES) -> list[list]:
  """A band [half] metres either side of a line [lateral] metres right, along the road from your car's bottom edge."""
  near = [[round(0.5 + (lateral - half) / 3.7 * LANE * NEAR, 4), BOTTOM]]
  near_r = [[round(0.5 + (lateral + half) / 3.7 * LANE * NEAR, 4), BOTTOM]]
  left = near + [road_point(lateral, d, -half) for d in samples]
  right = [road_point(lateral, d, half) for d in reversed(samples)] + near_r
  return left + right


def road() -> list[dict]:
  """The road's surface, its outer lines and its inner lines, dashed and passing at the car's pace."""
  layers: list[dict] = [
    {
      "type": "polygon",
      "points": strip(0, 5.8),
      "fill": {"linear": [0, 0, 0, 1], "stops": [[0, ROAD_FAR], [0.35, ROAD_NEAR], [1, ROAD_NEAR]]},
    },
    {"type": "polygon", "points": strip(-5.55, 0.09), "fill": LINE, "opacity": 0.9},
    {"type": "polygon", "points": strip(5.55, 0.09), "fill": LINE, "opacity": 0.9},
  ]
  # The lane's own lines (blue while openpilot steers) and the next lanes', dashed: a 3 m dash each 9 m, passing toward
  # your car as it drives.
  for lateral in (-1.85, 1.85):
    color = f"=engaged ? '{BLUE}' : ({LINE[1:]})"
    for i in range(6):
      # Nearer as the car drives on: each dash's distance falls with the odometer, from 5 m past its place to 4 m short.
      d0 = f"({i * 9 + 5} - odometer % 9)"
      d1 = f"({i * 9 + 8} - odometer % 9)"
      layers.append(
        {
          "type": "polygon",
          "points": [
            road_point(lateral, d0, -0.09),
            road_point(lateral, d1, -0.09),
            road_point(lateral, d1, 0.09),
            road_point(lateral, d0, 0.09),
          ],
          "fill": color,
          "opacity": f"clamp(1.15 - ({d0}) / 60, 0, 1)",
        }
      )
  return layers


def band() -> dict:
  """openpilot's path: a car-wide band, blue, from your car up to the lead (or far ahead), fading as it goes."""
  end = "(lead.present ? max(lead.distance - 4, 2) : 70)"
  ahead = [f"({end} * {k / 6})" for k in range(7)]
  return {
    "type": "polygon",
    "when": "engaged",
    "points": [road_point(0, d, -1.0) for d in ahead] + [road_point(0, d, 1.0) for d in reversed(ahead)],
    "fill": {"linear": [0, 0, 0, 1], "stops": [[0, f"{BLUE}14"], [0.6, f"{BLUE}66"], [1, f"{BLUE}B3"]]},
  }


def car(
  d, lateral, scale: float, body: str, glass: str, when: str, lights: bool = True, outline: str | None = None
) -> list[dict]:
  """A car seen from behind [d] metres ahead, [lateral] metres right: body, glass, tail lights; [scale] times a car there."""
  tt = t(d)
  w = f"({round(1.9 / 3.7 * LANE, 5)} * {s_of(tt)} * {scale})"
  h = f"(0.075 * {s_of(tt)} * {scale})"
  left = f"({x_of(lateral, tt)} - {w} / 2)"
  top = f"({y_of(tt)} - {h})"
  body_rect: dict = {
    "type": "rect",
    "when": when,
    "x": left,
    "y": top,
    "width": w,
    "height": h,
    "radius": f"{h} * 0.32",
    "fill": body,
    "glow": {"color": "#00000066", "radius": 0.02, "dy": 0.006},
  }
  if outline:
    body_rect.update({"stroke": outline, "strokeWidth": 0.004})
  layers: list[dict] = [
    body_rect,
    {
      "type": "rect",
      "when": when,
      "x": f"{left} + {w} * 0.16",
      "y": f"{top} + {h} * 0.06",
      "width": f"{w} * 0.68",
      "height": f"{h} * 0.4",
      "radius": f"{h} * 0.14",
      "fill": glass,
    },
  ]
  if lights:
    for side in (0.04, 0.72):
      layers.append(
        {
          "type": "rect",
          "when": when,
          "x": f"{left} + {w} * {side}",
          "y": f"{top} + {h} * 0.58",
          "width": f"{w} * 0.24",
          "height": f"{h} * 0.12",
          "radius": f"{h} * 0.05",
          "fill": "#E0303A",
        }
      )
  return layers


def lead_car(name: str) -> list[dict]:
  """openpilot's lead (lead, lead2) at its distance and side offset (left positive), a grey car."""
  return car(f"{name}.distance", f"(-{name}.yRel)", 1.5, LEAD_BODY, LEAD_GLASS, f"{name}.present")


def car_view() -> dict:
  """The card's bottom: the car view, a panel of its own."""
  distance = "{metric ? round(lead.distance) + ' m' : round(lead.distance * 3.28084) + ' ft'}"
  lead_t = t("lead.distance")
  return {
    "type": "group",
    "x": 0.045,
    "y": 0.4,
    "width": 0.91,
    "height": 0.575,
    "layers": [
      {"type": "rect", "x": 0, "y": 0, "width": 1, "height": 1, "radius": 0.05, "fill": VIEW},
      {"type": "group", "layers": road()},
      band(),
      {"type": "group", "layers": [*lead_car("lead2"), *lead_car("lead")]},
      # How far the lead is, to its right.
      {
        "type": "group",
        "when": "lead.present",
        "width": 0.3,
        "height": 0.045,
        "x": f"{x_of('(-lead.yRel)', lead_t)} + {round(1.9 / 3.7 * LANE, 5)} * {s_of(lead_t)} * 0.75 + 0.025",
        "y": f"{y_of(lead_t)} - 0.07 * {s_of(lead_t)}",
        "layers": [text(distance, 0, 0, 0.8, weight="semibold", color=FG2)],
      },
      # A car in a blind spot: a hint in that lane beside and behind, red.
      {
        "type": "group",
        "layers": [
          *car(-3.5, -3.7, 1.5, "#E8453CCC", "#7A1F1A", "blindspot.left", lights=False),
          *car(-3.5, 3.7, 1.5, "#E8453CCC", "#7A1F1A", "blindspot.right", lights=False),
        ],
      },
      # Your car: from behind, its glass roof blue.
      {"type": "group", "layers": car(-1, 0, 1.9, EGO_BODY, "#2F55C8", "true", outline=themed("#C5C9CF", "#00000000"))},
    ],
  }


def card() -> dict:
  """Down the left: the card, in the app's theme, the gauges over the car view."""
  return {
    "type": "group",
    "when": "design",
    "x": 0.018,
    "y": 0.035,
    "width": 0.4,
    "height": 0.93,
    "aspect": 0.6,
    "anchor": "topLeft",
    "layers": [
      {
        "type": "rect",
        "x": 0,
        "y": 0,
        "width": 1,
        "height": 1,
        "radius": 0.045,
        "fill": CARD,
        "glow": {"color": "#00000059", "radius": 0.03, "dy": 0.01},
      },
      *gauges(),
      car_view(),
    ],
  }


def overlay() -> dict:
  return {
    "format": 1,
    "level": 4,
    "id": "glass",
    "standalone": True,
    "design": {"name": "Glass"},
    "layers": [card()],
  }


def main() -> None:
  out = HERE / "overlay.json"
  out.write_text(json.dumps(overlay(), indent=2) + "\n")
  print(f"wrote {out.relative_to(HERE.parents[2])}")


if __name__ == "__main__":
  main()
