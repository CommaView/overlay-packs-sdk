"""
What the forks' raylib UIs do, as overlay expressions, for the official packs' builds (bluepilot/build-overlay.py and
dragonpilot-hud/build-overlay.py import it).

- filter_ms: openpilot's FirstOrderFilter as the app's smooth(). The filter steps alpha = dt / (rc + dt) of the way a
  UI frame, dt its frame time (1/20 s on the comma 3X, 1/60 on the comma four); smooth(x, ms) eases continuously,
  exp(-dt / ms) of the gap left after dt. They agree at each frame for ms = -dt / ln(1 - alpha), in milliseconds.
- blend_from_white: openpilot's blend_colors (selfdrive/ui/mici/onroad/__init__.py) from white to a colour whose red
  is 255 and blue 0, in HSV (raylib's ColorToHSV and ColorFromHSV): white is hue 0 and saturation 0, so the hue (hue x
  60 degrees) and the saturation go 0 to the colour's with the blend f, at full value, and opaque (ColorFromHSV's alpha
  is 255, whatever the two colours'): red 255, green 255 (1 - f (1 - hue f)), blue 255 (1 - f).
"""

import math

# The forks' UI frame times: tizi (the comma 3X) at 20 fps, the comma four at 60 (application.py's _DEFAULT_FPS).
DT_COMMA_3X = 1 / 20
DT_COMMA_4 = 1 / 60


def filter_ms(rc: float, dt: float) -> float:
  """FirstOrderFilter(rc, dt)'s time constant for smooth(), in ms to 0.1."""
  return round(-1000 * dt / math.log(1 - dt / (rc + dt)), 1)


def blend_from_white(hue: float, f: str) -> str:
  """blend_colors(white, the colour, f) as an rgba() expression. hue is the colour's green / 255 as raylib's float32
  works it out (so 200 is 0.7843136, 115 is 0.4509804); f an expression, from 0 to 1."""
  return f"rgba(255, 255 * (1 - {f} * (1 - {hue} * {f})), 255 * (1 - {f}))"
