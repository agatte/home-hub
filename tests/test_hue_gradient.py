"""Native CLIP palette projection, independent brightness and honest swatches."""
from copy import deepcopy

import pytest

from backend.services.hue_gradient import capabilities, clip_payload, observed, preview_hex


@pytest.fixture
def light():
    return {
        "color": {
            "gamut": {
                "red": {"x": .6915, "y": .3083},
                "green": {"x": .17, "y": .7},
                "blue": {"x": .1532, "y": .0475},
            },
            "xy": {"x": .3, "y": .36},
        },
        "on": {"on": False},
        "dimming": {"brightness": 1.57},
        "gradient": {
            "points_capable": 5,
            "mode": "interpolated_palette",
            "mode_values": ["interpolated_palette", "segmented_palette", "future"],
            "points": [],
        },
        "color_temperature": {
            "mirek_schema": {"mirek_minimum": 153, "mirek_maximum": 500},
        },
    }


def test_real_gamut_order_round_trip_with_no_power_or_brightness(light):
    stops = ("#FF0000", "#00FF00", "#0000FF")
    state = {"gradient": stops, "gradient_mode": "segmented_palette"}
    before = deepcopy(light)
    payload = clip_payload(state, light)
    assert set(payload) == {"gradient"}
    row = payload["gradient"]
    assert row["mode"] == "segmented_palette"
    assert len(row["points"]) == 3
    assert all(set(p) == {"color"} and set(p["color"]) == {"xy"} for p in row["points"])
    assert row["points"][0]["color"]["xy"] == light["color"]["gamut"]["red"]
    for point in row["points"]:
        x, y = point["color"]["xy"].values()
        assert .1532 <= x <= .6915 and .0475 <= y <= .7
    assert light == before
    light["gradient"].update(row)
    view = observed(light)
    assert view["on"] is False and view["brightness"] == 2
    assert view["mode"] == "segmented_palette" and len(view["points"]) == 3
    for pos, color in enumerate(view["points"]):
        channels = bytes.fromhex(color[1:])
        assert channels[pos] == 255 == max(channels)
        assert sum(v == 255 for v in channels) == 1
    assert clip_payload({"gradient": stops[::-1]}, light)["gradient"]["points"] == row["points"][::-1]


@pytest.mark.parametrize("state,expected", [
    ({"on": False}, {"on": {"on": False}}),
    ({"on": True}, {"on": {"on": True}}),
    ({"ct": 450}, {"color_temperature": {"mirek": 450}}),
    ({"bri": 127}, {"dimming": {"brightness": 50.0}}),
    ({"bri": 254, "on": True, "transitiontime": 8}, {
        "dimming": {"brightness": 100.0}, "on": {"on": True}, "dynamics": {"duration": 800},
    }),
])
def test_no_implied_fields(light, state, expected):
    assert clip_payload(state, light) == expected


@pytest.mark.parametrize("state", [
    {}, {"on": 0}, {"on": False, "bri": 4}, {"bri": True}, {"bri": 0}, {"bri": 255},
    {"bri": 1.1}, {"ct": 111}, {"ct": 510}, {"transitiontime": 2}, {"on": True, "transitiontime": 601},
    {"hue": 10, "sat": 220}, {"color": "#000000"}, {"color": "#abc"}, {"color": "#FF1122\n"},
    {"color": "#123456", "gradient": ("#234567", "#345678")}, {"ct": 300, "color": "#123456"},
    {"gradient": ("#000000", "#FFFFFF")}, {"gradient": ("#112233",)}, {"gradient": []},
    {"gradient": ("#FF1122",) * 6}, {"gradient_mode": "segmented_palette"},
    {"gradient": ("#112233", "#445566"), "gradient_mode": "future"},
    {"color": 42}, {"brightness": 22}, {"effect": "fire"},
])
def test_bad_or_mixed_intent_never_creates_a_command(light, state):
    with pytest.raises(ValueError):
        clip_payload(state, light)


@pytest.mark.parametrize("bad", [None, {}, {"x": float("nan"), "y": .4}, {"x": True, "y": .6},
                                 {"x": 0, "y": 0}, {"x": .8, "y": .6}])
def test_unknown_points_are_not_invented(light, bad):
    assert preview_hex({"xy": bad}) is None
    light["gradient"]["points"] = [{"color": light["color"]}, {"color": {"xy": bad}}]
    assert observed(light)["points"] == []
    light["color"]["gamut"]["red"] = bad
    assert capabilities(light) == (0, ())


@pytest.mark.parametrize("count,expected", [(0, 0), (True, 0), (None, 0), (2, 2), (5, 5), (99, 5)])
def test_capabilities_use_supported_stops_only(light, count, expected):
    light["gradient"]["points_capable"] = count
    maximum, modes = capabilities(light)
    assert maximum == expected
    assert "future" not in modes
    if maximum:
        assert modes == ("interpolated_palette", "segmented_palette")
        assert clip_payload({"gradient": ("#ACBE12",) * maximum}, light)
    with pytest.raises(ValueError):
        clip_payload({"gradient": ("#112233",) * (expected + 1)}, light)
    light["gradient"]["mode_values"] = ["unknown"]
    assert capabilities(light) == (0, ())
