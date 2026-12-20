"""Synthetic monitor frames only. No connection to the desktop or lights."""

import numpy as np
import pytest

from backend.services.pc_agent.desk_palette import desk_palette


def _bands(colors):
    frame = np.zeros((200, 360, 3), dtype=np.uint8)
    for band, color in zip(np.split(frame[10:190], 5), colors, strict=True):
        band[:] = color
    frame[:10] = colors[0]
    frame[190:] = colors[-1]
    return frame


@pytest.mark.parametrize("frame", [
    None, [], np.ones((60, 45)), np.ones((20, 21, 4), dtype=np.uint8),
    np.zeros((0, 6, 3), dtype=np.uint8), np.ones((100, 100, 3), dtype=float),
    np.full((180, 320, 3), 10, dtype=np.uint8),
])
def test_abstains(frame):
    assert desk_palette(frame) == []


def test_tiny_blue_icon_cannot_own_dark_or_neutral_scene():
    for level in (0, 86, 245):
        frame = np.full((180, 320, 3), level, dtype=np.uint8)
        frame[85:95, 151:169] = (15, 5, 255)
        assert desk_palette(frame) == ([[level] * 3] * 2 if level else [])


def test_letterbox_hud_and_caption_leave_storm_and_fire_separate():
    frame = np.zeros((180, 320, 3), dtype=np.uint8)
    frame[30:90] = (37, 68, 139)
    frame[90:150] = (216, 101, 34)
    frame[30:47, :30] = (0, 255, 0)
    frame[129:133, 100:210] = 255
    before = frame.copy()
    colors = desk_palette(frame)
    assert colors[0] == [37, 68, 139]
    assert colors[-1] == [216, 101, 34]
    assert colors == desk_palette(frame)
    np.testing.assert_array_equal(frame, before)


def test_broad_flame_against_stone_can_change_only_lower_region():
    frame = np.full((180, 320, 3), 40, dtype=np.uint8)
    frame[119:, 92:228] = (218, 102, 25)
    colors = desk_palette(frame)
    assert colors[0] == [40, 40, 40]
    red, green, blue = colors[-1]
    assert red > 100 and red > green > blue


@pytest.mark.parametrize("colors,stride", [
    ([[20 + i * 10, 80, 180 - i * 10] for i in range(5)], 4),
    ([[20, 50, b] for b in (60, 110, 160, 110, 60)], 2),
    ([[20, 60, 170], [100, 108, 168], [40, 88, 58], [164, 102, 62], [89, 38, 12]], 1),
])
def test_simplifies_only_redundant_stops(colors, stride):
    palette = desk_palette(_bands(colors))
    assert palette == colors[::stride]
    assert all(type(channel) is int for color in palette for channel in color)


def test_4k_input_has_bounded_sample_size(monkeypatch):
    frame = np.broadcast_to(np.array([45, 80, 97], dtype=np.uint8), (2160, 3840, 3))
    sizes = []
    original = np.partition

    def count_rows(pixels, *args, **kwargs):
        sizes.append(len(pixels))
        return original(pixels, *args, **kwargs)

    monkeypatch.setattr(np, "partition", count_rows)
    assert desk_palette(frame) == [[45, 80, 97]] * 2
    assert 0 < sum(sizes) <= 160 * 90


@pytest.mark.parametrize("bars", ["top", "bottom", "both"])
def test_controls_around_black_video_do_not_fill_the_lamp(bars):
    frame = np.zeros((900, 1600, 3), dtype=np.uint8)
    if bars in ("top", "both"):
        frame[:105] = (240, 230, 210)
    if bars in ("bottom", "both"):
        frame[-105:] = (198, 212, 232)
    frame[448:452, 798:802] = (255, 255, 255)
    assert desk_palette(frame) == []


def test_sky_and_fire_can_survive_a_dark_center():
    frame = np.zeros((900, 1600, 3), dtype=np.uint8)
    frame[:240] = (45, 98, 164)
    frame[650:, 440:1160] = (234, 95, 37)
    colors = desk_palette(frame)
    assert colors[0][2] > colors[0][0]
    assert colors[-1][0] > colors[-1][2]
