"""Exercise the exact embeddable reader with synthetic owner receipts."""

from copy import deepcopy

import pytest

from scripts.deploy_camera_check import CameraCheckFailed, check_camera_start


LIVE = (
    {"details": {}, "tasks": [{"name": "camera", "stale": False}]},
    {"status": "ok", "configured": True, "enabled": True, "paused": False,
     "calibrating": False, "calibrated": False, "brightness_fresh": False,
     "yolo_authority_enabled": True, "yolo_authority_ready": True, "yolo_authority_init_error": None},
)
MISSING = (
    {"details": {"camera": "camera_enabled=true but no service is live"}, "tasks": []},
    {"status": "ok", "configured": True, "enabled": False, "available": False},
)
OFF = ({"details": {}, "tasks": []},
       {"configured": False, "enabled": False, "available": False, "status": "ok"})


def run(samples, *, history=None, previous=None):
    history = [] if history is None else history
    remaining = iter(samples)
    tick = [0]

    def read():
        history.append(tick[0])
        result = next(remaining)
        if isinstance(result, Exception):
            raise result
        return deepcopy(result)

    def sleep(delay):
        tick[0] += delay

    messages = []
    result = check_camera_start(read, previous=previous, progress=messages.append,
                                clock=lambda: tick[0], sleep=sleep)
    return result, messages


def test_uncalibrated_active_service_and_deliberate_off_do_not_trigger_recovery():
    history = []
    assert run([LIVE, LIVE], history=history) == (LIVE, [])
    assert history == [0, 5]
    assert run([OFF]) == (OFF, [])


@pytest.mark.parametrize("health,camera", [
    (OFF[0], {"configured": False, "enabled": False, "status": "ok"}),
    (OFF[0], {**OFF[1], "available": True}),
    (OFF[0], {**OFF[1], "shutdown_unconfirmed": True}),
    ({"details": {}}, OFF[1]),
    (LIVE[0], OFF[1]),
    ({"tasks": [{"name": "camera", "stale": True}]}, OFF[1]),
])
def test_deliberate_off_requires_service_and_heartbeat_to_be_gone(health, camera):
    with pytest.raises(CameraCheckFailed, match="privacy"):
        run([(health, camera)])


@pytest.mark.parametrize("sample", [LIVE, MISSING, OFF])
def test_failed_saved_preference_probe_stops_in_any_camera_state(sample):
    health, camera = deepcopy(sample)
    health["details"]["camera_probe_error"] = "private internal error"
    with pytest.raises(CameraCheckFailed, match="preference") as exc:
        run([(health, camera)])
    assert "private" not in str(exc.value)


@pytest.mark.parametrize("sample", [LIVE, MISSING, OFF])
@pytest.mark.parametrize("light", [None, {}, {"enabled": False, "preference_confirmed": False}])
def test_lite_preference_uncertain_must_not_reactivate_meter_on_restart(sample, light):
    with pytest.raises(CameraCheckFailed, match="Lite brightness"):
        run([(sample[0], {**sample[1], "lite_brightness": light})])


def test_confirmed_lite_opt_out_allows_camera_preflight():
    live = LIVE[0], {**LIVE[1], "lite_brightness": {"enabled": False, "preference_confirmed": True}}
    assert run([live, live]) == (live, [])


@pytest.mark.parametrize("first", [MISSING, (MISSING[0], LIVE[1]),
                                    (MISSING[0], {**MISSING[1], "startup_reason": "camera_pending"})])
def test_missed_open_recovers_on_original_watchdog_without_changing_settings(first):
    history = []
    result, messages = run([first] * 30 + [LIVE, LIVE], history=history)
    assert result == LIVE and len(messages) == 6
    assert history[-2:] == [300, 305]
    assert "recovered" in messages[-1]


def test_wait_stops_on_first_lifecycle_or_invocation_change_and_at_the_deadline():
    with pytest.raises(RuntimeError, match="Sleep"):
        run([MISSING, RuntimeError("Sleep")])
    history = []
    with pytest.raises(CameraCheckFailed, match="Automatic recovery"):
        run([MISSING] * 38, history=history)
    assert history[-1] == 345


@pytest.mark.parametrize("field,value", [
    ("paused", True), ("calibrating", True), ("configured", None),
    ("yolo_authority_ready", False), ("yolo_authority_init_error", "private error"),
    ("brightness_fresh", None), ("calibrated", 0), ("enabled", False),
])
def test_no_recovery_for_a_different_problem(field, value):
    history = []
    with pytest.raises(CameraCheckFailed) as exc:
        run([(LIVE[0], {**LIVE[1], field: value})], history=history)
    assert history == [0] and "private error" not in str(exc.value)


@pytest.mark.parametrize("cause", ["camera_paused", "camera_dependency_unavailable",
                                   "camera_model_unavailable", "camera_shutdown_unconfirmed",
                                   "camera_start_failed", "undocumented"])
def test_missed_open_with_known_hold_or_unrecognized_problem_stops(cause):
    with pytest.raises(CameraCheckFailed):
        run([(MISSING[0], {**MISSING[1], "startup_reason": cause})])


@pytest.mark.parametrize("samples", [
    [MISSING, OFF], [LIVE, OFF], [LIVE, MISSING], [LIVE, ({"tasks": []}, LIVE[1])],
    [LIVE, (LIVE[0], {**LIVE[1], "calibrated": True})],
    [LIVE, (LIVE[0], {**LIVE[1], "yolo_authority_enabled": False})],
])
def test_drift_or_a_registration_only_heartbeat_never_qualifies(samples):
    with pytest.raises(CameraCheckFailed):
        run(samples)


@pytest.mark.parametrize("previous", [OFF[1], {**LIVE[1], "calibrated": True},
                                      {**LIVE[1], "yolo_authority_enabled": False}])
def test_preserve_previous_setting_on_postflight(previous):
    with pytest.raises(CameraCheckFailed):
        run([LIVE], previous=previous)
