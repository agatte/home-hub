"""Silent Game Day commentary tests. All HTTP traffic stays in memory."""

import asyncio

import httpx
import pytest

from backend.services.gameday_commentary import compose, local_line


@pytest.fixture(autouse=True)
def requests(monkeypatch):
    sent = []

    async def unexpected(*args, **kwargs):
        pytest.fail("Unexpected request")

    monkeypatch.setattr(httpx.AsyncClient, "post", unexpected)
    return sent


@pytest.mark.parametrize("kind,facts,expected", [
    ("pregame", {"opponent": "Comets", "colts_record": "9-3", "opponent_record": "8-4-1"},
     ["Comets", "9-3", "8-4-1"]),
    ("celebration", {"scoring_team": "colts", "play_type": "touchdown",
                     "player": "Taylor", "player_touchdowns": 2}, ["Touchdown", "2", "Taylor"]),
    ("celebration", {"scoring_team": "colts", "play_type": "field_goal",
                     "yards": 44, "kicker": "  "}, ["44 yards", "Three"]),
    ("drive", {"team": "colts", "plays": 1, "yards": 0, "elapsed": "0:14"},
     ["Colts", "1 play,", "0 yards", "0:14"]),
    ("drive", {"team": "opp", "opponent": "Comets", "plays": 3, "yards": -1},
     ["Comets", "3 plays", "-1 yard."]),
    ("halftime", {"score_colts": 0, "score_opp": 0}, ["Halftime", "tied at 0"]),
    ("halftime", {"score_colts": 10, "score_opp": 14}, ["Halftime", "trail by 4"]),
    ("postgame", {"score_colts": 17, "score_opp": 13, "largest_deficit": 10},
     ["Final score", "trailing by 10", "win by 4"]),
    ("postgame", {"score_colts": 7, "score_opp": 9}, ["Final score", "lose by 2"]),
])
async def test_local_copy(kind, facts, expected):
    line = local_line(kind, facts)
    assert all(part in line for part in expected)
    assert await compose(kind, facts) == await compose(kind, facts, api_key=" ") == line


@pytest.mark.parametrize("kind,facts", [
    ("pregame", {"opponent": " "}),
    ("celebration", {"scoring_team": "opp", "play_type": "touchdown"}),
    ("celebration", {"play_type": "field_goal"}),
    ("celebration", {"scoring_team": "colts", "play_type": "extra_point_good"}),
    ("drive", {"team": "colts", "yards": False, "elapsed": "3:66"}),
    ("drive", {"plays": 3}),
    ("halftime", {"score_opp": 10}),
    ("postgame", {"score_colts": False, "score_opp": 0}),
    ("postgame", {"score_colts": -1, "score_opp": 7}),
])
async def test_missing_or_ineligible_is_silent(kind, facts):
    assert await compose(kind, facts, api_key="dummy") == ""


def _reply(text):
    return {"status": "completed", "output": [
        {"type": "reasoning"},
        {"type": "message", "role": "assistant", "status": "completed",
         "content": [{"type": "output_text", "text": text}]},
    ]}


@pytest.mark.parametrize("reply", [
    _reply('{"line":"1"}'),
    _reply('{"line":"7"}'),
    _reply('{"line":"1","score":55}'),
    _reply('{"line":true}'),
    _reply("Unverified words"),
    dict(_reply('{"line":"1"}'), status="incomplete"),
    {"status": "completed", "output": [{"type": "refusal"}]},
    httpx.ReadTimeout("slow"),
    TimeoutError(),
    429,
    asyncio.CancelledError(),
])
async def test_only_local_choices_can_reach_speech(monkeypatch, requests, reply):
    facts = {"opponent": "Comets", "stakes": "preseason", "private": "unrelated input"}

    async def fake(client, url, **kwargs):
        requests.append(url)
        body = kwargs["json"]
        assert body["store"] is False and "unrelated" not in str(body)
        assert body["text"]["format"]["strict"]
        assert kwargs["headers"]["Authorization"] == "Bearer dummy"
        if isinstance(reply, BaseException):
            raise reply
        return httpx.Response(
            429 if reply == 429 else 200, json=reply, request=httpx.Request("POST", url),
        )

    monkeypatch.setattr(httpx.AsyncClient, "post", fake)
    if isinstance(reply, asyncio.CancelledError):
        with pytest.raises(asyncio.CancelledError):
            await compose("pregame", facts, api_key="dummy")
    else:
        line = await compose("pregame", facts, api_key="dummy")
        if reply == _reply('{"line":"1"}'):
            assert line == "Indianapolis takes on the Comets. It's a preseason matchup."
        else:
            assert line == local_line("pregame", facts)
    assert requests == ["https://api.openai.com/v1/responses"]


