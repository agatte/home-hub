"""
Philips Hue CLIP API v2 service — native scenes, dynamic effects, and the
server-sent EventStream that pushes external light changes (Hue app, wall
dimmer, motion sensor) to the dashboard in ~150ms instead of waiting for
the next v1 poll cycle.

Complements the v1 HueService with verified HTTPS calls to the bridge's
CLIP v2 API. This enables native scene activation (visible to Alexa) and
dynamic light effects (candlelight, fireplace, sparkle, etc.).
"""
import asyncio
from contextlib import AsyncExitStack
import json
import logging
import re
import time
from typing import TYPE_CHECKING, Any, Optional

import httpx

from backend.services.hue_transport import (
    STREAM_SILENCE_SECONDS, valid_event_stream, validated_light_resources,
)
from backend.services.lighting_transition_boundary import lighting_write_validator

if TYPE_CHECKING:
    from backend.services.hue_service import HueService
    from backend.services.websocket_manager import WebSocketManager

logger = logging.getLogger("home_hub.hue_v2")

# EventStream reconnect backoff bounds. 1s initial avoids hammering a
# briefly-flapping bridge; 30s cap keeps the recovery window tight after
# a firmware reboot or ~24h SSE drop.
_STREAM_BACKOFF_INITIAL_SECONDS = 1.0
_STREAM_BACKOFF_MAX_SECONDS = 30.0

# Max gap between received SSE lines before we treat the connection as
# silently dead and force a reconnect. The Hue bridge normally emits
# `: hi` keepalives every ~10s; quiet periods of 200+s observed in prod
# (see digests/2026-05-17.md) indicate the TCP socket can go silent
# without httpx detecting a disconnect. Application-level liveness probe.
_STREAM_SILENT_RECONNECT_SECONDS = STREAM_SILENCE_SECONDS

# Dynamic effects supported by Hue v2 API
AVAILABLE_EFFECTS = [
    {"name": "candle", "display_name": "Candlelight", "description": "Warm flickering candle effect"},
    {"name": "fire", "display_name": "Fireplace", "description": "Shifting oranges and reds"},
    {"name": "sparkle", "display_name": "Sparkle", "description": "Random bright flashes"},
    {"name": "prism", "display_name": "Prism", "description": "Slow color cycling"},
    {"name": "glisten", "display_name": "Glisten", "description": "Gentle shimmering glow"},
    {"name": "opal", "display_name": "Opal", "description": "Soft pastel transitions"},
]


def _resource_id(value) -> bool:
    # Check before URL normalization can move a write to another resource.
    return isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,128}", value) is not None


def _write_acknowledged(payload: Any, resource_id: str, resource_type: str) -> bool:
    """Require an error-free v2 write envelope for the requested resource.

    Acceptance is not observation; rejection may still mean partial application.
    """
    return (
        isinstance(payload, dict)
        and isinstance(payload.get("errors"), list)
        and not payload["errors"]
        and isinstance(payload.get("data"), list)
        and len(payload["data"]) == 1
        and isinstance(payload["data"][0], dict)
        and payload["data"][0].get("rid") == resource_id
        and payload["data"][0].get("rtype") == resource_type
    )


