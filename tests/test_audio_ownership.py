"""Tests for the shared Sonos/audio ownership authority."""
from __future__ import annotations

from copy import deepcopy

import pytest

from backend.services.audio_ownership import (
    INTERRUPTION,
    MANUAL_TRANSPORT_DIMENSIONS,
    MANUAL_VOLUME_DIMENSIONS,
    QUEUE_SOURCE,
    TRANSPORT,
    VOLUME,
    AudioOwnershipService,
)


class MemorySettings:
    def __init__(self, initial: dict | None = None) -> None:
        self.value = deepcopy(initial or {})

    async def load(self, _key: str) -> dict:
        return deepcopy(self.value)

    async def save(self, _key: str, value: dict) -> None:
        self.value = deepcopy(value)


def _new_authority() -> AudioOwnershipService:
    settings = MemorySettings()
    return AudioOwnershipService(setting_loader=settings.load, setting_saver=settings.save)


@pytest.mark.asyncio
async def test_conflicting_dimensions_cannot_be_double_owned() -> None:
    authority = _new_authority()

    first = await authority.acquire(
        owner="music_mapper",
        purpose="mode_auto_play",
        dimensions=(QUEUE_SOURCE, TRANSPORT),
    )
    assert first is not None

    second = await authority.acquire(
        owner="ambient",
        purpose="ambient_playback",
        dimensions=(QUEUE_SOURCE,),
    )
    assert second is None

    volume = await authority.acquire(
        owner="mode_volume",
        purpose="mode_ramp",
        dimensions=(VOLUME,),
    )
    assert volume is not None


@pytest.mark.asyncio
async def test_manual_volume_only_invalidates_volume_and_interruption() -> None:
    authority = _new_authority()
    queue = await authority.acquire(
        owner="music_mapper",
        purpose="mode_auto_play",
        dimensions=(QUEUE_SOURCE, TRANSPORT),
    )
    volume = await authority.acquire(
        owner="mode_volume",
        purpose="mode_ramp",
        dimensions=(VOLUME, INTERRUPTION),
    )
    assert queue is not None and volume is not None

    event = await authority.invalidate_manual(
        MANUAL_VOLUME_DIMENSIONS,
        source="dashboard",
        reason="manual_volume",
    )

    assert event["invalidated"][0]["lease_id"] == volume["lease_id"]
    assert await authority.is_valid(queue["lease_id"])
    assert not await authority.is_valid(volume["lease_id"])


@pytest.mark.asyncio
async def test_manual_transport_retires_queue_transport_but_not_volume() -> None:
    authority = _new_authority()

    queue = await authority.acquire(
        owner="music_mapper",
        purpose="mode_auto_play",
        dimensions=(QUEUE_SOURCE, TRANSPORT),
    )
    volume = await authority.acquire(
        owner="mode_volume",
        purpose="mode_ramp",
        dimensions=(VOLUME,),
    )
    assert queue is not None and volume is not None

    await authority.invalidate_manual(
        MANUAL_TRANSPORT_DIMENSIONS,
        source="sonos_app",
        reason="manual_skip",
    )

    assert not await authority.is_valid(queue["lease_id"])
    assert await authority.is_valid(volume["lease_id"])


@pytest.mark.asyncio
async def test_leases_survive_restart_with_evidence() -> None:
    settings = MemorySettings()
    first = AudioOwnershipService(
        setting_loader=settings.load, setting_saver=settings.save,
    )
    lease = await first.acquire(
        owner="music_mapper",
        purpose="mode_auto_play",
        dimensions=(QUEUE_SOURCE, TRANSPORT),
        evidence={"phase": "owned", "sonos": {"queue_update_id": "42"}},
        metadata={"mode": "social", "favorite_title": "2000s Hits Essentials"},
    )
    assert lease is not None


    restarted = AudioOwnershipService(
        setting_loader=settings.load, setting_saver=settings.save,
    )
    await restarted.load()
    restored = await restarted.find_lease(
        owner="music_mapper", purpose="mode_auto_play",
    )

    assert restored is not None
    assert restored["lease_id"] == lease["lease_id"]
    assert restored["evidence"]["sonos"]["queue_update_id"] == "42"
    assert restored["metadata"]["mode"] == "social"


