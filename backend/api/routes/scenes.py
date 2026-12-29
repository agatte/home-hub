"""
Scene endpoints — curated presets, custom user scenes, bridge scenes, and effects.

Curated presets define per-light states for 20 well-designed lighting combos
using color harmony theory (analogous, complementary, split-complementary).
Custom scenes are user-created and persisted to SQLite.
Bridge scenes are native Hue scenes visible to Alexa / the Hue app.
Effects are real-time dynamic animations run by the bridge hardware.
"""
import asyncio
import json
import logging
import uuid
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import select

from backend.api._guards import _check_hue_available
from backend.api.auth import require_owner_or_explicit_key, source_from_request
from backend.api.schemas.lights import CustomSceneCreate
from backend.database import async_session
from backend.models import Scene

logger = logging.getLogger("home_hub.scenes")

router = APIRouter(prefix="/api/scenes", tags=["scenes"])

_OFF = {"on": False}
PLANT_WASH_LIGHT_ID = "6"
CURATED_SCENE_EFFECT_LIGHT_IDS = ("1", "2", "3", "4", "5")


# ------------------------------------------------------------------
# 20 Curated Scene Presets
# Color harmony: analogous (adjacent hues), complementary (opposing),
# split-complementary, triadic. Brightness + saturation vary per light
# to create depth. Effects paired only when they enhance the scene.
#
# Lights: L1=living room corner, L2=bedroom desk lamp left,
#         L3=kitchen front, L4=kitchen back,
#         L5=bedroom desk lamp right (clear housing, added 2026-05-11),
#         L6=Plant Wash (conservative off until each preset is room-calibrated)
# ------------------------------------------------------------------