class HueV2Service:
    """
    Controls Philips Hue lights via the CLIP API v2.

    Uses direct HTTPS calls to the bridge for features not available in v1:
    native scene management, dynamic effects, and room groupings.
    """

    def __init__(self, bridge_ip: str, username: str, *, bridge_id: str = "") -> None:
        self._bridge_ip = bridge_ip
        self._username = username
        self._expected_id = bridge_id
        self._verified_id = None
        self._client: Optional[httpx.AsyncClient] = None
        # Separate client for the EventStream. The REST client's base_url
        # points at /clip/v2/resource, but the SSE endpoint lives at
        # /eventstream/clip/v2 (one path level up). The stream client allows
        # the existing silence budget between reads, including headers.
        self._stream_client: Optional[httpx.AsyncClient] = None
        self._connected = False
        self._ack_observer = None  # Explicit injection only; never enabled at startup.
        # Maps v1 light IDs ("1", "2") to v2 UUIDs and vice versa
        self._v1_to_v2: dict[str, str] = {}
        self._v2_to_v1: dict[str, str] = {}
        self._legacy_ids: frozenset[str] | None = None
        # Share one inventory read across concurrent library requests.
        self._scene_lock = asyncio.Lock()
        self._scene_cache: list[dict[str, Any]] | None = None
        self._scene_cache_time: float = 0
        self._scene_cache_ttl: float = 300  # 5 minutes
        # Heartbeat registry — injected via set_heartbeat_registry (same
        # pattern HueService uses). Ticked on every received stream frame
        # under the "hue_v2_stream" key so /health can surface silence.
        self._heartbeat = None

    @property
    def connected(self) -> bool:
        """Whether the v2 API connection is active."""
        return self._connected

    def limit_inventory(self, light_ids) -> None:
        """Only the established fixtures join legacy scenes, effects and push updates."""
        self._legacy_ids = frozenset(light_ids)
        self._v1_to_v2 = {k: v for k, v in self._v1_to_v2.items() if k in self._legacy_ids}
        self._v2_to_v1 = {v: k for k, v in self._v1_to_v2.items()}
        self._scene_cache = None

    @property
    def bridge_id(self) -> str | None:
        """Private, verified bridge identity for internal inventory matching."""
        return self._verified_id if self._connected else None

    @property
    def secure(self) -> bool:
        return self.bridge_id is not None

    def set_ack_observer(self, observer) -> None:
        """Inject a bounded synchronous observer, or None to detach.

        No production wiring is authorized by this seam. Observers must not
        mutate inputs, perform IO, or change write authority.
        """
        self._ack_observer = observer

    def set_heartbeat_registry(self, registry: Any) -> None:
        """Inject the heartbeat registry (called from lifespan)."""
        self._heartbeat = registry

    async def connect(self) -> None:
        """Use the same confirmed bridge ID and key on both verified TLS pools."""
        from backend.services.hue_transport import confirmed_endpoint

        await self.close()
        try:
            endpoint = await asyncio.to_thread(
                confirmed_endpoint, self._bridge_ip, self._username, self._expected_id
            )
            self._client = endpoint.v2_client(self._username)
            self._stream_client = endpoint.v2_client(self._username, stream=True)
            # Test connectivity and build ID map
            await self._build_id_map()
            self._verified_id = endpoint.bridge_id
            self._connected = True
            logger.info(
                f"Hue v2 API connected — {len(self._v1_to_v2)} lights mapped"
            )
        except Exception:
            logger.error("Hue v2 connection failed")
        finally:
            if not self._connected:
                await self.close()

    async def light_resources(self) -> list[dict]:
        """Read all native lights. A partial or ambiguous join is unusable."""
        response = await self._client.get("/light")
        response.raise_for_status()
        if response.status_code != 200:
            raise ValueError("Invalid Hue inventory")
        return validated_light_resources(response.json())

    async def _build_id_map(self) -> None:
        """Build the legacy view without adding discoveries to any writers."""
        v1_to_v2: dict[str, str] = {}
        v2_to_v1: dict[str, str] = {}
        for light in await self.light_resources():
            if not light.get("id_v1"):
                continue
            v1_id = light["id_v1"].removeprefix("/lights/")
            if self._legacy_ids is not None and v1_id not in self._legacy_ids:
                continue
            v2_id = light["id"]
            v1_to_v2[v1_id] = v2_id
            v2_to_v1[v2_id] = v1_id
        # Bridge inventory can change between connects. Swap only a fully
        # rebuilt pair so removed fixtures cannot leave stale reverse entries.
        self._v1_to_v2 = v1_to_v2
        self._v2_to_v1 = v2_to_v1
        self._scene_cache = None

    def v1_to_v2_id(self, v1_id: str) -> Optional[str]:
        """Convert a v1 light ID to its v2 UUID."""
        return self._v1_to_v2.get(v1_id)

    def v2_to_v1_id(self, v2_id: str) -> Optional[str]:
        """Convert a v2 UUID to its v1 light ID."""
        return self._v2_to_v1.get(v2_id)

    # ------------------------------------------------------------------
    # Scenes
    # ------------------------------------------------------------------

    async def _targets_current(self, targets: dict[str, str]) -> bool:
        """Confirm the original v1-to-v2 join before writing a stored resource."""
        if self._legacy_ids is None:
            return True
        client = self._client
        try:
            rows = await self.light_resources()
        except Exception:
            return False
        refs = {row["id"]: row.get("id_v1") for row in rows}
        return bool(
            targets and self._connected and self._client is client
            and all(
                lid in self._legacy_ids and refs.get(rid) == f"/lights/{lid}"
                and self._v2_to_v1.get(rid) == lid and self._v1_to_v2.get(lid) == rid
                for lid, rid in targets.items()
            )
        )

    def _scene_allowed(self, scene: dict) -> bool:
        if self._legacy_ids is None:
            return True
        actions = scene.get("actions")
        return bool(
            scene.get("type") == "scene" and isinstance(actions, list) and actions
            and all(
                isinstance(action, dict) and isinstance(action.get("target"), dict)
                and action["target"].get("rtype") == "light"
                and action["target"].get("rid") in self._v2_to_v1
                for action in actions
            )
        )

    async def get_scenes(self, force_refresh: bool = False) -> list[dict[str, Any]]:
        """Return only choices from a current inventory."""
        scenes, _ = await self.scene_inventory(force_refresh)
        return scenes

    async def scene_inventory(self, force_refresh: bool = False) -> tuple[list[dict[str, Any]], int]:
        """Return scenes and remaining cache lifetime in ms. Zero means unavailable."""
        client = self._client
        mapping = self._v2_to_v1

        def current() -> bool:
            return bool(self._connected and client is self._client and mapping is self._v2_to_v1)

        if not client or not self._connected:
            return [], 0

        # Ordinary readers can share an empty inventory or a failed read.
        # An explicit preflight must start its own fetch after the user tap.
        waiting = not force_refresh and self._scene_lock.locked()
        async with self._scene_lock:
            if not current() or (waiting and self._scene_cache is None):
                return [], 0
            age = time.monotonic() - self._scene_cache_time
            remaining = int(1000 * (self._scene_cache_ttl - age))
            if (not force_refresh and self._scene_cache is not None
                    and age >= 0 and remaining > 0):
                return self._scene_cache, remaining

            # A failed refresh revokes the old choices, even on a forced read.
            self._scene_cache = None
            try:
                resp = await client.get("/scene")
                resp.raise_for_status()
                if not current() or resp.status_code != 200:
                    return [], 0
                data = resp.json()
                if data.get("errors") != [] or not isinstance(data.get("data"), list):
                    return [], 0
                scenes = []
                seen = set()
                for scene in data["data"]:
                    if not isinstance(scene, dict) or not _resource_id(scene.get("id")):
                        return [], 0
                    if scene["id"] in seen:
                        return [], 0
                    seen.add(scene["id"])
                    if not self._scene_allowed(scene):
                        continue
                    name = scene.get("metadata", {}).get("name")
                    if not isinstance(name, str) or not name.strip():
                        return [], 0
                    scenes.append({
                        "id": scene["id"],
                        "name": name,
                        "group_id": scene.get("group", {}).get("rid", ""),
                        "status": scene.get("status", {}).get("active", "inactive"),
                        "source": "bridge",
                    })
                scenes.sort(key=lambda s: s["name"])
            except Exception:
                logger.error("Hue v2 scene inventory request failed")
                return [], 0

            self._scene_cache = scenes
            self._scene_cache_time = time.monotonic()
            return scenes, int(1000 * self._scene_cache_ttl)

    async def activate_scene(self, scene_id: str) -> bool:
        """
        Activate a native Hue scene by its v2 UUID.

        Args:
            scene_id: The v2 scene UUID.

        Returns:
            True for bridge acceptance, not observed scene state.
            False may include partial application.
        """
        if not self._connected or not self._client or not _resource_id(scene_id):
            return False

        try:
            validator = lighting_write_validator.get()
            if validator is not None and not validator():
                return False
            if getattr(validator, "desk_dependent", False):
                return False
            if self._legacy_ids is not None:
                # The list cache may predate a new lamp or an edit in the Hue app.
                client = self._client
                manifest = await client.get(f"/scene/{scene_id}")
                manifest.raise_for_status()
                result = manifest.json()
                rows = result.get("data")
                if (manifest.status_code != 200 or result.get("errors") != []
                        or not isinstance(rows, list) or len(rows) != 1
                        or rows[0].get("id") != scene_id or not self._scene_allowed(rows[0])
                        or client is not self._client):
                    return False
                resources = [action["target"]["rid"] for action in rows[0]["actions"]]
                targets = {self._v2_to_v1[rid]: rid for rid in resources}
                if (not await self._targets_current(targets)
                        or (validator is not None and not validator())):
                    return False
            resp = await self._client.put(
                f"/scene/{scene_id}",
                json={"recall": {"action": "active"}},
            )
            resp.raise_for_status()
            body = resp.json()
            observer = getattr(self, "_ack_observer", None)
            if observer is not None:
                try:
                    observer.observe_v2(resp.status_code, body, scene_id, "scene")
                except Exception:
                    pass  # Observation cannot change ACK or ownership semantics.
            if resp.status_code != 200 or not _write_acknowledged(body, scene_id, "scene"):
                logger.warning("Hue scene reply not accepted; remote outcome may be partial")
                return False
            logger.debug("Hue scene command acknowledged; physical completion unverified")
            return True
        except Exception:
            logger.error("Hue scene write failed; remote outcome unknown")
            return False

    # ------------------------------------------------------------------
    # Dynamic effects
    # ------------------------------------------------------------------

    async def observe_no_effects(self, expected_light_ids: set[str]) -> bool:
        """Require fresh, complete, explicitly static CLIP v2 light evidence.

        Do not infer no_effect from missing fields, failed reads, stale maps,
        or a partially returned inventory. This method never writes to Hue.
        """
        expected = set(expected_light_ids)
        mapping = self._v1_to_v2.copy()
        if (
            not self._connected or self._client is None or not expected
            or expected != set(mapping)
            or len(set(mapping.values())) != len(mapping)
            or not all(mapping.values())
        ):
            return False
        try:
            response = await self._client.get("/light", timeout=5.0)
            response.raise_for_status()
            payload = response.json()
            if (
                not isinstance(payload, dict) or payload.get("errors") != []
                or not isinstance(payload.get("data"), list)
            ):
                return False
            if response.status_code != 200:
                return False
            rows = payload["data"]
            if self._legacy_ids is not None:
                rows = validated_light_resources(payload)
            observed: set[str] = set()
            for row in rows:
                if self._legacy_ids is not None and "id_v1" not in row:
                    continue
                if not isinstance(row, dict) or row.get("type") != "light":
                    return False
                ref = row.get("id_v1")
                if not isinstance(ref, str) or not ref.startswith("/lights/"):
                    return False
                light_id = ref.removeprefix("/lights/")
                if self._legacy_ids is not None and light_id not in self._legacy_ids:
                    continue
                if (
                    light_id not in expected or light_id in observed
                    or row.get("id") != mapping[light_id]
                    or row.get("mode") != "normal"
                    or not isinstance(row.get("dynamics"), dict)
                    or row["dynamics"].get("status") != "none"
                ):
                    return False
                statuses = []
                if "effects" in row:
                    effects = row["effects"]
                    if not isinstance(effects, dict):
                        return False
                    statuses.append(effects.get("status"))
                if "effects_v2" in row:
                    effects_v2 = row["effects_v2"]
                    if not isinstance(effects_v2, dict) or not isinstance(effects_v2.get("status"), dict):
                        return False
                    statuses.append(effects_v2["status"].get("effect"))
                if not statuses or any(status != "no_effect" for status in statuses):
                    return False
                observed.add(light_id)
            return (
                self._connected and mapping == self._v1_to_v2
                and observed == expected
            )
        except Exception:
            logger.info("Hue effect startup observation unavailable")
            return False

    async def set_effect(self, v1_light_id: str, effect: str) -> bool:
        """
        Apply a dynamic effect to a single light.

        Args:
            v1_light_id: The v1 integer light ID (e.g., "1").
            effect: Effect name — one of: candle, fire, sparkle, prism,
                    glisten, opal.

        Returns:
            True for bridge acceptance, not observed effect state.
            False may include partial application.
        """
        if not self._connected or not self._client:
            return False

        v2_id = self.v1_to_v2_id(v1_light_id)
        if not _resource_id(v2_id):
            logger.error("Hue effect write skipped: resource mapping unavailable")
            return False

        client = self._client
        if not await self._targets_current({v1_light_id: v2_id}):
            return False
        return await self._put_effect(client, v1_light_id, v2_id, effect)

    async def _put_effect(self, client, v1_light_id, v2_id, effect):
        # Keep the per-lamp validator and receipt adjacent to each actual PUT.
        if (not self._connected or self._client is not client or not _resource_id(v2_id)
                or self.v1_to_v2_id(v1_light_id) != v2_id):
            return False
        try:
            path = f"/light/{v2_id}"
            payload = {"effects": {"effect": effect}}
            validator = lighting_write_validator.get()
            if validator is not None and not validator():
                return False
            accept = getattr(validator, "accept_effect_command", None)
            if accept is not None:
                receipt = accept(v1_light_id, "release" if effect == "no_effect" else "start")
                if receipt is None:
                    return False
            elif getattr(validator, "desk_dependent", False):
                return False
            resp = await self._client.put(
                path, json=payload,
            )
            resp.raise_for_status()
            body = resp.json()
            observer = getattr(self, "_ack_observer", None)
            if observer is not None:
                try:
                    observer.observe_v2(resp.status_code, body, v2_id, "light")
                except Exception:
                    pass  # Observation cannot change ACK or ownership semantics.
            if resp.status_code != 200 or not _write_acknowledged(body, v2_id, "light"):
                logger.warning("Hue effect reply not accepted; remote outcome may be partial")
                return False
            logger.debug("Hue effect command acknowledged; physical completion unverified")
            return True
        except httpx.HTTPStatusError as e:
            if e.response.status_code == 429:
                # Hue bridge rate-limits aggressive bursts (~10 req/s); a
                # fan-out scene that hits set_effect_all on multiple lights
                # can clip into this. Transient — the next bridge poll
                # cycle reaches steady state. Not actionable, don't burn
                # Sentry events.
                logger.warning(
                    "Hue effect write rate-limited (429); remote outcome unknown",
                )
                return False
            logger.error(
                "Hue effect write failed; remote outcome unknown"
            )
            return False
        except Exception:
            logger.error(
                "Hue effect write failed; remote outcome unknown"
            )
            return False

    async def set_effect_all(self, effect: str) -> bool:
        """Apply a dynamic effect to all mapped lights (parallel)."""
        client = self._client
        targets = self._v1_to_v2.copy()
        # Never certify a whole-room effect from an incomplete startup map.
        # Individual commands and scenes retain their own, narrower targets.
        if self._legacy_ids is not None and targets.keys() != self._legacy_ids:
            return False
        if not self._connected or not client or not targets or not await self._targets_current(targets):
            return False

        # One inventory read for the batch. Each lamp still accepts separately.
        results = await asyncio.gather(
            *(self._put_effect(client, lid, rid, effect) for lid, rid in targets.items())
        )
        return all(result is True for result in results)

    @property
    def mapped_light_ids(self) -> list[str]:
        """v1 light IDs affected by bridge-wide effect operations."""
        return list(self._v1_to_v2)

    async def stop_effect(self, v1_light_id: str) -> bool:
        """Stop any active effect on a light."""
        return await self.set_effect(v1_light_id, "no_effect")

    async def stop_effect_all(self) -> bool:
        """Stop effects on all lights."""
        return await self.set_effect_all("no_effect")

    async def get_effects(self) -> list[dict[str, str]]:
        """Return the list of available dynamic effects."""
        return AVAILABLE_EFFECTS.copy()

    # ------------------------------------------------------------------
    # Rooms
    # ------------------------------------------------------------------

    async def get_rooms(self) -> list[dict[str, Any]]:
        """
        List rooms configured on the Hue bridge.

        Returns:
            List of room dicts with id, name, and light IDs.
        """
        if not self._connected or not self._client:
            return []

        try:
            resp = await self._client.get("/room")
            resp.raise_for_status()
            data = resp.json()

            if resp.status_code != 200 or data.get("errors") != []:
                return []
            rooms = []
            for room in data.get("data", []):
                children = room.get("children", [])
                light_ids = [
                    c.get("rid", "")
                    for c in children
                    if c.get("rtype") == "device"
                ]
                rooms.append({
                    "id": room.get("id", ""),
                    "name": room.get("metadata", {}).get("name", "Unknown"),
                    "light_ids": light_ids,
                })

            return rooms
        except Exception:
            logger.error("Hue room inventory request failed")
            return []

    # ------------------------------------------------------------------
    # Cleanup
    # ------------------------------------------------------------------

    async def close(self) -> None:
        """Close both HTTPS clients (REST + EventStream)."""
        self._connected = False
        self._verified_id = None
        self._scene_cache = None
        if self._client:
            await self._client.aclose()
            self._client = None
        if self._stream_client:
            await self._stream_client.aclose()
            self._stream_client = None

    # ------------------------------------------------------------------
    # EventStream — push-based external-change visibility (Phase 3)
    # ------------------------------------------------------------------

    async def event_stream_loop(
        self,
        ws_manager: "WebSocketManager",
        hue_v1_service: "HueService",
    ) -> None:
        """
        SSE consumer for the bridge's v2 EventStream.

        Pushes external light changes (Hue app slider, wall dimmer, motion
        sensor) to the dashboard via the existing `light_update` WebSocket
        broadcast, in ~150ms vs. the v1 polling floor of 0.5s.

        Scope: brightness + on/off only. v2 events deliver color as
        `color.xy` (CIE 1931) and we don't have a gamut-aware converter
        to v1's hue/sat (0-65535 / 0-254); color and CT changes fall
        through to the v1 polling fallback at 5s cadence.

        On a successful stream connection, signals HueService to demote
        its own polling to 5s (still acts as bridge-reachability heartbeat
        and color/ct catch-up); re-armed to tight cadence on disconnect.
        """
        if not self._stream_client:
            logger.warning("v2 event stream: no stream client, aborting")
            return

        backoff = _STREAM_BACKOFF_INITIAL_SECONDS

        while True:
            try:
                async with AsyncExitStack() as stack:
                    # Bound the entire handshake as well as individual socket
                    # reads. Trickle-fed headers cannot postpone recovery forever.
                    stream = self._stream_client.stream(
                        "GET", "/eventstream/clip/v2", headers={"Accept": "text/event-stream"},
                    )
                    response = await asyncio.wait_for(
                        stack.enter_async_context(stream), timeout=_STREAM_SILENT_RECONNECT_SECONDS,
                    )
                    if not valid_event_stream(response):
                        raise httpx.RemoteProtocolError("Invalid Hue EventStream handshake")
                    logger.info("v2 event stream connected")
                    backoff = _STREAM_BACKOFF_INITIAL_SECONDS

                    # The stream being up is sufficient to demote v1 polling to
                    # safety-net cadence — we don't wait for the first light
                    # event. On an idle bridge no `light` event ever arrives
                    # (only keepalives), which previously stranded v1 at 0.5s
                    # all night. v1's 5s poll still acts as the bridge-reach
                    # heartbeat and color/ct catch-up. Reset to False in the
                    # disconnect path below.
                    try:
                        hue_v1_service.set_v2_stream_active(True)
                    except AttributeError:
                        pass  # Older HueService without the flag; fail-soft.

                    line_iter = response.aiter_lines()
                    while True:
                        try:
                            line = await asyncio.wait_for(
                                line_iter.__anext__(),
                                timeout=_STREAM_SILENT_RECONNECT_SECONDS,
                            )
                        except asyncio.TimeoutError:
                            # No bytes for the silence budget — bridge keepalives
                            # have stopped without httpx detecting a disconnect.
                            # Bail out so the outer loop reconnects and proves
                            # the socket is actually alive.
                            logger.warning(
                                "v2 event stream silent %.0fs — forcing reconnect",
                                _STREAM_SILENT_RECONNECT_SECONDS,
                            )
                            break
                        except StopAsyncIteration:
                            logger.info("v2 event stream ended, reconnecting")
                            break

                        # Any received line (including SSE keepalive comments)
                        # confirms the stream is alive. Ticking only on data:
                        # payloads went stale during quiet-bridge periods
                        # despite a healthy connection.
                        if self._heartbeat is not None:
                            self._heartbeat.tick("hue_v2_stream")
                        if not line or line.startswith(":"):
                            continue
                        if not line.startswith("data:"):
                            continue
                        payload = line[len("data:"):].strip()
                        if not payload:
                            continue

                        try:
                            events = json.loads(payload)
                        except json.JSONDecodeError:
                            logger.debug("v2 stream: malformed JSON payload")
                            continue

                        await self._dispatch_stream_events(
                            events, ws_manager, hue_v1_service
                        )

            except asyncio.CancelledError:
                logger.info("v2 event stream stopped (cancelled)")
                raise
            except (httpx.RemoteProtocolError, httpx.ReadTimeout, httpx.ConnectError, asyncio.TimeoutError):
                logger.warning(
                    "v2 event stream transport failure, backoff %.1fs",
                    backoff,
                )
            except Exception:
                logger.error(
                    "v2 event stream unexpected error, backoff %.1fs", backoff
                )

            finally:
                # Also clear on cancellation during a read or dispatch.
                try:
                    hue_v1_service.set_v2_stream_active(False)
                except AttributeError:
                    pass  # Older HueService without the flag; fail-soft.

            await asyncio.sleep(backoff)
            backoff = min(backoff * 2, _STREAM_BACKOFF_MAX_SECONDS)

    async def _dispatch_stream_events(
        self,
        events: list,
        ws_manager: "WebSocketManager",
        hue_v1_service: "HueService",
    ) -> None:
        """
        Translate one v2 SSE batch into v1-shaped `light_update` broadcasts.

        Each batch is a JSON array; each object has a `type` and `data` list
        (Hue spec: top-level wraps a batch of resource updates). We walk the
        embedded `data` arrays and only act on `type=="light"` entries.
        """
        for envelope in events:
            for update in envelope.get("data", []):
                if update.get("type") != "light":
                    continue

                v2_id = update.get("id")
                if not v2_id:
                    continue
                v1_id = self._v2_to_v1.get(v2_id)
                if not v1_id or update.get("id_v1", f"/lights/{v1_id}") != f"/lights/{v1_id}":
                    logger.debug("v2 stream: resource mapping unavailable")
                    continue

                prev = hue_v1_service._last_states.get(v1_id)
                if prev is None:
                    # v1 polling hasn't filled the cache yet — let polling
                    # catch up; broadcasting a half-known dict would race.
                    logger.debug(
                        "v2 stream: skipping update (v1 cache not populated yet)"
                    )
                    continue

                # Respect the inflight window — we just wrote this bulb,
                # the bridge event is mid-transition and would snap the UI
                # back to a stale value before the user releases the slider.
                now = time.monotonic()
                if now < hue_v1_service._inflight_until.get(v1_id, 0.0):
                    continue

                merged = dict(prev)
                changed = False

                on_field = update.get("on")
                if isinstance(on_field, dict) and "on" in on_field:
                    new_on = bool(on_field["on"])
                    if merged.get("on") != new_on:
                        merged["on"] = new_on
                        changed = True

                dimming = update.get("dimming")
                if isinstance(dimming, dict) and "brightness" in dimming:
                    # v2 brightness is 0-100 float. brightness==0 means the
                    # light is OFF; that state lives on the `on` field, don't
                    # write bri=0 (v1 range is 1-254).
                    brightness = dimming["brightness"]
                    if brightness and brightness > 0:
                        new_bri = max(1, min(254, int(round(brightness / 100 * 253 + 1))))
                        if merged.get("bri") != new_bri:
                            merged["bri"] = new_bri
                            changed = True

                if not changed:
                    continue

                # Update the v1 cache so the next poll diff doesn't
                # re-broadcast the same merged state we just pushed.
                hue_v1_service._last_states[v1_id] = merged
                await ws_manager.broadcast("light_update", merged)