@pytest.mark.asyncio
async def test_unsupported_persisted_version_fails_neutral() -> None:
    settings = MemorySettings({
        "version": 999,
        "generation": 80,
        "leases": {
            "stale": {
                "owner": "music_mapper",
                "purpose": "mode_auto_play",
                "dimensions": [QUEUE_SOURCE, TRANSPORT],
            },
        },
    })
    authority = AudioOwnershipService(
        setting_loader=settings.load, setting_saver=settings.save,
    )
    await authority.load()

    snapshot = await authority.snapshot()
    assert snapshot["generation"] == 0
    assert snapshot["leases"] == []


@pytest.mark.asyncio
async def test_autonomous_write_and_manual_invalidation_serialize() -> None:
    import asyncio

    authority = _new_authority()
    lease = await authority.acquire(
        owner="music_mapper",
        purpose="mode_auto_play",
        dimensions=(QUEUE_SOURCE, TRANSPORT),
    )
    assert lease is not None

    started = asyncio.Event()
    release_operation = asyncio.Event()
    events: list[str] = []

    async def operation():
        events.append("operation_started")
        started.set()
        await release_operation.wait()
        events.append("operation_finished")
        return True

    runner = asyncio.create_task(
        authority.run_if_valid(
            lease["lease_id"], (QUEUE_SOURCE, TRANSPORT), operation,
        )
    )
    await started.wait()
    invalidator = asyncio.create_task(
        authority.invalidate_manual(
            MANUAL_TRANSPORT_DIMENSIONS,
            source="dashboard",
            reason="manual_play",
        )
    )
    await asyncio.sleep(0)
    assert not invalidator.done()

    release_operation.set()
    executed, result = await runner
    await invalidator

    assert executed is True and result is True
    assert events == ["operation_started", "operation_finished"]
    assert not await authority.is_valid(lease["lease_id"])


@pytest.mark.asyncio
async def test_manual_write_stays_serialized_after_invalidation() -> None:
    import asyncio

    settings = MemorySettings()
    authority = AudioOwnershipService(
        setting_loader=settings.load, setting_saver=settings.save,
    )
    lease = await authority.acquire(
        owner="music_mapper",
        purpose="mode_auto_play",
        dimensions=(QUEUE_SOURCE, TRANSPORT),
    )
    assert lease is not None

    manual_started = asyncio.Event()
    finish_manual = asyncio.Event()
    events: list[str] = []

    async def manual_operation():
        events.append("manual_started")
        manual_started.set()
        await finish_manual.wait()
        events.append("manual_finished")
        return True

    manual = asyncio.create_task(
        authority.run_manual(
            MANUAL_TRANSPORT_DIMENSIONS,
            source="dashboard",
            reason="manual_play",
            operation=manual_operation,
        )
    )
    await manual_started.wait()
    assert lease["lease_id"] not in (settings.value.get("leases") or {})

    acquire = asyncio.create_task(
        authority.acquire(
            owner="music_mapper",
            purpose="mode_auto_play_after_manual",
            dimensions=(QUEUE_SOURCE, TRANSPORT),
        )
    )
    await asyncio.sleep(0)
    assert not acquire.done()

    finish_manual.set()
    assert await manual is True
    replacement = await acquire
    assert replacement is not None
    assert events == ["manual_started", "manual_finished"]


