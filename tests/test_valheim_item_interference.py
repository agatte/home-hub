"""Synthetic checks for a changing highlight beside an established Valheim flame."""

import numpy as np
import pytest

from backend.services.pc_agent.desk_palette import desk_palette, fire_palette, valheim_flame
from tests.test_screen_sync_pre_sample import _scheduled
from tests.test_valheim_fire import _dark_fire, _fire, _posts, _scene, _vary_core


def _item(frame, color=(12, 245, 190)):
    result = frame.copy()
    result[94:128, 214:248] = color
    return result


def _frames(monkeypatch, *pairs):
    run = _scheduled(monkeypatch, [_scene(), *[post for _, post in pairs]],
                     [pre for pre, _ in pairs])
    assert len(run.posts) == len(pairs) + 1
    return [item["desk_frame"] for _, item in run.posts[1:]]


@pytest.mark.parametrize("color", [(12, 245, 190), (242, 11, 250)])
@pytest.mark.parametrize("first", [False, True])
def test_side_item_cannot_displace_the_same_connected_flame(monkeypatch, first, color):
    hot = _fire()
    side = _item(hot, color)
    preview, regular = (side, hot) if first else (hot, side)
    # No change to the actual fire or to the surrounding bands in the report.
    assert np.array_equal(hot[:, 120:200], side[:, 120:200])
    start, kept, clear = _frames(monkeypatch, (hot, hot), (preview, regular), (side, _scene()))
    assert start["valheim_fire"] is kept["valheim_fire"] is True
    assert kept["bands"] == fire_palette(desk_palette(regular))
    assert set(kept) == {"activity", "edges", "bands", "highlight", "valheim_fire"}
    assert "valheim_fire" not in clear and clear["bands"] == desk_palette(_scene())


def test_item_mismatch_cannot_start_or_renew_fire(monkeypatch):
    hot = _fire()
    change = (hot, _item(hot))
    frames = _frames(monkeypatch, change, (hot, hot), change, change, change, change, (hot, hot))
    # The normal deadline still ends the hold. Only a clean pair restarts it.
    assert [i for i, d in enumerate(frames) if d.get("valheim_fire")] == [1, 2, 3, 6]


@pytest.mark.parametrize("case", ["weak", "no_body", "occluded", "shifted", "rectangle",
                                  "detached", "new_core", "other_window"])
@pytest.mark.parametrize("first", [False, True])
def test_a_changed_subject_or_missing_evidence_releases(monkeypatch, case, first):
    hot = _fire()
    other = hot.copy()
    if case == "weak":
        other = _vary_core(_fire, 2)
    elif case == "no_body":
        other = _scene()
    elif case == "occluded":
        other[60:, 136:184] = (40, 58, 76)
    elif case == "shifted":
        other = np.roll(hot, 25, axis=1)
    elif case in {"rectangle", "detached"}:
        other = _scene()
        other[67:113, 129:191] = (212, 95, 15)
        x = 160 if case == "rectangle" else 213
        other[81:99, x - 9:x + 9] = (250, 186, 52)
        assert valheim_flame(other).hot
    elif case == "new_core":
        other = _vary_core(_fire, 0)
        other[84:96, 156:164] = (250, 186, 52)
        assert valheim_flame(other).hot
    other = _item(other)
    if case == "other_window":
        other = dict(frame=other, handle=77)
    change = (other, hot) if first else (hot, other)
    start, released, restored = _frames(monkeypatch, (hot, hot), change, (hot, hot))
    assert start["valheim_fire"] is restored["valheim_fire"] is True
    assert "valheim_fire" not in released


@pytest.mark.parametrize("delay,accepted", [(2.49, True), (2.50, False)])
def test_last_covered_report_must_survive_the_final_focus_check(monkeypatch, delay, accepted):
    # Regular observations at 0, 2.5, 5 and 7.5 s. The original hold ends at
    # 10 s, exactly when the last regular sample's validity also ends.
    hot = _fire()
    calls = _posts(monkeypatch, ["fire", "fire", "fire", "slow_focus"],
                   [hot, hot, _item(hot), hot], final_delay=delay)
    assert calls[2]["desk_frame"]["valheim_fire"] is True
    assert ("desk_frame" in calls[-1]) is accepted
    if accepted:
        assert calls[-1]["desk_frame"]["valheim_fire"] is True


def test_partial_remaining_hold_cannot_authorize_a_delayed_hot_pair(monkeypatch):
    # The last sample starts at 9.75 s. Both images are fresh at the 10 s
    # focus read, but an unmatched accent cannot extend the original deadline.
    hot = _fire()
    calls = _posts(monkeypatch, ["fire", "near_limit", "fire", "slow_focus"],
                   [hot, hot, _item(hot), hot], final_delay=.25)
    assert calls[2]["desk_frame"]["valheim_fire"] is True
    assert "valheim_fire" not in calls[3]["desk_frame"]
    assert calls[3]["desk_frame"]["bands"] == desk_palette(hot)


def test_ambiguous_rectangular_fire_and_item_cannot_override_a_mismatch(monkeypatch):
    dark = _dark_fire().repeat(2, axis=0).repeat(2, axis=1)
    replacement = dark.copy()
    replacement[76:116, 124:196] = (250, 103, 18)
    replacement[80:92, 136:174] = (254, 185, 44)
    assert valheim_flame(dark).same_body(valheim_flame(replacement))
    start, released = _frames(monkeypatch, (dark, dark), (dark, _item(replacement)))
    assert start["valheim_fire"] is True
    assert "valheim_fire" not in released


@pytest.mark.parametrize("case", ["circle", "core_color", "rim_color", "core_shape", "core_shift"])
@pytest.mark.parametrize("first", [True, False])
def test_round_lookalikes_do_not_inherit_a_fire_hold(monkeypatch, case, first):
    hot = _fire()
    y, x = np.ogrid[-90:90, -160:160]
    outer = (x / 32) ** 2 + (y / 26) ** 2 < 1
    inner = (x / 21) ** 2 + (y / 15) ** 2 < 1
    if case == "circle":
        outer = x ** 2 + y ** 2 < 29 ** 2
    elif case == "core_shape":
        inner = (x / 12) ** 2 + (y / 21) ** 2 < 1
    elif case == "core_shift":
        inner = np.roll(inner, 6, axis=1)
    other = _scene()
    other[outer] = (190, 75, 8) if case == "rim_color" else (212, 95, 15)
    other[inner] = (244, 215, 161) if case == "core_color" else (250, 186, 52)
    assert valheim_flame(other).hot and valheim_flame(hot).same_body(valheim_flame(other))
    changed = (_item(other), hot) if first else (hot, _item(other))
    start, released = _frames(monkeypatch, (hot, hot), changed)
    assert start["valheim_fire"] is True
    assert "valheim_fire" not in released


def test_one_grid_cell_of_motion_and_a_small_exposure_change(monkeypatch):
    hot = _fire()
    moved = np.roll(hot, 2, axis=1)
    moved[moved[:, :, 0] > 200] -= 4
    start, kept = _frames(monkeypatch, (hot, hot), (hot, _item(moved)))
    assert start["valheim_fire"] is kept["valheim_fire"] is True


def test_two_unrelated_winning_highlights_are_not_evidence_of_the_flame(monkeypatch):
    hot = _fire()
    first = _item(hot)
    second = _item(hot, (242, 11, 250))
    start, released = _frames(monkeypatch, (hot, hot), (first, second))
    assert start["valheim_fire"] is True
    assert "valheim_fire" not in released
