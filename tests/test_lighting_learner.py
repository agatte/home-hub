"""
Tests for LightingPreferenceLearner — EMA-based per-light preference learner.
"""
import json
from datetime import datetime, timedelta, timezone

import pytest

from backend.models import LightAdjustment
from backend.services.ml import lighting_learner
from backend.services.ml.lighting_learner import (
    EMA_ALPHA,
    LIGHT_ID_TO_ROOM,
    MIN_ADJUSTMENTS,
    MIN_ADJUSTMENTS_WEATHER,
    ROOM_LIGHT_IDS,
    WEATHER_ANY,
    InvalidConfirmedBrightness,
    LightingPreferenceLearner,
    LightingPreferenceCommitError,
)


@pytest.fixture
def learner(tmp_model_manager):
    """Fresh learner backed by an empty tmp ModelManager."""
    return LightingPreferenceLearner(tmp_model_manager)


@pytest.fixture
def v2_input(learner):
    path = learner._model_manager.data_dir / "lighting_prefs.json"
    path.write_text('{"schema_version":2,"effective":{},"explicit_brightness":{}}', encoding="utf-8")
    learner._load_existing()


# Counter so successive _make_adjustment calls produce timestamps far enough
# apart to NOT be collapsed by _collapse_drag_clusters (DRAG_CLUSTER_SECONDS=3).
# Tests that previously relied on N rows producing N samples assumed a 1:1
# row-to-sample mapping; the collapse helper breaks that for same-timestamp
# rows. Bumping by 1 minute per call preserves the original test intent.
_ADJ_TS_COUNTER = [0]


def test_plant_wash_belongs_to_living_room_learning_group():
    assert LIGHT_ID_TO_ROOM["6"] == "living_room"
    assert ROOM_LIGHT_IDS["living_room"] == ("1", "6")


def _make_adjustment(*, light_id="1", mode="working", hour=14,
                     bri_after=180, trigger="ws", **extra):
    """Build a LightAdjustment row with sane defaults.

    Each call increments a module counter to give the row a unique timestamp
    spaced 1 minute past the prior call's — keeps the collapse helper from
    fusing distinct test rows into one cluster.
    """
    _ADJ_TS_COUNTER[0] += 1
    return LightAdjustment(
        timestamp=datetime(2026, 4, 24, hour, 0, tzinfo=timezone.utc)
        + timedelta(minutes=_ADJ_TS_COUNTER[0]),
        light_id=light_id,
        mode_at_time=mode,
        bri_before=100,
        bri_after=bri_after,
        trigger=trigger,
        **extra,
    )


class TestInit:
    def test_no_persisted_file_yields_empty_prefs(self, learner):
        assert learner._preferences == {}

    def test_loads_persisted_prefs(self, tmp_path):
        from backend.services.ml.model_manager import ModelManager
        # Pre-write a lighting_prefs.json. New key shape includes weather:
        # mode:period:weather. Legacy two-segment keys still load but never
        # match a lookup (get_overlay always asks with a weather class).
        prefs = {"working:day:any": {"1": {"bri": 200}}}
        (tmp_path / "lighting_prefs.json").write_text(json.dumps(prefs))
        # Need a meta file so ModelManager.load_all picks it up.
        (tmp_path / "model_meta.json").write_text(json.dumps({
            "lighting_prefs": {"file": "lighting_prefs.json", "status": "active"},
        }))
        mm = ModelManager(data_dir=tmp_path)

        async def _load():
            await mm.load_all()
        import asyncio
        asyncio.run(_load())

        learner = LightingPreferenceLearner(mm)
        assert learner._preferences == prefs


class TestGetOverlay:
    def test_returns_none_for_unknown_combo(self, learner):
        assert learner.get_overlay("working", "day") is None

    def test_returns_dict_when_any_bucket_exists(self, learner):
        """The 'any' bucket is the cross-weather baseline — applied when no
        weather-specific bucket matches."""
        learner._preferences = {"working:day:any": {"1": {"bri": 180}}}
        assert learner.get_overlay("working", "day") == {"1": {"bri": 180}}

    def test_weather_specific_overrides_any(self, learner):
        """Weather-specific bucket overrides the 'any' bucket per-light."""
        learner._preferences = {
            "working:day:any":          {"1": {"bri": 180}, "2": {"bri": 150}},
            "working:day:thunderstorm": {"1": {"bri": 240}},
        }
        # L1: storm value wins. L2: falls through to "any" baseline.
        out = learner.get_overlay("working", "day", "thunderstorm")
        assert out == {"1": {"bri": 240}, "2": {"bri": 150}}

    def test_unmatched_weather_falls_back_to_any(self, learner):
        learner._preferences = {
            "working:day:any":   {"1": {"bri": 180}},
            "working:day":       {"1": {"bri": 99}},  # legacy key — ignored
        }
        assert learner.get_overlay("working", "day", "rain") == {"1": {"bri": 180}}


    def test_zone_specific_overrides_generic_only_when_zone_matches(self, learner):
        learner._preferences = {
            "watching:night:any": {"2": {"bri": 38}},
            "watching:night:any:desk": {"2": {"bri": 90}},
            "watching:night:rain:desk": {"2": {"bri": 120}},
        }

        assert learner.get_overlay("watching", "night") == {"2": {"bri": 38}}
        assert learner.get_overlay(
            "watching", "night", zone="desk",
        ) == {"2": {"bri": 90}}
        assert learner.get_overlay(
            "watching", "night", "rain", zone="desk",
        ) == {"2": {"bri": 120}}


class TestHasWeatherPref:
    def test_empty_when_no_weather_bucket(self, learner):
        learner._preferences = {"working:day:any": {"1": {"bri": 180}}}
        assert learner.has_weather_pref("working", "day", "rain") == set()

    def test_excludes_any_bucket_intentionally(self, learner):
        """has_weather_pref drives the Layer-5 heuristic fade-out — only a
        WEATHER-SPECIFIC learned value should suppress the heuristic. The
        'any' baseline isn't weather knowledge."""
        learner._preferences = {"working:day:any": {"1": {"bri": 180}}}
        assert learner.has_weather_pref("working", "day", WEATHER_ANY) == set()

    def test_returns_light_ids_with_bri_in_specific_bucket(self, learner):
        learner._preferences = {
            "working:day:thunderstorm": {
                "1": {"bri": 240},
                "2": {"hue": 8000},  # no bri — excluded
            }
        }
        assert learner.has_weather_pref("working", "day", "thunderstorm") == {"1"}


@pytest.mark.asyncio
class TestWriteLearnedPref:
    async def test_persists_and_is_readable(self, learner):
        await learner.write_learned_pref(
            light_id="2", mode="working", time_period="day",
            weather_class="thunderstorm", bri=210,
        )
        out = learner.get_overlay("working", "day", "thunderstorm")
        assert out == {"2": {"bri": 210}}
        # And the model_manager has the saved model in its registry.
        assert learner._model_manager.get_model("lighting_prefs") is not None