@pytest.mark.parametrize("kind,facts,expected", [
    ("pregame", {"opponent": "Comets", "stakes": "victory_lap"}, "strong playoff position"),
    ("drive", {"team": "colts", "yards": 44, "plays": 8}, "5.5 yards per play"),
    ("celebration", {"play_type": "touchdown", "scoring_team": "colts", "score_colts": 14,
                     "score_opp": 14, "largest_deficit": 14}, "erased a 14-point deficit"),
])
async def test_contextual_selection(monkeypatch, kind, facts, expected):
    async def last_option(client, url, **kwargs):
        choices = kwargs["json"]["text"]["format"]["schema"]["properties"]["line"]["enum"]
        return httpx.Response(
            200, json=_reply('{"line":"' + choices[-1] + '"}'), request=httpx.Request("POST", url),
        )

    monkeypatch.setattr(httpx.AsyncClient, "post", last_option)
    assert expected in await compose(kind, facts, api_key="dummy")


@pytest.mark.parametrize("difference,expected", [
    (-9, "multiple scores"), (-8, "two-point conversion"), (-7, "extra point"),
    (-6, "tie it before the try"), (-5, "touchdown would put Indy ahead"),
    (-3, "field goal would tie"), (-1, "field goal would put Indy ahead"),
    (0, "field goal would put Indy ahead"), (3, "out of field goal range"),
    (4, "field goal alone can't catch Indy"), (9, "clock moving"),
])
def test_half_analysis_uses_only_current_margin(difference, expected):
    facts = {"score_colts": 14 + difference, "score_opp": 14}
    assert expected in local_line("halftime", facts)
    assert expected not in local_line("postgame", facts)


@pytest.mark.parametrize("kind", ["halftime", "postgame"])
@pytest.mark.parametrize("play,text", [
    ({"play_type": "touchdown", "player": "Taylor", "yards": 31}, "Taylor scored a 31-yard touchdown"),
    ({"play_type": "field_goal", "kicker": "Smith", "yards": 45}, "Smith hit a 45-yard field goal"),
    ({"play_type": "defensive_td"}, "The defense scored a touchdown"),
])
def test_every_report_includes_verified_key_play(kind, play, text):
    from backend.services.gameday_commentary import _options

    facts = {"score_colts": 14, "score_opp": 17, "key_play": dict(play, scoring_team="colts")}
    for line in _options(kind, facts):
        assert text in line and "14" in line and "17" in line
        assert "winner" not in line and "decisive" not in line


@pytest.mark.parametrize("overrides", [
    {"scoring_team": "opp"}, {"scoring_team": None}, {"synthetic": True},
    {"timestamp_trusted": False}, {"play_type": "other"},
])
def test_reject_unknown_or_contradictory_key_plays(overrides):
    play = {"play_type": "touchdown", "scoring_team": "colts", "player": "Taylor"}
    facts = {"score_colts": 10, "score_opp": 17, "key_play": play | overrides}
    assert "Taylor" not in local_line("halftime", facts)
    assert "Taylor" not in local_line("postgame", dict(facts, score_colts=3, key_play=play))


def test_pregame_keeps_records_and_stakes_in_every_variant():
    from backend.services.gameday_commentary import _options

    facts = {"colts_record": "10-3", "opponent_record": "9-4", "opponent": "Comets",
             "stakes": "big_stakes"}
    for line in _options("pregame", facts):
        assert "10-3" in line and "9-4" in line and "standings" in line
    assert "Even records" in _options("pregame", dict(facts, opponent_record="10-3"))[1]
