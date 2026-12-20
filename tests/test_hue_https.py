"""Offline Hue TLS proof. Only an ephemeral loopback server sees synthetic data."""
import asyncio
from contextlib import asynccontextmanager
from hashlib import sha256
from http.server import BaseHTTPRequestHandler
import json
import logging
import os
from pathlib import Path
import shutil
import socket
from socketserver import ThreadingTCPServer
import ssl
import subprocess
import sys
from threading import Event, Thread
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpcore
import httpx
import pytest

from backend.services import hue_transport as transport
from backend.services import hue_v2_service
from backend.services.hue_service import HueService
from backend.services.hue_v2_service import HueV2Service
from scripts import check_hue_https as preflight

IP = "10.252.218.11"
ID = "abcd00fffe123456"
OTHER = "beef00fffe123456"
KEY = "synthetic-transport-test"
LIGHTS = f"/api/{KEY}/lights"
V2 = "/clip/v2/resource"
SSE = "/eventstream/clip/v2"
SETTINGS = SimpleNamespace(HUE_BRIDGE_IP=IP, HUE_USERNAME=KEY, HUE_BRIDGE_ID="")


def _rid(n):
    return f"b1b10000-0000-4000-8000-{n:012x}"


def test_only_public_hue_roots(monkeypatch):
    monkeypatch.setenv("SSL_CERT_FILE", "not-a-real-store")
    context = transport._context()
    assert context.verify_mode == ssl.CERT_REQUIRED and context.check_hostname
    assert context.hostname_checks_common_name
    assert transport._context(discovery=True).verify_mode == ssl.CERT_REQUIRED
    assert context.minimum_version >= ssl.TLSVersion.TLSv1_2
    assert {sha256(cert).hexdigest() for cert in context.get_ca_certs(binary_form=True)} == {
        "f0bd8e6509e82f774d63bc009d5388c969fe3dcf7d6d541d6351b72b898d8acf",
        "d8b89448b2af8e1676185ac07219ee9dcbc8f01c122a026a2a4b7b5cfe0328b8",
    }


@pytest.fixture(scope="module")
def certs(tmp_path_factory):
    # The application does not need this tool. Fresh synthetic certificates
    # keep test-only keys out of Git and allow real validity/hostname checks.
    exe = shutil.which("openssl")
    if not exe and sys.platform == "win32":
        git_ssl = Path(os.environ["ProgramFiles"]) / "Git/usr/bin/openssl.exe"
        if git_ssl.is_file():
            exe = str(git_ssl)
    if not exe:
        pytest.skip("OpenSSL 3 CLI required for the loopback TLS proof")
    root = tmp_path_factory.mktemp("hue-local-tls")
    def issue(name, cn, ca=None, san=None):
        # A previous test may have initialized subprocess instrumentation.
        # Keep even synthetic identities out of its command breadcrumbs.
        config = root / f"{name}.cnf"
        options = "[req]\nprompt=no\ndistinguished_name=dn\n"
        if san:
            options += "x509_extensions=names\n"
        options += f"[dn]\nCN={cn}\n"
        if san:
            options += f"[names]\nsubjectAltName=DNS:{san}\n"
        config.write_text(options, encoding="ascii")
        args = [
            exe, "req", "-config", str(config), "-new", "-x509", "-nodes",
            "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1", "-days", "2",
            "-out", f"{name}.pem", "-keyout", f"{name}.key",
        ]
        if ca:
            args += ["-CA", f"{ca}.pem", "-CAkey", f"{ca}.key",
                     "-addext", "basicConstraints=critical,CA:FALSE",
                     "-addext", "extendedKeyUsage=serverAuth"]
        else:
            args += ["-addext", "basicConstraints=critical,CA:TRUE",
                     "-addext", "keyUsage=critical,keyCertSign,cRLSign"]
        subprocess.run(
            args, cwd=root, check=True, timeout=10, capture_output=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )

    issue("test-ca", "SyntheticRoot")
    issue("other-ca", "SyntheticRoot")
    issue("legacy", ID, "test-ca")
    issue("renewed", ID.upper(), "test-ca", ID)
    issue("different", OTHER, "test-ca")
    issue("mismatch", ID, "test-ca", OTHER)
    issue("wrong-cn", OTHER, "test-ca", ID)
    issue("invalid", "invalid", "test-ca")
    issue("unknown", ID, "other-ca")
    return root