@pytest.mark.asyncio
class TestExplicitPreferenceLifetime:
    @pytest.fixture(autouse=True)
    def later_snapshot(self, learner):
        # Simulate rollback FROM a separately activated release. Bridge itself
        # must never create this format from legacy data.
        path = learner._model_manager.data_dir / "lighting_prefs.json"
        path.write_text(json.dumps({"schema_version": 2, "effective": {},
                                    "explicit_brightness": {}}))
        learner._load_existing()

    async def test_accepted_brightness_survives_recalc_and_reload(
        self, learner, ml_db, tmp_model_manager,
    ):
        from backend.services.ml.model_manager import ModelManager

        await learner.write_learned_pref("2", "working", "day", "rain", 180)
        async with ml_db() as session:
            for _ in range(MIN_ADJUSTMENTS):
                session.add(_make_adjustment(
                    light_id="2", bri_after=80, weather_class="rain",
                    ct_after=370,
                ))
                session.add(_make_adjustment(light_id="1", bri_after=90))
            await session.commit()
        await learner.recalculate()
        assert learner.get_overlay("working", "day", "rain") == {
            "1": {"bri": 90}, "2": {"bri": 180, "ct": 370},
        }
        assert learner.get_overlay("working", "day", "any")["2"]["bri"] == 80
        reopened = ModelManager(data_dir=tmp_model_manager.data_dir)
        await reopened.load_all()
        restored = LightingPreferenceLearner(reopened)
        assert restored.get_overlay("working", "day", "rain") == (
            learner.get_overlay("working", "day", "rain")
        )
        await restored.recalculate()
        assert restored.get_overlay("working", "day", "rain")["2"]["bri"] == 180
        await restored.write_learned_pref("2", "working", "day", "rain", 110)
        await restored.recalculate()
        assert restored.get_overlay("working", "day", "rain")["2"]["bri"] == 110

    async def test_unrelated_history_cannot_erase_explicit(self, learner, ml_db):
        await learner.write_learned_pref("2", "working", "day", "rain", 180)
        async with ml_db() as session:
            for _ in range(MIN_ADJUSTMENTS):
                session.add(_make_adjustment(light_id="1", bri_after=90))
            await session.commit()
        await learner.recalculate()
        assert learner.get_overlay("working", "day", "rain")["2"] == {"bri": 180}
        learner._model_manager.delete_model("lighting_prefs")
        learner.clear_preferences()
        await learner.recalculate()
        assert learner.get_overlay("working", "day", "rain") == {"1": {"bri": 90}}
        assert learner._explicit_brightness == {}

    async def test_legacy_map_has_no_explicit_authority(self, learner, ml_db):
        learner._model_manager.save_model(
            "lighting_prefs", {"working:day:rain": {"2": {"bri": 180}}},
        )
        learner._load_existing()
        assert learner._explicit_brightness == {}
        async with ml_db() as session:
            for _ in range(MIN_ADJUSTMENTS):
                session.add(_make_adjustment(
                    light_id="2", bri_after=80, weather_class="rain",
                ))
            await session.commit()
        await learner.recalculate()
        assert learner.get_overlay("working", "day", "rain")["2"]["bri"] == 80

    async def test_failed_save_does_not_publish_learner_memory(
        self, learner, monkeypatch,
    ):
        await learner.write_learned_pref("2", "working", "day", "rain", 180)

        def fail(*args, **kwargs):
            raise OSError("synthetic save failure")

        monkeypatch.setattr("backend.services.ml.lighting_learner.os.replace", fail)
        with pytest.raises(OSError):
            await learner.write_learned_pref("2", "working", "day", "rain", 110)
        assert learner.get_overlay("working", "day", "rain")["2"]["bri"] == 180
        assert learner._explicit_brightness["working:day:rain"]["2"] == 180

    async def test_inconsistent_snapshot_abstains_and_blocks_writes(self, learner):
        learner._model_manager.save_model("lighting_prefs", {
            "schema_version": 2,
            "effective": {"working:day:rain": {"2": {"bri": 80}}},
            "explicit_brightness": {"working:day:rain": {"2": 180}},
        })
        learner._load_existing()
        assert learner._snapshot_invalid
        assert learner.get_overlay("working", "day", "rain") is None
        with pytest.raises(LightingPreferenceCommitError):
            await learner.write_learned_pref("2", "working", "day", "rain", 110)


