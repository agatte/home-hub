"""Exercise the skill dispatcher with a fake transport and no AWS dependencies."""
import json
import logging
from unittest.mock import Mock, patch

import pytest

# The standalone Lambda configures the root logger during import.
with patch.object(logging.getLogger(), "setLevel"):
    from alexa_skill import lambda_function as skill

PARTY = {"Scene": {"resolutions": {"resolutionsPerAuthority": [{
    "status": {"code": "ER_SUCCESS_MATCH"},
    "values": [{"value": {"id": "house_party", "name": "party"}}],
}]}}}

WRITES = [
    ("SetModeIntent", {"Mode": {"value": "gaming"}}, "automation/override", {"mode": "gaming"}, "Setting gaming mode."),
    ("ReleaseOverrideIntent", {}, "automation/override", {"mode": "auto"}, "Releasing manual override."),
    ("PlayMusicIntent", {}, "sonos/smart-play", None, "Playing."),
    ("PauseMusicIntent", {}, "sonos/pause", None, "Paused."),
    ("AdjustBrightnessIntent", {"Direction": {"value": "down"}}, "lights/brightness/down", None, "Dimmer."),
    ("SetEffectIntent", {"Effect": {"value": "fire"}}, "scenes/effects/fire", None, "Fire effect on."),
    ("StopEffectIntent", {}, "scenes/effects/stop", None, "Effect stopped."),
    ("ActivateSceneIntent", PARTY, "scenes/house_party/activate", None, "Setting the party scene."),
    ("EnableDNDIntent", {}, "automation/dnd", {"duration_minutes": 120}, "Do not disturb on for 2 hours."),
    ("DisableDNDIntent", {}, "automation/dnd", None, "Do not disturb off."),
    ("AdjustVolumeIntent", {"VolumeDirection": {"value": "up"}}, "sonos/volume/up", None, "Music up."),
    ("NextTrackIntent", {}, "sonos/next", None, "Skipping."),
    ("PreviousTrackIntent", {}, "sonos/previous", None, "Going back."),
]


@pytest.mark.parametrize("name,slots,path,body,confirmation", WRITES)
def test_each_write_requires_a_positive_receipt(monkeypatch, name, slots, path, body, confirmation):
    event = {"request": {"type": "IntentRequest", "intent": {"name": name, "slots": slots}}}
    method = "DELETE" if name == "DisableDNDIntent" else "POST"
    unconfirmed = "Home Hub couldn't confirm that change."
    receipt = {"status": "ok"}
    if path == "automation/dnd":
        receipt.update(enabled=method == "POST", duration_minutes=120 if method == "POST" else 0)
    elif path == "sonos/volume/up":
        receipt.update(direction="up", volume=35)
    for status, text, expected in [
        (200, json.dumps(receipt), confirmation),
        (200, '{"status":"partial_failure"}', "Some changes may have applied. Check Home Hub for the result."),
        (200, '{"status":"error"}', unconfirmed),
        (200, '{"status":true}', unconfirmed),
        (200, '{}', unconfirmed),
        (200, '["ok"]', unconfirmed),
        (200, 'null', unconfirmed),
        (200, 'malformed', unconfirmed),
        (204, '', unconfirmed),
        (409, '{"status":"ok"}', unconfirmed),
        (0, 'timeout', unconfirmed),
    ]:
        transport = Mock(return_value=(status, text))
        monkeypatch.setattr(skill, "_call_homehub", transport)
        response = skill.lambda_handler(event, None)["response"]
        transport.assert_called_once_with("/api/" + path, body, method=method)
        assert response["outputSpeech"]["text"] == expected, (status, text)
        assert response["shouldEndSession"] is True


