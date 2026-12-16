"""Windows kernel lifetime evidence for finite sleep holds."""

from __future__ import annotations

import ctypes
import hashlib
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path
from xml.etree import ElementTree

_MISSING = "0" * 16
_anchor = _MISSING
_QUERY = (
    "*[System[(Provider[@Name='Microsoft-Windows-Kernel-General'] and EventID=12)"
    " or (Provider[@Name='Microsoft-Windows-Kernel-Boot'] and EventID=27)]]"
)


def _full_start(xml: bytes) -> str:
    """Newest first. Ignore resumes, then require the adjacent full start pair."""
    previous = None
    full = None
    for event in ElementTree.fromstring(xml):
        system = event.find("{*}System")
        record = int(system.findtext("{*}EventRecordID"))
        if record <= 0 or previous is not None and record >= previous:
            raise ValueError("invalid event order")
        previous = record
        event_id = system.findtext("{*}EventID")
        provider = system.find("{*}Provider").attrib["Name"]
        if full is None and (provider, event_id) == ("Microsoft-Windows-Kernel-Boot", "27"):
            kind = event.findtext("{*}EventData/{*}Data[@Name='BootType']")
            if kind in ("1", "2"):
                continue
            if kind == "0":
                full = system.find("{*}TimeCreated").attrib["SystemTime"]
                continue
        if full and (provider, event_id) == ("Microsoft-Windows-Kernel-General", "12"):
            start = event.findtext("{*}EventData/{*}Data[@Name='StartTime']")
            if start.endswith("Z") and full.endswith("Z"):
                gap = datetime.fromisoformat(full[:-1]) - datetime.fromisoformat(start[:-1])
                if timedelta() <= gap <= timedelta(seconds=5):
                    return hashlib.sha256(f"{start}/{full}".encode()).hexdigest()[:16]
        raise ValueError("ambiguous startup")
    raise ValueError("missing startup")


def prepare() -> None:
    """Read bounded history outside admission, once at watcher or CLI startup."""
    global _anchor
    if sys.platform != "win32":
        return
    try:
        directory = ctypes.create_unicode_buffer(32768)
        if not 0 < ctypes.WinDLL("kernel32").GetSystemDirectoryW(directory, len(directory)) < len(directory):
            raise OSError("missing system directory")
        xml = subprocess.check_output(
            [str(Path(directory.value) / "wevtutil.exe"), "qe", "System", "/q:" + _QUERY,
             "/rd:true", "/c:32", "/f:xml", "/e:Events", "/uni:true"],
            creationflags=subprocess.CREATE_NO_WINDOW, stderr=subprocess.DEVNULL, timeout=5,
        )
        _anchor = _full_start(xml)
    except (OSError, subprocess.SubprocessError, ElementTree.ParseError, ValueError,
            TypeError, AttributeError, KeyError, OverflowError):
        _anchor = _MISSING


def _session_tag() -> str:
    """Compare a public test block protected for this Windows boot across processes."""
    dll = ctypes.WinDLL("crypt32")
    block = ctypes.create_string_buffer(b"HomeHub-holds-v3", 16)
    original = block.raw
    for operation in (dll.CryptProtectMemory, dll.CryptUnprotectMemory):
        operation.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32]
        operation.restype = ctypes.c_int
    if not dll.CryptProtectMemory(block, 16, 1) or block.raw == original:
        raise OSError("boot probe unavailable")
    tag = hashlib.sha256(block.raw).hexdigest()[:16]
    if not dll.CryptUnprotectMemory(block, 16, 1) or block.raw != original:
        raise OSError("boot probe failed")
    return tag


def identity() -> str:
    # CROSS_PROCESS is boot-scoped. A different result alone is never proof
    # of a restart. A non-repeatable provider cannot publish a grant.
    tag = _session_tag()
    if tag == _MISSING or tag != _session_tag():
        raise ValueError("unstable session")
    return tag + _anchor


def same_boot(saved: str, current: str) -> bool:
    same_session = saved[:16] == current[:16]
    if current[16:] == _MISSING:
        if same_session:
            return True
    elif same_session == (saved[16:] == current[16:]):
        return same_session
    raise ValueError("conflicting boot evidence")