@pytest.mark.asyncio
class TestBridgePersistence:
    @pytest.mark.parametrize("activation", [False, True])
    async def test_legacy_load_recalculate_and_reset_keep_format(self, learner, ml_db, monkeypatch, activation):
        monkeypatch.setattr(lighting_learner, "CREATE_CONFIRMED_BRIGHTNESS_SNAPSHOTS", activation)
        path = learner._model_manager.data_dir / "lighting_prefs.json"
        original = b'{"working:day:rain": {"3": {"bri": 170}, "4": {"bri": 170}}}\n'
        path.write_bytes(original)
        learner._load_existing()
        assert path.read_bytes() == original
        assert learner.get_status()["snapshot_format"] == "legacy"
        assert "explicit_brightness" not in learner.get_preference_report()
        async with ml_db() as session:
            for _ in range(MIN_ADJUSTMENTS):
                session.add(_make_adjustment(light_id="3", bri_after=80, weather_class="rain"))
            await session.commit()
        await learner.recalculate()
        assert "schema_version" not in json.loads(path.read_text())
        assert learner.get_overlay("working", "day", "rain")["3"]["bri"] == 80
        learner.clear_preferences()
        assert json.loads(path.read_bytes()) == {}
        assert learner.get_status()["snapshot_format"] == "legacy"

    async def test_activation_preserves_unattributed_values_from_prebridge_writer(self, learner, monkeypatch):
        from backend.services.ml.model_manager import ModelManager

        await learner.write_learned_pref("2", "working", "day", "rain", 170)
        manager = learner._model_manager
        old_manager = ModelManager(data_dir=manager.data_dir)
        # The pre-bridge writer used this plain ModelManager save path.
        legacy = {
            "working:day:any": {"2": {"bri": 0, "hue": 65535, "sat": 254, "ct": 500}},
            "working:day:rain": {"2": {"bri": 110, "ct": 370}, "1": {"bri": 88}},
        }
        old_manager.save_model("lighting_prefs", legacy)
        path = manager.data_dir / "lighting_prefs.json"
        original = path.read_bytes()

        restored = LightingPreferenceLearner(manager)  # The shared manager's cache is stale.
        assert restored.get_overlay("working", "day", "clear") == legacy["working:day:any"]
        assert restored.get_overlay("working", "day", "rain") == legacy["working:day:rain"]
        assert restored._explicit_brightness == {}
        assert path.read_bytes() == original
        monkeypatch.setattr(lighting_learner, "CREATE_CONFIRMED_BRIGHTNESS_SNAPSHOTS", True)
        await restored.write_learned_pref("2", "working", "day", "rain", 120)
        assert json.loads(path.read_bytes()) == {
            "schema_version": 2,
            "effective": {**legacy, "working:day:rain": {"2": {"bri": 120, "ct": 370}, "1": {"bri": 88}}},
            "explicit_brightness": {"working:day:rain": {"2": 120}},
        }
        assert LightingPreferenceLearner(old_manager).get_preference_report() == restored.get_preference_report()

    @pytest.mark.parametrize("metadata", [{}, {"lighting_prefs": {"file": "missing.json"}}])
    async def test_later_snapshot_ignores_stale_metadata_and_cache(self, tmp_path, metadata):
        from backend.services.ml.model_manager import ModelManager
        payload = {"schema_version": 2, "effective": {"working:day:rain": {"2": {"bri": 180}}},
                   "explicit_brightness": {"working:day:rain": {"2": 180}}}
        (tmp_path / "lighting_prefs.json").write_text(json.dumps(payload))
        (tmp_path / "model_meta.json").write_text(json.dumps(metadata))
        manager = ModelManager(data_dir=tmp_path)
        await manager.load_all()
        manager._models["lighting_prefs"] = {"stale": {}}
        restored = LightingPreferenceLearner(manager)
        assert restored.get_overlay("working", "day", "rain")["2"]["bri"] == 180
        await restored.write_learned_pref("2", "working", "day", "rain", 120)
        restarted = LightingPreferenceLearner(ModelManager(data_dir=tmp_path))
        assert restarted._explicit_brightness["working:day:rain"]["2"] == 120
        restarted.clear_preferences()
        again = LightingPreferenceLearner(ModelManager(data_dir=tmp_path))
        assert again._preferences == again._explicit_brightness == {}
        assert json.loads((tmp_path / "lighting_prefs.json").read_text())["schema_version"] == 2

    @pytest.mark.parametrize("stage,outcome,new_value", [
        ("fsync", "not_committed", 170), ("before_replace", "not_committed", 170),
        ("after_replace", "committed", 110), ("ambiguous", "unknown", None),
    ])
    async def test_commit_faults_reconcile_disk_memory_restart(
        self, learner, monkeypatch, stage, outcome, new_value,
    ):
        from backend.services.ml import lighting_learner as module
        from backend.services.ml.model_manager import ModelManager
        path = learner._model_manager.data_dir / "lighting_prefs.json"
        legacy_bytes = b'{"working:day:rain": {"3": {"bri": 170}, "4": {"bri": 170}}}\n'
        path.write_bytes(legacy_bytes)
        learner._load_existing()
        monkeypatch.setattr(module, "CREATE_CONFIRMED_BRIGHTNESS_SNAPSHOTS", True)
        original = module.os.replace
        sync = module.os.fsync
        def replace(source, target):
            if target.name != "lighting_prefs.json":
                return original(source, target)
            if stage == "after_replace":
                original(source, target)
            elif stage == "ambiguous":
                target.write_text("unreadable")
            raise OSError("synthetic replace failure")
        sync_calls = 0
        def fail_sync(fd):
            nonlocal sync_calls
            sync_calls += 1
            # Register metadata successfully, then fail flushing snapshot bytes.
            if sync_calls == (2 if module.os.name == "nt" else 3):
                raise OSError("synthetic fsync failure")
            return sync(fd)
        if stage == "fsync":
            monkeypatch.setattr(module.os, "fsync", fail_sync)
        else:
            monkeypatch.setattr(module.os, "replace", replace)
        with pytest.raises(module.LightingPreferenceCommitError) as error:
            await learner.write_learned_prefs({"3": 110, "4": 110}, "working", "day", "rain")
        assert error.value.outcome == outcome
        monkeypatch.setattr(module.os, "replace", original)
        monkeypatch.setattr(module.os, "fsync", sync)
        restored = LightingPreferenceLearner(ModelManager(data_dir=learner._model_manager.data_dir))
        if new_value is None:
            assert restored._snapshot_invalid and learner._snapshot_invalid
            assert learner.get_overlay("working", "day", "rain") is None
            assert learner._model_manager.get_model("lighting_prefs") is None
            assert learner.get_status()["snapshot_format"] == "unknown"
            assert "explicit_brightness" not in learner.get_preference_report()
        else:
            versioned = outcome == "committed"
            if not versioned:
                assert path.read_bytes() == legacy_bytes
            expected_format = "version_2" if versioned else "legacy"
            expected_explicit = {"working:day:rain": {"3": 110, "4": 110}} if versioned else {}
            for instance in (learner, restored):
                assert instance.get_status()["snapshot_format"] == expected_format
                assert instance._explicit_brightness == expected_explicit
                overlay = instance.get_overlay("working", "day", "rain")
                assert overlay["3"]["bri"] == overlay["4"]["bri"] == new_value

    @pytest.mark.parametrize("targets", [{"3": 170}, {"4": 170}, {"3": 170, "4": 0}, {"3": 170, "4": 120}])
    async def test_invalid_batch_never_partially_saves(self, learner, targets):
        with pytest.raises(LightingPreferenceCommitError) as error:
            await learner.write_learned_prefs(targets, "working", "day", "rain")
        assert error.value.outcome == "not_committed"
        assert learner._preferences == {}
        assert not (learner._model_manager.data_dir / "lighting_prefs.json").exists()

    async def test_nonfunctional_kitchen_mode_still_accepts_a_single_fixture(self, learner):
        await learner.write_learned_pref("3", "relax", "day", "rain", 170)
        assert learner.get_overlay("relax", "day", "rain") == {"3": {"bri": 170}}

    async def test_reset_fences_queried_recalc_and_acceptances(self, learner, ml_db, monkeypatch):
        import asyncio
        from contextlib import asynccontextmanager
        from backend.services.ml import lighting_learner as module
        entered, release = asyncio.Event(), asyncio.Event()
        @asynccontextmanager
        async def paused_session():
            async with ml_db() as session:
                yield session
            entered.set()
            await release.wait()
        async with ml_db() as session:
            for _ in range(MIN_ADJUSTMENTS):
                session.add(_make_adjustment(bri_after=90))
            await session.commit()
        monkeypatch.setattr(module, "async_session", paused_session)
        revision = learner.reset_revision
        task = asyncio.create_task(learner.recalculate())
        await entered.wait()
        learner.begin_reset()
        with pytest.raises(module.LightingPreferenceCommitError):
            await learner.write_learned_prefs({"2": 110}, "working", "day", "rain")
        learner.finish_reset(learner.reset_revision)
        with pytest.raises(module.LightingPreferenceCommitError):
            await learner.write_learned_prefs({"2": 110}, "working", "day", "rain",
                                              expected_reset_revision=revision)
        release.set()
        await task
        assert learner._preferences == {}
        assert json.loads((learner._model_manager.data_dir / "lighting_prefs.json").read_text()) == {}
        await learner.write_learned_prefs({"2": 120}, "working", "day", "rain",
                                          expected_reset_revision=learner.reset_revision)
        assert learner.get_overlay("working", "day", "rain") == {"2": {"bri": 120}}

    @pytest.mark.parametrize("database_fails", [False, True])
    @pytest.mark.usefixtures("v2_input")
    async def test_reset_route_fences_before_deletion_and_database_await(
        self, learner, monkeypatch, database_fails,
    ):
        from contextlib import asynccontextmanager
        from types import SimpleNamespace
        from fastapi import HTTPException
        from backend.api.routes import learning
        from backend import database
        await learner.write_learned_pref("2", "working", "day", "rain", 170)
        manager = learner._model_manager
        manager.save_model("disposable_test_model", {})
        path = manager.data_dir / "lighting_prefs.json"
        deleted = []
        original = manager.delete_model
        def delete(name):
            assert learner._reset_in_progress and json.loads(path.read_text()) == {
                "schema_version": 2, "effective": {}, "explicit_brightness": {},
            }
            assert name != "lighting_prefs"
            deleted.append(name)
            original(name)
        monkeypatch.setattr(manager, "delete_model", delete)
        class Session:
            async def execute(self, statement):
                assert learner._reset_in_progress and learner._preferences == {}
            async def commit(self):
                if database_fails:
                    raise OSError("synthetic database failure")
        @asynccontextmanager
        async def session():
            yield Session()
        monkeypatch.setattr(database, "async_session", session)
        request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(
            model_manager=manager, lighting_learner=learner,
        )))
        if database_fails:
            with pytest.raises(HTTPException):
                await learning.reset_ml(request)
            assert learner._reset_in_progress
        else:
            await learning.reset_ml(request)
            assert not learner._reset_in_progress
        assert deleted == ["disposable_test_model"]
        assert path.exists() and learner._preferences == {}

    async def test_overlapping_reset_rejected_and_failed_reset_can_retry(self, learner):
        from backend.services.ml.lighting_learner import LightingResetInProgress

        first = learner.begin_reset()
        with pytest.raises(LightingResetInProgress):
            learner.begin_reset()
        assert learner.reset_revision == first
        learner.finish_reset(first, succeeded=False)
        with pytest.raises(LightingPreferenceCommitError) as error:
            await learner.write_learned_pref("2", "working", "day", "rain", 120)
        assert error.value.outcome == "not_committed"
        second = learner.begin_reset()
        learner.finish_reset(first)
        assert learner.reset_in_progress
        learner.finish_reset(second)
        await learner.write_learned_pref("2", "working", "day", "rain", 120)

    async def test_reset_route_rejects_newer_request_while_first_paused(self, learner, monkeypatch):
        import asyncio
        from contextlib import asynccontextmanager
        from types import SimpleNamespace
        from fastapi import HTTPException
        from backend.api.routes import learning
        from backend import database

        entered, release = asyncio.Event(), asyncio.Event()
        calls = []

        class Session:
            async def execute(self, statement):
                calls.append("delete")
                entered.set()
                await release.wait()

            async def commit(self):
                calls.append("commit")

        @asynccontextmanager
        async def session():
            yield Session()

        monkeypatch.setattr(database, "async_session", session)
        request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(
            model_manager=learner._model_manager, lighting_learner=learner,
        )))
        first = asyncio.create_task(learning.reset_ml(request))
        try:
            await asyncio.wait_for(entered.wait(), timeout=5)
            with pytest.raises(HTTPException) as error:
                await learning.reset_ml(request)
            assert error.value.status_code == 409
            assert calls == ["delete"]
            with pytest.raises(LightingPreferenceCommitError):
                await learner.write_learned_pref("2", "working", "day", "rain", 120)
            assert learner.reset_in_progress and learner._preferences == {}
        finally:
            release.set()
            await first
        assert calls == ["delete", "delete", "commit"]
        assert not learner.reset_in_progress
        await learner.write_learned_pref("2", "working", "day", "rain", 120)

    @pytest.mark.parametrize("contents", [
        None, {"schema_version": 3}, {"broken": 1},
        {"working:day:any": {"2": {"bri": 110}}, "working:day:rain": {"2": {}}},
        {"schema_version": 2, "effective": {"working:day:rain": {"2": {}}},
         "explicit_brightness": {}},
        {"working:day:rain": {"2": {"on": True}}},
        {"schema_version": 2, "effective": {}, "explicit_brightness": {}, "future": {}},
        {"schema_version": 2, "effective": {"working:day:rain": {"3": {"bri": 80}}},
         "explicit_brightness": {"working:day:rain": {"3": 80}}},
    ])
    async def test_unsupported_or_inconsistent_snapshots_abstain(self, learner, contents, ml_db):
        path = learner._model_manager.data_dir / "lighting_prefs.json"
        original = (json.dumps(contents, indent=4) + "\n").encode()
        path.write_bytes(original)
        learner._load_existing()
        assert learner._snapshot_invalid and learner._preferences == {}
        await learner.recalculate()
        with pytest.raises(LightingPreferenceCommitError) as error:
            await learner.write_learned_pref("2", "working", "day", "rain", 120)
        assert error.value.outcome == "not_committed"
        with pytest.raises(LightingPreferenceCommitError):
            learner.clear_preferences()
        assert path.read_bytes() == original
        assert not path.with_name("model_meta.json").exists()

    @pytest.mark.parametrize("values", [
        {"bri": 1, "on": True}, {"bri": True}, {"bri": 255}, {"bri": -1},
        {"bri": 1.0}, {"hue": 65536}, {"sat": 255}, {"ct": 152}, {"ct": "370"},
    ])
    async def test_later_effective_fields_must_match_learner_contract(self, learner, values):
        path = learner._model_manager.data_dir / "lighting_prefs.json"
        slot = "working:day:rain"
        original = json.dumps({
            "schema_version": 2, "effective": {slot: {"2": values}}, "explicit_brightness": {},
        }, indent=4).encode()
        path.write_bytes(original)
        learner._load_existing()
        assert learner.get_status()["persistence_blocked"]
        assert learner.get_overlay("working", "day", "rain") is None
        with pytest.raises(LightingPreferenceCommitError) as error:
            await learner.write_learned_pref("2", "working", "day", "rain", 120)
        assert error.value.outcome == "not_committed"
        assert path.read_bytes() == original