SCENE_PRESETS: dict[str, dict[str, Any]] = {

    # ===================== FUNCTIONAL =====================

    # L5 ("Bedroom Lamp Right", clear housing, desk-side) added 2026-05-11.
    # Phase A placeholder across all scenes: L5 = L2. Phase C curator pass.
    "deep_focus": {
        # 4000K — alert without the D65 cool cast that flattens the warm-wood
        # + cream textile palette. 200K (~5000K) read as harsh blue-white in
        # the cozy room; 250K stays neutral-bright for desk work.
        "display_name": "Deep Focus",
        "category": "functional",
        "effect": None,
        "lights": {
            "1": {"on": True, "bri": 254, "ct": 250},
            "2": {"on": True, "bri": 254, "ct": 250},
            "3": {"on": True, "bri": 254, "ct": 250},
            "4": {"on": True, "bri": 254, "ct": 250},
            "5": {"on": True, "bri": 254, "ct": 250},
        },
    },
    "night_work": {
        "display_name": "Night Work",
        "category": "functional",
        "effect": None,
        "lights": {
            "1": _OFF,
            "2": {"on": True, "bri": 80, "ct": 370},
            "3": _OFF,
            "4": _OFF,
            "5": {"on": True, "bri": 80, "ct": 370},
        },
    },
    "morning_energize": {
        # 4500K — energy without the harsh blue cast. 153K (~6500K) is full
        # daylight and clashes with chocolate brown + cream bouclé first
        # thing in the morning. 220K still reads bright and alerting.
        "display_name": "Morning Energize",
        "category": "functional",
        "effect": None,
        "lights": {
            "1": {"on": True, "bri": 254, "ct": 220},
            "2": {"on": True, "bri": 254, "ct": 220},
            "3": {"on": True, "bri": 254, "ct": 220},
            "4": {"on": True, "bri": 254, "ct": 220},
            "5": {"on": True, "bri": 254, "ct": 220},
        },
    },
    "wind_down": {
        "display_name": "Wind Down",
        "category": "functional",
        "effect": None,
        "lights": {
            "1": {"on": True, "bri": 40, "ct": 454},
            "2": {"on": True, "bri": 40, "ct": 454},
            "3": {"on": True, "bri": 40, "ct": 454},
            "4": {"on": True, "bri": 40, "ct": 454},
            "5": {"on": True, "bri": 40, "ct": 454},
        },
    },

    # ===================== COZY & WARM =====================
    # Analogous warm palette — adjacent hues on warm side of wheel

    "golden_hour": {
        "display_name": "Golden Hour",
        "category": "cozy",
        "effect": None,
        "lights": {
            "1": {"on": True, "bri": 180, "hue": 7000, "sat": 220},
            "2": {"on": True, "bri": 160, "hue": 5000, "sat": 180},
            "3": {"on": True, "bri": 120, "hue": 8500, "sat": 200},
            "4": {"on": True, "bri": 100, "hue": 6000, "sat": 254},
            # L5 Phase C pass-2 2026-05-12: bri lift to 180 compensates for
            # clear-housing perceived-output gap vs L2 fabric; deeper amber
            # (hue 4500 < L2's 5000) for warmer/golden tone through seeded
            # glass; sat 170 < L2's 180 — seeded glass amplifies sat.
            "5": {"on": True, "bri": 180, "hue": 4500, "sat": 170},
        },
    },
    "ember": {
        # Retuned 2026-05-05: red-dominant sat254 overwhelmed the chocolate
        # brown couch. Now amber L1/L2 (hue 8K, deep-amber zone) at sat220
        # with sage-hint kitchen at sat100 — the fire effect (Hue v2 dynamic)
        # still scopes to L1/L2 via EFFECT_AUTO_MAP, kitchen pendants stay
        # static and let the sage breathe alongside the fire.
        "display_name": "Ember",
        "category": "cozy",
        "effect": "fire",
        "lights": {
            "1": {"on": True, "bri": 140, "hue": 8000, "sat": 220},
            "2": {"on": True, "bri": 100, "hue": 6500, "sat": 230},
            "3": {"on": True, "bri": 80, "hue": 22000, "sat": 100},
            "4": {"on": True, "bri": 80, "hue": 22000, "sat": 100},
            # L5 Phase C pass-2 2026-05-12: fire effect dominates color (per
            # Rule 6), so bri stays at 100 (clear housing reads brighter than
            # L2 fabric at equal bri — equalizes the two fire sources). Hue
            # 6500→6000 (deeper amber seed for pre-effect transition window).
            # Sat 230→220: seeded glass pops sat, step back so L5 doesn't
            # outshine L2 during the brief transition before fire engages.
            "5": {"on": True, "bri": 100, "hue": 6000, "sat": 220},
        },
    },
    "candlelit": {
        "display_name": "Candlelit",
        "category": "cozy",
        "effect": "candle",
        "lights": {
            "1": {"on": True, "bri": 50, "ct": 500},
            "2": {"on": True, "bri": 50, "ct": 500},
            "3": {"on": True, "bri": 50, "ct": 500},
            "4": {"on": True, "bri": 50, "ct": 500},
            "5": {"on": True, "bri": 50, "ct": 500},
        },
    },

    # ===================== MOODY & DRAMATIC =====================
    # Complementary + deep saturation, low brightness for drama

    "noir": {
        # Retuned 2026-05-05 (was purple/blue at sat254 — fought the room's
        # warm wood + teal pieces). Now "Inky Forest": deep-teal living
        # room paired with muted moss kitchen — drama from low brightness +
        # rich saturation in the room's actual hue band, not from
        # complementary clash.
        "display_name": "Inky Forest",
        "category": "moody",
        "effect": None,
        "lights": {
            "1": {"on": True, "bri": 80, "hue": 48000, "sat": 200},
            "2": {"on": True, "bri": 70, "hue": 46000, "sat": 200},
            "3": {"on": True, "bri": 60, "hue": 22000, "sat": 140},
            "4": {"on": True, "bri": 60, "hue": 22000, "sat": 140},
            "5": {"on": True, "bri": 70, "hue": 46000, "sat": 200},
        },
    },
    "midnight": {
        # Retuned 2026-05-05 (was purple/blue + glisten — too aggressive on
        # warm-wood room). Now "Midnight Garden" — Northern-Lights hue band
        # at lower brightness; glisten effect kept for shimmer but flattens
        # to the effect base on bridge so colors set ambience pre-shimmer.
        "display_name": "Midnight Garden",
        "category": "moody",
        "effect": "glisten",
        "lights": {
            "1": {"on": True, "bri": 60, "hue": 51000, "sat": 200},
            "2": {"on": True, "bri": 50, "hue": 44000, "sat": 200},
            "3": {"on": True, "bri": 30, "hue": 22000, "sat": 160},
            "4": {"on": True, "bri": 30, "hue": 22000, "sat": 160},
            "5": {"on": True, "bri": 50, "hue": 44000, "sat": 200},
        },
    },
    "blood_moon": {
        # Retuned 2026-05-05 (was sat254 red overwhelming cream/sage). Now
        # "Harvest Moon": amber living room, deep moss kitchen — the
        # designer-canonical chocolate+sage analogous pairing, just dim.
        "display_name": "Harvest Moon",
        "category": "moody",
        "effect": None,
        "lights": {
            "1": {"on": True, "bri": 70, "hue": 5000, "sat": 230},
            "2": {"on": True, "bri": 60, "hue": 4000, "sat": 230},
            "3": {"on": True, "bri": 40, "hue": 22000, "sat": 140},
            "4": {"on": True, "bri": 40, "hue": 22000, "sat": 140},
            # L5 Phase C pass-2 2026-05-12: bri 60→80 (clear housing needs
            # headroom to match L2's perceived output at fabric-diffused 60).
            # Hue 4000→3500 deepens the harvest-amber register. Sat 230→220:
            # seeded glass amplifies sat, step back to equalize vs L2.
            "5": {"on": True, "bri": 80, "hue": 3500, "sat": 220},
        },
    },

    # ===================== VIBRANT & ENERGETIC =====================
    # Triadic + split-complementary, high saturation, bold

    "neon_tokyo": {
        # Retuned 2026-05-05: was full RGB-pop (sat210 bri240). Now muted
        # neon — same hue band but sat→160, bri→180. Reads as evening-vibe
        # rather than arcade. Guest "neon" still hits this preset.
        "display_name": "Neon Tokyo",
        "category": "vibrant",
        "effect": None,
        "lights": {
            "1": {"on": True, "bri": 180, "hue": 56100, "sat": 160},
            "2": {"on": True, "bri": 170, "hue": 46920, "sat": 160},
            "3": {"on": True, "bri": 150, "hue": 52000, "sat": 160},
            "4": {"on": True, "bri": 150, "hue": 52000, "sat": 160},
            "5": {"on": True, "bri": 170, "hue": 46920, "sat": 160},
        },
    },
    "arcade": {
        # Retuned 2026-05-05: same RGB-pop issue as Neon Tokyo. Sat 220→170,
        # bri 240→180. Guest "arcade" still hits this preset.
        "display_name": "Arcade",
        "category": "vibrant",
        "effect": None,
        "lights": {
            "1": {"on": True, "bri": 180, "hue": 64500, "sat": 170},
            "2": {"on": True, "bri": 170, "hue": 52000, "sat": 170},
            "3": {"on": True, "bri": 150, "hue": 46000, "sat": 170},
            "4": {"on": True, "bri": 150, "hue": 46000, "sat": 170},
            "5": {"on": True, "bri": 170, "hue": 52000, "sat": 170},
        },
    },
    "miami_vice": {
        # Retuned 2026-05-05: was cyan+red polar split. Now keeps the
        # dual-tone dynamic but pairs muted teal (sat 215→150) with warm
        # amber (hue 2500→5000) — the same designer-canonical analogous
        # pairing the room actually uses. Guest "miami" still hits this.
        "display_name": "Miami Vice",
        "category": "vibrant",
        "effect": None,
        "lights": {
            "1": {"on": True, "bri": 200, "hue": 58000, "sat": 150},
            "2": {"on": True, "bri": 190, "hue": 5000, "sat": 200},
            "3": {"on": True, "bri": 170, "hue": 39000, "sat": 150},
            "4": {"on": True, "bri": 170, "hue": 39000, "sat": 150},
            "5": {"on": True, "bri": 190, "hue": 5000, "sat": 200},
        },
    },

    # ===================== NATURE-INSPIRED =====================
    # Analogous palettes drawn from natural phenomena

    "northern_lights": {
        "display_name": "Northern Lights",
        "category": "nature",
        "effect": None,
        "lights": {
            "1": {"on": True, "bri": 220, "hue": 51000, "sat": 200},
            "2": {"on": True, "bri": 210, "hue": 44000, "sat": 200},
            "3": {"on": True, "bri": 180, "hue": 22000, "sat": 200},
            "4": {"on": True, "bri": 180, "hue": 22000, "sat": 200},
            # L5 Phase C pass-2 2026-05-12: bri 210→180 (clear housing reads
            # brighter than L2 fabric at equal bri — step back to equalize
            # perceived output). Hue stays at 44000 (photo confirmed it's in
            # the right teal-blue band; no shift needed). Sat 200→185:
            # seeded glass amplifies cool saturation, minor reduction
            # prevents L5 reading colder/harder than L2.
            "5": {"on": True, "bri": 180, "hue": 44000, "sat": 185},
        },
    },
    "sunset_strip": {
        # Retuned 2026-05-05: was cyan + warm-red polar split. Now an actual
        # sunset gradient — amber living room → muted rose kitchen. Drops
        # the cyan that was fighting the room's warm wood. Guest "sunset"
        # still hits this preset.
        "display_name": "Sunset Strip",
        "category": "nature",
        "effect": None,
        "lights": {
            "1": {"on": True, "bri": 220, "hue": 6000, "sat": 200},
            "2": {"on": True, "bri": 210, "hue": 4500, "sat": 220},
            "3": {"on": True, "bri": 170, "hue": 60000, "sat": 140},
            "4": {"on": True, "bri": 170, "hue": 60000, "sat": 140},
            # L5 Phase C pass-2 2026-05-12: bri 210→190 creates subtle
            # two-anchor depth at the desk (L5 as deeper/dimmer left ember
            # vs L2's brighter amber). Hue 4500→4000 deepens toward
            # sunset-orange. Sat 220→210: seeded glass amplifies sat, minor
            # reduction equalizes perceived saturation vs L2 fabric.
            "5": {"on": True, "bri": 190, "hue": 4000, "sat": 210},
        },
    },
    "deep_ocean": {
        "display_name": "Deep Ocean",
        "category": "nature",
        "effect": "glisten",
        "lights": {
            "1": {"on": True, "bri": 100, "hue": 46920, "sat": 254},
            "2": {"on": True, "bri": 120, "hue": 38000, "sat": 200},
            "3": {"on": True, "bri": 80, "hue": 44000, "sat": 220},
            "4": {"on": True, "bri": 60, "hue": 30000, "sat": 180},
            "5": {"on": True, "bri": 120, "hue": 38000, "sat": 200},
        },
    },
    "cherry_blossom": {
        "display_name": "Cherry Blossom",
        "category": "nature",
        "effect": None,
        "lights": {
            "1": {"on": True, "bri": 180, "hue": 58000, "sat": 140},
            "2": {"on": True, "bri": 160, "ct": 300},
            "3": {"on": True, "bri": 140, "hue": 52000, "sat": 100},
            "4": {"on": True, "bri": 120, "hue": 60000, "sat": 160},
            "5": {"on": True, "bri": 160, "ct": 300},
        },
    },

    # ===================== ENTERTAINMENT =====================

    "movie_night": {
        "display_name": "Movie Night",
        "category": "entertainment",
        "effect": None,
        "lights": {
            "1": _OFF,
            "2": {"on": True, "bri": 30, "ct": 400},
            "3": _OFF,
            "4": _OFF,
            "5": {"on": True, "bri": 30, "ct": 400},
        },
    },
    "game_time": {
        # Retuned 2026-05-05: was vibrant blue/magenta clashing with the
        # warm-wood room. Sat dropped 200→160 across the board. Kitchen
        # pair (3+4) now identical per kitchen-pair rule for functional modes.
        "display_name": "Game Time",
        "category": "entertainment",
        "effect": None,
        "lights": {
            "1": {"on": True, "bri": 150, "hue": 50000, "sat": 160},
            "2": {"on": True, "bri": 120, "hue": 46920, "sat": 160},
            "3": {"on": True, "bri": 100, "hue": 52000, "sat": 160},
            "4": {"on": True, "bri": 100, "hue": 52000, "sat": 160},
            "5": {"on": True, "bri": 120, "hue": 46920, "sat": 160},
        },
    },

    # ===================== SOCIAL =====================

    "house_party": {
        # Retuned 2026-05-05: was cyan+red vibrant clash. Now "warm party"
        # — bright amber living room paired with sage kitchen. Energy without
        # the RGB-pop that fights the warm-wood + cream textile palette.
        # Guest "party" still hits this preset.
        "display_name": "House Party",
        "category": "social",
        "effect": None,
        "lights": {
            "1": {"on": True, "bri": 254, "hue": 6000, "sat": 200},
            "2": {"on": True, "bri": 240, "hue": 4500, "sat": 200},
            "3": {"on": True, "bri": 200, "hue": 22000, "sat": 140},
            "4": {"on": True, "bri": 200, "hue": 22000, "sat": 140},
            "5": {"on": True, "bri": 240, "hue": 4500, "sat": 200},
        },
    },
}

