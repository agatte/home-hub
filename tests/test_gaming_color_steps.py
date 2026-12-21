"""Gaming gradient convergence on dark, sustained scenes."""

import pytest

from backend.services.bedroom_gradient import _palette, _quiet_step
from backend.services.pc_agent.desk_palette import fire_palette


@pytest.mark.parametrize("rgb", [(12, 22, 31), (3, 13, 30), (10, 20, 40)])
@pytest.mark.parametrize("count", [2, 3, 5])
def test_dark_fire_converges_and_returns_to_cool_scene(rgb, count):
    scene = [rgb] * count
    prior = _palette(scene, 5, (81, 114), {}, gaming=True)
    original = prior
    for bands, warm in [(fire_palette(scene), True), (scene, False)]:
        for _ in range(6):
            state = _palette(bands, 5, (81, 114), prior, gaming=True)
            assert state["bri"] == original["bri"]
            assert state["gradient"][0] == original["gradient"][0]
            assert "on" not in state and state["transitiontime"] == 15
            prior = state
        red, green, blue = bytes.fromhex(state["gradient"][-1][1:])
        if warm:
            assert red > green > blue and red >= 2 * blue
        else:
            assert blue > green > red and blue >= 2 * red
        assert _palette(bands, 5, (81, 114), state, gaming=True) is state


def test_ignore_tiny_jitter_and_scale_only_and_preserve_video_threshold():
    assert _quiet_step("#080809", "#0A0808", True)
    assert _quiet_step("#080810", "#0B0B16", True)
    assert _quiet_step("#111212", "#17120B", False)
    assert not _quiet_step("#111212", "#17120B", True)
    for gaming in (True, False):
        assert not _quiet_step("#202020", "#282020", gaming)
