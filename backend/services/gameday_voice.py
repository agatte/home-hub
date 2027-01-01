"""Game Day only. Turn an approved script into verified 24 kHz mono PCM."""
from __future__ import annotations

import asyncio
import base64
import json
import logging
import re

from websockets.asyncio.client import connect

logger = logging.getLogger("home_hub.gameday")
# WebSocket debug frames can include headers and audio. Keep this connection private.
_wire_log = logging.Logger("gameday_voice_transport")
_wire_log.disabled = True
MODEL = "gpt-realtime-2.1"
MAX_BYTES = 24_000 * 2 * 35
_REPORTS = {"pregame", "halftime", "postgame"}
_TOUCHDOWNS = {"touchdown", "defensive_td", "return_td"}
_CELEBRATIONS = _TOUCHDOWNS | {"field_goal", "two_point_conv", "safety", "kickoff"}


def _request(kind: str, text: str) -> dict:
    if kind in _TOUCHDOWNS:
        direction = (
            "Call a Colts touchdown live on American football radio. Give it a little more "
            "excitement than a normal scoring call. A sudden bright lift, stretch the word "
            "touchdown slightly when present, punch Colts with genuine delight, then take "
            "a quick beat and finish the detail with a grin. Keep it clear, never scream."
        )
    elif kind in _CELEBRATIONS:
        direction = "Live Colts radio call. Upbeat, crisp and celebratory. Save peak excitement for touchdowns."
    elif kind in _REPORTS:
        direction = (
            "Conversational American sports radio " + kind + " report. Warm, measured and "
            "authoritative. Pause after the score, emphasize the last sentence. Match the result."
        )
    else:
        raise ValueError("Unsupported Game Day speech")
    return {"type": "response.create", "response": {
        "conversation": "none", "max_output_tokens": 1024, "output_modalities": ["audio"],
        "audio": {"output": {
            "voice": "marin" if kind in _REPORTS else "coral",
            "format": {"type": "audio/pcm", "rate": 24000},
        }},
        "instructions": "Read exactly the supplied text in English. No extra words. " + direction,
        "input": [{"type": "message", "role": "user",
                   "content": [{"type": "input_text", "text": text}]}],
    }}


def _words(text: str) -> list[str]:
    # Ignore delivery punctuation, but preserve numbers, names and word order.
    return re.findall(r"\w+|[+-](?=\d)", text.casefold().replace("\u2019", "'"))


async def _receive(ws, request, text):
    if json.loads(await ws.recv()).get("type") != "session.created":
        return None
    await ws.send(json.dumps(request))
    pcm = bytearray()
    response_id = None
    while True:
        event = json.loads(await ws.recv())
        kind = event["type"]
        if kind == "error":
            return None
        if kind == "response.output_audio.delta":
            response_id = response_id or event["response_id"]
            if not response_id or event["response_id"] != response_id:
                return None
            pcm.extend(base64.b64decode(event["delta"], validate=True))
            if len(pcm) > MAX_BYTES:
                return None
        elif kind == "response.done":
            result = event["response"]
            if (result["status"] != "completed" or result["id"] != response_id
                    or len(pcm) < 12000 or len(pcm) % 2 or not any(pcm)):
                return None
            message, = (item for item in result["output"] if item["type"] != "reasoning")
            part, = message["content"]
            if (message["type"] != "message" or message["role"] != "assistant"
                    or part["type"] != "output_audio" or _words(part["transcript"]) != _words(text)):
                return None
            return bytes(pcm)


async def synthesize(kind: str, text: str, api_key: str) -> bytes | None:
    if not api_key or not text.strip() or len(text) > 500:
        return None
    try:
        request = _request(kind, text)
        async with asyncio.timeout(12):
            async with connect(
                f"wss://api.openai.com/v1/realtime?model={MODEL}",
                additional_headers={"Authorization": f"Bearer {api_key}"},
                logger=_wire_log, open_timeout=4, close_timeout=0.3, max_size=2_500_000,
            ) as ws:
                return await _receive(ws, request, text)
    except Exception:
        # Never log credentials, provider payloads or audio.
        logger.warning("Game Day voice unavailable, using standard speech")
        return None
