"""Opt-in Gaming only. Never convert a client preview or a manual request to autoplay."""
from __future__ import annotations

import asyncio
import logging
import time
from datetime import datetime

from backend.services.game_music_rotation import GameMusicRotation
from backend.services.game_music_session import GameMusicSession
from backend.services.mode_volume_policy import compute_mode_volume
from backend.services.mode_volume_service import MODE_VOLUME_CURVES_KEY
from backend.services.music_curator import TZ, GamingContextAdapter
from backend.services.music_live_context import GAME_SEMANTIC_INTENTS
from backend.services.music_manual_policy import manual_music_reason
from backend.services.music_mapper import _time_period

_LOG = logging.getLogger(__name__)
_HISTORY = "game_music_rotation"


class GameMusic:
    def __init__(self, state, player, load, save):
        self.state, self.player = state, player
        self.load, self.save = load, save
        self.session = GameMusicSession()
        self.context = GamingContextAdapter(state)
        self.rotation = None
        self.tracks = {}
        self.recorded = set()
        self.active = False
        self.authority = state.audio_ownership
        self.sonos = state.sonos

    def _signal(self):
        state = self.state
        mode = state.automation.current_mode
        gaming = mode == "gaming"
        allowed = (
            state.bootstrap_ready is True and state.music_mapper.game_music_enabled is True
            and state.audio_ownership is self.authority and state.sonos is self.sonos
            and manual_music_reason(state, state.music_assisted_playback._lifecycle_state) is None
        )
        game = period = None
        if gaming and allowed:
            facts = {}
            self.context.current_facts(facts)
            identity = facts.get("game")
            if identity and identity.usable and facts["gaming_identity_trusted"].value is True:
                game = identity.value
            if "lighting_period" in facts:
                period = facts["lighting_period"].value
                if period != "late_night" and _time_period(datetime.now(TZ).hour) == "night":
                    period = "night"
        return (gaming, game, period, allowed, self.authority.capture_selected_manual_intent(),
                state.music_mapper._manual_music_block_revision)

    async def _pool(self, game, period):
        if self.rotation is None:
            history = await self.load(_HISTORY) or {}
            self.rotation = GameMusicRotation(history.get("plays"))
        intent = GAME_SEMANTIC_INTENTS[game]
        discovery = await self.state.music_discovery.preview(
            "gaming", count=12, tracks_per_artist=3, intent=intent,
            game_quiet=period in ("night", "late_night"), game_pool=True,
        )
        if not discovery.taste_available:
            return []
        preview = discovery.to_dict()
        # Keep lookup costs bounded and re-check identities with the actual provider.
        pool = self.rotation.select(preview, limit=10, eligible=lambda t: (
            t["provider_id"] not in self.recorded and t.get("taste_preference", 0) >= 0
        ))
        resolved = []
        for row in pool:
            candidate = await self.state.music_catalog.get_by_identity(row["provider"], row["provider_id"])
            if (candidate and candidate.verified and candidate.playback_capable
                    and candidate.catalog_verified and candidate.media_type == "track"
                    and candidate.provider == row["provider"] and candidate.provider_id == row["provider_id"]
                    and candidate.title == row["track_name"]
                    and candidate.metadata.get("artist_name") == row["artist_name"]
                    and candidate.metadata.get("album_name") == row.get("album_name")
                    and candidate.metadata.get("playback_verification") == "live_verified"
                    and candidate.playback_reference == row["playback_reference"]):
                resolved.append((row, candidate))
        if not resolved:
            return []
        snapshot = await self.state.music_taste.snapshot()
        actions = await self.state.music_approval.latest_actions([item for _, item in resolved])
        trusted, new = [], []
        for row, item in resolved:
            action = actions.get((item.provider, item.provider_id))
            match = snapshot.classify_candidate(item, mode="gaming")
            if action not in (None, "approve") or match.preference < 0 or match.classification == "rejected":
                continue
            trust = self.state.music_trust_policy.decide(item, match, approval_action=action)
            if trust.playback_eligible:
                trusted.append((row, item))
            elif match.classification in ("familiar", "exploratory") and action is None:
                # Opt-in game discovery only. No global trust graduation or learning.
                new.append((row, item))
        # Use discovery rank and play history to pick the opener even when
        # there is just one trusted song. Alternate the two pools afterwards.
        order = {row["provider_id"]: i for i, row in enumerate(pool)}
        groups = sorted((trusted, new), key=lambda g: order[g[0][0]["provider_id"]] if g else len(pool))
        mix = []
        while trusted or new:
            for group in groups:
                if group:
                    mix.append(group.pop(0))
        return mix[:6]

    async def _remember(self):
        for song in self.player.played_ids:
            if song in self.tracks and song not in self.recorded:
                self.rotation.record(self.tracks[song], launch=not self.recorded)
                self.recorded.add(song)
                try:
                    await self.save(_HISTORY, {"plays": self.rotation.history()})
                except Exception:
                    _LOG.warning("Game music rotation retained in memory only")

    async def _plan(self, signal, speaker, volume):
        task = asyncio.create_task(self._pool(signal[1], signal[2]))
        try:
            async with asyncio.timeout(40):
                while not task.done():
                    await asyncio.wait({task}, timeout=2)
                    if self._signal() != signal:
                        return []
                    if await self.player.observe() != (speaker, volume):
                        return []
                    await self._remember()
                return task.result()
        finally:
            if not task.done():
                task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    async def tick(self):
        if not self.active and self.state.automation.current_mode != "gaming":
            return
        signal = self._signal()
        gaming, game, period, allowed, revision, _ = signal
        speaker, volume = "unknown", 0
        if allowed and (game or self.tracks):
            speaker, volume = await self.player.observe()
            await self._remember()
        self.active = gaming
        decision = self.session.update(
            now=time.monotonic(), gaming=gaming, game=game, period=period,
            allowed=allowed, manual_revision=revision, speaker=speaker, volume=volume,
        )
        if decision.action == "hold":
            return
        if decision.action == "interrupt":
            self._forget()
            return

        def current():
            return self.session.current(decision) and self._signal() == signal

        ok = False
        submitted = False
        try:
            if not current():
                return
            if decision.action == "release":
                submitted = True
                ok = await self.player.stop(current) in ("paused", "idle")
                return
            config = await self.load(MODE_VOLUME_CURVES_KEY) or {}
            limit = compute_mode_volume("gaming", time_period=period, current_volume=volume,
                                        dnd=False, config=config).target
            cap = min(limit, decision.volume)
            if cap <= 0 or not current():
                return
            mix = []
            if decision.action != "adjust":
                remaining = self.player.remaining_capacity()
                if remaining < 2:
                    return
                mix = (await self._plan(signal, speaker, volume))[:remaining]
                if len(mix) < 2 or not current():
                    return
            submitted = True
            result = await self.player.update(game, tuple(item for _, item in mix), cap, current)
            if decision.action == "adjust":
                ok = result in ("lowered", "playing") and current()
            elif result == "started" and current():
                self.tracks = {row["provider_id"]: row for row, _ in mix}
                self.recorded.clear()
                ok = True
                await self._remember()
        finally:
            try:
                if not submitted and self.tracks:
                    # Selection can time out or outlive the game. Only retire
                    # the previous mix if the original authority is still ours.
                    def release_allowed():
                        fresh = self._signal()
                        return self.session.current(decision) and fresh[3] and fresh[4:] == signal[4:]

                    if release_allowed():
                        await self.player.stop(release_allowed)
            finally:
                self.session.complete(decision, success=ok)
                if not ok:
                    self._forget()
                elif decision.action == "release":
                    self.tracks.clear()
                    self.recorded.clear()

    def _forget(self):
        self.player.forget()
        self.tracks.clear()
        self.recorded.clear()

    async def run(self):
        while True:
            try:
                if self.state.bootstrap_ready:
                    await self.tick()
            except Exception:
                _LOG.warning("Game music unavailable; no automatic retry of an uncertain start")
                self._forget()
            await asyncio.sleep(2)