@pytest.mark.parametrize("context", [
    ("working:day", "night", "rain", None), (" working", "day", "rain", None),
    ("working", "morning", "rain", None), ("working", "day", "rain:desk", None),
    ("working", "day", "rain", ""), ("working", "day", "rain", "desk\n"),
    ("working", "day", "rain", False), ("working", "day", None, "desk"),
])
async def test_exact_context_rejects_invalid_components_without_writes(learner, context):
    with pytest.raises(LightingPreferenceCommitError, match="Invalid brightness context") as accept:
        await learner.write_learned_prefs({"2": 120}, *context)
    with pytest.raises(InvalidConfirmedBrightness, match="Invalid brightness context"):
        learner.change_confirmed_brightness({"2": 120}, *context, expected_revision="0" * 32)
    assert accept.value.outcome == "not_committed"
    assert not (learner._model_manager.data_dir / "lighting_prefs.json").exists()
    assert not (learner._model_manager.data_dir / "model_meta.json").exists()


@pytest.mark.parametrize("slot,targets", [
    ("working:now:rain", {"2": 120}),
    ("working:day:unknown", {"2": 120}),
    ("working:day:rain:", {"2": 120}),
    ("working:day:rain:bad:slot", {"2": 120}),
    ("Working:day:rain", {"2": 120}),
    ("working:day:rain", {}),
])
async def test_malformed_explicit_slot_is_byte_preserving(learner, ml_db, slot, targets):
    path = learner._model_manager.data_dir / "lighting_prefs.json"
    data = {
        "schema_version": 2,
        "effective": {slot: {"2": {"bri": 120}}},
        "explicit_brightness": {slot: targets},
    }
    original = (json.dumps(data, indent=2) + "\n").encode()
    path.write_bytes(original)
    learner._load_existing()
    assert learner.get_preference_report()["persistence_blocked"]
    assert learner.get_overlay("working", "day", "rain") is None
    await learner.recalculate()
    with pytest.raises(LightingPreferenceCommitError):
        await learner.write_learned_pref("2", "working", "day", "rain", 110)
    with pytest.raises(LightingPreferenceCommitError):
        learner.clear_preferences()
    assert path.read_bytes() == original
    assert not path.with_name("model_meta.json").exists()


