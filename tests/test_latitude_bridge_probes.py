import json
import socket
import sys
import threading
import time
from pathlib import Path

import pytest

from scripts import latitude_bridge_probes as probes
from scripts.latitude_bridge_collector import State


def serve(response, delay=0):
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(1)
    port = listener.getsockname()[1]

    def run():
        try:
            conn, _ = listener.accept()
            with conn:
                conn.recv(1024)
                if delay:
                    time.sleep(delay)
                conn.sendall(response)
        except OSError:
            pass
        finally:
            listener.close()

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    return port, thread


def test_health_real_loopback(monkeypatch):
    body = b'{"status":"healthy","build_id":"1234abcd","private":"ignored"}'
    port, thread = serve(b"HTTP/1.0 200 OK\r\nContent-Length: " + str(len(body)).encode() + b"\r\n\r\n" + body)
    monkeypatch.setattr(probes, "_HEALTH_PORT", port)
    health, build = probes._health()
    thread.join(2)
    assert (health.value, build.value) == ("healthy", "1234abcd")


@pytest.mark.parametrize("response", [
    b"HTTP/1.0 302 Found\r\nLocation: http://example.invalid\r\n\r\n",
    b'HTTP/1.0 200 OK\r\n\r\n{"status":"healthy","status":"degraded"}',
    b'HTTP/1.0 200 OK\r\nContent-Length: 999\r\n\r\n{}',
    b"HTTP/1.0 200 OK\r\n\r\n" + b"x" * 70000,
], ids=['redirect', 'duplicate', 'truncated', 'oversize'])
def test_health_rejects_redirect_malformed_and_oversize(monkeypatch, response):
    port, thread = serve(response)
    monkeypatch.setattr(probes, "_HEALTH_PORT", port)
    assert probes._health()[0].state is not State.OK
    thread.join(2)


def test_health_deadline(monkeypatch):
    port, thread = serve(b"HTTP/1.0 200 OK\r\n\r\n{}", delay=0.2)
    monkeypatch.setattr(probes, "_HEALTH_PORT", port)
    monkeypatch.setattr(probes, "_TIMEOUT", 0.05)
    start = time.monotonic()
    assert probes._health()[0].state is not State.OK
    assert time.monotonic() - start < 1
    thread.join(2)


def test_snapshot_unknowns_and_stale(monkeypatch, tmp_path):
    monkeypatch.setattr(probes, "_health", lambda: (probes.P(State.UNAVAILABLE), probes.P(State.UNAVAILABLE)))
    cfg = probes.Config(str(tmp_path), str(tmp_path), str(tmp_path / "systemctl"), str(tmp_path))
    data = json.loads(probes.collect_status(cfg))["data"]
    assert all(data[k] == "unknown" for k in ("head", "upstream", "tracked_clean", "origin_matches", "tracking_matches"))
    from datetime import datetime, timedelta, timezone
    from scripts import latitude_bridge_protocol as protocol
    payload = probes.collect_status(cfg)
    with pytest.raises(protocol.ProtocolError):
        protocol.project(b"status.v1", payload, now=datetime.now(timezone.utc) + timedelta(minutes=6))


@pytest.mark.skipif(sys.platform != "linux", reason="native Linux descriptor and subprocess behavior")
def test_native_files_and_subprocess(tmp_path, monkeypatch):
    (tmp_path / ".last-deployed-sha").write_text("a" * 40 + "\n")
    (tmp_path / "travel-mode").write_text("")
    assert probes._marker(str(tmp_path)).value == "a" * 40
    assert probes._lifecycle(str(tmp_path), "travel-mode").value is True
    assert probes._lifecycle(str(tmp_path), "returning-home").value is False
    (tmp_path / "returning-home").symlink_to(tmp_path / "travel-mode")
    assert probes._lifecycle(str(tmp_path), "returning-home").state is not State.OK
    helper = tmp_path / "helper"
    helper.write_text("#!/bin/sh\nprintf 'active\\n'\n")
    helper.chmod(0o700)
    cfg = probes.Config(str(tmp_path), str(tmp_path), str(helper), str(tmp_path))
    assert probes._service(cfg).value == "active"
    helper.write_text("#!/bin/sh\nexec sleep 2\n")
    monkeypatch.setattr(probes, "_TIMEOUT", 0.05)
    assert probes._service(cfg).state is State.TIMEOUT
    helper.write_text("#!/bin/sh\nexec head -c 5000 /dev/zero\n")
    assert probes._service(cfg).state is State.INVALID


