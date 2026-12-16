"""Disposable filesystem, clock and lock coverage for local sleep holds."""

import json
import stat
import threading
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

import pytest

from backend.services.pc_agent import sleep_boot, sleep_holds
from backend.services.pc_agent.sleep_holds import HoldError, _HoldStore


@pytest.fixture
def store(tmp_path):
    mutex = threading.Lock()

    @contextmanager
    def lock(_name):
        acquired = mutex.acquire(blocking=False)
        try:
            yield acquired
        finally:
            if acquired:
                mutex.release()

    return _HoldStore(
        tmp_path, clock=Mock(return_value=100_000), lock=lock, boot=Mock(return_value="a" * 32)
    )


def status(store):
    return store.status()


def grant(store, reason="backup", minutes=1):
    return store.change("grant", reason=reason, minutes=minutes)


def another_client(store):
    return _HoldStore(store.root, clock=store.clock, lock=store.lock, boot=store.boot)


def test_empty_status_is_read_only_and_needs_no_clock(store):
    assert not status(store).blocked
    assert not store.logs.exists()
    store.clock.assert_not_called()


def test_independent_owners_renew_release_and_expire_across_restart(store):
    owner_two = another_client(store)
    first = grant(store)
    second = grant(owner_two)
    assert first.id != second.id
    assert status(store).holds == (first, second)

    store.clock.return_value = 150_000
    renewed = owner_two.change("renew", id=second.id, minutes=2)
    assert renewed.id == second.id
    assert renewed.reason == second.reason
    assert renewed.expires_ms == 270_000
    assert status(another_client(store)).holds == (first, renewed)
    store.change("release", id=first.id)
    store.change("release", id=first.id)

    store.clock.return_value = 269_999
    assert status(another_client(store)).remaining_seconds(renewed) == 1
    store.clock.return_value = 270_000
    restarted = another_client(store)
    assert not status(restarted).blocked
    with pytest.raises(HoldError, match="expired"):
        restarted.change("renew", id=second.id, minutes=1)


def test_expiry_of_one_owner_keeps_other_owner_active(store):
    grant(store, "backup")
    second = grant(store, "render", minutes=2)
    store.clock.return_value = 160_000
    assert status(store).holds == (second,)
    assert status(store).summary() == "render"


def test_grant_cannot_publish_while_admission_is_held(store):
    writer = another_client(store)
    with store.admission() as decision:
        assert not decision.blocked
        with pytest.raises(HoldError, match="lock busy"):
            grant(writer)
        assert status(writer).problem == "hold lock busy or unavailable"
        assert not store.logs.exists()
    assert grant(writer) in status(store).holds


@pytest.mark.parametrize("failed_sample", [0, -1, True, None, 1 << 64, OSError("unknown")])
def test_uncertain_clock_blocks_but_exact_release_works(store, failed_sample):
    hold = grant(store)
    if isinstance(failed_sample, OSError):
        store.clock.side_effect = failed_sample
    else:
        store.clock.return_value = failed_sample
    current = status(another_client(store))
    assert current.blocked
    assert current.problem.startswith("hold clock")
    assert current.holds == (hold,)
    assert current.remaining_seconds(hold) is None
    with pytest.raises(HoldError, match="clock"):
        store.change("renew", id=hold.id, minutes=1)
    with pytest.raises(HoldError, match="clock"):
        grant(store, "render")
    store.change("release", id=hold.id)
    assert not status(store).blocked


def test_wall_clock_changes_have_no_effect_on_uptime_expiry(store, monkeypatch):
    import time

    hold = grant(store)
    with monkeypatch.context() as patch:
        patch.setattr(time, "time", lambda: 1e12)
        assert status(store).holds == (hold,)
        patch.setattr(time, "time", lambda: 0)
        store.clock.return_value = hold.expires_ms
        assert not status(store).blocked


@pytest.mark.parametrize(
    "data",
    [
        b"",
        b"[",
        b'{"format":"homehub-sleep-holds-v1","holds":[],"holds":[]}',
        b'{"format":"homehub-sleep-holds-v1","holds":[{"id":"private data"}]}',
        b"[" * 2000 + b"]" * 2000,
        b" " * (sleep_holds.MAX_BYTES + 1),
    ],
    ids=["empty", "truncated", "duplicate-key", "invalid-record", "deep-json", "oversized"],
)
def test_malformed_or_oversized_state_fails_closed_without_overwrite(store, data):
    store.directory.mkdir(parents=True)
    store.state.write_bytes(data)
    current = status(store)
    assert current.blocked and current.problem
    assert "private data" not in current.summary()
    with pytest.raises(HoldError):
        grant(store)
    assert store.state.read_bytes() == data
    assert not store.pending.exists()


