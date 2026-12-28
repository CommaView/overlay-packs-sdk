"""
The runtime half of the BluePilot pack: what BluePilot (BluePilotDev/bluepilot, bp-7.0) adds to sunnypilot's onroad
screen that CommaView doesn't export, read the way BluePilot's own widgets read it. overlay.json
draws it. Each element follows the BluePilot setting that shows it on the comma's screen, so the app shows what the
driver chose there.

- Hybrid battery (selfdrive/ui/bp/onroad/hybrid_battery_gauge.py) and power flow (power_flow_gauge.py,
  bp/mici/onroad/powerflow_gauge.py): carStateBP.hybridBattery and .hybridDrive, from the Ford's cluster and battery
  CAN messages. FordPrefHybridBatteryStatus, FordPrefHybridPowerFlow.
- Brake lights (hud_renderer_bp.py, _brakes_on): carStateBP.brakeLightStatus. ShowBrakeStatus.
- The lateral mode letter, A / C / OP (_draw_lateral_control_overlay): controllerStateBP.activeLateralMode, sent
  only on Ford BluePilot cars. BpShowLateralControl.
- The confidence ball (bp/mici/onroad/confidence_ball_bp.py): the stock ConfidenceBall's filter over
  modelV2.meta.disengagePredictions, kept here frame by frame as the widget keeps it. BPShowConfidenceBall (comma 3X;
  the comma four always draws it).
- The blind spot screen edges (blindspot_renderer.py): their setting, and whether carState is valid (BluePilot neither
  draws them nor steps their filters otherwise); overlay.json reads the app's blindspot. ShowBlindspotOverlay.
- The radar lead overlay (chevron_metrics_bp.py): each lead's distance, speed and time gap, whether radar or vision
  sees it, its close-range layout (under 100 ft, until 125 ft), its fade-in and its sizes at the overlay's size
  (overlay.json sizes each box to its text with textWidth); where ModelRendererBP places each lead, its distance and
  offset smoothed (rc 0.4 s and 0.5 s), and the chevron's size there. With the overlay off, BluePilot's own lead
  chevrons (model_renderer_bp.py _draw_lead_indicator): the same smoothed place, radar or vision, and the fill's alpha.
  FordPrefShowRadarLeadOverlay, FordPrefRadarOverlaySize (comma 3X).
- The comma 3X's gauge layout (augmented_road_view_bp.py _render_gauges): where the battery, the power flow bar, their
  shared container and the torque strip sit, at FordPrefHybridDriveGaugeSize, beside the confidence-ball strip or not,
  with sunnypilot's TorqueBar and its Developer UI (DevUIInfo: the gauges 60 px higher with it at the bottom, the bar
  0.85 as wide with it at the right); and the filters BluePilot steps them with, stepped here in observe() as often a
  UI frame as BluePilot's widgets step them, and held while they don't. Each x and width is sent as a + b x the battery's box width, which overlay.json
  measures (textWidth, overlay level 3): its SoC text's width is BluePilot's measure. FordPrefGaugeStyle 1 (with the
  power flow on) is the arched style (_render_gauges_arched): its scale, turn and torque strip.
- The wheel's turn with the steering (exp_button_bp.py, the comma four's hud_renderer_bp.py): BPAnimateSteeringWheel.
- The comma four's lower-right complication (bp/mici/onroad/complication.py): mici_complication picks lead speed,
  speed, lead distance or time to lead, and it fades over 3 s after the lead goes.

requiresModules names BluePilot's blindspot_renderer, which both of its road views import, so the pack costs nothing
on another fork.

SDK 1 (docs/extensions.md).
"""

import math
from typing import Any