@pytest.mark.parametrize("initial,cleanup_fault,expected", [
    (State.OK, "close", State.FAILED),
    (State.TIMEOUT, "kill", State.TIMEOUT),
    (State.TIMEOUT, "wait", State.TIMEOUT),
    (State.INVALID, "close", State.INVALID),
    (State.FAILED, "poll", State.FAILED),
    (State.OK, None, State.OK),
])
def test_subprocess_cleanup_preserves_probe_outcome(monkeypatch, initial, cleanup_fault, expected):
    from types import SimpleNamespace
    calls = []

    class Process:
        stdout = SimpleNamespace(fileno=lambda: 21)

        def poll(self):
            calls.append("poll")
            if cleanup_fault == "poll":
                raise OSError("synthetic poll detail")
            return 0 if initial is State.OK else None

        def kill(self):
            calls.append("kill")
            if cleanup_fault == "kill":
                raise OSError("synthetic kill detail")

        def wait(self, timeout=None):
            calls.append(("wait", timeout))
            if cleanup_fault == "wait":
                raise OSError("synthetic wait detail")
            return 0

    def close():
        calls.append("close")
        if cleanup_fault == "close":
            raise OSError("synthetic close detail")

    proc = Process()
    proc.stdout = SimpleNamespace(fileno=lambda: 21, close=close)

    class Selector:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def register(self, *args):
            pass

        def select(self, *args):
            if initial is State.FAILED:
                raise OSError("synthetic select detail")
            return [] if initial is State.TIMEOUT else [True]

    chunks = iter([b"active\n", b""])
    def read(fd, size):
        return b"x" * 4097 if initial is State.INVALID else next(chunks)

    monkeypatch.setattr(probes, "sys", SimpleNamespace(platform="linux"))
    monkeypatch.setattr(probes, "os", SimpleNamespace(read=read))
    monkeypatch.setattr(probes.subprocess, "Popen", lambda *a, **k: proc)
    monkeypatch.setattr(probes.selectors, "DefaultSelector", Selector)
    result = probes._run(["fixture"], {})
    assert result.state is expected
    assert result.value == (b"active\n" if expected is State.OK else None)
    assert "close" in calls
    assert any(isinstance(c, tuple) and c[0] == "wait" for c in calls)
    assert all(c[1] is not None for c in calls if isinstance(c, tuple))
    if initial is not State.OK:
        assert "kill" in calls


def test_git_refs_loose_packed_and_detached(monkeypatch):
    files = {
        "HEAD": b"ref: refs/heads/master\n",
        "refs/heads/master": b"a" * 40 + b"\n",
        "packed-refs": b"# pack-refs with: peeled fully-peeled sorted\n"
                       + b"b" * 40 + b" refs/remotes/origin/master\n",
    }
    monkeypatch.setattr(probes, "_git_file", lambda r, n, l: probes.P(State.OK, files.get(n)))
    head, upstream, branch = probes._git_refs("/fixture")
    assert (head.value, upstream.value, branch.value) == ("a" * 40, "b" * 40, True)
    files["HEAD"] = b"c" * 40 + b"\n"
    assert probes._git_refs("/fixture")[2].value is False
    files["HEAD"] = b"ref: refs/heads/topic\n"
    files["refs/heads/topic"] = b"d" * 40 + b"\n"
    assert probes._git_refs("/fixture")[0].value == "d" * 40
    assert probes._git_refs("/fixture")[2].value is False


