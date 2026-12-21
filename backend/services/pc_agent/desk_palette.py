"""Extract a small vertical RGB palette from the existing local ScreenSync capture."""

from __future__ import annotations

import numpy as np


def _bar_width(lit_fraction: np.ndarray) -> int:
    """Trim matching near-black borders only, never zoom into a lone bright object."""
    active = np.flatnonzero(lit_fraction > 0.05)
    if active.size == 0:
        return 0
    width = min(int(active[0]), len(lit_fraction) - 1 - int(active[-1]))
    return width if width <= len(lit_fraction) // 4 else 0


def _grid(frame):
    h, w = frame.shape[:2]
    # Fixed cell centers keep work bounded at 4K without resizing a full frame.
    rows = np.arange(min(90, h))
    cols = np.arange(min(160, w))
    return frame[
        ((2 * rows + 1) * h // (2 * rows.size))[:, None],
        (2 * cols + 1) * w // (2 * cols.size),
    ]


def desk_palette(frame: np.ndarray | None) -> list[list[int]]:
    """Return 2, 3 or 5 top-to-bottom RGB stops, or [] for no usable picture.

    Stateless. No capture, frame retention, color boosting or light-level decisions.
    The caller owns source eligibility, temporal smoothing and physical lamp order.
    """
    if (
        not isinstance(frame, np.ndarray)
        or frame.dtype != np.uint8
        or frame.ndim != 3
        or frame.shape[2] != 3
        or min(frame.shape[:2]) < 10
    ):
        return []

    sample = _grid(frame)
    rows, cols = sample.shape[:2]
    lit = sample.max(axis=2) > 12
    if lit.mean() < 0.08:
        return []
    # A toolbar or playback controls can fill an outer band on a black frame.
    # Require some interior evidence before propagating an edge color.
    dy, dx = rows // 5, cols // 5
    if lit[dy:-dy, dx:-dx].mean() < 0.02:
        return []
    y = _bar_width(lit.mean(axis=1))
    x = _bar_width(lit.mean(axis=0))
    y += (rows - 2 * y) // 20
    x += (cols - 2 * x) // 10
    picture = sample[y:rows - y, x:cols - x]

    # Per-channel trimmed means suppress captions and small saturated overlays.
    # A broad glow can still influence a band even when it occupies less than half.
    colors = []
    for band in np.array_split(picture, 5):
        pixels = band.reshape(-1, 3)
        trim = len(pixels) // 8
        bounds = (trim, len(pixels) - trim - 1)
        bulk = np.partition(pixels, bounds, axis=0)[trim:len(pixels) - trim]
        colors.append(bulk.mean(axis=0))
    points = np.rint(colors).astype(int)
    bright = np.flatnonzero(points.max(axis=1) > 12)
    if bright.size == 0:
        return []
    # Black has no chromaticity. Extend adjacent scene colors into empty bands.
    for i in range(5):
        if i not in bright:
            points[i] = points[bright[np.argmin(abs(bright - i))]]

    # Prefer fewer stops only when interpolating them preserves the whole gradient.
    if np.max(abs(points - np.linspace(points[0], points[-1], 5))) <= 8:
        return points[::4].tolist()
    if np.max(abs(points[1::2] - (points[:4:2] + points[2::2]) / 2)) <= 8:
        return points[::2].tolist()
    return points.tolist()


def has_valheim_fire(frame: np.ndarray) -> bool:
    """Look for a central flame lost in the trimmed means of a cool game scene."""
    red, green, blue = _grid(frame).astype(np.int16).transpose(2, 0, 1)
    cool = (blue >= red + 12) & (blue >= green + 4) & (blue >= 22)
    orange = (red >= 165) & (red >= green + 20) & (green >= blue + 30) & (green >= 55)
    if cool.mean() < 0.20 or not 0.008 <= orange.mean() <= 0.10:
        return False

    # Keep most of the glow away from the HUD. Sunset bands and health bars
    # are much wider than tall. A flat orange icon also lacks a hot core.
    h, w = orange.shape
    middle = np.s_[h // 4:h - h // 4, w // 4:w - w // 4]
    body = orange[middle]
    height = np.count_nonzero(body.any(axis=1))
    width = np.count_nonzero(body.any(axis=0))
    if body.sum() < 0.70 * orange.sum() or height < 0.09 * h or width > 3 * height:
        return False
    # Sparse sparks can cover the same area without forming a flame.
    solid = body[:-1, :-1] & body[1:, :-1] & body[:-1, 1:] & body[1:, 1:]
    if solid.sum() < 0.15 * body.sum():
        return False
    hot = ((red >= 220) & (green >= 130) & (green >= blue + 45) & (red >= green))[middle]
    return min(np.count_nonzero(hot), np.count_nonzero(body & ~hot)) >= 0.001 * orange.size


def fire_palette(bands: list[list[int]]) -> list[list[int]]:
    """Tint the visible upper stops while preserving the dimmer input exactly."""
    colors = bands.copy()
    for i in range(max(1, len(bands) // 2)):
        r, g, b = bands[i]
        total = 3 * r + 6 * g + b
        level = total / 10
        # Amber (11:6:1) at this luminance, fading toward white at red clipping.
        chroma = min(level / 7, (255 - level) / 4)
        red, green = round(level + 4 * chroma), round(level - chroma)
        blue = total - 3 * red - 6 * green
        if max(r, g, b) >= 18 and red >= 18 and 0 <= blue <= 255:
            colors[i] = [red, green, blue]
    return colors