class _BridgeHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def handle(self):
        try:
            super().handle()
        except (ConnectionError, ssl.SSLEOFError):
            pass  # Client refused a redirect or closed its event stream early.

    def do_GET(self):
        lab = self.server
        key = self.headers.get("hue-application-key")
        body = self.rfile.read(int(self.headers.get("Content-Length", "0")))
        data = json.loads(body) if body else None
        lab.requests.append((self.command, self.path, key, data, self.headers["Host"]))
        code, headers, content = 200, {}, {}
        if self.path == lab.redirect:
            code, headers = 307, {"Location": "https://elsewhere.invalid/api/redirect-private"}
        elif self.path == "/api/config":
            content = {"bridgeid": lab.reported_id}
        elif self.path == LIGHTS:
            content = {str(n): {"state": {"on": n % 2 == 1}} for n in range(1, 8)}
            if lab.mutate_v1:
                lab.mutate_v1(content)
            if lab.unauthorized:
                content = [{"error": {"type": 1, "description": "synthetic-private-error"}}]
            elif lab.missing == "v1":
                content.pop("5")
        elif self.path in {f"{LIGHTS}/{i}/state" for i in range(1, 7)} and self.command == "PUT":
            number = self.path.split("/")[-2]
            content = [{"success": {f"/lights/{number}/state/{k}": v}} for k, v in data.items()]
            if lab.partial:
                content = content[:-1]
        elif self.path == V2 + "/light" and key == KEY:
            rows = [{"id": _rid(n), "type": "light", "id_v1": f"/lights/{n}"}
                    for n in range(1, 8) if not (lab.missing == "v2" and n == 6)]
            content = {"data": rows, "errors": []}
            if lab.mutate_v2:
                lab.mutate_v2(content)
        elif (self.path in (V2 + "/light/" + _rid(2), V2 + "/light/" + _rid(7))
              and self.command == "PUT" and key == KEY):
            content = {"data": [{"rid": self.path.rsplit("/", 1)[1], "rtype": "light"}], "errors": []}
        elif self.path == SSE and self.headers.get("Accept") == "text/event-stream" and key == KEY:
            code = lab.stream_status
            if lab.stream_type is not None:
                headers["Content-Type"] = lab.stream_type if lab.missing != "sse" else "text/html"
            changes = [{"data": [{"type": "light", "id": _rid(1), "on": {"on": False}}]}]
            content = f"data: {json.dumps(changes)}\n\n".encode()
        else:
            code = 404
        if not isinstance(content, bytes):
            headers["Content-Type"] = "application/json"
            content = json.dumps(content).encode()
        self.send_response(206 if lab.partial_path == self.path else code)
        self.send_header("Content-Length", str(len(content)))
        for header, value in headers.items():
            self.send_header(header, value)
        if lab.disconnect:
            self.send_header("Connection", "close")
        self.end_headers()
        if self.path == SSE and lab.hold_stream is not None:
            lab.hold_stream.wait(timeout=5)
        self.wfile.write(content)

    do_PUT = do_GET


class _Server(ThreadingTCPServer):
    daemon_threads = True

    def __init__(self, root):
        self.root = root
        self.certs = ["legacy"]
        self.reported_id = ID.upper()
        self.requests, self.names, self.attempts = [], [], []
        self.redirect = self.missing = None
        self.mutate_v1 = self.mutate_v2 = None
        self.partial_path = None
        self.stream_status = 200
        self.stream_type = "Text/Event-Stream; charset=utf-8"
        self.hold_stream = None
        self.disconnect = self.unauthorized = self.partial = False
        super().__init__(("127.0.0.1", 0), _BridgeHandler)

    def get_request(self):
        raw, addr = super().get_request()
        name = self.certs[0]
        if len(self.certs) > 1:
            self.certs.pop(0)
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        if name != "missing":
            ctx.load_cert_chain(self.root / (name + ".pem"), self.root / (name + ".key"))
        ctx.set_servername_callback(lambda peer, sni, context: self.names.append(sni))
        return ctx.wrap_socket(raw, server_side=True), addr


