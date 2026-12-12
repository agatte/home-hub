"""Liveness classification of exact Windows process handles.

Native coverage uses only a disposable child which exits normally; no test
terminates a real supervisor or invokes its launcher.
"""
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from backend.services.pc_agent import supervisor_recovery as recovery


@pytest.mark.parametrize(
    ("created", "wait", "expected", "should_wait"),
    [
        (123, recovery.WAIT_TIMEOUT, recovery.IdentityInspection.EXACT, True),
        (123, recovery.WAIT_OBJECT_0, recovery.IdentityInspection.ABSENT_OR_DIFFERENT, True),
        (123, 0xFFFFFFFF, recovery.IdentityInspection.INDETERMINATE, True),
        (123, 0x80, recovery.IdentityInspection.INDETERMINATE, True),
        (124, recovery.WAIT_OBJECT_0, recovery.IdentityInspection.ABSENT_OR_DIFFERENT, False),
        (None, recovery.WAIT_OBJECT_0, recovery.IdentityInspection.INDETERMINATE, False),
    ],
)
def test_inspection_uses_signaled_state_on_same_exact_handle(
    monkeypatch, created, wait, expected, should_wait,
):
    handle = 567
    kernel = SimpleNamespace(
        OpenProcess=Mock(return_value=handle),
        WaitForSingleObject=Mock(return_value=wait),
        CloseHandle=Mock(),
    )
    creation = Mock(return_value=created)
    monkeypatch.setattr(recovery.sys, "platform", "win32")
    monkeypatch.setattr(recovery.ctypes, "set_last_error", Mock(), raising=False)
    monkeypatch.setattr(recovery.WindowsRecoveryOperations, "_kernel32", staticmethod(lambda: kernel))
    monkeypatch.setattr(recovery.WindowsRecoveryOperations, "_creation_filetime", staticmethod(creation))
    identity = recovery.ProcessIdentity(42, 123)

    assert recovery.WindowsRecoveryOperations().inspect_identity(identity) is expected
    kernel.OpenProcess.assert_called_once_with(
        recovery.PROCESS_QUERY_LIMITED_INFORMATION | recovery.SYNCHRONIZE, False, 42,
    )
    creation.assert_called_once_with(handle)
    if should_wait:
        kernel.WaitForSingleObject.assert_called_once_with(handle, 0)
    else:
        kernel.WaitForSingleObject.assert_not_called()
    kernel.CloseHandle.assert_called_once_with(handle)


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (recovery.ERROR_INVALID_PARAMETER, recovery.IdentityInspection.ABSENT_OR_DIFFERENT),
        (5, recovery.IdentityInspection.INDETERMINATE),
        (0, recovery.IdentityInspection.INDETERMINATE),
    ],
)
def test_open_failure_does_not_infer_exit_from_access_denial(monkeypatch, error, expected):
    kernel = SimpleNamespace(
        OpenProcess=Mock(return_value=None),
        WaitForSingleObject=Mock(),
        CloseHandle=Mock(),
    )
    monkeypatch.setattr(recovery.sys, "platform", "win32")
    monkeypatch.setattr(recovery.ctypes, "set_last_error", Mock(), raising=False)
    monkeypatch.setattr(recovery.ctypes, "get_last_error", lambda: error, raising=False)
    monkeypatch.setattr(recovery.WindowsRecoveryOperations, "_kernel32", staticmethod(lambda: kernel))
    assert recovery.WindowsRecoveryOperations().inspect_identity(
        recovery.ProcessIdentity(42, 123),
    ) is expected
    kernel.WaitForSingleObject.assert_not_called()
    kernel.CloseHandle.assert_not_called()


@pytest.mark.skipif(sys.platform != "win32", reason="native Windows process handles")
def test_exited_process_with_retained_handle_is_not_live():
    ops = recovery.WindowsRecoveryOperations()
    child = subprocess.Popen(
        [sys.executable, "-I", "-B", "-c", "import sys; sys.stdin.buffer.read(1)"],
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        identity = ops.identity_for_pid(child.pid)
        assert identity is not None
        assert ops.inspect_identity(identity) is recovery.IdentityInspection.EXACT
        wrong = recovery.ProcessIdentity(identity.pid, identity.creation_filetime + 1)
        assert ops.inspect_identity(wrong) is recovery.IdentityInspection.ABSENT_OR_DIFFERENT
    finally:
        # Closing stdin lets this test's own child exit normally, even if an
        # assertion failed. The Popen object intentionally retains its handle.
        assert child.stdin is not None
        child.stdin.close()
        exit_code = child.wait(timeout=30)
    assert exit_code == 0
    assert ops.inspect_identity(identity) is recovery.IdentityInspection.ABSENT_OR_DIFFERENT

    # The normal recovery loop can now advance without requesting a kill.
    # Both consequential operations are replaced by inert recording mocks.
    inert = SimpleNamespace(
        inspect_identity=ops.inspect_identity,
        terminate_exact=Mock(side_effect=AssertionError("must not terminate an exited process")),
        kick_canonical_launcher=Mock(),
    )
    crumbs = Mock()
    assert recovery.recover_supervisor(
        identity, inert, crumbs, grace_seconds=0, verify_seconds=0,
    )
    inert.terminate_exact.assert_not_called()
    inert.kick_canonical_launcher.assert_called_once_with()