@pytest.mark.asyncio
async def test_interruption_overlays_owned_lease_without_destroying_provenance() -> None:
    authority = _new_authority()
    base = await authority.acquire(
        owner="music_mapper",
        purpose="mode_auto_play",
        dimensions=(QUEUE_SOURCE, TRANSPORT),
        evidence={"phase": "owned", "sonos": {"queue_update_id": "42"}},
    )
    assert base is not None

    interruption = await authority.acquire_interruption(
        owner="tts",
        purpose="announcement",
        dimensions=(QUEUE_SOURCE, TRANSPORT, VOLUME, INTERRUPTION),
        evidence={"phase": "reserved"},
    )
    assert interruption is not None
    assert await authority.is_valid(base["lease_id"], (QUEUE_SOURCE, TRANSPORT))
    assert await authority.is_interrupted(base["lease_id"], (QUEUE_SOURCE, TRANSPORT))

    ran: list[str] = []

    async def base_write() -> bool:
        ran.append("base")
        return True

    executed, result = await authority.run_if_valid(
        base["lease_id"], (QUEUE_SOURCE, TRANSPORT), base_write,
    )
    assert (executed, result) == (False, None)
    assert ran == []

    async def tts_write() -> bool:
        ran.append("tts")
        return True

    executed, result = await authority.run_if_valid(
        interruption["lease_id"], (QUEUE_SOURCE, TRANSPORT, VOLUME), tts_write,
    )
    assert (executed, result) == (True, True)
    assert ran == ["tts"]

    await authority.release(interruption["lease_id"], reason="tts_done")
    assert not await authority.is_interrupted(
        base["lease_id"], (QUEUE_SOURCE, TRANSPORT),
    )
    executed, result = await authority.run_if_valid(
        base["lease_id"], (QUEUE_SOURCE, TRANSPORT), base_write,
    )
    assert (executed, result) == (True, True)
    assert ran == ["tts", "base"]


@pytest.mark.asyncio
async def test_manual_volume_partially_invalidates_interruption_restore() -> None:
    authority = _new_authority()
    interruption = await authority.acquire_interruption(
        owner="tts",
        purpose="announcement",
        dimensions=(QUEUE_SOURCE, TRANSPORT, VOLUME, INTERRUPTION),
    )
    assert interruption is not None

    await authority.invalidate_manual(
        MANUAL_VOLUME_DIMENSIONS,
        source="dashboard",
        reason="manual_volume",
    )

    assert await authority.is_valid(
        interruption["lease_id"], (QUEUE_SOURCE, TRANSPORT),
    )
    assert not await authority.is_valid(interruption["lease_id"], (VOLUME,))
    assert not await authority.is_valid(interruption["lease_id"], (INTERRUPTION,))


@pytest.mark.asyncio
async def test_interruption_refuses_reserved_owner_and_other_interruption() -> None:
    authority = _new_authority()
    reserved = await authority.acquire(
        owner="ambient",
        purpose="ambient_playback",
        dimensions=(QUEUE_SOURCE, TRANSPORT),
        evidence={"phase": "reserved"},
    )
    assert reserved is not None
    assert await authority.acquire_interruption(
        owner="tts",
        purpose="announcement",
        dimensions=(QUEUE_SOURCE, TRANSPORT, VOLUME, INTERRUPTION),
    ) is None
    assert await authority.is_valid(reserved["lease_id"])

    await authority.release(reserved["lease_id"], reason="test")
    first = await authority.acquire_interruption(
        owner="tts",
        purpose="announcement",
        dimensions=(QUEUE_SOURCE, TRANSPORT, VOLUME, INTERRUPTION),
    )
    assert first is not None
    assert await authority.acquire_interruption(
        owner="tts",
        purpose="announcement-2",
        dimensions=(QUEUE_SOURCE, TRANSPORT, VOLUME, INTERRUPTION),
        manual_source="dashboard",
        manual_reason="manual_tts",
    ) is None


@pytest.mark.asyncio
async def test_manual_interruption_preempts_reserved_but_preserves_owned_session() -> None:
    authority = _new_authority()
    owned = await authority.acquire(
        owner="music_mapper",
        purpose="mode_auto_play",
        dimensions=(QUEUE_SOURCE, TRANSPORT),
        evidence={"phase": "owned"},
    )
    reserved = await authority.acquire(
        owner="mode_volume",
        purpose="mode_ramp",
        dimensions=(VOLUME,),
        evidence={"phase": "reserved"},
    )
    assert owned is not None and reserved is not None

    interruption = await authority.acquire_interruption(
        owner="tts",
        purpose="announcement",
        dimensions=(QUEUE_SOURCE, TRANSPORT, VOLUME, INTERRUPTION),
        manual_source="dashboard",
        manual_reason="manual_tts",
    )

    assert interruption is not None
    assert await authority.is_valid(owned["lease_id"], (QUEUE_SOURCE, TRANSPORT))
    assert not await authority.is_valid(reserved["lease_id"])
    snapshot = await authority.snapshot()
    assert snapshot["last_invalidation"]["source"] == "dashboard"
    assert snapshot["last_invalidation"]["reason"] == "manual_tts"
    assert snapshot["last_invalidation"]["invalidated"] == [{
        "lease_id": reserved["lease_id"],
        "owner": "mode_volume",
        "purpose": "mode_ramp",
        "dimensions": [VOLUME],
    }]
    assert interruption["overlaid_lease_ids"] == [owned["lease_id"]]