@pytest.fixture
def lab(certs, tmp_path, monkeypatch):
    """Route only the expected synthetic RFC1918 TCP 443 destination to loopback."""
    monkeypatch.setattr(transport, "_ID_FILE", tmp_path / "private" / "id")
    monkeypatch.setattr(transport, "HUE_BRIDGE_ROOTS",
                        (certs / "test-ca.pem").read_text(encoding="ascii"))
    monkeypatch.setenv("SSL_CERT_FILE", str(certs / "other-ca.pem"))
    monkeypatch.setenv("HTTPS_PROXY", "http://127.0.0.1:1")
    monkeypatch.setenv("NO_PROXY", "")
    original_connect = socket.create_connection
    original_async = httpcore.AnyIOBackend.connect_tcp
    original_lookup = socket.getaddrinfo
    with _Server(certs) as server:
        def route(destination, *args, **kwargs):
            server.attempts.append(destination)
            if destination != (IP, 443):
                raise AssertionError("Unexpected network destination")
            return original_connect(server.server_address, *args, **kwargs)

        async def async_route(backend, host, port, *args, **kwargs):
            server.attempts.append((host, port))
            if (host, port) != (IP, 443):
                raise AssertionError("Unexpected async network destination")
            return await original_async(backend, *server.server_address, *args, **kwargs)

        def lookup(host, port, *args, **kwargs):
            if (host, port) != server.server_address:
                raise AssertionError("Unexpected host lookup")
            return original_lookup(host, port, *args, **kwargs)

        monkeypatch.setattr(socket, "create_connection", route)
        monkeypatch.setattr(httpcore.AnyIOBackend, "connect_tcp", async_route)
        monkeypatch.setattr(socket, "getaddrinfo", lookup)
        thread = Thread(target=server.serve_forever, args=(0.02,), daemon=True)
        thread.start()
        try:
            yield server
        finally:
            server.shutdown()
            thread.join(timeout=2)
            assert all(call == (IP, 443) for call in server.attempts)


@pytest.mark.asyncio
async def test_real_v1_v2_and_sse(lab, caplog):
    caplog.set_level(logging.DEBUG)
    v1, v2 = HueService(IP, KEY), HueV2Service(IP, KEY)
    try:
        await v1.connect()
        assert v1.secure and v1.bridge_id == ID
        assert transport._ID_FILE.read_text().strip() == ID
        assert lab.names == [None, ID]  # signed ID discovery then named TLS
        assert [r[1:3] for r in lab.requests] == [("/api/config", None), (LIGHTS, None)]
        lights = await v1.get_all_lights()
        assert lights[0]["on"] is True and len(lights) == 7
        v1._last_states["1"] = lights[0]
        assert await v1.set_light("1", {"bri": 24, "ct": 254, "transitiontime": 2})
        assert list(lab.requests[-1][3]) == ["bri", "sat", "ct", "transitiontime"]
        lab.partial = True
        assert not await v1.set_light("1", {"bri": 24, "on": False})
        assert len([r for r in lab.requests if r[0] == "PUT"]) == 2
        await v2.connect()
        assert v2.secure and v2.bridge_id == v1.bridge_id
        assert v2.v1_to_v2_id("2") == _rid(2)
        assert await v2.set_effect("2", "candle")
        assert lab.requests[-1][2:4] == (KEY, {"effects": {"effect": "candle"}})
        v1._inflight_until.clear()
        ws = AsyncMock()
        ws.broadcast.side_effect = asyncio.CancelledError
        with pytest.raises(asyncio.CancelledError):
            await asyncio.wait_for(v2.event_stream_loop(ws, v1), timeout=4)
        ws.broadcast.assert_awaited_once()
        assert not v1._v2_stream_active
        assert not v1._last_states["1"]["on"]
        assert lab.requests[-1][1:3] == (SSE, KEY)
        assert all(name == ID for name in lab.names[1:])
        assert all(req[4] == IP for req in lab.requests)
    finally:
        await v2.close()
        await v1.close()
    assert not v1.secure and not v2.secure
    assert v1.bridge_id is None and v2.bridge_id is None
    for secret in (IP, KEY, ID, SSE, V2, _rid(2)):
        assert secret not in caplog.text