async def test_forget_preserves_exact_color_and_whole_entry_precedence(learner, ml_db, monkeypatch):
    manager = learner._model_manager
    generic = "working:day:any"
    exact = "working:day:rain:bedroom_desk"
    manager.save_model("lighting_prefs", {
        generic: {"2": {"bri": 100}, "5": {"bri": 90}},
        exact: {"2": {"bri": 110, "ct": 370}},
    })
    learner._load_existing()
    path = manager.data_dir / "lighting_prefs.json"
    original = path.read_bytes()
    with pytest.raises(LightingPreferenceCommitError, match="absent"):
        learner.change_confirmed_brightness({"2": 110}, "working", "day", "rain", "bedroom_desk",
                                            expected_revision=learner._confirmation_revision)
    assert path.read_bytes() == original
    assert learner.get_status()["snapshot_format"] == "legacy"

    monkeypatch.setattr(lighting_learner, "CREATE_CONFIRMED_BRIGHTNESS_SNAPSHOTS", True)
    await learner.write_learned_prefs({"2": 170, "5": 165}, "working", "day", "rain", "bedroom_desk")
    await learner.write_learned_pref("1", "working", "late_night", "golden_hour", 120)
    await learner.write_learned_pref("2", "working", "day", "rain", 190, "bedroom_desk")
    path_before_stale = path.read_bytes()
    meta_before_stale = path.with_name("model_meta.json").read_bytes()
    with pytest.raises(LightingPreferenceCommitError, match="changed"):
        learner.change_confirmed_brightness({"2": 170}, "working", "day", "rain", "bedroom_desk",
                                            expected_revision=learner._confirmation_revision)
    assert path.read_bytes() == path_before_stale
    assert path.with_name("model_meta.json").read_bytes() == meta_before_stale

    learner.change_confirmed_brightness({"2": 190}, "working", "day", "rain", "bedroom_desk",
                                        expected_revision=learner._confirmation_revision, replacement=203)
    assert learner.get_preference_report()["explicit_brightness"][exact] == {"2": 203, "5": 165}
    assert learner.get_overlay("working", "day", "rain", "bedroom_desk")["2"] == {"bri": 203, "ct": 370}
    assert learner.get_overlay("working", "day", "rain")["2"] == {"bri": 100}
    learner.change_confirmed_brightness({"2": 203}, "working", "day", "rain", "bedroom_desk",
                                        expected_revision=learner._confirmation_revision)
    restored = LightingPreferenceLearner(manager)
    assert restored.get_overlay("working", "day", "rain", "bedroom_desk") == {
        "2": {"ct": 370}, "5": {"bri": 165},
    }
    assert restored.get_overlay("working", "day", "rain") == {
        "2": {"bri": 100}, "5": {"bri": 90},
    }
    assert restored.get_preference_report()["explicit_brightness"] == {
        exact: {"5": 165}, "working:late_night:golden_hour": {"1": 120},
    }
    async with ml_db() as session:
        for _ in range(MIN_ADJUSTMENTS):
            session.add(_make_adjustment(light_id="2", bri_after=80, ct_after=370,
                                         weather_class="rain", zone_at_time="bedroom_desk"))
        await session.commit()
    await restored.recalculate()
    assert restored.get_overlay("working", "day", "rain", "bedroom_desk")["2"] == {"bri": 80, "ct": 370}
    assert "2" not in restored.get_preference_report()["explicit_brightness"][exact]


@pytest.mark.usefixtures("v2_input")
async def test_forget_kitchen_pair_and_reset_fence(learner):
    targets = {"3": 140, "4": 140}
    path = learner._model_manager.data_dir / "lighting_prefs.json"
    await learner.write_learned_prefs(targets, "working", "day", "rain")
    await learner.write_learned_pref("3", "relax", "day", "rain", 120)
    snapshot, meta = path.read_bytes(), path.with_name("model_meta.json").read_bytes()
    confirmation_revision = learner._confirmation_revision
    for expected in ({"3": 140}, {"3": 140, "4": 130}, {"3": 130, "4": 130},
                     {"3": 140, "4": 140, "2": 110}):
        with pytest.raises((InvalidConfirmedBrightness, LightingPreferenceCommitError)):
            learner.change_confirmed_brightness(expected, "working", "day", "rain",
                                                expected_revision=confirmation_revision)
        assert path.read_bytes() == snapshot and path.with_name("model_meta.json").read_bytes() == meta

    learner.change_confirmed_brightness(targets, "working", "day", "rain",
                                        expected_revision=confirmation_revision)
    assert json.loads(path.read_bytes()) == {
        "schema_version": 2,
        "effective": {"relax:day:rain": {"3": {"bri": 120}}},
        "explicit_brightness": {"relax:day:rain": {"3": 120}},
    }
    revision = learner.begin_reset()
    with pytest.raises(LightingPreferenceCommitError, match="stale or blocked"):
        learner.change_confirmed_brightness({"3": 120}, "relax", "day", "rain",
                                            expected_revision=learner._confirmation_revision)
    learner.finish_reset(revision)
    await learner.write_learned_prefs(targets, "working", "day", "rain")
    snapshot = path.read_bytes()
    with pytest.raises(LightingPreferenceCommitError, match="stale or blocked"):
        learner.change_confirmed_brightness(targets, "working", "day", "rain",
                                            expected_revision=confirmation_revision)
    assert path.read_bytes() == snapshot


@pytest.mark.parametrize("replaced", [False, True])
@pytest.mark.usefixtures("v2_input")
async def test_forget_is_atomic_when_replacing_snapshot_fails(learner, monkeypatch, replaced):
    from backend.services.ml import lighting_learner as module

    targets = {"3": 140, "4": 140}
    slot = "working:day:rain"
    path = learner._model_manager.data_dir / "lighting_prefs.json"
    await learner.write_learned_prefs(targets, "working", "day", "rain")
    before = path.read_bytes()
    replace = module.os.replace

    def fail(source, target):
        if target == path:
            if replaced:
                replace(source, target)
            raise OSError("synthetic replace failure during forget")
        replace(source, target)

    monkeypatch.setattr(module.os, "replace", fail)
    with pytest.raises(LightingPreferenceCommitError) as error:
        learner.change_confirmed_brightness(targets, "working", "day", "rain",
                                            expected_revision=learner._confirmation_revision)
    assert error.value.outcome == ("committed" if replaced else "not_committed")
    report = learner.get_preference_report()
    assert report["snapshot_format"] == "version_2"
    assert report["explicit_brightness"] == ({} if replaced else {slot: targets})
    assert report["preferences"] == ({} if replaced else json.loads(before)["effective"])
    assert (path.read_bytes() == before) is not replaced
    assert learner.get_preference_report() == LightingPreferenceLearner(learner._model_manager).get_preference_report()