@pytest.mark.parametrize("handler,state", [
    (skill._handle_enable_dnd, {"enabled": False, "duration_minutes": 0}),
    (skill._handle_enable_dnd, {"enabled": True, "duration_minutes": 30}),
    (skill._handle_enable_dnd, {"enabled": 1, "duration_minutes": 120}),
    (skill._handle_disable_dnd, {"enabled": True, "duration_minutes": 120}),
    (skill._handle_disable_dnd, {}),
])
def test_dnd_does_not_confirm_a_superseded_or_missing_state(monkeypatch, handler, state):
    transport = Mock(return_value=(200, json.dumps({"status": "ok", **state})))
    monkeypatch.setattr(skill, "_call_homehub", transport)
    response = handler({})
    assert response["response"]["outputSpeech"]["text"] == "Home Hub couldn't confirm that change."
    transport.assert_called_once()


@pytest.mark.parametrize("direction,volume,expected", [
    ("up", 100, "Volume is at 100."),
    ("down", 0, "Volume is at 0."),
    ("up", 99, "Music up."),
    ("down", 1, "Music down."),
])
def test_volume_reports_the_limit_without_claiming_movement(monkeypatch, direction, volume, expected):
    receipt = {"status": "ok", "direction": direction, "volume": volume}
    transport = Mock(return_value=(200, json.dumps(receipt)))
    monkeypatch.setattr(skill, "_call_homehub", transport)
    response = skill._handle_adjust_volume({"VolumeDirection": {"value": direction}})
    assert response["response"]["outputSpeech"]["text"] == expected
    transport.assert_called_once_with(f"/api/sonos/volume/{direction}", None, method="POST")


@pytest.mark.parametrize("direction,fields", [
    ("up", {}),
    ("up", {"direction": "up"}),
    ("down", {"volume": 25}),
    ("down", {"direction": "up", "volume": 25}),
    ("up", {"direction": "up", "volume": 0}),
    ("down", {"direction": "down", "volume": 100}),
    *[("up", {"direction": "up", "volume": value}) for value in (None, True, "100", 100.0, -1, 101)],
])
def test_invalid_volume_receipt_is_not_confirmation(monkeypatch, direction, fields):
    transport = Mock(return_value=(200, json.dumps({"status": "ok", **fields})))
    monkeypatch.setattr(skill, "_call_homehub", transport)
    response = skill._handle_adjust_volume({"VolumeDirection": {"value": direction}})
    assert response["response"]["outputSpeech"]["text"] == "Home Hub couldn't confirm that change."
    transport.assert_called_once()


@pytest.mark.parametrize("direction", ["up", "down"])
def test_failed_volume_read_does_not_imply_a_disconnect(monkeypatch, direction):
    transport = Mock(return_value=(503, '{"detail":"Sonos volume unavailable"}'))
    monkeypatch.setattr(skill, "_call_homehub", transport)
    response = skill._handle_adjust_volume({"VolumeDirection": {"value": direction}})
    assert response["response"]["outputSpeech"]["text"] == "Sonos volume is unavailable."
    transport.assert_called_once_with(f"/api/sonos/volume/{direction}", None, method="POST")


def test_no_adjustment_is_not_a_brightness_change(monkeypatch):
    transport = Mock(return_value=(200, '{"status":"ok","updated":[]}'))
    monkeypatch.setattr(skill, "_call_homehub", transport)
    response = skill._handle_adjust_brightness({"Direction": {"value": "up"}})
    assert response["response"]["outputSpeech"]["text"] == "No lights were adjusted."
    transport.assert_called_once()


@pytest.mark.parametrize("handler,text,expected", [
    (skill._handle_what_mode, '{"current_mode":"gaming"}', "gaming mode."),
    (skill._handle_whats_playing, '{"state":"PLAYING","track":"Song"}', "Playing Song."),
])
def test_reads_do_not_require_write_receipts(monkeypatch, handler, text, expected):
    transport = Mock(return_value=(200, text))
    monkeypatch.setattr(skill, "_call_homehub", transport)
    assert handler({})["response"]["outputSpeech"]["text"] == expected
    assert transport.call_args.kwargs["method"] == "GET"