@pytest.mark.parametrize("mutation", [
    "unknown", "invalid", "mismatch", "switch", "switch-after-config",
    "config", "expected", "redirect", "broken-file", "wrong-file", "missing", "wrong-cn",
])
def test_no_key_to_unverified_identity(lab, mutation):
    expected = ""
    if mutation in {"unknown", "invalid", "mismatch", "missing"}:
        lab.certs = [mutation]
    elif mutation == "wrong-cn":
        lab.certs = ["legacy", "wrong-cn"]
    elif mutation == "switch":
        lab.certs = ["legacy", "different"]
    elif mutation == "switch-after-config":
        lab.disconnect = True
        lab.certs = ["legacy", "legacy", "different"]
    elif mutation == "config":
        lab.reported_id = OTHER
    elif mutation == "expected":
        expected = OTHER
    elif mutation == "redirect":
        lab.redirect = "/api/config"
    else:
        transport._ID_FILE.parent.mkdir()
        transport._ID_FILE.write_text(OTHER if mutation == "wrong-file" else "")
        transport._ID_FILE.chmod(0o600)
    with pytest.raises((transport.HueTransportError, ssl.SSLError)):
        transport.HueBridge.connect(IP, KEY, expected)
    assert all(path == "/api/config" and header is None
               for _, path, header, _, _ in lab.requests)
    if mutation not in {"broken-file", "wrong-file"}:
        assert not transport._ID_FILE.exists()


@pytest.mark.parametrize("ip,key", [
    ("127.0.0.1", KEY), ("0.0.0.0", KEY), ("::1", KEY), ("169.254.169.254", KEY),
    ("1.1.1.1", KEY), ("192.168.1.1:443", KEY), ("http://10.0.0.1", KEY),
    ("bridge.local", KEY), ("10.1.1.1/other", KEY), ("10.1.1.1@else", KEY),
    (IP, ""), (IP, "../another"), (IP, "x\r\nkey:y"), (IP, "x?key=x"),
])
def test_bad_config_never_connects(ip, key, monkeypatch):
    monkeypatch.setattr(transport, "_read_id", lambda: pytest.fail("Read before validation"))
    with pytest.raises(transport.HueTransportError):
        transport.HueBridge.connect(ip, key)


@pytest.mark.asyncio
async def test_identity_continuity_and_renewal(lab):
    v1, v2 = HueService(IP, KEY), HueV2Service(IP, KEY)
    await v2.connect()
    assert not v2.secure and not lab.attempts
    await v1.connect()
    assert v1.secure
    await v1.close()
    lab.certs = ["renewed"]
    await v1.connect()
    assert v1.secure and lab.names == [None, ID, ID]
    await v1.close()
    previous = len(lab.requests)
    lab.certs = ["different"]
    await v1.connect()
    await v2.connect()
    assert not v1.secure and not v2.secure
    assert not v2._client and not v2._stream_client
    assert not await v1.set_light("1", {"on": True})
    assert len(lab.requests) == previous
    assert transport._read_id() == ID
    with pytest.raises(transport.HueTransportError):
        transport.confirmed_endpoint(IP, KEY, OTHER)


@pytest.mark.asyncio
async def test_wrong_signed_cn_cannot_reuse_matching_san_on_v2_or_sse(lab):
    v1 = HueService(IP, KEY)
    await v1.connect()
    await v1.close()
    endpoint = transport.confirmed_endpoint(IP, KEY, ID)
    lab.certs = ["wrong-cn"]
    before = len(lab.requests)
    async with endpoint.v2_client(KEY) as rest:
        with pytest.raises(httpx.ConnectError):
            await rest.get("/light")
    async with endpoint.v2_client(KEY, stream=True) as stream:
        with pytest.raises(httpx.ConnectError):
            await preflight._stream(stream)
    assert len(lab.requests) == before