MS_TO_KPH = 3.6
MS_TO_MPH = 2.236936
M_TO_FT = 3.28084
# BluePilot's power flow scale: throttleDemandPercent over this is a full bar.
POWER_FLOW_FULL = 102.0
# The confidence ball's filter (selfdrive/ui/mici/onroad/confidence_ball.py): from -0.5, rc 0.5 s.
CONFIDENCE_START = -0.5
CONFIDENCE_RC = 0.5
# ChevronMetricsBP's close-range layout: on under 100 ft, off above 125 ft.
CLOSE_ON = 30.48
CLOSE_OFF = 38.10
# MiciComplication: a value fades out over this long after the lead goes.
COMPLICATION_FADE = 3.0
# BluePilot's widgets step their filters once a UI frame, with dt 1 / gui_app.target_fps: 20 on the comma 3X, 60 on
# the others (system/ui/lib/application.py _DEFAULT_FPS). observe() runs every UI frame, so it steps them there.
APPLICATION = "openpilot.system.ui.lib.application"
DEVICE_FPS = {"tizi": 20}
DEFAULT_FPS = 60
# raylib draws Inter at size * FONT_SCALE from its atlas: a line box of 1.16 x the size, an em of 0.9585 x it (the em
# overlay.json's textWidth measures at, in px).
FONT_SCALE = 1.16
INTER_EM = FONT_SCALE * 2816 / 3408
# ChevronMetricsBP's overlay sizes (model_renderer_bp.py OVERLAY_SCALE_FACTORS).
OVERLAY_SCALES = {0: 0.6, 1: 1.0, 2: 1.5}
# BluePilot's lead overlay and its renderer, which BluePilot 7.1 (bp-current at e2032cfd, on openpilot v0.11.3) changed:
# its triangle is max(72, int(128 x size)) px tall (7.0's 40) with the lead's source symbol in it, the row placed with its
# middle box on the lead (up close, centred on the road view), and a vision lead's place smoothed sideways at 0.2 s
# with the overlay on (VISION_OVERLAY_LATERAL_SMOOTHING_S). Read from BluePilot's own modules where the UI loaded them.
CHEVRON_METRICS = "openpilot.selfdrive.ui.bp.onroad.chevron_metrics_bp"
MODEL_RENDERER = "openpilot.selfdrive.ui.bp.onroad.model_renderer_bp"
CHEVRON_H_70 = 40
# 7.1's sideways smoothing of a vision lead with the overlay on, where the UI hasn't loaded ModelRendererBP.
VISION_LATERAL_RC_71 = 0.2
# The calibration's service, openpilot 0.11's name (BluePilot 7.1) and the one before (7.0).
CALIBRATIONS = ("extrinsicsCalibration", "liveCalibration")
# ChevronMetricsBP draws the second lead too when it's this much farther or nearer than the first.
SECOND_LEAD_APART = 3.0
# The driver-monitor icon's centre in the comma 3X's content rect (2160 x 1080 less the 30 px border):
# UI_BORDER_SIZE + BTN_SIZE / 2 above its bottom, which BluePilot centres its gauges on (_get_dm_center_y).
DM_CENTER_Y = 1020.0 - (30 + 192 // 2)
# sunnypilot's Developer UI (DevUIInfo, DeveloperUiState): off, bottom, right, both. At the bottom the icon, and the
# gauges with it, sit get_bottom_dev_ui_offset() = 60 px higher; at the right the power flow bar is 0.85 as wide
# (PowerFlowGauge.get_gauge_rect).
DEV_UI_BOTTOM = (1, 3)
DEV_UI_RIGHT = (2, 3)
DEV_UI_BOTTOM_OFFSET = 60
DEV_UI_RIGHT_WIDTH = 0.85
# The confidence-ball strip's width (ConfidenceBallTiciBP.BALL_WIDTH + BALL_BORDER_MARGIN), the HUD's offset for it.
BALL_OFFSET = 105 + 15
# hybrid_battery_gauge.py: GAUGE_SIZE_HEIGHTS less its padding over its natural height (50 + 8 + 2 * 53 + 12).
BATTERY_SCALES = {1: (120 - 30) / 176.0, 2: (155 - 30) / 176.0}
# power_flow_gauge.py SIZE_PRESETS: width of the content, height, font size.
FLOW_PRESETS = {1: (0.32, 125, 28), 2: (0.38, 160, 32)}
# The shared container's padding, the gap between the gauges, the torque strip's height and gap.
SHARED_PADDING = 8
SHARED_GAP = 10
STRIP_ALLOCATION = 11 + 3
# The filters' time constants: the power flow bar's FirstOrderFilter(0, 0.05, dt), the battery fill's
# FirstOrderFilter(50, 50, 10 dt), the brackets' BounceFilter(1.0, 0.08, dt, bounce=3).
FLOW_RC = 0.05
SOC_RC = 50.0
SOC_DT_FRAMES = 10
BRACKET_RC = 0.08
# ModelRendererBP._update_leads: each lead's dRel, yRel and vRel through FirstOrderFilter(raw, rc, dt), started afresh
# at its first value each time the lead appears.
LEAD_RCS = (0.4, 0.5, 0.3)
# The lateral modes controllerStateBP.activeLateralMode names, as BluePilot letters them.
LATERAL_LETTERS = {"angle": "A", "curvature": "C", "openpilot": "OP"}
# ctx.status as the runtime names it (latOnly, longOnly: _status_mode_name); the UI's own spelling too.
LATERAL_STATUSES = ("latOnly", "lat_only")
LONGITUDINAL_STATUSES = ("longOnly", "long_only")


def _number(value, default=0.0):
  try:
    number = float(value)
  except (TypeError, ValueError):
    return default
  return number if math.isfinite(number) else default


def _max(values) -> float:
  # As the stock ball's max(probs or [1]): no predictions is no confidence.
  try:
    return max((_number(value) for value in values), default=1.0)
  except TypeError:
    return 1.0


def _flow_border(value: float, ev: bool, hybrid: bool) -> str:
  # PowerFlowGauge.get_border_color, from its filtered value.
  return "#00FF7FB4" if value < -0.01 else "#1E90FFB4" if ev else "#6495EDB4" if hybrid else "#4682B4A0"


def _alpha(rc: float, dt: float) -> float:
  # FirstOrderFilter's alpha.
  return dt / (rc + dt)


class _Bounce:
  # openpilot's BounceFilter(1.0, 0.08, dt, bounce=3), PowerFlowGauge's bracket scale.
  def __init__(self):
    self.x = 1.0
    self.velocity = 0.0

  def update(self, target: float, dt: float) -> None:
    self.x += _alpha(BRACKET_RC, dt) * (target - self.x)
    self.velocity += (target - self.x) * 3 * (dt / (1.0 / 60.0)) * dt
    self.velocity *= 1.0 - _alpha(0.15, dt)
    if abs(self.velocity) < 1e-3:
      self.velocity = 0.0
    self.x += self.velocity


def _hybrid_data(bp):
  """carStateBP as BluePilot's gauges read it: (battery, drive, soc, value, threshold). battery and drive are its
  hybridBattery and hybridDrive while dataAvailable, else None; soc the battery's charge (socActual, 0-100), read
  whether or not it's available, as the arched battery's filter reads it; value the demand, -1 (regen) to 1, as
  the power flow bar has it (throttleDemandPercent / 102); threshold the engine's start, %."""
  battery = getattr(bp, "hybridBattery", None)
  drive = getattr(bp, "hybridDrive", None)
  soc = max(0.0, min(_number(getattr(battery, "socActual", 0.0)), 100.0))
  value = max(-1.0, min(_number(getattr(drive, "throttleDemandPercent", 0.0)) / POWER_FLOW_FULL, 1.0))
  threshold = _number(getattr(drive, "throttleThresholdPercent", 0.0))
  return (
    battery if getattr(battery, "dataAvailable", False) else None,
    drive if getattr(drive, "dataAvailable", False) else None,
    soc,
    value,
    threshold,
  )


def _lead_geo(scale: float, layout_71: bool) -> dict:
  # ChevronMetricsBP's sizes at the overlay's size, px: the box's height and border, the triangle's gap to the boxes,
  # the text's em and line box, the box's pad and the gap between boxes; the triangle's height (40 on 7.0, max(72,
  # int(128 x size)) on 7.1), and 7.1's source symbol's size, min(78 x size, 0.6 x the triangle) (0 on 7.0, which draws
  # none), nudged iconDy toward the apex for radar.
  font = int(60 * scale)
  pad = int(12 * scale)
  border = max(2, int(6 * scale))
  chevron_h = max(72, int(128 * scale)) if layout_71 else CHEVRON_H_70
  return {
    "bh": round(font * FONT_SCALE + 2 * pad, 2),
    "bw": border,
    "gap": border / 2 + 1,
    "em": round(font * INTER_EM, 4),
    "line": round(font * FONT_SCALE, 2),
    "pad": pad,
    "sp": int(15 * scale),
    "chevH": chevron_h,
    "icon": round(min(78 * scale, chevron_h * 0.6), 2) if layout_71 else 0,
    "iconDy": round(6 * scale, 2),
  }


def _across(k: float, cx: float, lo: float, hi: float, boxes: int) -> dict:
  # How overlay.json places a lead's group across (leads()): the row's middle k x (first - last text width) left of the
  # lead (up close, cx px left of the view's middle), kept lo px from the content's left and hi from its right, its
  # width its texts' + boxes px.
  return {"k": k, "cx": cx, "lo": lo, "hi": round(hi, 2), "boxes": boxes}


def _calibration(ctx) -> str:
  # The calibration service this UI subscribes to, as ModelRendererBP reads it: extrinsicsCalibration from openpilot
  # 0.11 (BluePilot 7.1), else liveCalibration (7.0).
  try:
    return CALIBRATIONS[0] if CALIBRATIONS[0] in ctx.ui_state.sm.recv_frame else CALIBRATIONS[1]
  except (AttributeError, TypeError):
    return CALIBRATIONS[1]


def _field_names(message) -> tuple:
  # A capnp message's field names (its schema's), none for anything else.
  try:
    return tuple(message.schema.fieldnames)
  except (AttributeError, TypeError, ValueError):
    return ()


def _lead_present(lead) -> bool:
  # A radarState lead's present (openpilot 0.11, BluePilot 7.1), else its status (BluePilot 7.0).
  if lead is None:
    return False
  names = _field_names(lead)
  if names:
    return bool(lead.present if "present" in names else lead.status if "status" in names else False)
  present = getattr(lead, "present", None)
  return bool(present if present is not None else getattr(lead, "status", False))


def _car_state_valid(ctx) -> bool:
  # sm.valid['carState'], as BlindspotRenderer reads it.
  try:
    return bool(ctx.ui_state.sm.valid["carState"])
  except (AttributeError, KeyError, TypeError):
    return False


class Extension:
  def __init__(self):
    self._confidence = CONFIDENCE_START
    self._last_time = None
    self._close = False
    self._complication_seen = None
    self._complication_value = None
    self._complication_kind = 0
    self._cluster_seen = False
    # BluePilot's own filters, stepped every UI frame in observe() as its widgets step them, each held while its
    # widget doesn't step it: the flat power flow bar's (from 0), its brackets', the flat battery's fill (from 50 %)
    # and the arched battery's (its own widget, from 50 %), the lead overlay's fade, and each lead's smoothed dRel,
    # yRel and vRel (None while that lead is away).
    self._flow = 0.0
    self._bracket = _Bounce()
    self._soc = 50.0
    self._soc_arched = 50.0
    self._lead_alpha = 0.0
    self._lead_filters: list = [None, None]
    # This frame's radarState leads and lead overlay setting, read once in observe() for payload() too.
    self._frame_leads: tuple = (None, None)
    self._overlay_on = True
    # Whether BluePilot draws 7.1's lead overlay (None until its module is loaded).
    self._layout_71: bool | None = None

  @staticmethod
  def _fps(ctx) -> int:
    # gui_app.target_fps, which BluePilot's filters take their dt from; by the device where it can't be read.
    app = getattr(ctx.module(APPLICATION), "gui_app", None)
    try:
      fps = int(getattr(app, "target_fps", 0))
    except (TypeError, ValueError):
      fps = 0
    return fps if fps > 0 else DEVICE_FPS.get(ctx.device, DEFAULT_FPS)

  @staticmethod
  def _radar_leads(radar):
    # radarState's two leads where present; none without a message. openpilot 0.11 renamed the lead's status to present
    # (BluePilot 7.1 reads lead.present, 7.0 lead.status): whichever this schema has.
    one, two = (getattr(radar, name, None) for name in ("leadOne", "leadTwo"))
    return (one if _lead_present(one) else None), (two if _lead_present(two) else None)

  def _lead_layout(self, ctx, lead) -> bool:
    # Whether this BluePilot is 7.1, which draws 7.1's lead overlay (the source symbol in a taller triangle, the row on
    # the middle box): its ChevronMetricsBP loads the symbols' textures in __init__ (read where the UI has loaded the
    # module), or its radarState lead has present (openpilot 0.11) rather than status (where the UI hasn't: the comma
    # four's UI). Known once either says 7.1 or a lead has been seen; until then 7.0's, and asked again.
    if self._layout_71 is not None:
      return self._layout_71
    metrics = getattr(ctx.module(CHEVRON_METRICS), "ChevronMetricsBP", None)
    init = getattr(getattr(metrics, "__init__", None), "__code__", None)
    if init is not None and "_radar_source_icon" in init.co_names:
      self._layout_71 = True
    elif lead is not None:
      self._layout_71 = "present" in _field_names(lead)
    else:
      return False
    return self._layout_71

  def _lateral_rc(self, ctx, lead) -> float:
    # ModelRendererBP's sideways smoothing of a lead's place: 7.1 follows a vision lead faster with the overlay on, at
    # its module's VISION_OVERLAY_LATERAL_SMOOTHING_S where the UI loaded it, else 7.1's 0.2 s (the comma four's UI).
    if not self._overlay_on or bool(getattr(lead, "radar", False)) or not self._lead_layout(ctx, lead):
      return LEAD_RCS[1]
    vision_rc = getattr(ctx.module(MODEL_RENDERER), "VISION_OVERLAY_LATERAL_SMOOTHING_S", VISION_LATERAL_RC_71)
    return _number(vision_rc, VISION_LATERAL_RC_71)

  def observe(self, ctx) -> None:
    # The confidence ball's filter, every frame as the widget steps it.
    dt = 0.0 if self._last_time is None else max(0.0, min(ctx.now - self._last_time, 0.5))
    self._last_time = ctx.now
    target = CONFIDENCE_START
    # The latest model message this drive, as the stock ball follows it (valid or not).
    model = ctx.service("modelV2")
    # As the stock ball: down while disengaged; engaged and override (which only paints it white) both follow the model.
    if model is not None and ctx.status not in ("disengaged", "unknown"):
      predictions = getattr(getattr(model, "meta", None), "disengagePredictions", None)
      steer = 1.0 - _max(getattr(predictions, "steerOverrideProbs", ()))
      brake = 1.0 - _max(getattr(predictions, "brakeDisengageProbs", ()))
      target = (
        steer if ctx.status in LATERAL_STATUSES else brake if ctx.status in LONGITUDINAL_STATUSES else steer * brake
      )
    if dt > 0.0:
      self._confidence += _alpha(CONFIDENCE_RC, dt) * (target - self._confidence)
    # BluePilot's other filters, a step a frame at its dt.
    frame = 1.0 / self._fps(ctx)
    self._step_hybrid(ctx, frame)
    self._step_leads(ctx, frame)

  def _step_hybrid(self, ctx, frame: float) -> None:
    # AugmentedRoadViewBP._render_gauges, each frame: the filters of the widgets it draws, as often as it steps them.
    show_battery = ctx.param("FordPrefHybridBatteryStatus", kind="bool", default=False)
    show_flow = ctx.param("FordPrefHybridPowerFlow", kind="bool", default=False)
    if not (show_battery or show_flow):
      return
    battery, drive, soc, value, threshold = _hybrid_data(ctx.service("carStateBP"))
    # The fill's animated charge, either style's: FirstOrderFilter(50, 50, 10 dt), from 50 %, about 5 s behind on the
    # comma 3X.
    soc_alpha = _alpha(SOC_RC, SOC_DT_FRAMES * frame)
    if show_flow and drive is not None and ctx.param("FordPrefGaugeStyle", kind="int", default=0) == 1:
      # The arched style (_render_gauges_arched) steps its battery's filter in its _update_state(), hidden or not
      # (it reads socActual whether or not it's available), and again in render()'s while the battery shows. Its power
      # flow's FirstOrderFilter(0, 0, ...) passes the demand through (overlay.json draws flow.value). The flat
      # widgets aren't drawn, so their filters hold.
      for _ in range(2 if show_battery and battery is not None else 1):
        self._soc_arched += soc_alpha * (soc - self._soc_arched)
      return
    # The flat style: each gauge's filters step once a frame while it shows (render_at's _update_state; the power flow
    # bar's returns early while it's hidden, and a hidden battery isn't drawn), held otherwise.
    if show_battery and battery is not None:
      self._soc += soc_alpha * (soc - self._soc)
    if show_flow and drive is not None:
      # The comma 3X's bar steps the demand through FirstOrderFilter(0, 0.05) and its brackets swell toward 1.3
      # (BounceFilter) while the demand is within 5 % of the engine's threshold.
      self._flow += _alpha(FLOW_RC, frame) * (value - self._flow)
      self._bracket.update(1.3 if threshold > 0 and abs(abs(value * 100) - threshold) < 5.0 else 1.0, frame)

  def _step_leads(self, ctx, frame: float) -> None:
    # radarState while it's valid (fresh), as ModelRendererBP reads it.
    radar = ctx.service("radarState") if ctx.fresh("radarState") else None
    one, two = self._frame_leads = self._radar_leads(radar)
    self._overlay_on = overlay = ctx.param("FordPrefShowRadarLeadOverlay", kind="bool", default=True)
    # ModelRendererBP._render steps the leads' filters and draws the lead status only while it draws (modelV2 and the
    # calibration received this drive: 7.0's liveCalibration, 7.1's extrinsicsCalibration), radarState is
    # valid, and it draws lead indicators (openpilot longitudinal or the overlay on): otherwise all of them hold, a
    # radarState dropout included.
    if (
      radar is None
      or ctx.service("modelV2") is None
      or ctx.service(_calibration(ctx)) is None
      or not (overlay or getattr(ctx.ui_state, "has_longitudinal_control", False))
    ):
      return
    # _update_leads: each lead's place smoothed, from its first value each time it appears; stepped when the model or
    # radarState has a new message, as BluePilot steps it.
    sm = getattr(ctx.ui_state, "sm", None)
    updated = getattr(sm, "updated", None)
    try:
      step = updated is None or bool(updated.get("modelV2") or updated.get("radarState"))
    except AttributeError:
      step = True
    for i, lead in enumerate((one, two)):
      filters = self._lead_filters[i]
      if lead is None:
        if step:
          self._lead_filters[i] = None
        continue
      raw = [_number(getattr(lead, name, 0.0)) for name in ("dRel", "yRel", "vRel")]
      if filters is None:
        if step:
          self._lead_filters[i] = raw
      elif step:
        rcs = (LEAD_RCS[0], self._lateral_rc(ctx, lead), LEAD_RCS[2])
        self._lead_filters[i] = [x + _alpha(rc, frame) * (r - x) for x, r, rc in zip(filters, raw, rcs, strict=True)]
    # ChevronMetricsBP.draw_lead_status: the overlay's fade (+0.1 a frame while there's a lead, -0.05 otherwise), and,
    # while it draws (the overlay or sunnypilot's chevron metrics on, and not faded out), its close-range layout by the
    # closer lead (on under 100 ft, off over 125 ft).
    present = [lead for lead in (one, two) if lead is not None]
    self._lead_alpha = min(1.0, self._lead_alpha + 0.1) if present else max(0.0, self._lead_alpha - 0.05)
    drawn = overlay or getattr(ctx.ui_state, "chevron_metrics", 0) != 0
    if present and drawn and self._lead_alpha > 0.0:
      closest = min(_number(getattr(lead, "dRel", 0.0)) for lead in present)
      self._close = closest < CLOSE_ON or (self._close and closest <= CLOSE_OFF)

  def _hybrid(self, ctx) -> dict:
    # As BluePilot's gauges: received this drive and dataAvailable (carStateBP's valid follows CAN's, which they don't
    # wait on).
    bp = ctx.service("carStateBP")
    battery, drive, soc, value, threshold = _hybrid_data(bp)
    brake = getattr(bp, "brakeLightStatus", None)
    out: dict[str, Any] = {
      "battery": None,
      "flow": None,
      "brakeLights": bool(getattr(brake, "dataAvailable", False) and getattr(brake, "brakeLightsOn", False)),
    }
    if battery is not None:
      amps = _number(getattr(battery, "ampsActual", 0.0))
      # Its figures as BluePilot prints them, truncated: f"{int(soc)}%", f"{int(volts)}V", f"{int(amps):+d}A"; the
      # fill's and the amps' colours from the values themselves (19.96 % is still under 20, -0.6 A still drawing).
      out["battery"] = {
        "soc": round(soc, 2),
        "socText": f"{int(soc)}%",
        "voltsText": f"{int(_number(getattr(battery, 'voltActual', 0.0)))}V",
        "amps": round(amps, 2),
        "ampsText": f"{int(amps):+d}A",
        # The arched style's, unsigned (its colour says which way).
        "ampsAbsText": f"{int(abs(amps))}A",
        # The fill's animated charge, the flat battery's (observe() steps it; payload() sends the arched one's in the
        # arched style).
        "fill": round(self._soc, 2),
      }
    if drive is not None:
      mode = str(getattr(drive, "powerFlowMode", "") or "")
      reason = str(getattr(drive, "engineOnReason", "") or "")
      ev = "Electric" in mode
      out["flow"] = {
        # -1 (regen) to 1 (full demand), as the gauge's bar; the comma four's edge bar and ring draw it as it is, the
        # comma 3X's bar as its filter has it (observe() steps it).
        "value": round(value, 3),
        "smooth": round(self._flow, 3),
        # In electric drive, the demand at which the engine starts, 0-1 of the bar.
        "threshold": round(max(0.0, min(threshold / 100.0, 1.0)), 3),
        "ev": ev,
        "hybrid": "Hybrid" in mode,
        "text": "  |  ".join(part for part in (mode, reason) if part),
        # The arched style sets each along its half of the arch.
        "mode": mode,
        "reason": reason,
        # The EV brackets' reach along the bar and depth, px: int(12 * scale), int(8 * scale).
        "bracket": [int(12 * self._bracket.x), int(8 * self._bracket.x)],
        "border": _flow_border(self._flow, ev, "Hybrid" in mode),
        # The comma four's alternate style: a ring round the wheel in place of the bar up the left edge.
        "ring": ctx.param("FordPrefHybridPowerFlowAlternate", kind="bool", default=False),
      }
    return out

  def _gauges(self, battery, flow, ball: bool, size: int, strip: bool, dev_ui: int = 0):
    # AugmentedRoadViewBP._render_gauges, flat style, in the comma 3X's content rect (px): the battery's background box,
    # the power flow bar and the container round them, centred on the driver-monitor icon (60 px higher with the
    # Developer UI at the bottom), with the torque strip at its top while sunnypilot's TorqueBar is on. None while
    # neither gauge shows. Each x and width is [a, b, c], a + b x
    # the battery's box width (155 s and its SoC text as BluePilot measures it, which overlay.json measures with
    # textWidth at socEm) + c x the content's width (2100 px on the comma 3X; overlay.json's WPX on a view of another
    # shape, as the bar is 0.32 of it and centred on it): bat [x, y], pf [x, y, w, h], box [x, y, w, h] and strip
    # [x, y, w], each x and w a triple. Each y is px from the content's top at its 1020 px height (the gauges are placed
    # from its bottom: overlay.json moves them with it).
    if battery is None and flow is None:
      return None
    s = BATTERY_SCALES[size]
    ball_offset = BALL_OFFSET if ball else 0
    dm_center_y = DM_CENTER_Y - (DEV_UI_BOTTOM_OFFSET if dev_ui in DEV_UI_BOTTOM else 0)
    alloc = STRIP_ALLOCATION if strip else 0
    out: dict[str, Any] = {
      "size": size,
      "s": round(s, 6),
      "glow": 4,
      "border": None,
      "strip": None,
      "bat": None,
      "pf": None,
      "socEm": None,
    }
    if battery is not None:
      va_font = max(14, int(53 * s))
      soc_font = max(14, int(48 * s))
      bg_h = 100 * s + 2 * va_font
      # Beside the driver-monitor icon: content x + ball offset + 250 + 40 s, less a quarter of the battery and 5,
      # less its padding.
      bg_x = ball_offset + 245 + 2.5 * s
      out["bh"] = round(bg_h, 2)
      out["fillW"] = int(90 * s * battery["fill"] / 100.0)
      out["socEm"] = round(soc_font * INTER_EM, 4)
    if flow is not None:
      ratio, pf_h, _ = FLOW_PRESETS[size]
      # PowerFlowGauge.get_gauge_rect: 0.85 as wide with the Developer UI at the right, then 0.92 beside the ball strip.
      # The bar's width and its left as fractions of the content's width (pr, mid).
      pr = ratio * (DEV_UI_RIGHT_WIDTH if dev_ui in DEV_UI_RIGHT else 1.0) * (0.92 if ball else 1.0)
      mid = (1 - pr) / 2
      out["barH"] = int(pf_h * 0.4) - 16
      out["border"] = flow["border"]
    if battery is not None and flow is not None:
      # Both in one container centred on the content, from (W - (width + 10 + pr W)) / 2 of its width W.
      left = -SHARED_GAP / 2
      content_h = max(bg_h, pf_h)
      top = dm_center_y - (content_h + alloc) / 2
      out["bat"] = [[left, -0.5, mid], top + alloc + (content_h - bg_h) / 2]
      out["pf"] = [[left + SHARED_GAP, 0.5, mid], top + alloc, [0, 0, pr], pf_h]
      out["box"] = [
        [left - SHARED_PADDING, -0.5, mid],
        top - SHARED_PADDING,
        [SHARED_GAP + 2 * SHARED_PADDING, 1, pr],
        content_h + alloc + 2 * SHARED_PADDING,
      ]
      strip_rect = [[left, -0.5, mid], top, [SHARED_GAP, 1, pr]]
    elif flow is not None:
      top = dm_center_y - (pf_h + alloc) / 2
      out["pf"] = [[0, 0, mid], top + alloc, [0, 0, pr], pf_h]
      out["box"] = [
        [-SHARED_PADDING, 0, mid],
        top - SHARED_PADDING,
        [2 * SHARED_PADDING, 0, pr],
        pf_h + alloc + 2 * SHARED_PADDING,
      ]
      strip_rect = [[0, 0, mid], top, [0, 0, pr]]
    elif strip:
      top = dm_center_y - (bg_h + alloc) / 2
      out["bat"] = [[bg_x, 0, 0], top + alloc]
      out["box"] = [
        [bg_x - SHARED_PADDING, 0, 0],
        top - SHARED_PADDING,
        [2 * SHARED_PADDING, 1, 0],
        bg_h + alloc + 2 * SHARED_PADDING,
      ]
      out["border"] = "#78787864"
      strip_rect = [[bg_x, 0, 0], top, [0, 1, 0]]
    else:
      # The battery alone draws its own background box, a glow 4 s round it, and no border.
      out["bat"] = [[bg_x, 0, 0], dm_center_y - bg_h / 2]
      out["box"] = [[bg_x, 0, 0], dm_center_y - bg_h / 2, [0, 1, 0], bg_h]
      out["glow"] = 4 * s
      strip_rect = None
    if strip and strip_rect is not None:
      out["strip"] = strip_rect
    for key in ("bat", "pf", "box", "strip"):
      if out[key] is not None:
        out[key] = [[round(v[0], 2), v[1], round(v[2], 6)] if isinstance(v, list) else round(v, 2) for v in out[key]]
    out["glow"] = round(out["glow"], 2)
    return out

  def _arched(self, battery, size: int, strip: bool) -> dict:
    # AugmentedRoadViewBP._render_gauges_arched (FordPrefGaugeStyle 1, with the power flow on): the power flow's arch and
    # the battery's segment left of it, at 0.75 for gauge size 1 and 1.0 for 2 (clamped to them), turned 2 degrees
    # clockwise while the battery shows. Its texts' sizes: int(51 s), and the volts' and amps' int(51 s x 0.9). With
    # sunnypilot's TorqueBar, the torque strip along its top (render_strip_arched).
    s = 0.75 if min(max(size, 1), 2) == 1 else 1.0
    return {
      "s": s,
      "rot": 2 if battery is not None else 0,
      "battery": battery is not None,
      "strip": strip,
      "vaEm": round(int(51 * s * 0.9) * INTER_EM, 4),
      "gap": int(5 * s),
    }

  def _lateral(self, ctx):
    if not ctx.fresh("controllerStateBP", timeout=1.0):
      return None
    mode = getattr(ctx.service("controllerStateBP"), "activeLateralMode", None)
    return LATERAL_LETTERS.get(str(mode), "OP") if mode is not None else None

  def _place(self, i: int, scale: float) -> dict:
    # Where ModelRendererBP draws lead i: at its smoothed dRel and yRel (overlay.json pins a group to the road there,
    # its point clamped as _update_lead_vehicle clamps the chevron's), and the chevron's size there,
    # clip(750 / (d / 3 + 30), 15, 30) x 2.35 x the overlay's size, px.
    d, y, _ = self._lead_filters[i]
    sz = max(15.0, min((25 * 30) / (d / 3 + 30), 30.0)) * 2.35 * scale
    return {"d": round(d, 3), "y": round(y, 3), "sz": round(sz, 2)}

  def _chevrons(self, ctx, scale: float) -> list:
    # ModelRendererBP._draw_lead_indicator with the overlay off: each lead's chevron at its smoothed place, blue for
    # radar and red for vision (radar from radarState's own flag), its fill's alpha int(255 x ...) from the smoothed
    # distance and speed: solid as the lead closes within 40 m and while it's slower.
    out = []
    for i, lead in enumerate(self._frame_leads):
      if lead is None or self._lead_filters[i] is None:
        continue
      d, _, v = self._lead_filters[i]
      fill = 0.0
      if d < 40.0:
        fill = 255 * (1.0 - d / 40.0) + (255 * (-v / 10.0) if v < 0 else 0.0)
      alpha = round(int(min(fill, 255.0)) / 255, 4)
      place = self._place(i, scale)
      out.append(
        {
          "chevron": True,
          **place,
          "radar": bool(getattr(lead, "radar", False)),
          "fill": alpha,
          # Where overlay.json keeps it across (leads()): its point from 30 px left of the content to 30 + sz / 2 short
          # of its right; no text, so no row.
          "texts": ["", "", ""],
          "all": "",
          "close": False,
          **_across(0.0, 0.0, -30.0, 30.0 + place["sz"] / 2, 0),
        }
      )
    return out

  def _leads(self, ctx, metric: bool, scale: float) -> dict:
    # ChevronMetricsBP.draw_lead_status: the first lead's overlay, the second's where it's more than 3 m from the
    # first, each at its lead's place, or, while the closer is under 100 ft (until 125 ft), both at the top of the road,
    # the second drawn over the first, each with its own triangle and colour. Faded in and out (observe() steps it).
    # Its sizes at the overlay's size; overlay.json sizes each box to its text (textWidth at em, in Inter SemiBold) and
    # 2 x pad. Sent as a list overlay.json repeats a group over, in BluePilot's order.
    one, two = self._frame_leads
    car = ctx.service("carState")
    v_ego = _number(getattr(car, "vEgo", 0.0)) if car is not None else 0.0
    pad = int(12 * scale)
    layout_71 = self._lead_layout(ctx, one or two)
    # Where overlay.json keeps the row across (leads()): 7.1's middle box on the lead, 20 px inside the content either
    # side, centred up close; 7.0's row centred on the lead, from 20 px left of the content to 50 px short of its
    # right, up close centred 30 px left of the content's middle. The row's 6 pads and 2 gaps beside its texts.
    across = (
      _across(0.5, 0.0, 20.0, 20.0, 6 * pad + 2 * int(15 * scale))
      if layout_71
      else _across(0.0, 30.0, -10.0, 50.0, 6 * pad + 2 * int(15 * scale))
    )

    def boxes(i, lead):
      # Its figures from the lead's own (unsmoothed) dRel and vRel, as ChevronMetricsBP prints them.
      distance = _number(getattr(lead, "dRel", 0.0))
      speed = max(0.0, (_number(getattr(lead, "vRel", 0.0)) + v_ego) * (MS_TO_KPH if metric else MS_TO_MPH))
      gap = distance / v_ego if distance > 0 and v_ego > 0 else 0.0
      texts = [
        f"{max(0.0, distance) * (1.0 if metric else M_TO_FT):.0f} {'m' if metric else 'ft'}",
        f"{speed:.0f} {'km/h' if metric else 'mph'}",
        f"{gap:.1f} s" if 0 < gap < 200 else "---",
      ]
      # "all": the three run together, whose width (Inter has no kerning) is the three boxes' text: the row's.
      return {
        "chevron": False,
        "texts": texts,
        "all": "".join(texts),
        "radar": bool(getattr(lead, "radar", False)),
        "close": self._close,
        **self._place(i, scale),
        **across,
      }

    apart = (
      abs(_number(getattr(one, "dRel", 0.0)) - _number(getattr(two, "dRel", 0.0))) if one is not None else math.inf
    )
    shown = [(0, one), (1, two if apart > SECOND_LEAD_APART else None)]
    return {
      "leads": [boxes(i, lead) for i, lead in shown if lead is not None and self._lead_filters[i] is not None],
      "leadAlpha": round(self._lead_alpha, 2),
      "leadGeo": _lead_geo(scale, layout_71),
    }

  def _complication(self, ctx, kind: int, metric: bool, hide_speed: bool):
    # MiciComplication: 1 lead speed, 2 speed, 3 lead distance, 4 time to lead.
    car = ctx.service("carState")
    if kind != self._complication_kind:
      # Another complication picked: the last one's value and fade go with it.
      self._complication_kind, self._complication_seen, self._complication_value = kind, None, None
    if kind not in (1, 2, 3, 4) or car is None:
      return None
    # MiciComplication reads vEgoCluster alone.
    cluster = _number(getattr(car, "vEgoCluster", 0.0))
    speed_unit = MS_TO_KPH if metric else MS_TO_MPH
    lead = self._frame_leads[0]
    gear = str(getattr(car, "gearShifter", ""))
    present = lead is not None and gear not in ("park", "reverse")
    v_rel = _number(getattr(lead, "vRel", 0.0)) if present else 0.0
    distance = _number(getattr(lead, "dRel", 0.0)) if present else 0.0
    if kind == 2:
      # The speed, always shown (at full alpha), but BluePilot respects "Speedometer: Hide from Onroad Screen"
      # (HideVEgoUI) here too.
      if hide_speed:
        return None
      self._complication_value = {
        "text": str(round(max(0.0, cluster * speed_unit))),
        "unit": "km/h" if metric else "mph",
        "color": "#FFFFFFDC",
      }
      self._complication_seen = ctx.now
    # The time to the lead shows only while the lead pulls away, fading 3 s after it stops; the others while there's
    # a lead, fading 3 s after it goes.
    elif present and (kind != 4 or v_rel > 0):
      if kind == 1:
        # Orange when the lead is 4.5 m/s or more slower, green when as much faster.
        t = max(-1.0, min(v_rel / 4.5, 1.0))
        r, g, b = (
          (255, int(160 + 95 * (1 + t)), int(255 * (1 + t))) if t < 0 else (int(255 * (1 - t)), 255, int(255 * (1 - t)))
        )
        self._complication_value = {
          "text": str(round(max(0.0, (cluster + v_rel) * speed_unit))),
          "unit": "km/h" if metric else "mph",
          "color": f"#{r:02X}{g:02X}{b:02X}DC",
        }
      elif kind == 3:
        self._complication_value = {
          "text": str(round(distance if metric else distance * M_TO_FT)),
          "unit": "m" if metric else "ft",
          "color": "#FFFFFFDC",
        }
      else:
        ttc = distance / cluster if cluster > 0 else 0.0
        self._complication_value = {
          "text": f"{ttc:.1f}" if 0 < ttc < 200 else "---",
          "unit": "sec",
          "color": "#FFFFFFDC",
        }
      self._complication_seen = ctx.now
    if self._complication_seen is None or self._complication_value is None:
      return None
    alpha = 1.0 - (ctx.now - self._complication_seen) / COMPLICATION_FADE
    if alpha <= 0.0:
      self._complication_value = None
      return None
    # Its kind sets its text's size (68, 55 or 50 px) and kind 1's red chevron.
    return {"kind": kind, **self._complication_value, "alpha": round(alpha, 2)}

  def payload(self, ctx) -> dict:
    # Both of BluePilot's screens' figures: overlay.json draws the comma 3X's or the comma four's by the design on
    # screen (`screen`), which isn't always the comma's own. Only what overlay.json reads is sent.
    metric = bool(getattr(ctx.ui_state, "is_metric", True))
    show_battery = ctx.param("FordPrefHybridBatteryStatus", kind="bool", default=False)
    show_flow = ctx.param("FordPrefHybridPowerFlow", kind="bool", default=False)
    show_brake = ctx.param("ShowBrakeStatus", kind="bool", default=False)
    hybrid = self._hybrid(ctx) if show_battery or show_flow or show_brake else None
    battery = hybrid["battery"] if hybrid and show_battery else None
    flow = hybrid["flow"] if hybrid and show_flow else None
    show_ball = ctx.param("BPShowConfidenceBall", kind="bool", default=True)
    size = ctx.param("FordPrefHybridDriveGaugeSize", kind="int", default=1)
    # The arched gauges (FordPrefGaugeStyle 1) while the power flow shows; the flat ones otherwise.
    arched = ctx.param("FordPrefGaugeStyle", kind="int", default=0) == 1 and flow is not None
    if arched and battery is not None:
      # The arched battery is a widget of its own, its fill's filter its own.
      battery["fill"] = round(self._soc_arched, 2)
    kind = ctx.param("mici_complication", kind="int", default=0)
    # sunnypilot's "Speedometer: Hide from Onroad Screen", which BluePilot's speed readouts respect.
    hide_speed = ctx.param("HideVEgoUI", kind="bool", default=False)
    lead_overlay = self._overlay_on
    overlay_scale = OVERLAY_SCALES.get(ctx.param("FordPrefRadarOverlaySize", kind="int", default=1), 1.0)
    car = ctx.service("carState")
    # The speed the comma 3X design shows, as sunnypilot's HUD picks it: vEgo with "Always Display True Speed"
    # (TrueVEgoUI), else the cluster's where the car reports one; never below 0.
    true_speed = ctx.param("TrueVEgoUI", kind="bool", default=False)
    v_ego = _number(getattr(car, "vEgo", 0.0)) if car is not None else 0.0
    cluster = _number(getattr(car, "vEgoCluster", 0.0)) if car is not None else 0.0
    # Once the car has reported a cluster speed, sunnypilot keeps showing it, 0 included (a Ford's below 1.5 km/h).
    self._cluster_seen = self._cluster_seen or cluster != 0.0
    shown = v_ego if true_speed or not self._cluster_seen else cluster
    torque_bar = ctx.param("TorqueBar", kind="bool", default=False)
    if lead_overlay:
      leads = self._leads(ctx, metric, overlay_scale)
    else:
      # BluePilot's own chevrons in place of the overlay, in the same list (overlay.json draws them with openpilot
      # longitudinal, as ModelRendererBP does).
      # Its sizes as the overlay's, for the one group that draws both (a chevron has no text, so no row).
      leads = {
        "leads": self._chevrons(ctx, overlay_scale),
        "leadAlpha": 0.0,
        "leadGeo": _lead_geo(overlay_scale, False),
      }
    return {
      "show": {
        # The comma 3X's strip follows its setting; the comma four's ball is always drawn.
        "ball": show_ball,
        # BlindspotRenderer draws its edges, and steps their filters, only while its setting is on and carState is
        # valid (sm.valid): it returns before either otherwise, so overlay.json holds the filters then.
        "blindspot": ctx.param("ShowBlindspotOverlay", kind="bool", default=True) and _car_state_valid(ctx),
      },
      "battery": battery,
      "flow": flow,
      # The comma 3X's gauges as BluePilot lays them out, the torque strip with sunnypilot's TorqueBar (its arc is
      # hidden while they show: BluePilot draws the strip in its place).
      "g3x": None
      if arched
      else self._gauges(
        battery,
        flow,
        show_ball,
        size if size in (1, 2) else 1,
        torque_bar,
        # sunnypilot's Developer UI, which moves BluePilot's gauges (ui_state.developer_ui, DevUIInfo).
        ctx.param("DevUIInfo", kind="int", default=0, attr="developer_ui"),
      ),
      "arch": self._arched(battery, size, torque_bar) if arched else None,
      "brakeLights": bool(hybrid and show_brake and hybrid["brakeLights"]),
      # The speed the comma 3X design shows, the cluster's where the car reports it, for the red one in its place.
      "clusterSpeed": round(max(0.0, shown) * (MS_TO_KPH if metric else MS_TO_MPH)),
      # BPAnimateSteeringWheel: the wheel turns with the steering (on by default).
      "animateWheel": ctx.param("BPAnimateSteeringWheel", kind="bool", default=True),
      "lateral": self._lateral(ctx) if ctx.param("BpShowLateralControl", kind="bool", default=False) else None,
      # -0.5 to 1, as the ball's filter: its height in its strip is (confidence + 0.5) / 1.5.
      "confidence": round(self._confidence, 3),
      # With the overlay on, BluePilot draws no lead chevron: its triangle points at the lead. With it off, its own
      # chevrons (leads, each "chevron").
      "leadOverlay": lead_overlay,
      **leads,
      "complication": self._complication(ctx, kind, metric, hide_speed),
      "hideSpeed": hide_speed,
      # Minimal Driving View (cameraview_bp.py): the camera painted black onroad; and the border band hidden.
      "hideCamera": ctx.param("BPHideCameraView", kind="bool", default=False),
      "hideBorder": ctx.param("BPHideOnroadBorder", kind="bool", default=False),
      # BluePilot's lane lines on the comma 3X: its current lanes white rather than the status colour.
      "laneWhite": ctx.param("BPDisableLaneLineStatusColor", kind="bool", default=False),
    }
