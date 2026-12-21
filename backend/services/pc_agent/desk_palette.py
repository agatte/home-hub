"""Extract a small vertical RGB palette from the existing local ScreenSync capture."""

from __future__ import annotations

import colorsys
import math
from typing import NamedTuple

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


class Highlight(NamedTuple):
    """One local candidate. No pixels or window metadata leave this calculation."""

    rgb: tuple[int, int, int]
    x: float
    y: float

    def matches(self, previous: Highlight) -> bool:
        # Allow motion and exposure changes, not a cut to a different subject.
        hue = colorsys.rgb_to_hsv(*self.rgb)[0]
        other = colorsys.rgb_to_hsv(*previous.rgb)[0]
        gap = abs(hue - other)
        return (min(gap, 1 - gap) <= 1 / 12
                and abs(self.x - previous.x) <= .18 and abs(self.y - previous.y) <= .20)


def _highlight(picture: np.ndarray) -> Highlight | None:
    """Find one compact, bright patch that stands out from the surrounding scene."""
    try:
        import cv2
    except ImportError:
        return None  # The ordinary palette, edges and Valheim cue remain available.

    h, w = picture.shape[:2]
    pixels = picture.astype(np.float32)
    background = np.median(pixels.reshape(-1, 3), axis=0)
    _, saturation, value = cv2.cvtColor(pixels / 255, cv2.COLOR_RGB2HSV).transpose(2, 0, 1)
    contrast = np.minimum(1, np.linalg.norm(pixels - background, axis=2) / 140)
    weight = saturation * value**1.6 * contrast
    mask = ((value >= .52) & (saturation >= .28) & (weight > .16)).astype(np.uint8)
    # Count coherent patches, not the accumulated area of scattered sparks.
    _, labels, stats, centers = cv2.connectedComponentsWithStats(mask)
    best = 0.0
    result = None
    sizes = stats[1:, cv2.CC_STAT_AREA]
    for i in 1 + np.flatnonzero((sizes >= max(40, .004 * w * h)) & (sizes <= .30 * w * h)):
        left, top, width, height, area = stats[i]
        x, y = centers[i] / (w, h)
        if (not .20 <= x <= .80 or not .16 <= y <= .84
                or min(width, height) < 5 or width > 3 * height or height > 4 * width
                or area < .25 * width * height):
            continue
        region = np.s_[top:top + height, left:left + width]
        component = labels[region] == i
        weights = weight[region][component]
        score = float(weights.mean()) * min(1, area / 120)
        if score <= max(.14, best):
            continue
        rgb = np.rint(np.average(pixels[region][component], axis=0, weights=weights)).astype(int)
        if rgb.max() - rgb.min() < .25 * rgb.max():
            continue
        result = Highlight(tuple(rgb.tolist()), float(x), float(y))
        best = score
    return result