@pytest.mark.asyncio
async def test_invalid_v2_identifier_never_normalizes_to_another_write(lab):
    v1, v2 = HueService(IP, KEY), HueV2Service(IP, KEY)
    try:
        await v1.connect()
        await v2.connect()
        before = len(lab.requests)
        assert not await v2.activate_scene("../light/uuid-2")
        v2._v1_to_v2["2"] = "../scene/uuid-2"
        assert not await v2.set_effect("2", "fire")
        assert len(lab.requests) == before
    finally:
        await v2.close()
        await v1.close()


@pytest.mark.asyncio
async def test_redirect_and_path_escape(lab, caplog):
    caplog.set_level(logging.DEBUG)
    v1, v2 = HueService(IP, KEY), HueV2Service(IP, KEY)
    try:
        await v1.connect()
        await v2.connect()
        assert v1.secure and v2.secure
        lab.redirect = LIGHTS + "/1/state"
        assert not await v1.set_light("1", {"on": True})
        lab.redirect = V2 + "/light/" + _rid(2)
        assert not await v2.set_effect("2", "fire")
        lab.redirect = SSE
        with pytest.raises(transport.HueTransportError):
            await preflight._stream(v2._stream_client)
        before = len(lab.requests)
        for path in (
            "https://elsewhere.invalid/light", f"http://{IP}/clip/v2/resource/light",
            f"https://{IP}:8443/clip/v2/resource/light", "/../../api/config",
            "/light?fake=key", "/scene/%2e%2e/unrelated",
        ):
            with pytest.raises(transport.HueTransportError):
                await v2._client.get(path)
        assert len(lab.requests) == before
        assert len([r for r in lab.requests if r[0] == "PUT"]) == 2
    finally:
        await v1.close()
        await v2.close()
    for private in (KEY, ID, IP, "/api/", "elsewhere.invalid", "redirect-private", V2, SSE):
        assert private not in caplog.text


@pytest.mark.parametrize("missing", [None, "v1", "v2", "sse", "auth", "mismatched", "root"])
def test_read_only_preflight(lab, missing, monkeypatch, capsys):
    monkeypatch.setitem(sys.modules, "backend.config", SimpleNamespace(settings=SETTINGS))
    lab.missing = missing
    lab.unauthorized = missing == "auth"
    if missing == "mismatched":
        lab.reported_id = OTHER
    if missing == "root":
        lab.certs = ["unknown"]
    assert preflight.main() == int(missing is not None)
    assert all(method == "GET" for method, *_ in lab.requests)
    assert not transport._ID_FILE.exists()
    out, err = capsys.readouterr()
    assert not err and out
    assert not any(item in out for item in (IP, KEY, ID, "synthetic-private-error", SSE, V2))


def test_setup_cancellation_and_resume(lab, monkeypatch):
    monkeypatch.setitem(sys.modules, "backend.config", SimpleNamespace(settings=SETTINGS))
    with monkeypatch.context() as blocked:
        blocked.setattr(preflight.asyncio, "run", lambda check: _cancel(check))
        assert preflight.main() == 130
    assert not transport._ID_FILE.exists()
    assert preflight.main() == 0


@pytest.mark.asyncio
@pytest.mark.parametrize(("status", "kind"), [
    (200, "text/html"), (206, "text/event-stream"), (200, None),
    (200, "text/event-stream-bogus"), (200, "text/event-stream; charset=utf-8, text/html"),
])
async def test_bad_stream_never_changes_polling_or_state(lab, status, kind):
    lab.stream_status, lab.stream_type = status, kind
    v1, v2 = HueService(IP, KEY), HueV2Service(IP, KEY)
    v1._last_states["1"] = {"on": True}
    ws = AsyncMock()
    try:
        await v1.connect()
        await v2.connect()
        assert v1.secure and v2.secure
        changes = await _one_stream(v1, v2, ws)
        assert changes == [False]
        assert v1._last_states["1"] == {"on": True}
        ws.broadcast.assert_not_awaited()
        assert not await preflight.check(SETTINGS)
    finally:
        await v2.close()
        await v1.close()


