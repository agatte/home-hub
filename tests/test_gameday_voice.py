"""Full-model Game Day speech. All provider traffic and playback are simulated."""
import asyncio
import base64
import io
import json
import wave
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from backend.services import gameday_voice as voice
from backend.services.tts_service import TTSService


@pytest.mark.parametrize("kind", [
    "touchdown", "return_td", "defensive_td", "kickoff", "field_goal",
    "safety", "two_point_conv", "halftime", "pregame", "postgame",
])
def test_voice_contract(kind):
    request = voice._request(kind, "Colts!")
    r = request["response"]
    assert voice.MODEL == "gpt-realtime-2.1"
    assert r["conversation"] == "none" and r["max_output_tokens"] == 1024
    assert r["input"][0]["content"] == [{"type": "input_text", "text": "Colts!"}]
    expected = "marin" if kind in ("pregame", "halftime", "postgame") else "coral"
    assert r["audio"]["output"] == {
        "voice": expected, "format": {"type": "audio/pcm", "rate": 24000},
    }
    assert ("bright lift" in r["instructions"]) == (kind in ("touchdown", "return_td", "defensive_td"))


@pytest.mark.parametrize("case", [
    "ok", "wrong_team", "wrong_score", "partial", "mixed", "too_long", "odd", "provider_error", "offline",
])
async def test_verified_audio_only(monkeypatch, case, caplog):
    pcm = b"\x01\x02" * 8000
    text = "Colts lead 17 to 10!"
    transcript = {"wrong_team": "Texans lead 17 to 10", "wrong_score": "Colts lead 17 to 13"}.get(
        case, "Colts lead 17 to 10.",
    )
    frames = [
        {"type": "session.created"},
        {"type": "response.output_audio.delta", "response_id": "one",
         "delta": base64.b64encode(pcm + (b"x" if case == "odd" else b"")).decode()},
        {"type": "response.done", "response": {
            "id": "two" if case == "mixed" else "one",
            "status": "incomplete" if case == "partial" else "completed",
            "output": [{"type": "reasoning"}, {
                "type": "message", "role": "assistant",
                "content": [{"type": "output_audio", "transcript": transcript}],
            }],
        }},
    ]
    if case == "provider_error":
        frames[1] = {"type": "error"}
    if case == "too_long":
        monkeypatch.setattr(voice, "MAX_BYTES", 10)
    sock = SimpleNamespace(send=AsyncMock(), recv=AsyncMock(side_effect=list(map(json.dumps, frames))))
    seen = []

    @asynccontextmanager
    async def fake(url, **kwargs):
        seen.append(url)
        if case == "offline":
            raise TimeoutError("mock-secret")
        yield sock

    monkeypatch.setattr(voice, "connect", fake)
    result = await voice.synthesize("halftime", text, "mock-secret")
    assert result == (pcm if case == "ok" else None)
    assert seen == ["wss://api.openai.com/v1/realtime?model=gpt-realtime-2.1"]
    assert "mock-secret" not in caplog.text and text not in caplog.text


async def test_wave_duration_and_no_early_playback(monkeypatch):
    stream = io.BytesIO()
    path = MagicMock()
    path.open.return_value.__enter__.return_value = stream
    tts = TTSService.__new__(TTSService)
    tts._shutdown = False
    tts._prepared_paths = set()
    tts._tts_dir = MagicMock()
    tts._tts_dir.__truediv__.return_value = path
    prepared = tts.prepare_pcm("Touchdown!", b"\x01\x00" * 96000)
    stream.seek(0)
    with wave.open(stream, "rb") as audio:
        assert audio.getparams()[:4] == (1, 2, 24000, 96000)
    assert tts._playback_wait("Touchdown!", path, prepared) == 5
    assert tts._playback_wait("Touchdown!", path, None) == 2
    assert tts._consume_prepared("Other", prepared) is None
    assert tts._consume_prepared("Touchdown!", prepared) is path
    assert tts._consume_prepared("Touchdown!", prepared) is None
    tts._shutdown = True
    assert tts.prepare_pcm("Colts", b"xx") is None


async def test_speech_cancellation_propagates(monkeypatch):
    monkeypatch.setattr(voice, "connect", MagicMock(side_effect=asyncio.CancelledError))
    with pytest.raises(asyncio.CancelledError):
        await voice.synthesize("pregame", "Go Colts!", "mock")