# Preserve every established L1-L5 preset exactly while giving Plant Wash an
# explicit safe target. This also makes bridge-wide effect release resolvable
# immediately after a clean process start, before any per-light cache exists.
for _preset in SCENE_PRESETS.values():
    _preset["lights"][PLANT_WASH_LIGHT_ID] = _OFF.copy()


def _curated_effect_target(effect: str | None) -> dict[str, Any] | None:
    """Keep existing curated-scene effects on their reviewed L1-L5 scope."""
    if effect is None:
        return None
    return {"effect": effect, "lights": list(CURATED_SCENE_EFFECT_LIGHT_IDS)}


def _custom_effect_target(
    effect: str | None, light_states: dict[str, Any],
) -> dict[str, Any] | None:
    """Scope a custom-scene effect to the fixtures saved by that scene."""
    if effect is None:
        return None
    return {
        "effect": effect,
        "lights": sorted({str(light_id) for light_id in light_states}),
    }


def _custom_scene_release_targets(light_states: dict[str, Any]) -> dict[str, dict]:
    """Add safety-only targets for canonical fixtures old scenes omit.

    Old persisted scenes keep their saved representation and those fixtures
    remain the scene's only aesthetic scope. Plant Wash has no generic
    current-mode target resolver on this scene path, so an omitted target is
    conservatively off solely for effect-release safety.
    """
    targets = {
        str(light_id): state.copy()
        for light_id, state in light_states.items()
    }
    targets.setdefault(PLANT_WASH_LIGHT_ID, _OFF.copy())
    return targets


