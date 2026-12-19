"""Local Hue HTTPS for v1, CLIP v2 and the EventStream.

The IPv4 address is a route, not a certificate name. Only the two Hue roots
are trusted. The credential-free first handshake learns a signed bridge ID.
Every HTTP request requires normal OpenSSL name validation against that ID.
"""
from dataclasses import dataclass
from ipaddress import IPv4Address, IPv4Network
import os
import re
import socket
import ssl
import stat
from uuid import UUID

import httpx

from backend.paths import DATA_DIR
from backend.services.hue_bridge_roots import HUE_BRIDGE_ROOTS
from backend.utils.hue_http_privacy import suppress_httpcore_debug_logging, suppress_hue_httpx_logging

_ID_FILE = DATA_DIR / "hue-bridge-id"
_LAN = tuple(map(IPv4Network, ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")))
_TIMEOUT = 4.0
_RESOURCE = "/clip/v2/resource"
_STREAM = "/eventstream/clip/v2"
STREAM_SILENCE_SECONDS = 90.0


class HueTransportError(Exception):
    """A non-sensitive transport failure. Never attach request or response data."""


def valid_event_stream(response: httpx.Response) -> bool:
    """Only a complete SSE handshake can slow down the v1 safety poller."""
    header = response.headers.get("content-type", "")
    # HTTPX joins duplicate field values with commas. Refuse ambiguity
    # even when the second type follows the first one's parameters.
    return (
        response.status_code == 200 and "," not in header
        and header.partition(";")[0].strip().lower() == "text/event-stream"
    )


def validated_light_resources(payload) -> list[dict]:
    """Require the whole CLIP light inventory to be error-free and unambiguous."""
    if (not isinstance(payload, dict) or payload.get("errors") != []
            or not isinstance(payload.get("data"), list)):
        raise ValueError("Invalid Hue inventory")
    seen = set()
    refs = set()
    for row in payload["data"]:
        if not isinstance(row, dict) or row.get("type") != "light":
            raise ValueError("Invalid Hue light")
        rid = row.get("id")
        if not isinstance(rid, str) or len(rid) != 36 or rid in seen:
            raise ValueError("Invalid Hue resource")
        try:
            parsed = UUID(rid)
        except ValueError:
            raise ValueError("Invalid Hue resource") from None
        if not parsed.int or str(parsed) != rid:
            raise ValueError("Invalid Hue resource")
        seen.add(rid)
        if "id_v1" not in row:
            continue  # Valid native-only resources still participate in UUID uniqueness.
        ref = row["id_v1"]
        if (not isinstance(ref, str) or not re.fullmatch(r"/lights/[1-9][0-9]{0,9}", ref)
                or ref in refs):
            raise ValueError("Invalid Hue reference")
        refs.add(ref)
    return payload["data"]


def _identity(value: str) -> str:
    if not isinstance(value, str) or not re.fullmatch("[0-9a-fA-F]{16}", value):
        raise HueTransportError("Invalid Hue bridge identity")
    return value.lower()


def _check_settings(ip: str, key: str) -> None:
    try:
        address = IPv4Address(ip)
    except ValueError:
        raise HueTransportError("Invalid Hue bridge address") from None
    if ip != str(address) or not any(address in network for network in _LAN):
        raise HueTransportError("Hue requires a private IPv4 address")
    # v1 embeds the existing application key as a single URL path segment.
    if not isinstance(key, str) or not re.fullmatch("[A-Za-z0-9_-]{1,128}", key):
        raise HueTransportError("Invalid Hue application key")
    suppress_hue_httpx_logging(bridge_ip=ip)
    suppress_httpcore_debug_logging()


def _peer_id(peer) -> str:
    subject = peer.getpeercert()["subject"]
    names = [value for rdn in subject for key, value in rdn if key == "commonName"]
    if len(names) != 1:
        raise HueTransportError("Missing Hue bridge identity")
    return _identity(names[0])


def _verify_peer(peer) -> None:
    # Hue binds identity to the subject CN. A matching DNS SAN alone would
    # otherwise satisfy OpenSSL even when this certificate names another bridge.
    if _peer_id(peer) != peer.server_hostname:
        raise ssl.SSLCertVerificationError("Hue bridge identity mismatch")


class _BridgeSocket(ssl.SSLSocket):
    def do_handshake(self, block=False):
        super().do_handshake(block)
        _verify_peer(self)


class _BridgeObject(ssl.SSLObject):
    def do_handshake(self):
        super().do_handshake()
        _verify_peer(self)


def _context(*, discovery: bool = False) -> ssl.SSLContext:
    # No system, environment or public Web PKI roots. The original Hue Bridge
    # certificates use a CN without a SAN. OpenSSL checks a DNS SAN first.
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.hostname_checks_common_name = True
    context.load_verify_locations(cadata=HUE_BRIDGE_ROOTS)
    if discovery:
        context.check_hostname = False  # No HTTP. See _discover_signed_id.
    else:
        # Standard SSLContext extension points for synchronous and BIO/async
        # handshakes, including every new pooled connection and SSE reconnect.
        context.sslsocket_class = _BridgeSocket
        context.sslobject_class = _BridgeObject
    return context


def _discover_signed_id(ip: str) -> str:
    # This socket is used solely for the certificate, never HTTP. We have
    # no name yet. CERT_REQUIRED checks the Hue CA, validity and server use.
    context = _context(discovery=True)
    with socket.create_connection((ip, 443), timeout=_TIMEOUT) as raw:
        with context.wrap_socket(raw) as peer:
            return _peer_id(peer)


def _read_id() -> str | None:
    """Missing permits CA-backed discovery. Unreadable or malformed never does."""
    path = _ID_FILE
    if path.is_symlink():
        raise HueTransportError("Invalid Hue identity file")
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    try:
        fd = os.open(path, flags)
    except FileNotFoundError:
        return None
    with os.fdopen(fd, "rb") as handle:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or (
            os.name == "posix" and (info.st_uid != os.geteuid() or info.st_mode & 0o077)
        ):
            raise HueTransportError("Unsafe Hue identity file")
        return _identity(handle.read(19).removesuffix(b"\n").decode("ascii"))


def _remember_id(bridge_id: str) -> None:
    # Exclusive create only. Do not replace an existing identity, including
    # after address changes or a concurrent startup. Partial files fail closed.
    _ID_FILE.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        fd = os.open(_ID_FILE, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        pass
    else:
        with os.fdopen(fd, "wb") as handle:
            handle.write(bridge_id.encode("ascii") + b"\n")
    if _read_id() != bridge_id:
        raise HueTransportError("Hue bridge identity changed")


def _reject_redirect(response: httpx.Response) -> None:
    if response.is_redirect:
        raise HueTransportError("Hue redirects are not allowed")


@dataclass(frozen=True, repr=False)
class _Endpoint:
    ip: str
    bridge_id: str

    @property
    def origin(self) -> str:
        return f"https://{self.ip}"

    def secure(self, request: httpx.Request) -> None:
        url = request.url
        if (
            url.scheme != "https" or url.host != self.ip or url.port is not None
            or request.headers.get("host") != self.ip or url.userinfo or url.query or url.fragment
        ):
            raise HueTransportError("Unexpected Hue destination")
        # httpcore routes TCP to the literal IPv4 address and supplies this
        # hostname to TLS for both SNI and OpenSSL certificate validation.
        request.extensions["sni_hostname"] = self.bridge_id

    def v2_client(self, key: str, *, stream: bool = False) -> httpx.AsyncClient:
        async def authorize(request: httpx.Request) -> None:
            self.secure(request)
            path = request.url.raw_path.decode("ascii")
            if stream:
                allowed = request.method == "GET" and path == _STREAM
            elif request.method == "GET":
                allowed = re.fullmatch(_RESOURCE + r"(?:/[a-z_0-9]+(?:/[\w-]+)?)?/?", path)
            else:
                allowed = request.method == "PUT" and re.fullmatch(
                    _RESOURCE + r"/(?:scene|light)/[\w-]+", path
                )
            if not allowed:
                raise HueTransportError("Unexpected Hue resource")
            request.headers["hue-application-key"] = key

        async def check(response: httpx.Response) -> None:
            _reject_redirect(response)

        return httpx.AsyncClient(
            base_url=self.origin if stream else self.origin + _RESOURCE,
            verify=_context(), trust_env=False, follow_redirects=False,
            timeout=httpx.Timeout(10.0, read=STREAM_SILENCE_SECONDS) if stream else 10.0,
            event_hooks={"request": [authorize], "response": [check]},
        )


def _endpoint(ip: str, key: str, expected: str, *, discover: bool) -> _Endpoint:
    _check_settings(ip, key)
    stored = _read_id()
    if expected:
        expected = _identity(expected)
        if stored and expected != stored:
            raise HueTransportError("Configured and retained Hue identities differ")
    if not stored and not discover:
        raise HueTransportError("Missing confirmed Hue identity")
    return _Endpoint(ip, stored or expected or _discover_signed_id(ip))


def confirmed_endpoint(ip: str, key: str, expected: str = "") -> _Endpoint:
    """V2 must reuse the ID already verified by v1. Never discover independently."""
    return _endpoint(ip, key, expected, discover=False)


class HueBridge:
    """Thread-safe v1 adapter preserving the two phue2 methods HomeHub uses."""

    def __init__(self, endpoint: _Endpoint, key: str) -> None:
        self.endpoint = endpoint
        self._lights = f"/api/{key}/lights"
        self._client = httpx.Client(
            base_url=endpoint.origin,
            verify=_context(), trust_env=False, follow_redirects=False,
            timeout=_TIMEOUT, limits=httpx.Limits(keepalive_expiry=20.0),
            event_hooks={"request": [endpoint.secure], "response": [_reject_redirect]},
        )

    @classmethod
    def connect(
        cls, ip: str, key: str, expected: str = "", *, remember: bool = True,
        required_power: frozenset[str] = frozenset(),
    ) -> "HueBridge":
        endpoint = _endpoint(ip, key, expected, discover=True)
        bridge = cls(endpoint, key)
        try:
            # Check self-reported identity over name-verified TLS *before*
            # using the secret, including when an address has been reused.
            config = bridge._request("GET", "/api/config")
            if not isinstance(config, dict) or _identity(config.get("bridgeid")) != endpoint.bridge_id:
                raise HueTransportError("Hue identity confirmation failed")
            lights = bridge.get_api()["lights"]  # v1 authorization errors can be HTTP 200.
            if any(type(lights.get(lid, {}).get("state", {}).get("on")) is not bool
                   for lid in required_power):
                raise HueTransportError("Hue power unavailable")
            if remember:
                _remember_id(endpoint.bridge_id)
            return bridge
        except BaseException:
            bridge.close()
            raise

    def _request(self, method: str, path: str, payload: dict | None = None):
        try:
            response = self._client.request(method, path, json=payload)
            if response.status_code != 200:
                raise HueTransportError("Unexpected Hue response")
            return response.json()
        except Exception:
            # HTTPX status exceptions include the v1 credential-bearing URL.
            raise HueTransportError("Hue HTTPS request failed") from None

    def get_api(self) -> dict:
        # HomeHub consumes only lights. Avoid requesting the full bridge
        # config, application whitelist and unrelated resources on every poll.
        lights = self._request("GET", self._lights)
        if not isinstance(lights, dict) or not all(
            re.fullmatch("[1-9][0-9]{0,9}", ref) and isinstance(row, dict)
            and isinstance(row.get("state"), dict)
            for ref, row in lights.items()
        ):
            raise HueTransportError("Hue inventory unavailable")
        return {"lights": lights}

    def set_light(self, light_id: int, command: dict) -> list:
        if type(light_id) is not int or light_id < 1:
            raise HueTransportError("Invalid Hue light")
        # One PUT, no write retries. Match phue2's outer per-light list,
        # retaining the original ordered command and every per-field reply.
        return [self._request("PUT", f"{self._lights}/{light_id}/state", command)]

    def close(self) -> None:
        self._client.close()
