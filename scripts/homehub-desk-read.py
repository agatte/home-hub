#!/usr/bin/env python3
"""Windows reader for the fixed HomeHub Desk diagnostics origin."""

from __future__ import annotations

import argparse
import ctypes
import hashlib
import http.client
import json
import os
import re
import secrets
import ssl
import sys
from ctypes import wintypes
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import urlencode

_HOST = "192.168.86.210"
_PORT = 8443
_LIVE = "/api/diagnostics/desk/live"
_HISTORY = "/api/diagnostics/desk/history"
_MAX_RESPONSE = 2 * 1024 * 1024
_PROFILE_NAME = "desk-read.dpapi"
_DPAPI_NO_UI = 0x01


class ReaderError(Exception):
    """A failure with a message safe for the console."""


@dataclass(frozen=True)
class Profile:
    leaf_sha256: str
    token: str = field(repr=False)


class _DataBlob(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_ubyte))]


def _dpapi(data: bytes, *, protect: bool) -> bytes:
    crypt = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    function = crypt.CryptProtectData if protect else crypt.CryptUnprotectData
    function.argtypes = [
        ctypes.POINTER(_DataBlob), ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
        ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(_DataBlob),
    ]
    function.restype = wintypes.BOOL
    kernel.LocalFree.argtypes = [wintypes.HLOCAL]
    kernel.LocalFree.restype = wintypes.HLOCAL

    buffer = (ctypes.c_ubyte * len(data)).from_buffer_copy(data)
    source, result = _DataBlob(len(data), buffer), _DataBlob()
    try:
        if not function(ctypes.byref(source), None, None, None, None,
                        _DPAPI_NO_UI, ctypes.byref(result)):
            raise ReaderError("Windows could not protect or open the Desk reader profile.")
        return ctypes.string_at(result.data, result.size)
    finally:
        ctypes.memset(buffer, 0, len(data))
        if result.data:
            if not protect:
                ctypes.memset(result.data, 0, result.size)
            kernel.LocalFree(ctypes.cast(result.data, ctypes.c_void_p))


def _profile_path() -> Path:
    appdata = os.environ.get("LOCALAPPDATA")
    if sys.platform != "win32" or not appdata or not Path(appdata).is_absolute():
        raise ReaderError("The Desk reader needs the provisioned Windows user profile.")
    return Path(appdata) / "HomeHub" / _PROFILE_NAME


def _fingerprint(value: str) -> str:
    if not re.fullmatch(r"[0-9a-fA-F]{64}", value):
        raise ReaderError("Use the independently verified 64-digit certificate fingerprint.")
    return value.lower()


def _load_profile(path: Path) -> Profile:
    with path.open("rb") as handle:
        sealed = handle.read(8193)
    if not 0 < len(sealed) <= 8192:
        raise ReaderError("Desk reader profile is invalid.")
    try:
        profile = json.loads(_dpapi(sealed, protect=False))
        token = profile["token"]
        leaf = _fingerprint(profile["leaf_sha256"])
        if not re.fullmatch(r"[A-Za-z0-9_-]{43}", token):
            raise ValueError
    except (KeyError, TypeError, ValueError):
        raise ReaderError("Desk reader profile is invalid.") from None
    return Profile(leaf, token)


def _save_profile(path: Path, profile: Profile) -> None:
    encoded = json.dumps({"leaf_sha256": profile.leaf_sha256, "token": profile.token}).encode()
    sealed = _dpapi(encoded, protect=True)
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, prefix=".desk-read-", delete=False) as pending:
        pending.write(sealed)
        pending.flush()
        os.fsync(pending.fileno())
    # Windows rename/replace keeps the previous complete profile if the write fails.
    os.replace(pending.name, path)


