"""Phase1 local read primitives, isolated from release execution imports.

Implementations retained from the reviewed observations candidate. No release
admission, submission, writer or launcher is imported. Installation owns config.
"""

from dataclasses import dataclass
import json
import re
import socket
import subprocess
import sys
import time

from scripts import latitude_bridge_journal_reader as journal_reader
from scripts import latitude_bridge_probes as probes

SURFACES = ("/health", "/api/readiness")
ENV = dict(journal_reader._ENV, GIT_CONFIG_NOSYSTEM="1",
           GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_SYSTEM="/dev/null",
           GIT_OPTIONAL_LOCKS="0", GIT_TERMINAL_PROMPT="0",
           GIT_NO_REPLACE_OBJECTS="1", XDG_CONFIG_HOME="/nonexistent")
SERVICE_PROPERTIES = ("Id", "LoadState", "ActiveState", "SubState", "InvocationID",
                      "MainPID", "ActiveEnterTimestampMonotonic")

def _require(condition):
    if not condition:
        raise ValueError("release observations unavailable")

def _sha(value):
    return (type(value) is str and re.fullmatch(r"[0-9a-f]{40}", value) is not None
            and value != "0" * 40)

@dataclass(frozen=True)
class Inventory:
    sha: str
    files: tuple
    entries: tuple

def _run(argv, env):
    """Reuse bounded concurrent stderr/stdout drain (1 MiB, 3 s + cleanup).

    Only internal fixed-command methods call this; no requester argv exists.
    The separately verified manager supplies hard descendant/crash containment.
    """
    _require(sys.platform == "linux")
    process = None
    try:
        process = subprocess.Popen(argv, cwd="/", env=env, shell=False,
                                   stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                   stderr=subprocess.PIPE, close_fds=True)
        return journal_reader._drain(process, time.monotonic() + 3)
    finally:
        if process is not None:
            try:
                if process.poll() is None:
                    process.kill()
                process.wait(timeout=.25)
            finally:
                process.stdout.close()
                process.stderr.close()

def _json(raw):
    _require(type(raw) is bytes and 0 < len(raw) <= 65536)
    return json.loads(raw, object_pairs_hook=probes._pairs,
                      parse_constant=lambda _: _require(False))

def _http(path):
    """Fixed direct IPv4 localhost GET; no proxy, redirect, auth or credentials."""
    _require(path in SURFACES)
    deadline = time.monotonic() + 2
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(2)
        sock.connect(("127.0.0.1", 8000))
        sock.settimeout(max(.001, deadline - time.monotonic()))
        sock.sendall(("GET " + path + " HTTP/1.0\r\nHost: 127.0.0.1\r\n"
                      "Connection: close\r\n\r\n").encode("ascii"))
        raw = bytearray()
        while True:
            _require(time.monotonic() < deadline)
            sock.settimeout(max(.001, deadline - time.monotonic()))
            part = sock.recv(min(8192, 65537 - len(raw)))
            if not part:
                break
            raw.extend(part)
            _require(len(raw) <= 65536)
    header, body = bytes(raw).split(b"\r\n\r\n", 1)
    lines = header.split(b"\r\n")
    _require(re.fullmatch(rb"HTTP/1\.[01] 200(?: [^\r\n]*)?", lines[0]))
    headers = {}
    for line in lines[1:]:
        key, value = line.split(b":", 1)
        key, value = key.lower(), value.strip()
        _require(key not in headers and re.fullmatch(rb"[a-z0-9-]+", key))
        headers[key] = value
    _require(b"transfer-encoding" not in headers
             and b"content-length" in headers
             and re.fullmatch(rb"[0-9]{1,6}", headers[b"content-length"])
             and int(headers[b"content-length"]) == len(body))
    return _json(body)


class LocalReads:
    """Fixed read-only commands; config belongs to the protected publisher."""

    def __init__(self, config):
        self.c = config

    def git(self, *args):
        return _run(("/usr/bin/git", "--no-pager", "--no-replace-objects",
                     "-C", self.c.repository, *args), dict(ENV))

    def service(self):
        env = dict(ENV, XDG_RUNTIME_DIR=self.c.runtime_directory,
                   DBUS_SESSION_BUS_ADDRESS="unix:path=" + self.c.runtime_directory + "/bus")
        raw = _run(("/usr/bin/systemctl", "--user", "show", "home-hub.service",
                    "--no-pager", "--property=" + ",".join(SERVICE_PROPERTIES)), env)
        _require(len(raw) <= 4096)
        result = {}
        for line in raw.decode("ascii").splitlines():
            key, sep, value = line.partition("=")
            _require(sep and key in SERVICE_PROPERTIES and key not in result)
            result[key] = value
        _require(set(result) == set(SERVICE_PROPERTIES)
                 and result["Id"] == "home-hub.service" and result["LoadState"] == "loaded"
                 and result["ActiveState"] == "active" and result["SubState"] == "running"
                 and re.fullmatch(r"[0-9a-f]{32}", result["InvocationID"])
                 and result["InvocationID"] != "0" * 32
                 and re.fullmatch(r"[1-9][0-9]{0,9}", result["MainPID"])
                 and re.fullmatch(r"[1-9][0-9]{0,19}", result["ActiveEnterTimestampMonotonic"]))
        return result

    def http(self, path):
        return _http(path)
