"""Regression for a foreground game while a scheduled room and media coexist."""
from backend.api.routes.automation import receive_screen_color
from tests.test_activity_detector import game_poll  # noqa: F401
from tests.test_desk_frame import frame
from tests.test_scheduled_desk import activity, game, levels  # noqa: F401


async def test_game_takes_over_desk_without_ending_schedule(game, game_poll):  # noqa: F811
    _, poll = game_poll
    await game.schedule._maybe_flip_gameday()
    await activity(game, poll(0, "vlc.exe"))
    assert levels(game) == (160, 70, 30)
    for second in (5, 10):
        assert poll(second, "valheim.exe") == "watching"
        assert not (await receive_screen_color(frame("gaming"), game.request))["applied"]
    await activity(game, poll(15, "valheim.exe"))
    assert game.engine.current_mode == "gameday"
    assert game.engine.scheduled_desk_mode() == "gaming"
    result = await receive_screen_color(frame("gaming"), game.request)
    assert result["gradient_applied"]
    shade, glass, gradient = levels(game)
    assert (shade, glass) == (210, 56)
    assert 89 <= gradient <= 140
    assert poll(20, "code.exe") == "gaming"
    assert game.engine.current_mode == "gameday"
