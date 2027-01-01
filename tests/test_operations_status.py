"""Synthetic-only coverage of the fixed Linux diagnostics collector."""

import os
from unittest.mock import patch

import pytest

from backend import operations_status as ops

SHA = "a" * 40
RUN = "b" * 32


def _block(unit):
    return (f"Id={unit}\nLoadState=loaded\nActiveState=active\n"
            f"StateChangeTimestampMonotonic=54321\nInvocationID={RUN}\nMainPID={os.getpid()}")


def _probe(argv, deadline, limit=4096):
    if argv[0] == "/usr/bin/systemctl":
        assert argv[1:3] == ("--user", "show")
        assert argv[-8:] == ops.SERVICES
        return "\n\n".join(map(_block, ops.SERVICES)).encode()
    assert argv[:len(ops._GIT)] == ops._GIT
    subcommand = argv[len(ops._GIT)]
    if subcommand == "rev-parse":
        if "--symbolic-full-name" in argv:
            return b"refs/heads/master\n"
        return (SHA + "\n").encode()
    return {"config": b"core.repositoryformatversion\n", "ls-files": b"H 100644 some\0",
            "status": b""}[subcommand]


@pytest.fixture
def synthetic(monkeypatch):
    monkeypatch.setattr(ops, "_read", _probe)
    monkeypatch.setattr(ops, "_marker", lambda: SHA)
    # Patch only this module's platform check, including on the Windows dev machine.
    with patch.object(ops, "sys") as platform:
        platform.platform = "linux"
        yield


def test_full_sanitized_response(synthetic):
    assert ops.collect_status(SHA) == {
        "checkout": SHA, "marker": SHA, "tracking": SHA, "startup": SHA,
        "branch_master": True, "tracked_clean": True,
        "services": {u: dict(state="active", transition_us=54321, run_id=RUN)
                     for u in ops.SERVICES},
    }


def test_partial_probe_and_unsupported_inputs(synthetic):
    with patch.object(ops, "_read", return_value=None):
        data = ops.collect_status("not a revision")
    assert data["startup"] is data["checkout"] is data["tracked_clean"] is None
    assert data["branch_master"] is None
    assert all(entry["state"] is None for entry in data["services"].values())


@pytest.mark.parametrize("cmd,reply,expected", [
    ("status", b" M private-name", False),
    ("status", None, None),
    ("config", b"filter.lfs.clean\n", None),
    ("ls-files", b"h 100644 ignored\0", None),
    ("ls-files", b"H 160000 submodule\0", None),
    ("ls-files", b"S 100644 sparse\0", None),
    ("ls-files", b"H 100644 truncated", None),
])
def test_incomplete_coverage_never_reports_clean(synthetic, cmd, reply, expected):
    def probe(argv, deadline, limit=4096):
        if cmd in argv:
            return reply
        assert "status" not in argv
        return _probe(argv, deadline, limit)

    with patch.object(ops, "_read", probe):
        assert ops._clean(100) is expected


def test_concurrent_change_invalidates_clean(synthetic):
    with patch.object(ops, "_marker", side_effect=[SHA, "c"*40]):
        assert ops.collect_status(SHA)["tracked_clean"] is None


def test_no_private_fields_or_stale_main_process(synthetic):
    main, guest, ambient, tunnel = ops.SERVICES[:4]
    probes = [
        _block(main).replace(f"MainPID={os.getpid()}", "MainPID=0"),
        _block(guest).replace(RUN, "private").replace("54321", "private"),
        _block(ambient).replace("loaded", "not-found"),
        _block(tunnel), _block(tunnel),
        _block("unknown.service"),
    ]
    with patch.object(ops, "_read", return_value="\n\n".join(probes).encode()):
        results = ops._services(100)
    assert set(results) == set(ops.SERVICES)
    assert results[guest] == dict(state="active", transition_us=None, run_id=None)
    assert results[ambient]["state"] is results[main]["state"] is results[tunnel]["state"] is None


def test_expired_budget_cannot_spawn():
    with patch.object(ops.os, "getuid", return_value=1000, create=True), \
         patch.object(ops.subprocess, "Popen") as popen:
        assert ops._read(ops._GIT, 0) is None
        popen.assert_not_called()
