"""Stateless CLIP v2 color conversion and validated, power-independent commands."""

from __future__ import annotations

import math
import re
from typing import Any

XY = tuple[float, float]
Gamut = tuple[XY, XY, XY]
_HEX = re.compile(r"#[A-Fa-f0-9]{6}")
GRADIENT_MODES = (
    "interpolated_palette", "interpolated_palette_mirrored", "segmented_palette",
    "random_pixelated",
)
MAX_POINTS = 5


def _number(value: object) -> bool:
    return type(value) in (float, int) and math.isfinite(value)


def _xy(value: dict) -> XY:
    if not isinstance(value, dict):
        raise ValueError("Missing chromaticity")
    x, y = value.get("x"), value.get("y")
    if not (_number(x) and _number(y) and 0 <= x <= 1 and 0 < y <= 1 and x + y <= 1.0001):
        raise ValueError("Invalid chromaticity")
    return x, y


def _cross(a: XY, b: XY, p: XY) -> float:
    return (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])


def _gamut(color: dict) -> Gamut:
    gamut = color.get("gamut")
    if not isinstance(gamut, dict):
        raise ValueError("Unavailable color gamut")
    triangle = (_xy(gamut.get("red")), _xy(gamut.get("green")), _xy(gamut.get("blue")))
    if abs(_cross(*triangle)) < 1e-6:
        raise ValueError("Degenerate color gamut")
    return triangle


def _nearest(a: XY, b: XY, p: XY) -> XY:
    dx, dy = b[0] - a[0], b[1] - a[1]
    along = ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / (dx * dx + dy * dy)
    t = min(1.0, max(0.0, along))
    return a[0] + t * dx, a[1] + t * dy


def _clip(point: XY, gamut: Gamut) -> XY:
    a, b, c = gamut
    edges = ((a, b), (b, c), (c, a))
    orientation = _cross(*gamut)
    if all(_cross(start, end, point) * orientation >= 0 for start, end in edges):
        return point
    return min((_nearest(u, v, point) for u, v in edges), key=lambda q: math.dist(q, point))


def _linear(v: float) -> float:
    return v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4


def _encode(v: float) -> int:
    srgb = 12.92 * v if v <= .0031308 else 1.055 * v ** (1 / 2.4) - .055
    return round(max(0.0, min(1.0, srgb)) * 255)


def color_xy(value: str, gamut: Gamut) -> dict:
    """Hue wide RGB D65, projected onto this fixture's actual gamut."""
    if not isinstance(value, str) or not _HEX.fullmatch(value) or value == "#000000":
        raise ValueError("Choose a nonblack color or use Off")
    r, g, b = (_linear(int(value[i:i + 2], 16) / 255) for i in (1, 3, 5))
    x = .664511 * r + .154324 * g + .162028 * b
    y = .283881 * r + .668433 * g + .047685 * b
    z = .000088 * r + .072310 * g + .986039 * b
    total = x + y + z
    cx, cy = _clip((x / total, y / total), gamut)
    return {"xy": {"x": round(cx, 6), "y": round(cy, 6)}}


def preview_hex(color: Any) -> str | None:
    """Approximate the observed chromaticity at full intensity for a UI swatch."""
    try:
        x, y = _xy(color.get("xy") if isinstance(color, dict) else None)
    except ValueError:
        return None
    # Scale cancels. Keep Y = y to avoid division near black.
    z = 1 - x - y
    rgb = (
        1.656492 * x - .354851 * y - .255038 * z,
        -.707196 * x + 1.655397 * y + .036152 * z,
        .051713 * x - .121364 * y + 1.011530 * z,
    )
    return "#" + "".join(f"{_encode(channel / max(rgb)):02X}" for channel in rgb)


def capabilities(light: dict) -> tuple[int, tuple[str, ...]]:
    """Never infer gradient support from model, name, or the current palette."""
    feature = light.get("gradient")
    color = light.get("color")
    if not isinstance(feature, dict) or not isinstance(color, dict):
        return 0, ()
    try:
        _gamut(color)
    except ValueError:
        return 0, ()
    count = feature.get("points_capable")
    values = feature.get("mode_values")
    if type(count) is not int or count < 2 or not isinstance(values, list):
        return 0, ()
    modes = tuple(m for m in GRADIENT_MODES if m in values)
    if "interpolated_palette" not in modes:
        return 0, ()
    return min(MAX_POINTS, count), modes


def observed(light: dict) -> dict:
    gradient = light.get("gradient")
    gradient = gradient if isinstance(gradient, dict) else {}
    points = gradient.get("points")
    stops = []
    if isinstance(points, list) and 2 <= len(points) <= MAX_POINTS:
        stops = [preview_hex(p.get("color")) if isinstance(p, dict) else None for p in points]
    power = light.get("on")
    on = power.get("on") if isinstance(power, dict) else None
    dimming = light.get("dimming")
    bri = dimming.get("brightness") if isinstance(dimming, dict) else None
    mode = gradient.get("mode")
    return {
        "on": on if type(on) is bool else None,
        "brightness": max(1, round(bri)) if _number(bri) and 0 <= bri <= 100 else None,
        "points": stops if all(stops) else [],
        "mode": mode if mode in GRADIENT_MODES else None,
        "color": preview_hex(light.get("color")),
    }


def _integer(v: Any, low: int, high: int) -> int:
    if type(v) is not int or not low <= v <= high:
        raise ValueError("Invalid light value")
    return v


def clip_payload(state: dict, light: dict) -> dict:
    """Project one validated intent. No implied On, power changes or extra requests."""
    fields = set(state)
    if (fields - {"on", "bri", "ct", "color", "gradient", "gradient_mode", "transitiontime"}
            or len(fields & {"ct", "color", "gradient"}) > 1
            or ("gradient_mode" in fields and "gradient" not in fields)):
        raise ValueError("Unsupported combination")
    payload = {}
    if "on" in state:
        if type(state["on"]) is not bool or (
            not state["on"] and fields - {"on", "transitiontime"}
        ):
            raise ValueError("Invalid power command")
        payload["on"] = {"on": state["on"]}
    if "bri" in state:
        bri = _integer(state["bri"], 1, 254)
        payload["dimming"] = {"brightness": round(bri * 100 / 254, 2)}
    if "ct" in state:
        ct = _integer(state["ct"], 153, 500)
        temperature = light.get("color_temperature")
        if not isinstance(temperature, dict):
            raise ValueError("Missing color temperature")
        bounds = temperature.get("mirek_schema", {})
        if not isinstance(bounds, dict) or not (
            _integer(bounds.get("mirek_minimum"), 1, 1000) <= ct
            <= _integer(bounds.get("mirek_maximum"), 1, 1000)
        ):
            raise ValueError("Unsupported color temperature")
        payload["color_temperature"] = {"mirek": ct}
    if "color" in state or "gradient" in state:
        gamut = _gamut(light["color"])
        if "color" in state:
            payload["color"] = color_xy(state["color"], gamut)
        else:
            maximum, modes = capabilities(light)
            points = state["gradient"]
            mode = state.get("gradient_mode", "interpolated_palette")
            if (not isinstance(points, (tuple, list)) or not 2 <= len(points) <= maximum
                    or mode not in modes):
                raise ValueError("Unsupported gradient")
            payload["gradient"] = {
                "points": [{"color": color_xy(p, gamut)} for p in points],
                "mode": mode,
            }
    if not payload:
        raise ValueError("Missing state")
    if "transitiontime" in state:
        duration = 100 * _integer(state["transitiontime"], 0, 600)
        payload["dynamics"] = {"duration": duration}
    return payload