class TestGetStatus:
    def test_shape(self, learner):
        learner._preferences = {
            "working:day:any":  {"1": {"bri": 180}, "2": {"bri": 150}},
            "relax:night:any":  {"1": {"bri": 50}},
        }
        status = learner.get_status()
        assert status["learned_slots"] == 2  # mode:period:weather keys
        assert status["learned_combos"] == 3  # per-light entries: 2 + 1
        assert status["lights_with_preferences"] == 2  # unique ids: 1, 2
        assert status["min_adjustments"] == MIN_ADJUSTMENTS
        assert status["ema_alpha"] == EMA_ALPHA


@pytest.mark.asyncio
class TestRecalculate:
    async def test_no_data_no_overlay(self, learner, ml_db):
        await learner.recalculate()
        assert learner._preferences == {}

    async def test_filters_non_user_triggers(self, learner, ml_db):
        async with ml_db() as session:
            for _ in range(MIN_ADJUSTMENTS + 2):
                # automation trigger should be excluded.
                session.add(_make_adjustment(
                    light_id="1", trigger="automation", bri_after=200,
                ))
            await session.commit()

        await learner.recalculate()
        assert learner._preferences == {}

    async def test_min_adjustments_threshold(self, learner, ml_db):
        async with ml_db() as session:
            # Only 4 user-triggered adjustments — below MIN_ADJUSTMENTS=5.
            for _ in range(MIN_ADJUSTMENTS - 1):
                session.add(_make_adjustment(bri_after=180))
            await session.commit()

        await learner.recalculate()
        assert learner._preferences == {}

    async def test_sufficient_data_writes_ema(self, learner, ml_db):
        async with ml_db() as session:
            for i in range(MIN_ADJUSTMENTS + 2):
                # Vary brightness slightly so EMA produces a stable value.
                session.add(_make_adjustment(bri_after=180 + i))
            await session.commit()

        await learner.recalculate()
        # Expect one combo learned for working:day:any light_id="1".
        assert "working:day:any" in learner._preferences
        assert "1" in learner._preferences["working:day:any"]
        learned = learner._preferences["working:day:any"]["1"]
        assert "bri" in learned
        # EMA over [180..186] should land in that range.
        assert 180 <= learned["bri"] <= 186

    async def test_weather_specific_bucket_lower_threshold(self, learner, ml_db):
        """Three weather-tagged rows cross MIN_ADJUSTMENTS_WEATHER (=3) — the
        weather-specific bucket appears even though the same data is below
        MIN_ADJUSTMENTS (=5) for the 'any' baseline."""
        async with ml_db() as session:
            for i in range(MIN_ADJUSTMENTS_WEATHER):
                session.add(_make_adjustment(
                    bri_after=210 + i,
                    weather_class="thunderstorm",
                ))
            await session.commit()

        await learner.recalculate()
        assert "working:day:thunderstorm" in learner._preferences
        assert "1" in learner._preferences["working:day:thunderstorm"]
        # The "any" baseline shouldn't appear — 3 samples < MIN_ADJUSTMENTS.
        assert "working:day:any" not in learner._preferences

    async def test_zone_specific_bucket_after_recalc(self, learner, ml_db):
        async with ml_db() as session:
            for _ in range(MIN_ADJUSTMENTS):
                session.add(_make_adjustment(
                    mode="watching", hour=2, bri_after=35,
                ))
            for i in range(MIN_ADJUSTMENTS):
                session.add(_make_adjustment(
                    mode="watching", hour=2, bri_after=85 + i,
                    zone_at_time="desk", posture_at_time="upright",
                ))
            await session.commit()

        await learner.recalculate()

        generic = learner.get_overlay("watching", "night")
        desk = learner.get_overlay("watching", "night", zone="desk")
        assert generic["1"]["bri"] < desk["1"]["bri"]
        assert "watching:night:any:desk" in learner._preferences


    async def test_weather_specific_overrides_any_after_recalc(
        self, learner, ml_db,
    ):
        """End-to-end: enough rows to populate BOTH any and storm buckets.
        The storm bucket's EMA differs from any's, and the storm value wins
        when get_overlay is asked with weather='thunderstorm'."""
        async with ml_db() as session:
            # 5 clear-weather rows around bri=120 — populates "any".
            for i in range(MIN_ADJUSTMENTS):
                session.add(_make_adjustment(
                    bri_after=120 + i,
                    weather_class="clear",
                ))
            # 3 storm rows around bri=210 — populates storm-specific.
            for i in range(MIN_ADJUSTMENTS_WEATHER):
                session.add(_make_adjustment(
                    bri_after=210 + i,
                    weather_class="thunderstorm",
                ))
            await session.commit()

        await learner.recalculate()
        any_bri = learner._preferences["working:day:any"]["1"]["bri"]
        storm_bri = learner._preferences[
            "working:day:thunderstorm"
        ]["1"]["bri"]
        # Storm bucket only sees storm data — its EMA stays high. Any bucket
        # mixes both, so it's somewhere in between. The directional invariant
        # is what matters: storm > any.
        assert storm_bri > 200  # only storm data
        assert storm_bri > any_bri  # weather-specific bucket reflects storm
        out = learner.get_overlay("working", "day", "thunderstorm")
        assert out["1"]["bri"] == storm_bri


@pytest.mark.asyncio
class TestRecalculateKitchenPair:
    async def test_pair_modes_pool_l3_only(self, learner, ml_db):
        # Only L3 has adjustments in working/day. After recalc, L4 should
        # carry the same EMA via kitchen-pair pooling.
        async with ml_db() as session:
            for i in range(MIN_ADJUSTMENTS + 2):
                session.add(_make_adjustment(
                    light_id="3", mode="working", bri_after=180 + i,
                ))
            await session.commit()

        await learner.recalculate()

        slot = learner._preferences.get("working:day:any", {})
        assert "3" in slot
        assert "4" in slot
        assert slot["3"] == slot["4"]

    async def test_pair_modes_pool_split_history(self, learner, ml_db):
        # L3 and L4 each have 3 adjustments — below MIN_ADJUSTMENTS alone,
        # but pooled they cross the threshold and both light IDs learn.
        async with ml_db() as session:
            for _ in range(3):
                session.add(_make_adjustment(
                    light_id="3", mode="gaming", bri_after=150,
                ))
            for _ in range(3):
                session.add(_make_adjustment(
                    light_id="4", mode="gaming", bri_after=150,
                ))
            await session.commit()

        await learner.recalculate()

        slot = learner._preferences.get("gaming:day:any", {})
        assert "3" in slot
        assert "4" in slot
        assert slot["3"] == slot["4"]

    async def test_relax_does_not_pool(self, learner, ml_db):
        # In relax (not pair-enforced), divergent L3 vs L4 EMAs are allowed.
        async with ml_db() as session:
            for i in range(MIN_ADJUSTMENTS + 2):
                session.add(_make_adjustment(
                    light_id="3", mode="relax", bri_after=80 + i,
                ))
            for i in range(MIN_ADJUSTMENTS + 2):
                session.add(_make_adjustment(
                    light_id="4", mode="relax", bri_after=140 + i,
                ))
            await session.commit()

        await learner.recalculate()

        slot = learner._preferences.get("relax:day:any", {})
        assert "3" in slot
        assert "4" in slot
        assert slot["3"]["bri"] != slot["4"]["bri"]


