"""Small offline automation snapshot for tests of the socket handshake."""
from types import SimpleNamespace


def socket_automation(*, current_mode="idle", mode_source="test", house_state="home", activity="general"):
    return SimpleNamespace(
        current_mode=current_mode, mode_source=mode_source, manual_override=None,
        house_state=house_state, activity=activity, get_time_period=lambda: "day",
        override_source=None, override_user_owned=False,
        dnd_status=lambda: {"enabled": False, "expiry_utc": None, "minutes_remaining": 0},
    )