async def _one_stream(v1, v2, ws):
    """Wait for one stream attempt to finish, then stop before the next connection."""
    stopped = asyncio.Event()
    states = []
    original = v1.set_v2_stream_active

    def record(value):
        states.append(value)
        original(value)
        if not value:
            stopped.set()

    v1.set_v2_stream_active = record
    task = asyncio.create_task(v2.event_stream_loop(ws, v1))
    try:
        await asyncio.wait_for(stopped.wait(), timeout=1.5)
    finally:
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    return states


@pytest.mark.asyncio
@pytest.mark.parametrize("stalled", ["headers", "body"])
async def test_stalled_stream_reverts_to_polling(monkeypatch, stalled):
    closed = asyncio.Event()
    never = asyncio.Event()

    class StalledBody(httpx.AsyncByteStream):
        async def __aiter__(self):
            await never.wait()
            yield b"unreachable"

    @asynccontextmanager
    async def stream(*args, **kwargs):
        try:
            if stalled == "headers":
                await never.wait()
            yield httpx.Response(
                200, headers={"Content-Type": "text/event-stream"}, stream=StalledBody(),
                request=httpx.Request("GET", "https://offline.invalid/"),
            )
        finally:
            closed.set()

    monkeypatch.setattr(hue_v2_service, "_STREAM_SILENT_RECONNECT_SECONDS", 0.04)
    v1, v2, ws = HueService(IP, KEY), HueV2Service(IP, KEY), AsyncMock()
    v2._stream_client = SimpleNamespace(stream=stream)
    states = await _one_stream(v1, v2, ws)
    assert states == ([False] if stalled == "headers" else [True, False])
    assert closed.is_set() and not v1._v2_stream_active
    ws.broadcast.assert_not_awaited()


@pytest.mark.asyncio
async def test_real_reconnect_then_cancel_during_read(lab, monkeypatch):
    monkeypatch.setattr(hue_v2_service, "_STREAM_BACKOFF_INITIAL_SECONDS", 0.01)
    v1, v2, ws = HueService(IP, KEY), HueV2Service(IP, KEY), AsyncMock()
    states = []
    connected = asyncio.Event()
    blocked = Event()
    original = v1.set_v2_stream_active
    lab.stream_status = 206

    def record(active):
        original(active)
        states.append(active)
        if active:
            connected.set()
        else:
            lab.stream_status = 200
            lab.hold_stream = blocked

    v1.set_v2_stream_active = record
    task = None
    try:
        await v1.connect()
        await v2.connect()
        assert v2._stream_client.timeout.read == transport.STREAM_SILENCE_SECONDS == 90
        task = asyncio.create_task(v2.event_stream_loop(ws, v1))
        await asyncio.wait_for(connected.wait(), timeout=3)
        assert v1._v2_stream_active and not task.done()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await asyncio.wait_for(task, timeout=2)
        assert states == [False, True, False] and not v1._v2_stream_active
        assert [r[1] for r in lab.requests].count(SSE) == 2
        ws.broadcast.assert_not_awaited()
    finally:
        blocked.set()
        if task is not None and not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        await v2.close()
        await v1.close()


@pytest.mark.parametrize("payload", [
    None, [], {"data": []}, {"errors": [], "data": {}}, {"errors": [], "data": [None]},
    {"errors": [], "data": [{"id": None, "type": "light"}]},
    {"errors": [], "data": [{"id": "x" * 36, "type": "light"}]},
])
def test_invalid_inventory_raises_generic_value_error(payload):
    with pytest.raises(ValueError, match="^Invalid Hue ") as error:
        transport.validated_light_resources(payload)
    assert type(error.value) is ValueError