@pytest.mark.asyncio
class TestScanForSuggestions:
    @staticmethod
    def _recent_adjustment(**kwargs):
        """Build a LightAdjustment with a timestamp inside the scanner's
        14-day window AND deterministically in the "day" period.

        Indianapolis local 14:00 (~18:00 UTC during DST, ~19:00 during
        standard time) is solidly inside the day window regardless of
        DST. Using "now - 1 day, hour-pinned" instead of just "now -
        1 day" prevents the test from flipping period (and therefore
        the dedup bucket key) based on what time of day the suite runs.

        Each call increments a module counter to space rows 1 minute
        apart — keeps the drag-cluster collapse helper from fusing
        same-timestamp rows into a single observation.
        """
        _ADJ_TS_COUNTER[0] += 1
        days_ago = kwargs.pop("days_ago", 1)
        now = datetime.now(timezone.utc) - timedelta(days=days_ago)
        ts = now.replace(hour=18, minute=0, second=0, microsecond=0)
        ts += timedelta(minutes=_ADJ_TS_COUNTER[0])
        kwargs.setdefault("light_id", "1")
        kwargs.setdefault("mode_at_time", "working")
        kwargs.setdefault("bri_before", 100)
        kwargs.setdefault("trigger", "ws")
        return LightAdjustment(timestamp=ts, **kwargs)

    async def test_returns_empty_with_no_rows(self, learner, ml_db):
        assert await learner.scan_for_suggestions() == []

    async def test_automation_general_rows_are_not_learning_candidates(
        self, learner, ml_db,
    ):
        async with ml_db() as session:
            for value, days_ago in zip((210, 212, 211, 213, 209), (5, 4, 3, 2, 1)):
                session.add(self._recent_adjustment(
                    mode_at_time="general",
                    trigger="automation",
                    bri_after=value,
                    weather_class="clear",
                    days_ago=days_ago,
                ))
            await session.commit()

        assert await learner.scan_for_suggestions() == []

    async def test_three_consistent_rows_are_not_enough_for_a_candidate(
        self, learner, ml_db,
    ):
        async with ml_db() as session:
            for v, days_ago in zip((210, 215, 208), (3, 2, 1)):
                session.add(self._recent_adjustment(
                    bri_after=v, weather_class="thunderstorm", days_ago=days_ago,
                ))
            await session.commit()
        assert await learner.scan_for_suggestions() == []

    async def test_five_consistent_rows_across_three_days_produce_candidate(
        self, learner, ml_db,
    ):
        async with ml_db() as session:
            for v, days_ago in zip((210, 215, 208, 212, 211), (5, 4, 3, 2, 1)):
                session.add(self._recent_adjustment(
                    bri_after=v, weather_class="thunderstorm", days_ago=days_ago,
                ))
            await session.commit()
        suggestions = await learner.scan_for_suggestions()
        assert len(suggestions) == 1
        s = suggestions[0]
        assert s["light_id"] == "1"
        assert s["mode"] == "working"
        assert s["weather_class"] == "thunderstorm"
        assert s["zone_at_time"] is None
        assert 208 <= s["suggested_bri"] <= 215
        assert s["sample_count"] == 5
        assert s["distinct_days"] >= 3

    async def test_large_bedroom_correction_alone_does_not_produce_candidate(
        self, learner, ml_db,
    ):
        async with ml_db() as session:
            for light_id in ("2", "5"):
                session.add(self._recent_adjustment(
                    light_id=light_id, mode_at_time="watching",
                    bri_before=180, bri_after=70, weather_class="rain",
                ))
            await session.commit()

        assert await learner.scan_for_suggestions() == []

    async def test_repeated_room_corrections_need_conservative_evidence(
        self, learner, ml_db,
    ):
        async with ml_db() as session:
            for bri in (96, 98):
                session.add(self._recent_adjustment(
                    light_id="2", mode_at_time="watching",
                    bri_before=130, bri_after=bri, weather_class="clouds",
                ))
            await session.commit()

        assert await learner.scan_for_suggestions() == []

    async def test_kitchen_room_candidate_keeps_pair_matched(
        self, learner, ml_db,
    ):
        async with ml_db() as session:
            rows = [
                ("3", 80, 5), ("4", 100, 4), ("3", 86, 3),
                ("4", 94, 2), ("3", 90, 1),
            ]
            for light_id, bri, days_ago in rows:
                session.add(self._recent_adjustment(
                    light_id=light_id, mode_at_time="working",
                    bri_before=160, bri_after=bri, weather_class="clear",
                    days_ago=days_ago,
                ))
            await session.commit()

        suggestions = await learner.scan_for_suggestions()

        assert len(suggestions) == 1
        assert suggestions[0]["room"] == "kitchen"
        assert suggestions[0]["light_targets"]["3"] == suggestions[0]["light_targets"]["4"]
        assert suggestions[0]["sample_count"] == 5
        assert suggestions[0]["distinct_days"] >= 3

    @pytest.mark.parametrize("other_fixture_already_learned", [False, True])
    async def test_kitchen_scan_does_not_offer_one_fixture(
        self, learner, ml_db, other_fixture_already_learned,
    ):
        async with ml_db() as session:
            for days_ago in range(1, 6):
                session.add(self._recent_adjustment(
                    light_id="3", mode_at_time="working", bri_before=160,
                    bri_after=80, weather_class="clear", days_ago=days_ago,
                ))
            if other_fixture_already_learned:
                learner._preferences["working:day:clear"] = {"4": {"bri": 130}}
                session.add(self._recent_adjustment(
                    light_id="4", mode_at_time="working", bri_before=160,
                    bri_after=85, weather_class="clear", days_ago=6,
                ))
            await session.commit()

        assert await learner.scan_for_suggestions() == []
        rejections = learner.get_last_suggestion_scan_status()["rejection_counts"]
        assert rejections["room_incomplete_kitchen_pair"] == 1
        assert rejections["per_light_requires_kitchen_pair"] >= 1

    async def test_zone_context_included_in_candidate(self, learner, ml_db):
        async with ml_db() as session:
            for v, days_ago in zip((70, 72, 74, 76, 78), (5, 4, 3, 2, 1)):
                session.add(self._recent_adjustment(
                    mode_at_time="watching",
                    bri_after=v,
                    weather_class="clear",
                    zone_at_time="desk",
                    posture_at_time="upright",
                    days_ago=days_ago,
                ))
            await session.commit()
        suggestions = await learner.scan_for_suggestions()
        assert len(suggestions) == 1
        assert suggestions[0]["zone_at_time"] == "desk"

    async def test_zone_candidate_not_deduped_by_generic_weather_pref(
        self, learner, ml_db,
    ):
        learner._preferences = {
            "watching:day:clear": {"1": {"bri": 110}},
        }
        async with ml_db() as session:
            for v, days_ago in zip((70, 72, 74, 76, 78), (5, 4, 3, 2, 1)):
                session.add(self._recent_adjustment(
                    mode_at_time="watching",
                    bri_after=v,
                    weather_class="clear",
                    zone_at_time="desk",
                    posture_at_time="upright",
                    days_ago=days_ago,
                ))
            await session.commit()

        suggestions = await learner.scan_for_suggestions()

        assert len(suggestions) == 1
        assert suggestions[0]["zone_at_time"] == "desk"

    async def test_high_variance_rejected(self, learner, ml_db):
        async with ml_db() as session:
            # 50, 100, 250 — (250-50)/133 = 1.5 way above 0.20 threshold.
            for v in (50, 100, 250):
                session.add(self._recent_adjustment(
                    bri_after=v, weather_class="rain",
                ))
            await session.commit()
        assert await learner.scan_for_suggestions() == []

    async def test_already_learned_bucket_dedupes(self, learner, ml_db):
        # Pre-seed a learned pref for the bucket the scanner would otherwise
        # surface — scanner must skip it.
        learner._preferences = {
            "working:day:thunderstorm": {"1": {"bri": 211}},
        }
        async with ml_db() as session:
            for v in (210, 215, 208):
                session.add(self._recent_adjustment(
                    bri_after=v, weather_class="thunderstorm",
                ))
            await session.commit()
        assert await learner.scan_for_suggestions() == []