@pytest.mark.asyncio
async def test_abandon_interruption_retires_only_exact_overlaid_owners() -> None:
    authority = _new_authority()
    owned = await authority.acquire(
        owner="music_mapper",
        purpose="mode_auto_play",
        dimensions=(QUEUE_SOURCE, TRANSPORT),
        evidence={"phase": "owned"},
    )
    unrelated = await authority.acquire(
        owner="mode_volume",
        purpose="mode_ramp",
        dimensions=(VOLUME,),
        evidence={"phase": "owned"},
    )
    assert owned is not None and unrelated is not None

    interruption = await authority.acquire_interruption(
        owner="tts",
        purpose="announcement",
        dimensions=(QUEUE_SOURCE, TRANSPORT, INTERRUPTION),
        evidence={"phase": "speaking"},
    )
    assert interruption is not None
    assert interruption["overlaid_lease_ids"] == [owned["lease_id"]]

    retired = await authority.abandon_interruption(
        interruption["lease_id"],
        reason="restart_boundary",
    )

    assert retired == [{
        "lease_id": owned["lease_id"],
        "owner": "music_mapper",
        "purpose": "mode_auto_play",
        "dimensions": [QUEUE_SOURCE, TRANSPORT],
    }]
    assert not await authority.is_valid(interruption["lease_id"])
    assert not await authority.is_valid(owned["lease_id"])
    assert await authority.is_valid(unrelated["lease_id"], (VOLUME,))


@pytest.mark.asyncio
async def test_opportunistic_volume_token_is_dimension_scoped() -> None:
    authority = _new_authority()
    token = await authority.capture_opportunistic((VOLUME,))
    assert token is not None

    await authority.run_manual(
        MANUAL_TRANSPORT_DIMENSIONS,
        source="dashboard",
        reason="manual_play",
        operation=_return_true,
    )
    executed, result = await authority.run_if_opportunistic(
        token, _return_true,
    )
    assert (executed, result) == (True, True)


@pytest.mark.asyncio
async def test_manual_volume_invalidates_opportunistic_volume_token() -> None:
    authority = _new_authority()
    token = await authority.capture_opportunistic((VOLUME,))
    assert token is not None

    await authority.run_manual(
        MANUAL_VOLUME_DIMENSIONS,
        source="dashboard",
        reason="manual_volume",
        operation=_return_true,
    )
    executed, result = await authority.run_if_opportunistic(
        token, _return_true,
    )
    assert (executed, result) == (False, None)


@pytest.mark.asyncio
async def test_stronger_volume_owner_preempts_opportunistic_token() -> None:
    authority = _new_authority()
    token = await authority.capture_opportunistic((VOLUME,))
    assert token is not None

    lease = await authority.acquire(
        owner="ambient",
        purpose="ambient_playback",
        dimensions=(VOLUME,),
    )
    assert lease is not None
    assert await authority.capture_opportunistic((VOLUME,)) is None
    executed, result = await authority.run_if_opportunistic(
        token, _return_true,
    )
    assert (executed, result) == (False, None)


async def _return_true() -> bool:
    return True