@pytest.mark.parametrize(
    "field,value",
    [
        ("reason", "arbitrary filename"),
        ("issued_ms", False),
        ("expires_ms", 100_000),
        ("expires_ms", 100_001 + sleep_holds.MAX_MINUTES * sleep_holds.MS_PER_MINUTE),
    ],
)
def test_rejects_invalid_hold_fields(store, field, value):
    grant(store)
    snapshot = json.loads(store.state.read_bytes())
    snapshot["holds"][0][field] = value
    store.state.write_text(json.dumps(snapshot), encoding="ascii")
    assert status(store).problem == "malformed hold state"


def test_hold_capacity_and_duplicate_identity_validation(store):
    for _ in range(sleep_holds.MAX_HOLDS):
        grant(store, minutes=sleep_holds.MAX_MINUTES)
    original = store.state.read_bytes()
    with pytest.raises(HoldError, match="hold limit"):
        grant(store)
    assert store.state.read_bytes() == original

    snapshot = json.loads(original)
    snapshot["holds"][-1] = snapshot["holds"][0]
    store.state.write_text(json.dumps(snapshot), encoding="ascii")
    assert status(store).problem == "malformed hold state"

    store.state.write_bytes(original)
    store.clock.return_value += sleep_holds.MAX_MINUTES * sleep_holds.MS_PER_MINUTE
    current = grant(store, "development")
    assert status(store).holds == (current,)


@pytest.mark.parametrize(
    "path_name,mode,attributes,links",
    [
        ("logs", stat.S_IFDIR, stat.FILE_ATTRIBUTE_REPARSE_POINT, 1),
        ("directory", stat.S_IFLNK, 0, 1),
        ("state", stat.S_IFREG, stat.FILE_ATTRIBUTE_REPARSE_POINT, 1),
        ("state", stat.S_IFREG, 0, 2),
    ],
)
def test_path_checks_refuse_aliases_without_following(
    store, monkeypatch, path_name, mode, attributes, links
):
    store.directory.mkdir(parents=True)
    original = Path.lstat
    recorded = []

    def lstat(path):
        recorded.append(path)
        if path == getattr(store, path_name):
            return SimpleNamespace(st_mode=mode, st_file_attributes=attributes, st_nlink=links)
        return original(path)

    monkeypatch.setattr(Path, "lstat", lstat)
    with monkeypatch.context() as patch:
        read = Mock(side_effect=AssertionError("path was followed"))
        patch.setattr(Path, "open", read)
        assert status(store).blocked
        with pytest.raises(HoldError, match="unexpected hold state"):
            grant(store)
        read.assert_not_called()
    assert recorded[-1] == getattr(store, path_name)


def test_io_fault_blocks_admission_then_recovers(store, monkeypatch):
    current = grant(store)
    with monkeypatch.context() as patch:
        patch.setattr(Path, "open", Mock(side_effect=PermissionError("private path")))
        assert status(store).problem == "hold state IO unavailable"
        with pytest.raises(HoldError, match="hold state IO unavailable"):
            store.change("release", id=current.id)
    assert status(store).holds == (current,)


def test_failed_publish_preserves_committed_hold_and_can_be_retried(store, monkeypatch):
    original = grant(store)
    with monkeypatch.context() as patch:
        patch.setattr(Path, "replace", Mock(side_effect=PermissionError("sharing violation")))
        with pytest.raises(HoldError, match="hold state IO unavailable"):
            grant(store, "render")
        assert status(another_client(store)).holds == (original,)
        assert store.pending.is_file()
    added = grant(another_client(store), "render")
    assert status(store).holds == (original, added)
    assert not store.pending.exists()


def test_partial_staging_is_never_published_or_cleaned_up(store):
    original = grant(store)
    store.pending.write_bytes(b"partial")
    with pytest.raises(HoldError, match="hold staging unavailable"):
        store.change("release", id=original.id)
    assert status(store).holds == (original,)
    assert store.pending.read_bytes() == b"partial"


def test_cli_uses_ids_and_allowlisted_reasons(store, monkeypatch, capsys):
    monkeypatch.setattr(sleep_holds, "_STORE", store)
    assert sleep_holds.main(["grant", "recovery", "--minutes", "12"]) == 0
    id, reason, duration = capsys.readouterr().out.split()
    assert (reason, duration) == ("recovery", "12m")
    with sleep_holds.suspend_admission() as decision:
        assert [hold.id for hold in decision.holds] == [id]
    assert sleep_holds.main(["renew", id, "--minutes", "20"]) == 0
    assert capsys.readouterr().out.split() == [id, "recovery", "20m"]
    assert sleep_holds.main(["status"]) == 0
    assert capsys.readouterr().out.split() == [id, "recovery", "1200s", "remaining"]

    store.clock.return_value = 0
    assert sleep_holds.main(["status"]) == 1
    output = capsys.readouterr()
    assert f"{id} recovery unknown expiry" in output.out
    assert "Indeterminate" in output.err
    assert sleep_holds.main(["release", id]) == 0
    assert not status(store).blocked