class TestComputeEma:
    def test_known_input(self):
        adjustments = [
            _make_adjustment(bri_after=100),
            _make_adjustment(bri_after=200),
            _make_adjustment(bri_after=200),
            _make_adjustment(bri_after=200),
            _make_adjustment(bri_after=200),
        ]
        learned = LightingPreferenceLearner._compute_ema(adjustments)
        # Manual EMA: start 100, then accumulate towards 200 with α=0.3.
        # 100 → 130 → 151 → 165.7 → 175.99 → round → 176
        assert learned["bri"] == 176

    def test_skips_property_with_too_few_values(self):
        # bri_after present in all 5 → learned. hue_after absent → skipped.
        adjustments = [_make_adjustment(bri_after=180) for _ in range(5)]
        learned = LightingPreferenceLearner._compute_ema(adjustments)
        assert "bri" in learned
        assert "hue" not in learned


class TestCollapseDragClusters:
    """A single slider drag emits 5-10 WS rows; the collapse helper
    should treat each consecutive same-bucket cluster as one observation
    (the drag-end value). Without this, sample_count inflates and EMAs
    pull toward transit values rather than rest values."""

    @staticmethod
    def _row(ts: datetime, *, light_id="2", mode="gaming",
             weather="clouds", bri=100):
        return LightAdjustment(
            timestamp=ts, light_id=light_id, mode_at_time=mode,
            weather_class=weather, bri_before=bri - 1, bri_after=bri,
            trigger="ws",
        )

    def test_empty_input_returns_empty(self):
        assert LightingPreferenceLearner._collapse_drag_clusters([]) == []

    def test_single_row_passes_through(self):
        base = datetime(2026, 5, 19, 22, 38, 35, tzinfo=timezone.utc)
        row = self._row(base, bri=147)
        out = LightingPreferenceLearner._collapse_drag_clusters([row])
        assert len(out) == 1
        assert out[0].bri_after == 147

    def test_drag_collapses_to_drag_end_value(self):
        # The L2 night/clouds bug case: 6 rows in 1.3s, drag rested at 147.
        # The learner previously saw 6 "samples" averaging ~131 → suggested 151.
        # After collapse: 1 sample = 147 (the rest value).
        base = datetime(2026, 5, 19, 22, 38, 35, tzinfo=timezone.utc)
        rows = [
            self._row(base + timedelta(milliseconds=ms), bri=bri)
            for ms, bri in [
                (0, 111), (250, 126), (500, 136),
                (750, 141), (1000, 145), (1300, 147),
            ]
        ]
        out = LightingPreferenceLearner._collapse_drag_clusters(rows)
        assert len(out) == 1
        assert out[0].bri_after == 147

    def test_gap_over_window_splits_cluster(self):
        # Two real preference moments 4s apart → two observations.
        base = datetime(2026, 5, 19, 22, 38, 35, tzinfo=timezone.utc)
        rows = [
            self._row(base, bri=120),
            self._row(base + timedelta(seconds=4), bri=180),
        ]
        out = LightingPreferenceLearner._collapse_drag_clusters(rows)
        assert len(out) == 2
        assert [r.bri_after for r in out] == [120, 180]

    def test_different_lights_stay_independent(self):
        # Kitchen-pair paired writes (L3 then L4 interleaved within 250ms).
        # Each light's stream clusters separately → 1 survivor per light_id.
        base = datetime(2026, 5, 19, 22, 38, 35, tzinfo=timezone.utc)
        rows = []
        for ms, bri in [(0, 80), (250, 90), (500, 100), (750, 108)]:
            rows.append(self._row(base + timedelta(milliseconds=ms),
                                  light_id="3", bri=bri))
            rows.append(self._row(base + timedelta(milliseconds=ms + 50),
                                  light_id="4", bri=bri))
        out = LightingPreferenceLearner._collapse_drag_clusters(rows)
        # 2 survivors: one per light_id, both at the drag-end value.
        assert len(out) == 2
        survivors_by_light = {r.light_id: r.bri_after for r in out}
        assert survivors_by_light == {"3": 108, "4": 108}

    def test_different_weather_splits_cluster(self):
        # Same light, same mode, different weather_class — different
        # buckets, so they don't merge even within the time window.
        base = datetime(2026, 5, 19, 22, 38, 35, tzinfo=timezone.utc)
        rows = [
            self._row(base, weather="clouds", bri=100),
            self._row(base + timedelta(milliseconds=500),
                      weather="rain", bri=120),
        ]
        out = LightingPreferenceLearner._collapse_drag_clusters(rows)
        assert len(out) == 2
        assert {r.weather_class for r in out} == {"clouds", "rain"}

    def test_unordered_input_is_sorted(self):
        # Helper must be robust to caller order. Sort by timestamp internally.
        base = datetime(2026, 5, 19, 22, 38, 35, tzinfo=timezone.utc)
        rows = [
            self._row(base + timedelta(milliseconds=1300), bri=147),
            self._row(base, bri=111),
            self._row(base + timedelta(milliseconds=500), bri=136),
        ]
        out = LightingPreferenceLearner._collapse_drag_clusters(rows)
        assert len(out) == 1
        assert out[0].bri_after == 147