@pytest.mark.asyncio
async def test_opportunistic_token_does_not_persist_across_restart() -> None:
    settings = MemorySettings()
    first = AudioOwnershipService(
        setting_loader=settings.load, setting_saver=settings.save,
    )
    await first.invalidate_opportunistic((VOLUME,))
    token = await first.capture_opportunistic((VOLUME,))
    assert token is not None
    assert (await first.snapshot())["leases"] == []

    restarted = AudioOwnershipService(
        setting_loader=settings.load, setting_saver=settings.save,
    )
    await restarted.load()
    assert (await restarted.snapshot())["leases"] == []
    assert await restarted.capture_opportunistic((VOLUME,)) == {"volume": 0}


@pytest.mark.asyncio
@pytest.mark.parametrize("interruption", [False, True])
@pytest.mark.parametrize("cancel", [False, True])
@pytest.mark.parametrize("committed", [False, True])
async def test_failed_claim_allows_retry_and_preserves_other_owners(interruption, cancel, committed):
    import asyncio

    settings = MemorySettings()
    saving = asyncio.Event()

    async def save(key, value):
        if len(value["leases"]) == 2 and not saving.is_set():
            if committed:
                await settings.save(key, value)
            saving.set()
            if cancel:
                await asyncio.Event().wait()
            raise OSError("uncertain commit")
        await settings.save(key, value)

    service = AudioOwnershipService(setting_loader=settings.load, setting_saver=save)
    prior = await service.acquire(owner="music", purpose="source", dimensions=(TRANSPORT,))
    assert prior is not None
    if interruption:
        acquire = service.acquire_interruption
        dims = (TRANSPORT, INTERRUPTION)
    else:
        acquire = service.acquire
        dims = (VOLUME,)
    args = dict(owner="request", purpose="failed_acquisition", dimensions=dims)
    task = asyncio.create_task(acquire(**args))
    await asyncio.wait_for(saving.wait(), 2)
    if cancel:
        task.cancel()
    with pytest.raises(asyncio.CancelledError if cancel else OSError):
        await task

    restarted = AudioOwnershipService(setting_loader=settings.load, setting_saver=settings.save)
    assert (await service.snapshot())["leases"] == [prior]
    assert (await restarted.snapshot())["leases"] == [prior]
    assert await acquire(**args) is not None


@pytest.mark.asyncio
async def test_manual_preemption_survives_failed_claim_and_deferred_reconciliation():
    settings = MemorySettings()
    offline = False

    async def save(key, value):
        if offline:
            raise OSError("unavailable")
        await settings.save(key, value)

    service = AudioOwnershipService(setting_loader=settings.load, setting_saver=save)
    reserved = await service.acquire(
        owner="ambient", purpose="pending", dimensions=(TRANSPORT,), evidence={"phase": "reserved"},
    )
    assert reserved is not None
    offline = True
    with pytest.raises(OSError, match="unavailable"):
        await service.acquire_interruption(
            owner="tts", purpose="speak", dimensions=(TRANSPORT, INTERRUPTION), manual_source="dashboard",
        )
    with pytest.raises(OSError, match="unavailable"):
        await service.run_if_valid(reserved["lease_id"], (TRANSPORT,), _return_true)

    offline = False
    snapshot = await service.snapshot()
    assert snapshot["leases"] == []
    assert snapshot["last_invalidation"]["source"] == "dashboard"
    assert settings.value["leases"] == {}
    assert await service.acquire(owner="ambient", purpose="retry", dimensions=(TRANSPORT,)) is not None


@pytest.mark.asyncio
async def test_reconciliation_does_not_overwrite_newer_durable_ownership():
    settings = MemorySettings()

    async def save(key, value):
        value["generation"] += 1
        lease, = value["leases"].values()
        lease.update(owner="newer", generation=value["generation"])
        await settings.save(key, value)
        raise OSError("original save lost its result")

    service = AudioOwnershipService(setting_loader=settings.load, setting_saver=save)
    with pytest.raises(OSError, match="lost its result"):
        await service.acquire(owner="older", purpose="source", dimensions=(TRANSPORT,))

    newer = await service.find_lease(owner="newer")
    assert newer is not None
    assert settings.value["leases"] == {newer["lease_id"]: newer}
    assert await service.acquire(owner="retry", purpose="source", dimensions=(TRANSPORT,)) is None