@pytest.mark.parametrize(
    "args",
    [
        ["grant", "my-file", "--minutes", "1"],
        ["grant", "backup", "--minutes", "0"],
        ["grant", "backup", "--minutes", str(sleep_holds.MAX_MINUTES + 1)],
        ["release", "../private"],
    ],
)
def test_cli_rejects_invalid_inputs_before_accessing_store(args, monkeypatch):
    monkeypatch.setattr(sleep_holds, "_STORE", None)
    with pytest.raises(SystemExit) as error:
        sleep_holds.main(args)
    assert error.value.code == 2


@pytest.mark.parametrize(
    "result,owned", [(0, True), (0x80, True), (258, False), (0xFFFFFFFF, False)]
)
def test_windows_mutex_is_nonblocking_and_closes_handles(monkeypatch, result, owned):
    kernel = MagicMock()
    kernel.CreateMutexW.return_value = 42
    kernel.WaitForSingleObject.return_value = result
    monkeypatch.setattr(sleep_holds.sys, "platform", "win32")
    monkeypatch.setattr(sleep_holds.ctypes, "WinDLL", Mock(return_value=kernel), raising=False)
    with sleep_holds._windows_lock("synthetic") as acquired:
        assert acquired is owned
        kernel.ReleaseMutex.assert_not_called()
        kernel.CloseHandle.assert_not_called()
    kernel.CreateMutexW.assert_called_once_with(None, False, "synthetic")
    kernel.WaitForSingleObject.assert_called_once_with(42, 0)
    if owned:
        kernel.ReleaseMutex.assert_called_once_with(42)
    else:
        kernel.ReleaseMutex.assert_not_called()
    kernel.CloseHandle.assert_called_once_with(42)


def test_windows_uptime_uses_64_bit_counter(monkeypatch):
    counter = Mock(return_value=(1 << 32) + 1)
    windll = SimpleNamespace(kernel32=SimpleNamespace(GetTickCount64=counter))
    monkeypatch.setattr(sleep_holds.ctypes, "windll", windll, raising=False)
    assert sleep_holds._uptime_ms() == (1 << 32) + 1
    assert counter.restype is sleep_holds.ctypes.c_uint64


@pytest.mark.parametrize("ticks", [90_000, 100_000, 130_000, 160_000, 200_000])
def test_new_boot_never_revives_or_renews_old_grant(store, ticks):
    old = grant(store)
    store.clock.return_value = old.expires_ms
    assert not store.status().blocked
    original = store.state.read_bytes()
    store.boot.return_value = "b" * 32
    store.clock.return_value = ticks
    client = another_client(store)
    with client.admission() as decision:
        assert not decision.blocked
    with pytest.raises(HoldError, match="expired"):
        client.change("renew", id=old.id, minutes=1)
    assert store.state.read_bytes() == original
    fresh = grant(client)
    client.change("release", id=old.id)
    assert store.status().holds == (fresh,)


@pytest.mark.parametrize("identity", [None, 1, "0" * 32, "bad", OSError("private")])
def test_unavailable_identity_cannot_clear_or_publish(store, identity):
    old = grant(store)
    original = store.state.read_bytes()
    if isinstance(identity, Exception):
        store.boot.side_effect = identity
    else:
        store.boot.return_value = identity
    assert store.status().problem == "hold boot identity unavailable"
    for action in ("grant", "renew", "release"):
        with pytest.raises(HoldError, match="boot identity"):
            store.change(action, id=old.id, reason="backup", minutes=1)
    assert store.state.read_bytes() == original


def test_no_unverified_default_boot_provider(store):
    client = _HoldStore(store.root, clock=store.clock, lock=store.lock)
    assert client.status().blocked
    with pytest.raises(HoldError, match="boot identity"):
        grant(client)
    assert not store.logs.exists()


def test_inconsistent_boot_pair_cannot_admit_or_publish(store):
    old = grant(store)
    original = store.state.read_bytes()
    store.boot.side_effect = ["b" * 32, "a" * 32, "a" * 32, "b" * 32]
    assert store.status().problem == "hold boot identity changed"
    with pytest.raises(HoldError, match="identity changed"):
        store.change("renew", id=old.id, minutes=1)
    assert store.state.read_bytes() == original


