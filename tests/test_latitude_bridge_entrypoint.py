"""Entrypoint behavior with synthetic identities and no live probes."""

import os
import subprocess
import sys
from types import SimpleNamespace

import pytest

from scripts import latitude_bridge_entrypoint as entry


@pytest.fixture
def harness(monkeypatch, capsysbinary):
    config = SimpleNamespace(reader_uid=41, publisher_uid=42)
    monkeypatch.setattr(entry.sys, "platform", "linux")
    monkeypatch.setattr(entry.sys, "argv", ["entry"])
    monkeypatch.setattr(entry, "_config", lambda: config)
    monkeypatch.setattr(entry.os, "geteuid", lambda: 41, raising=False)
    monkeypatch.setattr(entry.storage, "handle_read", lambda *a, **k: b'{"ok":true}\n')
    def read(config, command, **kwargs):
        if command not in (b"status.v1", b"status.v2", b"journal-summary.v1"):
            return entry._FAILURE
        return entry.storage.handle_read(config, command, now=kwargs["now"])
    monkeypatch.setattr(entry.policy, "handle_read", read)
    return capsysbinary


@pytest.mark.parametrize("command", ["", "status.v1 extra", "status.v1\n", "é", "x" * 100])
def test_reader_rejects_uniformly(harness, monkeypatch, command):
    monkeypatch.setenv("SSH_ORIGINAL_COMMAND", command)
    assert entry.main() == 1
    assert harness.readouterr().out == entry._FAILURE


def test_reader_and_extra_arguments(harness, monkeypatch):
    monkeypatch.setenv("SSH_ORIGINAL_COMMAND", "status.v1")
    assert entry.main() == 0
    assert harness.readouterr().out == b'{"ok":true}\n'
    monkeypatch.setattr(entry.sys, "argv", ["entry", "status.v1"])
    assert entry.main() == 1
    assert harness.readouterr().out == entry._FAILURE


def test_publisher_ignores_ssh_and_composes_fixed_publisher(harness, monkeypatch):
    calls = []
    monkeypatch.setattr(entry.os, "geteuid", lambda: 42, raising=False)
    monkeypatch.setenv("SSH_ORIGINAL_COMMAND", "journal-summary.v1")
    observed = []
    monkeypatch.setenv("HOME", "/untrusted-home")
    monkeypatch.setenv("XDG_RUNTIME_DIR", "/untrusted-runtime")
    monkeypatch.setenv("DBUS_SESSION_BUS_ADDRESS", "unix:path=/untrusted-bus")
    def publish(config, probe_config, storage):
        calls.append(config)
        observed.append(probe_config)
        assert storage is entry.storage
        return True
    monkeypatch.setattr(entry.publisher, "publish", publish)
    assert entry.main() == 0
    assert calls == [entry._config()]
    assert observed == [entry.probes.Config(
        "/home/anthony/home-hub", "/home/anthony/.local/state/home-hub",
        "/usr/bin/systemctl", "/run/user/42")]
    assert harness.readouterr().out == entry._SUCCESS


def test_failure_does_not_disclose_exception(harness, monkeypatch):
    monkeypatch.setenv("SSH_ORIGINAL_COMMAND", "status.v1")
    def fail(*args, **kwargs):
        raise RuntimeError("private diagnostic")
    monkeypatch.setattr(entry.storage, "handle_read", fail)
    assert entry.main() == 1
    captured = harness.readouterr()
    assert captured.out == entry._FAILURE and captured.err == b""


@pytest.mark.skipif(sys.platform != "linux", reason="native Linux subprocess fixture")
def test_isolated_subprocess_wrapper(tmp_path):
    # Disposable installed-layout simulation; dummy modules perform no host I/O.
    root = tmp_path / "lib"
    package = root / "scripts"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text("")
    (package / "latitude_bridge_linux.py").write_text(
        "def handle_read(c, command, **kw): return b'{\"fixture\":true}\\n'\n")
    (package / "latitude_bridge_probes.py").write_text("")
    (package / "latitude_bridge_read_publisher.py").write_text("")
    (package / "latitude_bridge_read_policy.py").write_text(
        'def handle_read(c, command, **kw): return kw["storage"].handle_read(c, command)\n')
    source = open(entry.__file__, encoding="utf-8").read()
    source = source.replace('"/opt/homehub-bridge/lib"', repr(str(root)))
    source = source.replace('config = _config()',
                            'config = type("C", (), {"reader_uid": os.geteuid(), "publisher_uid": -1})()')
    wrapper = tmp_path / "entry.py"
    wrapper.write_text(source, encoding="utf-8")
    env = {"SSH_ORIGINAL_COMMAND": "status.v1", "PYTHONPATH": str(tmp_path / "evil")}
    result = subprocess.run([sys.executable, "-I", str(wrapper)], env=env, capture_output=True, check=False)
    assert result.returncode == 0
    assert result.stdout == b'{"fixture":true}\n' and result.stderr == b""

@pytest.mark.parametrize("publisher_uid", [1000, 12345])
def test_protected_config_accepts_verified_nonroot_publisher(publisher_uid):
    import json
    config = entry._decode_config(json.dumps({
        "publisher_uid": publisher_uid, "reader_uid": 12346, "reader_gid": 12347,
    }).encode("ascii"))
    assert config.publisher_uid == publisher_uid
    assert config.reader_uid == 12346 and config.reader_gid == 12347


@pytest.mark.parametrize("payload", [
    b'{"publisher_uid":0,"reader_uid":41,"reader_gid":42}',
    b'{"publisher_uid":41,"reader_uid":41,"reader_gid":42}',
    b'{"publisher_uid":true,"reader_uid":41,"reader_gid":42}',
    b'{"publisher_uid":4294967295,"reader_uid":41,"reader_gid":42}',
    b'{"publisher_uid":1000,"reader_uid":41,"reader_gid":0}',
    b'{"publisher_uid":1000,"reader_uid":41,"reader_gid":42,"home":"/tmp"}',
    b'{"publisher_uid":1000,"publisher_uid":1001,"reader_uid":41,"reader_gid":42}',
])
def test_protected_config_rejects_invalid_identity_or_path_override(payload):
    with pytest.raises(ValueError):
        entry._decode_config(payload)


@pytest.mark.parametrize("broken", [None, "raise RuntimeError('private import detail')",
                                    "this is not valid Python !!!"])
def test_isolated_startup_failure_has_fixed_response(tmp_path, broken):
    root = tmp_path / "lib"
    package = root / "scripts"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text("", encoding="utf-8")
    if broken is not None:
        (package / "latitude_bridge_linux.py").write_text(broken, encoding="utf-8")
    source = open(entry.__file__, encoding="utf-8").read()
    source = source.replace('"/opt/homehub-bridge/lib"', repr(str(root)))
    wrapper = tmp_path / "entry.py"
    wrapper.write_text(source, encoding="utf-8")
    result = subprocess.run([sys.executable, "-I", str(wrapper)], capture_output=True,
                            check=False, timeout=5)
    assert result.returncode == 1
    assert result.stdout == entry._FAILURE and result.stderr == b""
