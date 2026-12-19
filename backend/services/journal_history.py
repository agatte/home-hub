"""Owner-only Journal history. Return point observations, never intervals."""
from datetime import date, datetime, time, timedelta, timezone

from sqlalchemy import case, func, select

from backend.database import async_session
from backend.models import LivingRoomDecisionRecord as Record, SceneActivation
from backend.services.journal_service import TZ


_SCENE_LIMIT = 200
_CHECKPOINT_LIMIT = 500
_VERSION = "living_room_capability_snapshot.v1"
_BEHAVIOR = "living_room_scene_curator_shadow_eligibility"
_ACTIVITIES = {"general", "working", "gaming", "watching", "cooking", "relax", "social", "gameday", "pregameday"}
_SOURCES = {"process", "ambient", "automation", "time_of_day", "pc_agent"}


def _stamp(value: datetime) -> str:
    # SQLite returns the logger's UTC instants without their timezone.
    return (value if value.tzinfo else value.replace(tzinfo=timezone.utc)).isoformat()


def _scene(row) -> dict:
    source = row.source
    if source not in {"preset", "custom", "bridge", "atmosphere", "guest"}:
        # Request tags can contain network addresses or arbitrary text.
        source = next((tag for tag in ("alexa", "ios_shortcut", "api")
                       if isinstance(source, str) and source.startswith(tag + ":")), None)
    name = row.scene_name.strip()[:100] if isinstance(row.scene_name, str) else ""
    return {"timestamp": _stamp(row.timestamp), "name": name or None, "source": source}


def _checkpoint_query():
    # Never load the snapshot or the decision into Journal. Keep an invalid
    # checkpoint in chronological order as an explicit break in the evidence.
    doc = case((func.json_valid(Record.snapshot), Record.snapshot), else_="{}")

    def field(path):
        return func.json_extract(doc, "$." + path)

    def flag(path):
        # json_extract alone would make a number 0 indistinguishable from false.
        return func.json_type(doc, "$." + path)

    return select(
        Record.evaluated_at, Record.snapshot_version, Record.behavior,
        field("version").label("version"),
        field("decision_pipeline_health.status").label("status"),
        field("decision_pipeline_health.freshness").label("freshness"),
        field("effective_mode").label("mode"),
        field("effective_source").label("source"),
        flag("apartment_away").label("away"),
        flag("sleeping_active").label("sleeping"),
        field("manual_mode_override.source").label("override_source"),
        flag("manual_mode_override.present").label("mode_flag"),
        flag("manual_mode_override.authoritative").label("authoritative"),
        field("manual_mode_override.status").label("mode_status"),
        field("manual_mode_override.freshness").label("mode_freshness"),
        flag("manual_mode_override.stale_fallback").label("stale_fallback"),
        flag("manual_light_override.active").label("light_flag"),
        field("manual_light_override.freshness").label("light_freshness"),
    )


def _checkpoint(row) -> dict:
    result = {"timestamp": _stamp(row.evaluated_at), "state": None}
    # Scene eligibility can be vetoed *by* Away or an override. Only the
    # checkpoint's own health and typed facts establish its usability.
    if (row.behavior != _BEHAVIOR or row.snapshot_version != _VERSION or row.version != _VERSION
            or row.status != "healthy" or row.freshness != "fresh"):
        return result

    # A hard Away hold outranks a still-held Sleeping mode. These flags
    # are sampled independently, and neither admits a missing/numeric value.
    if row.away == "true" and row.mode == "away" and row.sleeping in {"true", "false"}:
        house, activity = "away", None
    elif (row.away, row.sleeping, row.mode) == ("false", "true", "sleeping"):
        house, activity = "sleeping", None
    elif row.away == row.sleeping == "false" and row.mode in _ACTIVITIES:
        house, activity = "home", row.mode
    else:
        # Unknown, conflicting or unsupported. Never promote idle or infer
        # Winding Down from a clock, a detector or an old mode transition.
        return result

    flags = {"true": True, "false": False}
    mode_valid = (row.authoritative == "true" and row.mode_status == "healthy"
                  and row.mode_freshness == "not_applicable" and row.stale_fallback == "false")
    # The engine calls the override path "manual" even for automation.
    # The recorded flag describes that gate, never the person who acted.
    source = row.source if row.source in _SOURCES else None
    if row.source == "manual":
        source = "override"
        if mode_valid:
            source = {
                "physical_context_relax": "automatic_relax",
                "gameday:auto": "game_schedule",
                "gameday:auto:pregame": "game_schedule",
                "gameday:auto:synthetic:pregame": "game_test",
                "guest": "guest",
            }.get(row.override_source, "override")
    result["state"] = {
        "house": house,
        "activity": activity,
        "source": None if house == "away" else source,
        "mode_override": flags.get(row.mode_flag) if mode_valid else None,
        "light_override": flags.get(row.light_flag) if row.light_freshness == "not_applicable" else None,
    }
    return result


async def read_history(day: date, now: datetime) -> dict:
    midnight = datetime.combine(day, time.min, tzinfo=TZ)
    start = midnight.astimezone(timezone.utc)
    end = (midnight + timedelta(days=1)).astimezone(timezone.utc)

    async with async_session() as session:
        async def read(query, clock, key, limit, project):
            rows = (await session.execute(
                query.where(clock >= start, clock < end, clock <= now)
                .order_by(clock.desc(), key.desc()).limit(limit + 1)
            )).all()
            truncated = len(rows) > limit
            if truncated:
                # A tie crossing the cap has no trustworthy winner. Exclude
                # the whole boundary instant, including any equal siblings.
                cutoff = rows[-1][0]
                rows = [row for row in rows if row[0] > cutoff]
            return {"items": [project(row) for row in rows], "truncated": truncated}

        scenes = await read(
            select(SceneActivation.timestamp, SceneActivation.scene_name, SceneActivation.source),
            SceneActivation.timestamp, SceneActivation.id, _SCENE_LIMIT, _scene,
        )
        checkpoints = await read(
            _checkpoint_query(), Record.evaluated_at, Record.id, _CHECKPOINT_LIMIT, _checkpoint,
        )
    return {"date": day.isoformat(), "scenes": scenes, "checkpoints": checkpoints}