@pytest.mark.parametrize("legacy", [False, True])
def test_bad_snapshot_not_discarded_as_prior_boot(store, legacy):
    grant(store)
    record = json.loads(store.state.read_bytes())
    if legacy:
        record.pop("boot")
        record["format"] = "homehub-sleep-holds-v1"
    else:
        record["boot"] = "0" * 32
    original = json.dumps(record).encode()
    store.state.write_bytes(original)
    store.boot.return_value = "b" * 32
    assert store.status().problem == "malformed hold state"
    with pytest.raises(HoldError, match="malformed"):
        grant(store)
    assert store.state.read_bytes() == original


def test_no_false_release_success_when_first_sample_hides_hold(store):
    old = grant(store)
    original = store.state.read_bytes()
    store.boot.side_effect = ["b" * 32, "a" * 32]
    with pytest.raises(HoldError, match="identity changed"):
        store.change("release", id=old.id)
    assert store.state.read_bytes() == original
    store.boot.side_effect = None
    assert store.status().holds == (old,)


@pytest.mark.parametrize("tag,anchor", [("b", "a"), ("a", "b"), ("b", "0")])
def test_one_changed_signal_never_discards_a_grant(store, tag, anchor):
    hold = grant(store)
    original = store.state.read_bytes()
    store.boot.return_value = tag * 16 + anchor * 16
    assert store.status().problem == "conflicting boot evidence"
    with pytest.raises(HoldError, match="conflicting"):
        store.change("release", id=hold.id)
    assert store.state.read_bytes() == original


def test_rolled_log_preserves_same_session_and_expiry(store):
    old = grant(store)
    store.boot.return_value = "a" * 16 + "0" * 16
    assert store.status().holds == (old,)
    renewed = store.change("renew", id=old.id, minutes=5)
    assert json.loads(store.state.read_bytes())["boot"] == "a" * 32
    store.clock.return_value = renewed.expires_ms
    assert not store.status().blocked
    store.change("release", id=old.id)
    assert not store.status().blocked


def test_missing_log_cannot_seed_a_new_store(store):
    store.boot.return_value = "a" * 16 + "0" * 16
    assert not store.status().blocked
    with pytest.raises(HoldError, match="startup evidence"):
        grant(store)
    assert not store.state.exists()


def _history(*kinds, offset=0, second=2):
    events = []
    for index, kind in enumerate(reversed(kinds)):
        start = kind == "start"
        provider, event = ("General", 12) if start else ("Boot", 27)
        name, value = ("StartTime", "2026-01-01T00:00:00Z") if start else ("BootType", kind)
        events.append(
            f'<Event xmlns="urn:events"><System><Provider Name="Microsoft-Windows-Kernel-{provider}"/>'
            f'<EventID>{event}</EventID><EventRecordID>{100 + offset - index}</EventRecordID>'
            f'<TimeCreated SystemTime="2026-01-01T00:00:{second:02d}Z"/></System>'
            f'<EventData><Data Name="{name}">{value}</Data></EventData></Event>'
        )
    return ("<Events>" + "".join(events) + "</Events>").encode("utf-16")


def test_hibernate_hybrid_and_renumbering_keep_full_start():
    before = sleep_boot._full_start(_history("start", "0"))
    assert before == sleep_boot._full_start(_history("start", "0", "2", "1", offset=10))
    assert before != sleep_boot._full_start(_history("start", "0", second=3))


@pytest.mark.parametrize("kinds", [(), ("0",), ("start",), ("start", "0", "9"),
                                  ("start", "0", "0"), ("start", "2", "0")])
def test_incomplete_or_ambiguous_history(kinds):
    with pytest.raises(ValueError):
        sleep_boot._full_start(_history(*kinds))


def test_bad_order_and_unpaired_times():
    with pytest.raises(ValueError):
        sleep_boot._full_start(_history("start", "0", second=6))
    data = _history("start", "0").decode("utf-16").replace(">99<", ">100<")
    with pytest.raises(ValueError):
        sleep_boot._full_start(data.encode("utf-16"))


def test_unstable_session_is_unavailable(store, monkeypatch):
    grant(store)
    monkeypatch.setattr(sleep_boot, "_session_tag", Mock(side_effect=["a" * 16, "b" * 16]))
    store.boot = sleep_boot.identity
    assert store.status().problem == "hold boot identity unavailable"


@pytest.fixture(autouse=True)
def offline_startup(monkeypatch):
    monkeypatch.setattr(sleep_holds.sleep_boot, "prepare", MagicMock())


def test_runtime_provider_is_connected(monkeypatch):
    monkeypatch.setattr(sleep_boot, "_session_tag", lambda: "a" * 16)
    monkeypatch.setattr(sleep_boot, "_anchor", "b" * 16)
    assert sleep_holds._STORE._boot() == "a" * 16 + "b" * 16
