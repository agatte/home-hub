"""
Pydantic models for the automation system.
"""
from datetime import datetime
from typing import Annotated, Literal, Optional

from pydantic import BaseModel, Field, model_validator


class ActivityReport(BaseModel):
    """Activity report from the PC agent or ambient monitor."""

    mode: str = Field(
        ...,
        description="Detected activity mode: gaming, watching, working, "
        "social, idle, away",
    )
    source: str = Field(
        default="process",
        description="Detection source: 'process' (PC agent) or 'ambient' (mic)",
    )
    detected_at: Optional[str] = Field(
        default=None,
        description="ISO client timestamp of detection; fresh values participate in Sleeping wake authority",
    )
    factors: Optional[list[dict]] = Field(
        default=None,
        description="Optional sub-factors the lane considered (foreground app, "
        "idle bucket, top YAMNet classes, etc). Surfaced to the analytics "
        "constellation UI — not used for fusion math. Each entry shape: "
        "{key, label, value, display, impact∈[0,1], stale?}.",
    )


class AutomationStatus(BaseModel):
    """Current state of the automation engine."""

    current_mode: str = Field(
        default="idle",
        description="Active mode: gaming, watching, working, social, idle, away",
    )
    mode_source: str = Field(
        default="time",
        description="What set the current mode: time, process, ambient, manual",
    )
    house_state: str = Field(
        default="home",
        description="Projected house state: away, home, winding_down, sleeping",
    )
    activity: Optional[str] = Field(
        default="general",
        description="Projected user-facing activity; idle maps to general while home",
    )
    manual_override: bool = Field(
        default=False,
        description="Whether the internal override latch is active; may be autonomous",
    )
    override_mode: Optional[str] = Field(
        default=None,
        description="Mode held by the active override latch, if any",
    )
    override_source: Optional[str] = Field(
        default=None,
        description="Source that owns the active override latch, if any",
    )
    override_user_owned: bool = Field(
        default=False,
        description="Whether the active override represents explicit user intent",
    )
    last_activity_change: Optional[str] = Field(
        default=None,
        description="ISO timestamp of last mode change",
    )
    automation_enabled: bool = Field(
        default=True,
        description="Whether the automation engine is active",
    )
    manual_light_overrides: list[str] = Field(
        default_factory=list,
        description="Light IDs with active per-light manual overrides",
    )
    dnd_enabled: bool = Field(
        default=False,
        description="Whether Do Not Disturb is currently active",
    )
    dnd_expiry_utc: Optional[str] = Field(
        default=None,
        description="ISO timestamp (UTC) when DND auto-expires",
    )
    dnd_minutes_remaining: int = Field(
        default=0,
        description="Whole minutes left on the DND window",
    )
    time_period: str = Field(
        default="day",
        description="Resolved time period: day, evening, night, late_night",
    )


class DNDRequest(BaseModel):
    """Activate Do Not Disturb for a finite window."""

    duration_minutes: int = Field(
        default=120,
        ge=1,
        le=720,
        description="Minutes before DND auto-clears (1-720, default 120 = 2h)",
    )


class ManualOverride(BaseModel):
    """Request to manually override the current mode."""

    mode: str = Field(
        ...,
        description="Mode to set: gaming, watching, working, social, cooking, "
        "relax, auto (clears override)",
    )


class MicCalibrationResult(BaseModel):
    """Result of microphone calibration."""

    threshold: int = Field(..., description="New noise threshold after calibration")
    avg_floor: float = Field(..., description="Measured average noise floor")


class AutomationConfig(BaseModel):
    """Configurable automation settings."""

    enabled: bool = Field(default=True, description="Enable/disable automation")
    override_timeout_hours: int = Field(
        default=4,
        description="Hours before manual override auto-clears",
    )
    gaming_effect: Optional[str] = Field(
        default=None,
        description="Hue effect to activate in gaming mode (e.g., 'candle')",
    )


class AutomationEnableEdit(BaseModel, strict=True, extra="forbid"):
    enabled: bool


class AutomationTimeoutEdit(BaseModel, strict=True, extra="forbid"):
    override_timeout_hours: int = Field(ge=1, le=12)


class DayScheduleSchema(BaseModel):
    """Time-based lighting schedule for one day type."""

    wake_hour: int = Field(default=5, ge=0, le=23)
    wake_brightness: int = Field(default=40, ge=1, le=254)
    ramp_start_hour: int = Field(default=6, ge=0, le=23)
    ramp_duration_minutes: int = Field(default=60, ge=10, le=240)
    evening_start_hour: int = Field(default=18, ge=0, le=23)
    winddown_start_hour: int = Field(default=21, ge=0, le=23)
    late_night_start_hour: int = Field(
        default=23, ge=0, le=23,
        description="Hour after which relax enters the Moss & Ember late-night palette",
    )

    @model_validator(mode="after")
    def validate_hour_order(self):
        """Ensure hours are in a logical order."""
        if self.ramp_start_hour < self.wake_hour:
            raise ValueError("Ramp must start at or after wake time")
        if self.ramp_start_hour >= self.evening_start_hour:
            raise ValueError("Ramp must start before evening")
        if self.evening_start_hour >= self.winddown_start_hour:
            raise ValueError("Wind-down must start after evening")
        if self.late_night_start_hour < self.winddown_start_hour:
            raise ValueError("Late night must start at or after wind-down")
        return self