# ------------------------------------------------------------------
# Scene list + activate
# ------------------------------------------------------------------


async def _activate_per_light(hue, light_states: dict, transitiontime: int = 10):
    """Apply per-light states to the bridge with a smooth transition."""
    tasks = []
    for lid, lstate in light_states.items():
        state_with_transition = {**lstate, "transitiontime": transitiontime}
        tasks.append(lambda target=lid, payload=state_with_transition: hue.set_light(target, payload))
    boundary = getattr(hue, "_transition_boundary", None)
    if boundary is not None and boundary.held_by_current_task:
        results = await boundary.write_many(tasks)
    else:
        results = await asyncio.gather(*(write() for write in tasks), return_exceptions=True)
    return all(result is True for result in results)


async def _activate_scene_safely(
    automation,
    effect_manager,
    light_states: dict,
    effect: str | dict[str, Any] | None,
    *,
    transitiontime: int = 10,
    action=None,
    on_complete=None,
    before_transition=None,
) -> bool:
    """Run a preset/native scene replacement through the effect boundary."""
    if automation is None or effect_manager is None:
        return False

    normalized = {
        str(light_id): state.copy()
        for light_id, state in light_states.items()
    }

    async def no_op_action() -> bool:
        return True

    return await effect_manager.replace_with_action(
        action or no_op_action,
        establish_safety=lambda release_ids: automation.establish_effect_release(
            normalized or None,
            transitiontime,
            release_ids,
        ),
        desired=effect,
        **({"on_complete": on_complete} if on_complete is not None else {}),
        **({"before_transition": before_transition} if before_transition is not None else {}),
    )


async def _saved_scenes() -> list[dict[str, Any]]:
    # Older databases appended category and effect after created_at.
    async with async_session() as session:
        result = await session.execute(
            select(Scene.id, Scene.name, Scene.light_states, Scene.category, Scene.effect)
            .order_by(Scene.name)
        )
        return [
            {
                "id": row.id,
                "name": row.name,
                "light_states": row.light_states,
                "category": row.category or "custom",
                "effect": row.effect,
                "source": "custom",
            }
            for row in result
        ]


# Leave ample room inside the dashboard's eight-second request budget.
_HUE_SCENE_TIMEOUT = 3.0


