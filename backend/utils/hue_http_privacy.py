"""Hue HTTP logging guards, safe to install without opening application logs."""
import ipaddress
import logging
import re

import httpx


def _hue_host(settings) -> str | None:
    """Accept only a bare IP/DNS host, never a URL or credential-bearing value."""
    value = getattr(settings, "HUE_BRIDGE_IP", None)
    if not isinstance(value, str) or not value or value != value.strip():
        return None
    try:
        return ipaddress.ip_address(value).compressed.lower()
    except ValueError:
        host = value.lower().removesuffix(".")
        if len(host) <= 253 and all(
            re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label)
            for label in host.split(".")
        ):
            return host
        return None


class HueHTTPXFilter(logging.Filter):
    """Reject bridge URL records before Logger.callHandlers (including Sentry).

    Only structured URL.host is inspected; no URL/exception is rendered. Unknown
    request-summary shapes/config fail closed. Unrelated diagnostics are retained.
    This covers the pinned emitting logger, not children, direct telemetry, earlier
    records or later filter removal. HTTPcore traces are a separate review surface.
    """

    _homehub_hue_httpx_filter = True

    def __init__(self):
        super().__init__()
        self.settings = None
        self.bridge_ips: set[str] = set()

    def filter(self, record: logging.LogRecord) -> bool:
        summary = isinstance(record.msg, str) and record.msg.startswith("HTTP Request:")
        host = _hue_host(self.settings)
        args = record.args
        if summary and not (
            record.msg == 'HTTP Request: %s %s "%s %d %s"'
            and isinstance(args, tuple) and len(args) == 5
            and isinstance(args[1], httpx.URL)
        ):
            return False
        values = args.values() if isinstance(args, dict) else args if isinstance(args, tuple) else ()
        found = False
        try:
            for value in values:
                if isinstance(value, httpx.URL):
                    found = True
                    request_host = value.host.lower().removesuffix(".")
                    try:
                        request_host = ipaddress.ip_address(request_host.strip("[]")).compressed.lower()
                    except ValueError:
                        pass  # Preserve normalized DNS hostnames.
                    if (not request_host or request_host == host or request_host in self.bridge_ips
                            or (self.settings is not None and not host)):
                        return False
        except Exception:
            # Classification failure must not render the record or exception.
            return False
        return not summary or (found and (host is not None or bool(self.bridge_ips)))


def suppress_hue_httpx_logging(*, settings=None, bridge_ip: str | None = None) -> None:
    """Protect standalone preflights and clients as well as application startup."""
    emitter = logging.getLogger("httpx")
    guard = next((f for f in emitter.filters if getattr(f, "_homehub_hue_httpx_filter", False)), None)
    if guard is None:
        guard = HueHTTPXFilter()
    if settings is not None:
        guard.settings = settings
    if bridge_ip is not None:
        guard.bridge_ips.add(bridge_ip)
    emitter.addFilter(guard)


# Pinned httpcore==1.0.9 Trace emitters. Upgrade gate: re-audit emitter names
# and preformatted exception/header traces before changing the dependency.
_HTTPCORE_EMITTERS = (
    "httpcore.connection", "httpcore.http11", "httpcore.http2",
    "httpcore.proxy", "httpcore.socks",
)


class HTTPcoreTraceFilter(logging.Filter):
    """Drop DEBUG at emission before callHandlers/Sentry; never render payloads."""

    _homehub_httpcore_trace_filter = True

    def filter(self, record: logging.LogRecord) -> bool:
        return record.levelno != logging.DEBUG


def suppress_httpcore_debug_logging() -> None:
    """Guard exact pinned emitters, preserving INFO+ and unrelated loggers."""
    for name in _HTTPCORE_EMITTERS:
        emitter = logging.getLogger(name)
        if not any(getattr(f, "_homehub_httpcore_trace_filter", False)
                   for f in emitter.filters):
            emitter.addFilter(HTTPcoreTraceFilter())
