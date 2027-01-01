"""Optional Game Day reporting. Only the viewer clock can admit a live report."""
from __future__ import annotations

import asyncio
import logging
from dataclasses import replace

from backend.services import gameday_voice
from backend.services.gameday_commentary import compose, local_line

logger = logging.getLogger("home_hub.gameday")


class GameDayBooth:
    def __init__(self, game, sync, ws, api_key, speak_report):
        self.game = game
        self.sync = sync
        self.ws = ws
        self.api_key = api_key
        self.speak_report = speak_report
        self.report = None
        self.anchor = None
        self.generation = None
        self.last_frame = None
        self.sent = set()
        self.scorers = {}
        self.tasks = set()
        self.deficit = 0
        self.key_play = None
        self.calls = 0
        self.voice_calls = 0
        self.pending = None
        self.serial = 0

    def _spawn(self, work):
        task = asyncio.create_task(work)
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)

    async def close(self):
        for task in self.tasks:
            task.cancel()
        await asyncio.gather(*self.tasks, return_exceptions=True)

    def _current(self):
        state = self.game.current_state()
        if not state or not state.kickoff_utc or state is not self.game._current_state:
            return None
        return state.kickoff_utc.isoformat()

    def _visible(self):
        snap = self.sync.snapshot()
        frame = snap.get("viewer_state")
        if (snap.get("authoritative") and frame and self._current()
                and frame.get("kickoff_utc") == self._current()
                and snap.get("seek_generation") == self.generation):
            return frame
        return None

    def _start(self, anchor):
        if anchor != self.anchor:
            self.sent.clear()
            self.calls = 0
            self.voice_calls = 0
            self.deficit = 0
            self.key_play = None
            self.scorers.clear()
            self.anchor = anchor
            self.report = None
            self.serial += 1

    async def _line(self, kind, facts):
        # Bound attempts, including failures. No retries or requests per poll.
        # Reserve room for live delivery within the existing combined cap.
        if self.api_key and self.calls < 8 and self.calls + self.voice_calls < 24:
            self.calls += 1
            try:
                return await compose(kind, facts, api_key=self.api_key)
            except Exception:
                logger.warning("Game Day commentary unavailable, using local copy")
        return local_line(kind, facts)

    @property
    def voice_enabled(self):
        return bool(self.api_key and self.api_key.strip())

    async def prepare_voice(self, tts, kind, text, *, timeout=12):
        if not self.voice_enabled or self.calls + self.voice_calls >= 24 or timeout <= 0:
            return None
        self.voice_calls += 1
        try:
            async with asyncio.timeout(timeout):
                pcm = await gameday_voice.synthesize(kind, text, self.api_key)
                if pcm:
                    return tts.prepare_pcm(text, pcm)
        except Exception:
            logger.warning("Game Day voice preparation unavailable")
        return None

    async def speak(self, tts, kind, text, volume, admission, *, timeout=12, on_dispatch=None):
        """Synthesize outside the Sonos lock and recheck before handing off."""
        if not await admission():
            return False
        audio = await self.prepare_voice(tts, kind, text, timeout=timeout)
        try:
            if not await admission():
                return False
            if on_dispatch is not None:
                on_dispatch()
            return await tts.speak(text, volume=volume, prepared_audio=audio, admission=admission)
        finally:
            if audio is not None:
                await tts.discard_prepared(audio)

    async def _publish(self, report):
        try:
            await self.ws.broadcast("gameday_commentary", report)
        except Exception:
            logger.debug("Game Day report delivery unavailable")

    def _show(self, kind, text):
        self.serial += 1
        self.report = {"anchor": self.anchor, "kind": kind, "text": text} if text else None
        self._spawn(self._publish(self.report))

    def snapshot(self):
        if not self.report or self._current() != self.anchor:
            return None
        if self.report["kind"] == "pregame":
            return self.report if self.game.current_state().status == "pregame" else None
        return self.report if self._visible() else None

    async def pregame(self, decision):
        state = self.game.current_state()
        anchor = self._current()
        if not decision.tts_line or not anchor or state.status != "pregame":
            return decision
        self._start(anchor)
        if "pregame" in self.sent:
            return decision
        self.sent.add("pregame")
        text = await self._line("pregame", {
            "opponent": state.opponent, "stakes": decision.tier,
            "colts_record": state.colts_record, "opponent_record": state.opponent_record,
        })
        if not text or self._current() != anchor or self.game.current_state().status != "pregame":
            return decision
        self._show("pregame", text)
        return replace(decision, tts_line=text)

    def frame(self):
        """Called after publication, outside the provider and speaker paths."""
        snap = self.sync.snapshot()
        generation = snap.get("seek_generation")
        if generation != self.generation or not snap.get("viewer_state"):
            self.generation = generation
            self.pending = None
            self.last_frame = None
            self.deficit = 0
            self.key_play = None
            self.scorers.clear()
            if self.report and self.report["kind"] != "pregame":
                self._show(None, None)
        frame = self._visible()
        if frame and self.pending:
            pending, self.pending = self.pending, None
            self._spawn(self._deliver(*pending))
        if not frame or frame == self.last_frame:
            return
        self._start(frame["kickoff_utc"])
        previous, self.last_frame = self.last_frame, frame
        if frame["status"] == "pregame":
            return
        if self.report:
            self._show(None, None)
        if frame.get("score_verified") is False:
            return
        self.deficit = max(self.deficit, frame["score_opp"] - frame["score_colts"])
        facts = {k: frame.get(k) for k in ("opponent", "score_colts", "score_opp", "quarter")}
        facts.update(largest_deficit=self.deficit, key_play=self.key_play)
        if frame["status"] == "final":
            kind = token = "postgame"
        elif frame.get("halftime"):
            kind = token = "halftime"
        elif frame["status"] == "in-progress" and frame.get("current_drive"):
            drive = frame["current_drive"]
            if not drive.get("team") or (drive.get("plays") or 0) < 3:
                return
            kind = "drive"
            token = (kind, frame["quarter"], drive["team"])
            facts.update(drive)
        else:
            return
        if token in self.sent:
            return
        self.sent.add(token)
        # No spoken replay when joining at halftime or seeking into it.
        announce = bool(
            previous and previous.get("kickoff_utc") == self.anchor
            and previous.get("status") == "in-progress" and (
                (kind == "halftime" and previous.get("quarter") == 2
                 and not previous.get("halftime"))
                # Wins already have a dedicated spoken celebration.
                or (kind == "postgame" and frame["score_colts"] <= frame["score_opp"])
            )
        )
        self._spawn(self._report(kind, facts, frame, self.serial, announce))

    async def _report(self, kind, facts, frame, serial, announce):
        try:
            text = await self._line(kind, facts)
            await self._deliver(kind, text, frame, serial, announce)
        except Exception:
            logger.warning("Game Day report unavailable")

    async def _deliver(self, kind, text, frame, serial, announce):
        if not text or self.serial != serial:
            return
        if self._visible() != frame:
            if self.sync.snapshot().get("recovering"):
                self.pending = (kind, text, frame, serial, announce)
            return
        self._show(kind, text)
        if announce:
            try:
                identity = self.visible_identity()
                await self.speak_report(text, lambda: self.visible_identity() == identity,
                                        final=kind == "postgame")
            except Exception:
                logger.warning("Spoken Game Day report unavailable")

    def visible_identity(self):
        return self.generation, self._visible()

    def final_line(self):
        frame = self._visible()
        if not frame or frame.get("status") != "final" or frame.get("score_verified") is False:
            return None
        if self.report and self.report["kind"] == "postgame":
            return self.report["text"]
        return local_line("postgame", dict(frame, largest_deficit=self.deficit, key_play=self.key_play))

    def prepare(self, play, context, target):
        # No canonical scores in celebration copy. A delayed play can be
        # several possessions behind the provider's latest snapshot.
        if not play.timestamp_trusted or not self._current() or not play.game_id:
            return
        facts = {k: getattr(play, k) for k in (
            "scoring_team", "play_type", "player", "kicker", "yards",
        )}
        # The abbreviated drive format can name a passer instead of a receiver.
        if play.play_type == "touchdown" and play.yards is None:
            facts["player"] = None
        if play.play_type != "kickoff" and not local_line("celebration", facts):
            return
        snap = self.sync.snapshot()
        if not snap.get("authoritative"):
            return
        self._start(self._current())
        lead = target.timestamp() + snap["program_time_offset_seconds"] - snap["media_timestamp"]
        context["booth_target"] = (self.anchor, snap.get("seek_generation"), target)
        context["voice_deadline"] = asyncio.get_running_loop().time() + lead
        if play.play_type == "kickoff":
            return
        previous = self.scorers.get(facts["player"])
        if (previous and play.event_id and previous[0] != play.event_id
                and previous[1] < play.timestamp):
            facts["repeat_score"] = True
        context["booth_facts"] = facts
        context["booth_request"] = lead >= 6

    async def prepare_line(self, context):
        facts = context.get("booth_facts")
        if facts:
            context["booth_line"] = (
                await self._line("celebration", facts) if context.get("booth_request")
                else local_line("celebration", facts)
            )
            return context["booth_line"]
        return None

    def can_call(self, context):
        target = context.get("booth_target")
        if not target:
            return False
        anchor, generation, timestamp = target
        frame = self._visible()
        if (not frame or frame.get("status") != "in-progress" or frame.get("halftime")
                or self.generation != generation or anchor != self.anchor):
            return False
        decision = self.sync.release_decision(timestamp)
        return not decision.defer and not decision.drop

    def release(self, play, context):
        if not self.can_call(context):
            return
        facts = context.get("booth_facts")
        if not facts:
            return
        player = facts["player"]
        if (play.play_type == "touchdown" and play.event_id and player and " " in player):
            self.scorers[player] = (play.event_id, play.timestamp)
        line = context.get("booth_line") or local_line("celebration", facts)
        if line:
            self.key_play = facts
            self._show("celebration", line)