class TimeScheduleConfig(BaseModel):
    """Combined weekday + weekend schedule."""

    weekday: DayScheduleSchema = Field(default_factory=DayScheduleSchema)
    weekend: DayScheduleSchema = Field(
        default_factory=lambda: DayScheduleSchema(
            wake_hour=8,
            ramp_start_hour=8,
            ramp_duration_minutes=120,
        )
    )


BrightnessMultiplier = Annotated[float, Field(ge=0.3, le=1.5)]


class ModeBrightnessConfig(BaseModel):
    """Per-mode brightness multipliers (0.3 = 30%, 1.5 = 150%)."""

    gaming: BrightnessMultiplier = 1.0
    working: BrightnessMultiplier = 1.0
    watching: BrightnessMultiplier = 1.0
    relax: BrightnessMultiplier = 1.0
    cooking: BrightnessMultiplier = 1.0
    social: BrightnessMultiplier = 1.0


class ModeVolumeCurve(BaseModel):
    """A single per-mode Sonos volume curve."""

    day: int = Field(..., ge=0, le=100)
    evening: int = Field(..., ge=0, le=100)
    night: int = Field(..., ge=0, le=100)
    fade_duration_s: int = Field(..., ge=1, le=30)


class ModeVolumeCurvesConfig(BaseModel):
    """Per-mode Sonos volume targets + fade durations for GH#17.

    All modes optional — PUT bodies can supply a partial dict to update
    individual modes; missing modes fall back to ``MODE_VOLUME_DEFAULTS``.
    """

    gaming: Optional[ModeVolumeCurve] = None
    working: Optional[ModeVolumeCurve] = None
    watching: Optional[ModeVolumeCurve] = None
    relax: Optional[ModeVolumeCurve] = None
    social: Optional[ModeVolumeCurve] = None
    cooking: Optional[ModeVolumeCurve] = None
    sleeping: Optional[ModeVolumeCurve] = None
    gameday: Optional[ModeVolumeCurve] = None


DeskByte = Annotated[int, Field(strict=True, ge=0, le=255)]
DeskRGB = tuple[DeskByte, DeskByte, DeskByte]


class DeskFrame(BaseModel):
    """Local foreground classification and upper-to-lower colors, never pixels."""

    model_config = {"extra": "forbid"}
    activity: Literal["gaming", "watching"]
    bands: list[DeskRGB] = Field(min_length=2, max_length=5)
    edges: tuple[DeskRGB, DeskRGB] | None = None
    highlight: bool = Field(default=False, strict=True)
    valheim_fire: bool = Field(default=False, strict=True)

    @model_validator(mode="after")
    def validate_fire(self):
        if self.valheim_fire and self.activity != "gaming":
            raise ValueError("Fire requires Gaming")
        return self


class ScreenColorReport(BaseModel):
    """RGB color reported by a screen sync source.

    Mirrored to every target lamp managed by ScreenSyncService (currently
    L2 + L5). Per-light EMA, brightness caps, and luma compensation are
    applied independently after dispatch — the lamps still differ in their
    final output even though the input color is shared.
    """

    r: int = Field(..., ge=0, le=255, description="Red channel 0-255")
    g: int = Field(..., ge=0, le=255, description="Green channel 0-255")
    b: int = Field(..., ge=0, le=255, description="Blue channel 0-255")
    luma: Optional[int] = Field(
        default=None,
        ge=0,
        le=255,
        description="Whole-frame brightness (Rec.601), 0-255. Used by the Rust "
        "profile's room-dims-with-the-game path; ignored by the color "
        "screen-sync path. Optional — older agents omit it, in which case the "
        "backend derives a fallback luma from r/g/b.",
    )
    source: str = Field(
        default="desktop",
        description="Reporting source — 'desktop' or 'laptop'",
    )
    @model_validator(mode="before")
    @classmethod
    def validate_desk_signal(cls, data):
        if isinstance(data, dict) and data.get("desk_frame") is not None:
            if type(data.get("foreground_media")) is not bool or data.get("source", "desktop") != "desktop":
                raise ValueError("Desk colors require explicit desktop foreground evidence")
        return data

    desk_frame: Optional[DeskFrame] = None
    foreground_media: Optional[bool] = Field(
        default=None,
        description=(
            "Desktop-only immediate foreground media evidence. False lets "
            "Watching hold the last valid media color while mode dwell is active; "
            "None preserves compatibility with older/indeterminate sources."
        ),
    )


class LaptopLoopbackToggle(BaseModel):
    """Toggle for the in-process laptop screen capture (TV-on-laptop escape hatch)."""

    enabled: bool = Field(..., description="True to start the loopback, False to stop")


class RustEventReport(BaseModel):
    """In-game Rust event detected by the desktop screen agent (Phase 2).

    Currently only ``damage`` — the red edge-vignette spike when the player is
    hit. ``score`` is the agent's vignette intensity; the backend gates it
    against a runtime-tunable threshold before reacting."""

    type: str = Field(
        default="damage",
        description="Event type — only 'damage' is handled today",
    )
    score: float = Field(
        default=0.0, ge=0,
        description="Vignette intensity score from the agent (edge red - center red)",
    )