@pytest.mark.parametrize("value", [
    b"ref: refs/heads/../../secret\n", b"ref: refs/heads/.hidden\n",
    b"ref: refs/heads/a.lock\n", b"ref: refs/heads/a//b\n",
    b"ref: refs/heads/a\nextra\n", b"ref: refs/heads/master",
    b"ref: refs/remotes/origin/master\n", b"bad\n",
])
def test_git_invalid_head_does_not_open_dynamic_path(monkeypatch, value):
    calls = []
    def read(repo, name, limit):
        calls.append(name)
        return probes.P(State.OK, value if name == "HEAD" else None)
    monkeypatch.setattr(probes, "_git_file", read)
    assert probes._git_refs("/fixture")[0].state is not State.OK
    assert set(calls) <= {"HEAD", "refs/remotes/origin/master", "packed-refs"}


@pytest.mark.parametrize("packed", [
    b"a" * 40 + b" refs/remotes/origin/master\n" + b"b" * 40
    + b" refs/remotes/origin/master\n",
    b"bad refs/remotes/origin/master\n",
    b"^" + b"a" * 40 + b"\n",
    b"a" * 40 + b" refs/remotes/origin/master",
])
def test_git_malformed_packed_refs(monkeypatch, packed):
    files = {"HEAD": b"a" * 40 + b"\n", "packed-refs": packed}
    monkeypatch.setattr(probes, "_git_file", lambda r, n, l: probes.P(State.OK, files.get(n)))
    assert probes._git_refs("/fixture")[1].state is not State.OK


def test_git_loose_error_does_not_fall_back(monkeypatch):
    def read(repo, name, limit):
        if name == "HEAD":
            return probes.P(State.OK, b"ref: refs/heads/master\n")
        if name == "refs/heads/master":
            return probes.P(State.FAILED)
        return probes.P(State.OK, b"b" * 40 + b" refs/heads/master\n")
    monkeypatch.setattr(probes, "_git_file", read)
    assert probes._git_refs("/fixture")[0].state is State.FAILED


def test_git_changed_ref_invalidates_batch(monkeypatch):
    reads = 0
    def read(repo, name, limit):
        nonlocal reads
        if name == "HEAD":
            reads += 1
            return probes.P(State.OK, (b"a" if reads == 1 else b"b") * 40 + b"\n")
        return probes.P(State.OK, None)
    monkeypatch.setattr(probes, "_git_file", read)
    assert all(p.state is State.INVALID for p in probes._git_refs("/fixture"))


@pytest.mark.skipif(sys.platform != "linux", reason="native Linux descriptor behavior")
def test_git_native_descriptor_boundary(tmp_path):
    repo = tmp_path / "repo"
    git = repo / ".git"
    (git / "refs" / "heads").mkdir(parents=True)
    (git / "HEAD").write_bytes(b"ref: refs/heads/master\n")
    (git / "refs" / "heads" / "master").write_bytes(b"a" * 40 + b"\n")
    (git / "packed-refs").write_bytes(b"b" * 40 + b" refs/remotes/origin/master\n")
    head, upstream, branch = probes._git_refs(str(repo))
    assert (head.value, upstream.value, branch.value) == ("a" * 40, "b" * 40, True)
    (git / "refs" / "heads" / "master").unlink()
    (git / "refs" / "heads" / "master").symlink_to(git / "HEAD")
    assert probes._git_refs(str(repo))[0].state is not State.OK
    (git / "refs" / "heads" / "master").unlink()
    (git / "refs" / "heads" / "master").write_bytes(b"x" * 65)
    assert probes._git_refs(str(repo))[0].state is not State.OK