@router.get("")
async def list_scenes(
    request: Request, response: Response = None, refresh_hue: bool = False,
) -> dict:
    """
    List all available scenes — curated presets, custom user scenes, and bridge scenes.

    Each scene includes source ('preset', 'custom', 'bridge'), category, and effect.
    """
    # Curated presets — include per-light states for frontend preview
    presets = [
        {
            "id": name,
            "name": name,
            "display_name": data["display_name"],
            "category": data["category"],
            "effect": data.get("effect"),
            "source": "preset",
            "lights": data.get("lights"),
        }
        for name, data in SCENE_PRESETS.items()
    ]

    # Custom scenes from DB — include per-light states for frontend preview
    custom_scenes = []
    try:
        for scene in await _saved_scenes():
            custom_scenes.append({
                "id": f"custom_{scene['id']}",
                "name": scene["name"],
                "display_name": scene["name"],
                "category": scene["category"],
                "effect": scene["effect"],
                "source": "custom",
                "lights": scene["light_states"],
            })
    except Exception as e:
        logger.debug(f"No custom scenes or table not ready: {e}")

    # Keep the local library available when the bridge cannot confirm its list.
    bridge_scenes = []
    hue_valid_for_ms = 0
    hue_v2 = getattr(request.app.state, "hue_v2", None)
    if hue_v2 and hue_v2.connected:
        try:
            rows, lifetime = await asyncio.wait_for(
                hue_v2.scene_inventory(force_refresh=refresh_hue), timeout=_HUE_SCENE_TIMEOUT,
            )
            if hue_v2 is request.app.state.hue_v2 and hue_v2.connected:
                bridge_scenes, hue_valid_for_ms = rows, lifetime
        except asyncio.TimeoutError:
            logger.debug("Hue scene inventory timed out")
        except Exception:
            logger.error("Hue scene inventory unavailable")
    if response is not None:
        response.headers["Cache-Control"] = "no-store"
    return {
        "scenes": presets + custom_scenes + bridge_scenes,
        "hue_valid_for_ms": hue_valid_for_ms,
    }


async def _log_scene_activation(
    request: Request, scene_id: str, scene_name: Optional[str], source: str
) -> None:
    """Fire-and-forget scene activation log entry."""
    event_logger = getattr(request.app.state, "event_logger", None)
    automation = getattr(request.app.state, "automation", None)
    if event_logger:
        mode_at_time = automation.current_mode if automation else None
        await event_logger.log_scene_activation(
            scene_id=scene_id,
            scene_name=scene_name,
            source=source,
            mode_at_time=mode_at_time,
        )


@router.post("/{scene_id}/activate", dependencies=[Depends(require_owner_or_explicit_key)])
async def activate_scene(scene_id: str, request: Request) -> dict:
    return await _activate_scene(scene_id, request)