@pytest.mark.parametrize("on", [None, "true", 0, 1, "missing"])
def test_preflight_needs_actual_power_before_v2(lab, monkeypatch, on):
    monkeypatch.setitem(sys.modules, "backend.config", SimpleNamespace(settings=SETTINGS))

    def mutate(lights):
        lights["3"]["state"] = {} if on == "missing" else {"on": on}

    lab.mutate_v1 = mutate
    assert preflight.main() == 1
    assert [request[1] for request in lab.requests] == ["/api/config", LIGHTS]
    assert not transport._ID_FILE.exists()


@pytest.mark.parametrize("mutate", [
    lambda body: body.update(errors=[{"type": "error"}]),
    lambda body: body.pop("errors"),
    lambda body: body["data"][6].update(id="malformed"),
    lambda body: body["data"][6].update(id=_rid(7).upper()),
    lambda body: body["data"][6].update(id="00000000-0000-0000-0000-000000000000"),
    lambda body: body["data"][6].update(id_v1="/lights/01"),
    lambda body: body["data"][6].update(id_v1="/lights/0"),
    lambda body: body["data"][6].update(id_v1="/lights/7/other"),
    lambda body: body["data"][6].update(id_v1="/lights/12345678901"),
    lambda body: body["data"][6].update(id_v1="/lights/٣"),
    lambda body: body["data"][6].update(id_v1=None),
    lambda body: body["data"][6].update(id_v1="/lights/3"),
    lambda body: body["data"][6].update(type="scene"),
    lambda body: body["data"].append({"type": "light", "id": _rid(5)}),
    lambda body: body["data"].extend([{"type": "light", "id": _rid(8)}] * 2),
])
def test_invalid_resource_anywhere_stops_preflight_before_sse(lab, monkeypatch, mutate):
    monkeypatch.setitem(sys.modules, "backend.config", SimpleNamespace(settings=SETTINGS))
    lab.mutate_v2 = mutate
    assert preflight.main() == 1
    assert lab.requests[-1][1] == V2 + "/light"
    assert all(request[0] == "GET" for request in lab.requests)
    assert not transport._ID_FILE.exists()


def test_preflight_permits_distinct_v2_only_resources(lab, monkeypatch):
    monkeypatch.setitem(sys.modules, "backend.config", SimpleNamespace(settings=SETTINGS))
    lab.mutate_v2 = lambda body: body["data"].append({"type": "light", "id": _rid(8)})
    assert preflight.main() == 0
    assert lab.requests[-1][1] == SSE
    assert not transport._ID_FILE.exists()


def test_no_id_saved_for_failed_authorization(lab):
    lab.unauthorized = True
    with pytest.raises(transport.HueTransportError):
        transport.HueBridge.connect(IP, KEY, ID.upper())
    assert lab.names == [ID]  # Independently supplied ID skips first-use discovery.
    assert not transport._ID_FILE.exists()
    lab.unauthorized = False
    bridge = transport.HueBridge.connect(IP, KEY, ID)
    bridge.close()
    assert transport._read_id() == ID


def test_tls_failure_logs_stay_private_in_sdk(lab, caplog):
    import sentry_sdk
    from sentry_sdk.integrations.logging import LoggingIntegration
    from tests.test_hue_sentry_telemetry_privacy import MemoryTransport, startup_options

    # Same Sentry options as production, synthetic DSN and memory only.
    caplog.set_level(logging.DEBUG)
    lab.redirect = LIGHTS
    with sentry_sdk.isolation_scope() as scope:
        scope.clear_breadcrumbs()
        with sentry_sdk.Client(
            **startup_options("production"), default_integrations=False,
            integrations=[LoggingIntegration()], transport=MemoryTransport,
        ) as sdk:
            scope.set_client(sdk)
            service = HueService(IP, KEY)
            asyncio.run(service.connect())
            assert not service.connected
            sentry_sdk.capture_event({"level": "error", "message": "Synthetic failure"})
            assert sdk.transport.events
            payload = json.dumps(sdk.transport.events)
            assert all(item not in payload and item not in caplog.text
                       for item in (KEY, ID, IP, LIGHTS, "/api/config", "redirect-private"))


def _cancel(check):
    check.close()
    raise KeyboardInterrupt