def desk_accents(frame: np.ndarray) -> tuple[list[list[int]] | None, Highlight | None]:
    """Sample the left/right atmosphere and local color from this same usable picture."""
    sample = _grid(frame)
    h, w = sample.shape[:2]
    lit = sample.max(axis=2) > 12
    y, x = _bar_width(lit.mean(axis=1)), _bar_width(lit.mean(axis=0))
    picture = sample[y:h - y, x:w - x]
    h, w = picture.shape[:2]
    # Leave out the corners and outermost bezel. Trim isolated overlays.
    margin, span = w // 32, max(1, w // 5)
    middle = picture[h // 6:h - h // 6]
    edges = []
    for start in (margin, w - margin - span):
        side = middle[:, start:start + span].reshape(-1, 3)
        trim = len(side) // 6
        bulk = np.sort(side, axis=0)[trim:len(side) - trim]
        edges.append(np.rint(bulk.mean(axis=0)).astype(int).tolist())
    return (edges if all(max(rgb) > 12 for rgb in edges) else None), _highlight(picture)


def highlight_palette(bands: list[list[int]], rgb: tuple[int, int, int]) -> list[list[int]]:
    """Project the local hue onto the upper stops at their existing dimmer inputs."""
    colors = bands.copy()
    target = 3 * rgb[0] + 6 * rgb[1] + rgb[2]
    if target in {0, 2550}:
        return colors
    for i in range(max(1, len(bands) // 2)):
        r, g, b = bands[i]
        total = 3 * r + 6 * g + b
        # Fade toward white at the top of the range instead of clipping channels.
        if total <= target:
            values = [c * total / target for c in rgb[:2]]
        else:
            values = [255 - (255 - c) * (2550 - total) / (2550 - target) for c in rgb[:2]]
        red, green = map(round, values)
        blue = total - 3 * red - 6 * green
        if not 0 <= blue <= 255:
            red, green = map(math.floor if blue < 0 else math.ceil, values)
            blue = total - 3 * red - 6 * green
        if 0 <= blue <= 255 and max(red, green, blue) >= 18:
            colors[i] = [red, green, blue]
    return colors


class _Region(NamedTuple):
    """Scalar measurements on the fixed desk grid, without any stored pixels."""

    x: float
    y: float
    width: int
    height: int
    area: int
    rgb: tuple[int, int, int]

    def matches(self, other: _Region) -> bool:
        # Permit about one sampled cell of movement or growth. A similar
        # orange color alone is not enough to identify the same subject.
        return (abs(self.x - other.x) <= 1 and abs(self.y - other.y) <= 1
                and abs(self.width - other.width) <= 1 and abs(self.height - other.height) <= 1
                and abs(self.area - other.area) <= max(self.width, self.height, other.width, other.height)
                and all(abs(a - b) <= 12 for a, b in zip(self.rgb, other.rgb)))


def _measure_region(pixels, mask):
    y, x = np.nonzero(mask)
    width, height = int(np.ptp(x)) + 1, int(np.ptp(y)) + 1
    rgb = tuple(np.rint(pixels[mask].mean(axis=0)).astype(int).tolist())
    return _Region(float(x.mean()), float(y.mean()), width, height, len(x), rgb)


class _FlameShape(NamedTuple):
    body: _Region
    core: _Region
    accent_inside: bool

    def matches(self, other: _FlameShape) -> bool:
        return self.body.matches(other.body) and self.core.matches(other.core)


def _flame_shape(sample, body, hot, minimum, accent):
    """Extra evidence only for a competing highlight, never for initial entry."""
    try:
        import cv2
    except ImportError:
        return None
    h, w = sample.shape[:2]
    _, labels, stats, _ = cv2.connectedComponentsWithStats(body.astype(np.uint8))
    index = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
    left, top, width, height, area = stats[index]
    # A rectangular icon or two unrelated patches offer no reliable outline.
    if area <= body.sum() / 2 or area < .008 * w * h or not .25 <= area / (width * height) < .95:
        return None
    if left == 0 or top == 0 or left + width == body.shape[1] or top + height == body.shape[0]:
        return None  # A clipped outline cannot prove that the subject stayed put.
    component = labels == index
    core = component & hot
    size = np.count_nonzero(core)
    if min(size, area - size) < minimum:
        return None  # The hot core and the cooler rim must be connected.

    # Accents use the bar-trimmed picture. Map the accent center back into the
    # detector's middle half and require a clear inside/outside distinction.
    lit = sample.max(axis=2) > 12
    dy, dx = _bar_width(lit.mean(axis=1)), _bar_width(lit.mean(axis=0))
    x = dx + round(accent.x * (w - 2 * dx)) - w // 4
    y = dy + round(accent.y * (h - 2 * dy)) - h // 4
    inside = left <= x < left + width and top <= y < top + height
    if inside and not component[y, x]:
        return None
    pixels = sample[h // 4:h - h // 4, w // 4:w - w // 4]
    return _FlameShape(_measure_region(pixels, component), _measure_region(pixels, core), bool(inside))


class ValheimFlame(NamedTuple):
    """Coarse outline and rim color, independent of the flickering hot core."""

    hot: bool
    x: float
    y: float
    area: int
    rim: tuple[int, int, int]
    shape: _FlameShape | None = None

    def same_strong_shape(self, other: ValheimFlame) -> bool:
        return (self.hot and other.hot and self.same_body(other)
                and self.shape is not None and other.shape is not None and self.shape.matches(other.shape))

    def same_body(self, other: ValheimFlame) -> bool:
        # A generic orange highlight can match in hue alone. Require the flame
        # to stay in place and retain roughly the same footprint and rim.
        return (abs(self.x - other.x) <= .04 and abs(self.y - other.y) <= .04
                and min(self.area, other.area) >= .75 * max(self.area, other.area)
                and all(abs(a - b) <= 24 for a, b in zip(self.rim, other.rim)))


def valheim_flame(frame: np.ndarray, *, accent: Highlight | None = None) -> ValheimFlame | None:
    """Find a central flame body, including one whose core is temporarily dim."""
    sample = _grid(frame)
    red, green, blue = sample.astype(np.int16).transpose(2, 0, 1)
    cool = (blue >= red + 12) & (blue >= green + 4) & (blue >= 22)
    orange = (red >= 165) & (red >= green + 20) & (green >= blue + 30) & (green >= 55)
    if cool.mean() < 0.20 or not 0.008 <= orange.mean() <= 0.10:
        return None

    # Keep most of the glow away from the HUD. Sunset bands and health bars
    # are much wider than tall. A flat orange icon also lacks a hot core.
    h, w = orange.shape
    middle = np.s_[h // 4:h - h // 4, w // 4:w - w // 4]
    body = orange[middle]
    height = np.count_nonzero(body.any(axis=1))
    width = np.count_nonzero(body.any(axis=0))
    if body.sum() < 0.70 * orange.sum() or height < 0.09 * h or width > 3 * height:
        return None
    # Sparse sparks can cover the same area without forming a flame.
    solid = body[:-1, :-1] & body[1:, :-1] & body[:-1, 1:] & body[1:, 1:]
    if solid.sum() < 0.15 * body.sum():
        return None
    hot = ((red >= 220) & (green >= 130) & (green >= blue + 45) & (red >= green))[middle]
    rim = body & ~hot
    minimum = 0.001 * orange.size
    if np.count_nonzero(rim) < minimum:
        return None
    y, x = np.nonzero(body)
    rgb = tuple(round(channel[middle][rim].mean()) for channel in (red, green, blue))
    strong = np.count_nonzero(hot) >= minimum
    shape = _flame_shape(sample, body, hot, minimum, accent) if strong and accent is not None else None
    return ValheimFlame(strong, float(x.mean() / w), float(y.mean() / h), len(x), rgb, shape)


def has_valheim_fire(frame: np.ndarray) -> bool:
    """A single strong observation still requires both the body and hot core."""
    flame = valheim_flame(frame)
    return flame is not None and flame.hot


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