async def _activate_scene(
    scene_id: str, request: Request, lease_sink=None, before_transition=None,
    acknowledgement_guard=None,
) -> dict:
    """
    Activate a scene by ID.

    Routes to curated preset, custom DB scene, or native bridge scene by ID type.
    """
    hue = request.app.state.hue
    hue_v2 = getattr(request.app.state, "hue_v2", None)
    effect_manager = getattr(request.app.state, "effect_manager", None)
    ws_manager = request.app.state.ws_manager

    # Stamp every light a scene touches as manually-overridden so the next
    # automation reconcile (60s cadence) doesn't roll the scene back to the
    # current mode's ACTIVITY_LIGHT_STATES values. Mirrors the existing
    # behavior in lights.py PUT — both endpoints write user-intent state
    # to the bridge, so both should preserve through reconcile until the
    # user explicitly hands control back (tap "auto", change mode, etc.).
    automation = getattr(request.app.state, "automation", None)

    ownership_changed = False

    def acknowledge_targets(
        targets, *, direct_readback=False, check_acknowledgement_guard=True,
    ):
        nonlocal ownership_changed
        if not targets:
            return  # Unknown readback cannot grant a trial restore lease.
        if (
            check_acknowledgement_guard
            and acknowledgement_guard is not None
            and not acknowledgement_guard()
        ):
            return
        for lid, state in targets.items():
            # Preset safety writes are already acknowledged by LightApplicator,
            # which may retain a stronger protected target. Never replace that
            # physical cache with a merely requested preset target.
            if direct_readback:
                automation.record_leased_light_write(str(lid), state, supersede_screen_sync=True)
            automation.mark_light_manual(str(lid), state)
            ownership_changed = True
        if lease_sink is not None:
            lease_sink(automation.lighting_transition_boundary.authority.issue("try_it", None))

    # Check curated preset
    if scene_id in SCENE_PRESETS:
        _check_hue_available(hue)

        preset = SCENE_PRESETS[scene_id]

        # Apply light states first — setting explicit hue/sat/bri or ct
        # automatically cancels any running effect on that light, so we
        # don't need a separate stop_effect_all (which causes a visible
        # flash as the bridge snaps to a raw state before our transition).
        success = await _activate_scene_safely(
            automation,
            effect_manager,
            preset["lights"],
            _curated_effect_target(preset.get("effect")),
            on_complete=lambda: acknowledge_targets(preset["lights"]),
            before_transition=before_transition,
        )
        if not success:
            raise HTTPException(
                status_code=409,
                detail="Scene transition aborted: safe effect release not established",
            )

        if ownership_changed:
            await automation.persist_manual_light_ownership()

        await asyncio.sleep(0.3)
        lights = await hue.get_all_lights()
        for light in lights:
            await ws_manager.broadcast("light_update", light)

        await _log_scene_activation(
            request, scene_id, preset.get("display_name"),
            source_from_request(request, fallback="preset"),
        )
        return {"status": "ok", "scene": scene_id, "source": "preset"}

    # Check custom scene (custom_{id})
    if scene_id.startswith("custom_"):
        db_id = scene_id.removeprefix("custom_")
        try:
            from sqlalchemy import text

            async with async_session() as session:
                result = await session.execute(
                    text("SELECT name, light_states, effect FROM scenes WHERE id = :id"),
                    {"id": int(db_id)},
                )
                row = result.fetchone()
                if not row:
                    raise HTTPException(status_code=404, detail="Custom scene not found")

                scene_name = row[0]
                light_states = json.loads(row[1]) if isinstance(row[1], str) else row[1]
                effect = row[2] if len(row) > 2 else None

                safety_targets = _custom_scene_release_targets(light_states)
                success = await _activate_scene_safely(
                    automation,
                    effect_manager,
                    safety_targets,
                    _custom_effect_target(effect, light_states),
                    on_complete=lambda: acknowledge_targets(light_states),
                    before_transition=before_transition,
                )
                if not success:
                    raise HTTPException(
                        status_code=409,
                        detail=(
                            "Scene transition aborted: safe effect release "
                            "not established"
                        ),
                    )

                if ownership_changed:
                    await automation.persist_manual_light_ownership()

                await asyncio.sleep(0.3)
                lights = await hue.get_all_lights()
                for light in lights:
                    await ws_manager.broadcast("light_update", light)

                await _log_scene_activation(
                    request, scene_id, scene_name,
                    source_from_request(request, fallback="custom"),
                )
                return {"status": "ok", "scene": scene_id, "source": "custom"}
        except HTTPException:
            raise
        except Exception as e:
            logger.error(f"Error activating custom scene: {e}")
            raise HTTPException(status_code=500, detail=str(e))

    # Native bridge scene UUID
    if not hue_v2 or not hue_v2.connected:
        raise HTTPException(
            status_code=503,
            detail="Hue v2 API not connected — cannot activate native scene",
        )

    async def activate_native() -> bool:
        return await hue_v2.activate_scene(scene_id)

    acknowledgement = None

    def capture_acknowledgement():
        nonlocal acknowledgement
        if acknowledgement_guard is not None and not acknowledgement_guard():
            return
        # This callback runs before replace_with_action releases its boundary.
        automation._invalidate_external_light_owners("native_scene")
        automation.supersede_screen_sync_lights(effect_manager.release_light_ids())
        automation._invalidate_dedup_cache()  # Native manifests are unknown until readback.
        acknowledgement = automation.lighting_transition_boundary.authority.issue("native_scene_ack", None)

    success = await _activate_scene_safely(
        automation,
        effect_manager,
        {},
        None,
        action=activate_native,
        on_complete=capture_acknowledgement,
        before_transition=before_transition,
    )
    if not success:
        raise HTTPException(
            status_code=404,
            detail=f"Scene '{scene_id}' not found or activation failed",
        )

    await asyncio.sleep(0.5)
    # Bridge scenes don't expose a per-light manifest through our path, so
    # stamp every light the bridge currently reports — over-marking is
    # acceptable here (bridge scenes are whole-apartment vibes; a user tap
    # on "auto" releases). Lights that the scene didn't touch already
    # have whatever state automation set; reconcile would only no-op them.
    async with automation.lighting_transition_boundary.serialized():
        lights = await hue.get_all_lights()
        if automation.validate_lighting_lease(
            acknowledgement, allow_manual=True, allow_scene=True, scene_ack=True,
        ):
            acknowledge_targets(
                {
                    str(light["light_id"]): _snapshot_target(light, 0)
                    for light in lights if light.get("light_id") is not None
                },
                direct_readback=True,
                check_acknowledgement_guard=False,
            )
    if ownership_changed:
        await automation.persist_manual_light_ownership()
    for light in lights:
        await ws_manager.broadcast("light_update", light)

    await _log_scene_activation(
        request, scene_id, None,
        source_from_request(request, fallback="bridge"),
    )
    return {"status": "ok", "scene": scene_id, "source": "bridge"}


# ------------------------------------------------------------------
# Custom scene CRUD
# ------------------------------------------------------------------


@router.post("/custom", dependencies=[Depends(require_owner_or_explicit_key)])
async def create_custom_scene(body: CustomSceneCreate, request: Request) -> dict:
    """Create a new custom scene."""
    async with async_session() as session:
        scene = Scene(
            name=body.name,
            light_states=body.light_states,
            category=body.category or "custom",
            effect=body.effect,
        )
        session.add(scene)
        await session.flush()
        scene_id = scene.id
        await session.commit()

    return {"status": "ok", "id": scene_id, "name": body.name}


@router.get("/custom")
async def list_custom_scenes(request: Request) -> dict:
    """List all custom user scenes."""
    return {"scenes": await _saved_scenes()}