@pytest.mark.parametrize("suffix, expected", [
    (b"", (True, True)),
    (b"remote.origin.url\nhttps://evil.invalid/repo\0", (None, None)),
    (b"include.path\n/private/path\0", (None, None)),
    (b"includeif.gitdir:foo.path\n/private/path\0", (None, None)),
    (b"extensions.worktreeconfig\ntrue\0", (None, None)),
    (b"url.https://evil.invalid/.insteadof\nhttps://github.com/\0", (None, None)),
])
def test_local_config_parser_boundary(monkeypatch, suffix, expected):
    from types import SimpleNamespace
    output = (b"core.repositoryformatversion\n0\0core.bare\nfalse\0"
              b"remote.origin.url\ngit@github.com:agatte/home-hub.git\0"
              b"remote.origin.fetch\n+refs/heads/*:refs/remotes/origin/*\0"
              b"branch.master.remote\norigin\0branch.master.merge\nrefs/heads/master\0")
    def run(argv, **kw):
        assert argv[:7] == ["/usr/bin/git", "config", "--file", "-",
                            "--no-includes", "--null", "--get-regexp"]
        assert kw["cwd"] == "/" and kw["timeout"] == 1.0
        assert kw["env"]["GIT_CONFIG_GLOBAL"] == "/dev/null"
        assert kw["env"]["GIT_CONFIG_NOSYSTEM"] == "1"
        assert kw["input"] == b"fixture"
        return SimpleNamespace(returncode=0, stdout=output + suffix)
    monkeypatch.setattr(probes.subprocess, "run", run)
    assert tuple(p.value for p in probes._parse_local_config(b"fixture")) == expected


@pytest.mark.skipif(sys.platform != "linux", reason="native Git parser")
def test_native_config_parser_no_includes(tmp_path):
    source = (b"[core]\nrepositoryformatversion=0\nbare=false\n"
              b"[remote \"origin\"]\nurl=git@github.com:agatte/home-hub.git\n"
              b"fetch=+refs/heads/*:refs/remotes/origin/*\n"
              b"[branch \"master\"]\nremote=origin\nmerge=refs/heads/master\n")
    assert tuple(p.value for p in probes._parse_local_config(source)) == (True, True)
    assert probes._parse_local_config(source.replace(b"agatte/home-hub", b"other/repo"))[0].value is False
    assert probes._parse_local_config(source.replace(b"merge=refs/heads/master", b"merge=refs/heads/topic"))[1].value is False
    external = tmp_path / "untrusted-config"
    external.write_bytes(b"[remote \"origin\"]\nurl=secret\n")
    included = source + b"[include]\npath=" + str(external).encode() + b"\n"
    assert all(p.state is not State.OK for p in probes._parse_local_config(included))
    assert all(p.state is not State.OK for p in probes._parse_local_config(source + b"[broken\n"))
    assert all(p.state is not State.OK for p in probes._parse_local_config(b"x" * 16385))


def test_positive_git_metadata_never_implies_tracked_clean(monkeypatch, tmp_path):
    positive = probes.P(State.OK, True)
    sha = probes.P(State.OK, "a" * 40)
    monkeypatch.setattr(probes, "_git_refs", lambda _: (sha, sha, positive))
    monkeypatch.setattr(probes, "_git_local_config", lambda *_: (positive, positive))
    monkeypatch.setattr(probes, "_marker", lambda _: sha)
    monkeypatch.setattr(probes, "_lifecycle", lambda *_: probes.P(State.OK, False))
    monkeypatch.setattr(probes, "_service", lambda _: probes.P(State.OK, "active"))
    monkeypatch.setattr(
        probes, "_health",
        lambda: (probes.P(State.OK, "healthy"), probes.P(State.OK, "aaaaaaaa")),
    )
    cfg = probes.Config(str(tmp_path), str(tmp_path), "/usr/bin/systemctl", str(tmp_path))
    data = json.loads(probes.collect_status(cfg))["data"]
    assert data["head"] == data["upstream"] == data["marker"] == "a" * 40
    assert data["branch_matches"] is data["origin_matches"] is data["tracking_matches"] is True
    assert data["tracked_clean"] == "unknown"