class _PinnedConnection(http.client.HTTPSConnection):
    def __init__(self, leaf_sha256: str):
        self._leaf_sha256 = leaf_sha256
        # Discover only the public leaf, then compare to the independently verified pin.
        pem = ssl.get_server_certificate((_HOST, _PORT), timeout=5)
        self._verify_pin(ssl.PEM_cert_to_DER_cert(pem))
        # Trust only this leaf. The authenticated handshake also verifies the IP and dates.
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        context.hostname_checks_common_name = False
        context.verify_flags |= ssl.VERIFY_X509_PARTIAL_CHAIN
        context.load_verify_locations(cadata=pem)
        super().__init__(_HOST, _PORT, timeout=5, context=context)

    def _verify_pin(self, leaf: bytes | None) -> None:
        if not leaf or not secrets.compare_digest(
            hashlib.sha256(leaf).hexdigest(), self._leaf_sha256,
        ):
            raise ReaderError("HomeHub presented an unexpected TLS certificate.")

    def connect(self) -> None:
        super().connect()
        try:
            self._verify_pin(self.sock.getpeercert(binary_form=True))
        except Exception:
            self.close()
            raise


def _read(profile: Profile, path: str) -> dict:
    connection = _PinnedConnection(profile.leaf_sha256)
    try:
        connection.request("GET", path, headers={
            "Authorization": "Bearer " + profile.token,
            "Accept": "application/json",
            "Cache-Control": "no-store",
        })
        response = connection.getresponse()
        if response.status != 200:
            raise ReaderError(f"Desk diagnostics returned HTTP {response.status}.")
        if response.getheader("Content-Type", "").partition(";")[0] != "application/json":
            raise ReaderError("Invalid Desk diagnostics response.")
        body = response.read(_MAX_RESPONSE + 1)
        if len(body) > _MAX_RESPONSE:
            raise ReaderError("Desk diagnostics response exceeds its size limit.")
        result = json.loads(body)
        if not isinstance(result, dict):
            raise ReaderError("Invalid Desk diagnostics response.")
        return result
    finally:
        connection.close()


def _history_path(start_arg: str, end_arg: str, limit: int) -> str:
    try:
        start, end = (datetime.fromisoformat(value) for value in (start_arg, end_arg))
        if start.utcoffset() is None or end.utcoffset() is None:
            raise ValueError
        start, end = start.astimezone(timezone.utc), end.astimezone(timezone.utc)
        if not 1 <= limit <= 720 or not timedelta(0) < end - start <= timedelta(days=7):
            raise ValueError
    except (OverflowError, ValueError):
        raise ReaderError("Use an explicit timezone, a window up to seven days and limit 1–720.") from None
    return _HISTORY + "?" + urlencode(
        {"start": start.isoformat(), "end": end.isoformat(), "limit": limit},
    )


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command")
    commands.add_parser("live", help="Read the current Desk diagnostics (default)")
    history = commands.add_parser("history", help="Read an ISO timestamp window")
    history.add_argument("start")
    history.add_argument("end")
    history.add_argument("--limit", type=int, default=720)
    setup = commands.add_parser("setup", help="Set the independently verified certificate pin")
    setup.add_argument("--leaf-sha256", required=True)
    setup.add_argument("--rotate", action="store_true", help="Generate a new read-only credential")
    commands.add_parser("verifier", help="Print the public verifier for owner provisioning")
    args = parser.parse_args(argv)

    try:
        path = _profile_path()
        if args.command == "setup":
            leaf = _fingerprint(args.leaf_sha256)
            # A certificate renewal can retain the existing scoped credential.
            if args.rotate:
                token = secrets.token_urlsafe(32)
            else:
                try:
                    token = _load_profile(path).token
                except FileNotFoundError:
                    token = secrets.token_urlsafe(32)
            _save_profile(path, Profile(leaf, token))
            output = {"configured": True}
        else:
            endpoint = (
                _history_path(args.start, args.end, args.limit)
                if args.command == "history" else _LIVE
            )
            profile = _load_profile(path)
            if args.command == "verifier":
                output = {"sha256": hashlib.sha256(profile.token.encode("ascii")).hexdigest()}
            else:
                output = _read(profile, endpoint)
        encoded = json.dumps(output, ensure_ascii=True, allow_nan=False, separators=(",", ":"))
    except ReaderError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except ssl.SSLCertVerificationError:
        print("HomeHub TLS certificate failed IP or validity verification.", file=sys.stderr)
        return 1
    except FileNotFoundError:
        print("Desk reader profile is unavailable. Owner setup is required.", file=sys.stderr)
        return 1
    except (OSError, ValueError, http.client.HTTPException):
        print("Desk diagnostics are unavailable.", file=sys.stderr)
        return 1
    print(encoded)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