@router.put("/custom/{scene_id}", dependencies=[Depends(require_owner_or_explicit_key)])
async def update_custom_scene(
    scene_id: int, body: CustomSceneCreate, request: Request
) -> dict:
    """Update an existing custom scene."""
    from sqlalchemy import text

    async with async_session() as session:
        result = await session.execute(
            text(
                "UPDATE scenes SET name = :name, light_states = :light_states, "
                "category = :category, effect = :effect WHERE id = :id"
            ),
            {
                "name": body.name,
                "light_states": json.dumps(body.light_states),
                "category": body.category or "custom",
                "effect": body.effect,
                "id": scene_id,
            },
        )
        await session.commit()
        if result.rowcount == 0:
            raise HTTPException(status_code=404, detail="Scene not found")

    return {"status": "ok", "id": scene_id}


@router.delete("/custom/{scene_id}", dependencies=[Depends(require_owner_or_explicit_key)])
async def delete_custom_scene(scene_id: int, request: Request) -> dict:
    """Delete a custom scene."""
    from sqlalchemy import text

    async with async_session() as session:
        result = await session.execute(
            text("DELETE FROM scenes WHERE id = :id"), {"id": scene_id}
        )
        await session.commit()
        if result.rowcount == 0:
            raise HTTPException(status_code=404, detail="Scene not found")

    return {"status": "ok"}


# ------------------------------------------------------------------
# Dynamic effects
# ------------------------------------------------------------------


@router.get("/effects")
async def list_effects(request: Request) -> dict:
    """List available dynamic light effects (candlelight, fireplace, etc.)."""
    hue_v2 = getattr(request.app.state, "hue_v2", None)
    if not hue_v2 or not hue_v2.connected:
        return {"effects": [], "available": False}

    effects = await hue_v2.get_effects()
    return {"effects": effects, "available": True}


@router.post("/effects/{effect_name}", dependencies=[Depends(require_owner_or_explicit_key)])
async def activate_effect(effect_name: str, request: Request) -> dict:
    """
    Activate a dynamic effect on all lights.

    Valid effects: candle, fire, sparkle, prism, glisten, opal.
    Use effect_name 'stop' to stop all effects.
    """
    hue_v2 = getattr(request.app.state, "hue_v2", None)
    effect_manager = getattr(request.app.state, "effect_manager", None)
    automation = getattr(request.app.state, "automation", None)
    if (
        not hue_v2
        or not hue_v2.connected
        or effect_manager is None
        or automation is None
    ):
        raise HTTPException(
            status_code=503,
            detail="Hue v2 API not connected — cannot control effects",
        )

    if effect_name == "stop":
        success = await effect_manager.reconcile(
            None,
            establish_safety=lambda release_ids: automation.establish_effect_release(
                None, 4, release_ids,
            ),
        )
        return {"status": "ok" if success else "partial_failure", "effect": "stopped"}

    valid_effects = {e["name"] for e in await hue_v2.get_effects()}
    if effect_name not in valid_effects:
        raise HTTPException(
            status_code=400,
            detail=f"Unknown effect '{effect_name}'. "
            f"Available: {', '.join(sorted(valid_effects))}",
        )

    success = await effect_manager.reconcile(
        effect_name,
        establish_safety=lambda release_ids: automation.establish_effect_release(
            None, 4, release_ids,
        ),
    )
    return {"status": "ok" if success else "partial_failure", "effect": effect_name}


@router.post("/effects/{effect_name}/light/{light_id}", dependencies=[Depends(require_owner_or_explicit_key)])
async def activate_effect_on_light(
    effect_name: str, light_id: str, request: Request
) -> dict:
    """Activate a dynamic effect on a specific light (by v1 ID)."""
    hue_v2 = getattr(request.app.state, "hue_v2", None)
    effect_manager = getattr(request.app.state, "effect_manager", None)
    automation = getattr(request.app.state, "automation", None)
    if (
        not hue_v2
        or not hue_v2.connected
        or effect_manager is None
        or automation is None
    ):
        raise HTTPException(
            status_code=503,
            detail="Hue v2 API not connected",
        )

    success = await effect_manager.reconcile_light(
        light_id,
        None if effect_name == "stop" else effect_name,
        establish_safety=lambda release_ids: automation.establish_effect_release(
            None, 4, release_ids,
        ),
    )

    if not success:
        raise HTTPException(
            status_code=400,
            detail=f"Failed to set effect '{effect_name}' on light {light_id}",
        )

    return {"status": "ok", "effect": effect_name, "light_id": light_id}


# ------------------------------------------------------------------
# "Try It" — activate a scene temporarily and auto-revert
# ------------------------------------------------------------------

# Trials are process-local; no restore authority is recovered after restart.
_try_it_state: dict[str, Any] = {"trial": None}
_try_control_lock = asyncio.Lock()


def _snapshot_target(light: dict, transitiontime: int) -> dict:
    state = {key: light[key] for key in ("on", "bri") if light.get(key) is not None}
    if light.get("colormode") == "ct" and light.get("ct"):
        state["ct"] = light["ct"]
    elif light.get("hue") is not None and light.get("sat") is not None:
        state.update(hue=light["hue"], sat=light["sat"])
    return {**state, "transitiontime": transitiontime}


