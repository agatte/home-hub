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

    h, w = frame.shape[:2]
    # Fixed cell centers keep work bounded at 4K without resizing a full frame.
    rows = np.arange(min(90, h))
    cols = np.arange(min(160, w))
    sample = frame[
        ((2 * rows + 1) * h // (2 * rows.size))[:, None],
        (2 * cols + 1) * w // (2 * cols.size),
    ]
    lit = sample.max(axis=2) > 12
    if lit.mean() < 0.08:
        return []
    # A toolbar or playback controls can fill an outer band on a black frame.
    # Require some interior evidence before propagating an edge color.
    dy, dx = len(rows) // 5, len(cols) // 5
    if lit[dy:-dy, dx:-dx].mean() < 0.02:
        return []
    y = _bar_width(lit.mean(axis=1))
    x = _bar_width(lit.mean(axis=0))
    y += (len(rows) - 2 * y) // 20
    x += (len(cols) - 2 * x) // 10
    picture = sample[y:len(rows) - y, x:len(cols) - x]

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