async def _restore_trial(trial: dict, transitiontime: int) -> bool:
    engine = trial["engine"]
    boundary = engine.lighting_transition_boundary
    ownership_changed = False
    try:
        async with boundary.serialized():
            for light in trial["snapshot"]:
                if _try_it_state["trial"] is not trial or not engine.validate_lighting_lease(
                    trial["lease"], allow_manual=True, allow_scene=True,
                ):
                    return False
                lid = str(light["light_id"])
                state = _snapshot_target(light, transitiontime)
                try:
                    success = await boundary.run_write(
                        lambda: trial["hue"].set_light(lid, state),
                        validator=lambda: (
                            _try_it_state["trial"] is trial
                            and engine.validate_lighting_lease(
                                trial["lease"], allow_manual=True, allow_scene=True,
                            )
                        ),
                        light_ids=[lid],
                    )
                except asyncio.CancelledError:
                    trial["lease"] = None
                    engine.forget_ambiguous_light_write([lid])
                    raise
                if success is not True:
                    return False
                # Intent may change during adapter I/O. Never adopt it as our lease.
                if not engine.validate_lighting_lease(trial["lease"], allow_manual=True, allow_scene=True):
                    engine.record_leased_light_write(lid, state, supersede_screen_sync=True)
                    return False
                engine.record_leased_light_write(lid, state, supersede_screen_sync=True)
                engine.mark_light_manual(lid, state)
                trial["lease"] = boundary.authority.issue("try_it", None)
                ownership_changed = True
            engine._effect_manager.acknowledge_static_replacement(
                {str(light["light_id"]) for light in trial["snapshot"]},
            )
    finally:
        if ownership_changed:
            await engine.persist_manual_light_ownership()
    lights = await trial["hue"].get_all_lights()
    for light in lights:
        await trial["ws"].broadcast("light_update", light)
    return True


async def _revert_after_delay(trial: dict, delay: int) -> None:
    try:
        await asyncio.sleep(delay)
        await _restore_trial(trial, 10)
    except asyncio.CancelledError:
        raise  # Cancellation never attempts a physical restore.
    except Exception:
        logger.exception("Try-it revert failed")
    finally:
        # An old task cannot clear a replacement's state.
        if _try_it_state["trial"] is trial:
            _try_it_state["trial"] = None


async def _cancel_trial_task(trial: dict) -> None:
    task = trial.get("task")
    if task is not None and not task.done():
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


async def close_scene_trials() -> None:
    """Discard process-local timers on shutdown; never replay snapshots."""
    async with _try_control_lock:
        trial = _try_it_state["trial"]
        _try_it_state["trial"] = None
        if trial is not None:
            await _cancel_trial_task(trial)


@router.post("/try/cancel", dependencies=[Depends(require_owner_or_explicit_key)])
async def cancel_try(request: Request) -> dict:
    """Cancel the timer; restore only while the trial still owns authority."""
    async with _try_control_lock:
        trial = _try_it_state["trial"]
        if trial is None:
            return {"status": "ok", "detail": "No active trial"}
        # Detach before cancellation so the timer's finally cannot clear us.
        _try_it_state["trial"] = None
        await _cancel_trial_task(trial)
        _try_it_state["trial"] = trial
        try:
            reverted = await _restore_trial(trial, 5)
        finally:
            if _try_it_state["trial"] is trial:
                _try_it_state["trial"] = None
        return {"status": "reverted" if reverted else "discarded"}


@router.post("/{scene_id}/try", dependencies=[Depends(require_owner_or_explicit_key)])
async def try_scene(scene_id: str, request: Request) -> dict:
    """Snapshot and establish one trial inside the serialized scene operation."""
    hue = request.app.state.hue
    engine = getattr(request.app.state, "automation", None)
    _check_hue_available(hue)
    if engine is None:
        raise HTTPException(status_code=503, detail="Lighting authority unavailable")
    async with _try_control_lock:
        old = _try_it_state["trial"]
        _try_it_state["trial"] = None
        if old is not None:
            await _cancel_trial_task(old)
        trial = {
            "engine": engine, "hue": hue, "ws": request.app.state.ws_manager,
            "snapshot": [], "lease": None, "task": None,
            "snapshot_id": str(uuid.uuid4())[:8],
        }

        async def snapshot_inside_boundary():
            authority = engine.lighting_transition_boundary.authority
            lease = authority.issue("try_snapshot", None)
            trial["snapshot"] = await hue.get_all_lights()
            if not authority.valid(lease):
                raise HTTPException(status_code=409, detail="Lighting changed during trial snapshot")
            # Safety writes are our own acknowledged phase, not new intent.
            # Manual/transit/source/lifecycle publication during activation must
            # still prevent the trial from adopting a fresh restore lease.
            trial["setup_lease"] = authority.issue("try_setup", None, intent_only=True)

        result = await _activate_scene(
            scene_id, request, lease_sink=lambda lease: trial.update(lease=lease),
            before_transition=snapshot_inside_boundary,
            acknowledgement_guard=lambda: engine.lighting_transition_boundary.authority.valid(
                trial.get("setup_lease"),
            ),
        )
        if result.get("status") != "ok" or trial["lease"] is None:
            raise HTTPException(status_code=409, detail="Scene trial authority changed")
        _try_it_state["trial"] = trial
        trial["task"] = asyncio.create_task(_revert_after_delay(trial, 30))
        return {"status": "ok", "revert_after": 30, "snapshot_id": trial["snapshot_id"]}
