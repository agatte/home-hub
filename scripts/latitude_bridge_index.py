"""Offline SHA-1 Git index v2 entry comparison; never invokes Git.

Only ordinary stage-zero entries without hidden flags; bounded optional TREE cache is validated and ignored qualify.
A match is not a repository-clean assertion or a deployment authorization.
"""

import hashlib
import hmac
import re
import struct
from dataclasses import dataclass
from enum import Enum

_MAX_BYTES = 4 * 1024 * 1024
_MAX_ENTRIES = 4096
_OID = re.compile(r"[0-9a-f]{40}")
_MODES = (0o100644, 0o100755)


class IndexResult(Enum):
    MATCH = "match"
    DIFFERENT = "different"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class ExpectedEntry:
    path: str
    oid: str
    mode: int


def _path(path):
    if type(path) is not str or not 0 < len(path) <= 512:
        raise ValueError()
    parts = path.split("/")
    if len(parts) > 24 or any(
        not 0 < len(p) <= 255 or p in (".", "..") or p.lower() == ".git"
        or any(not 32 <= ord(c) <= 126 or c in "\\:" for c in p)
        for p in parts
    ):
        raise ValueError()
    return path.encode("ascii")


def _expected(entries):
    if type(entries) is not tuple or not 0 < len(entries) <= _MAX_ENTRIES:
        raise ValueError()
    result = {}
    for entry in entries:
        if (type(entry) is not ExpectedEntry or type(entry.oid) is not str
                or not _OID.fullmatch(entry.oid) or entry.oid == "0" * 40
                or type(entry.mode) is not int or entry.mode not in _MODES):
            raise ValueError()
        path = _path(entry.path)
        if path in result:
            raise ValueError()
        result[path] = (entry.mode, bytes.fromhex(entry.oid))
    for path in result:
        parts = path.split(b"/")
        if any(b"/".join(parts[:i]) in result for i in range(1, len(parts))):
            raise ValueError()
    return result


def compare_index_entries(raw, entries):
    """Compare bounded index bytes to authenticated expected staged entries.

    SHA-1 trailer is a format checksum, not authentication. The caller must
    independently authenticate the manifest and collect stable index bytes.
    Extensions other than validated optional TREE, non-v2 formats, conflict stages, symlinks,
    gitlinks and assume-valid/extended flags fail closed. Stat-cache fields
    are not used as proof of current file contents. No IO or raw output.
    """
    try:
        expected = _expected(entries)
        if type(raw) is not bytes or not 32 <= len(raw) <= _MAX_BYTES:
            return IndexResult.UNKNOWN
        end = len(raw) - 20
        if not hmac.compare_digest(hashlib.sha1(raw[:end]).digest(), raw[end:]):
            return IndexResult.UNKNOWN
        signature, version, count = struct.unpack_from(">4sII", raw)
        if signature != b"DIRC" or version != 2 or not 0 <= count <= _MAX_ENTRIES:
            return IndexResult.UNKNOWN
        observed = {}
        offset = 12
        previous = b""
        for _ in range(count):
            start = offset
            if start + 63 > end:
                return IndexResult.UNKNOWN
            mode = struct.unpack_from(">I", raw, start + 24)[0]
            oid = raw[start + 40:start + 60]
            flags = struct.unpack_from(">H", raw, start + 60)[0]
            size = flags & 0xFFF
            if (flags & 0xF000 or mode not in _MODES or oid == b"\0" * 20
                    or not 0 < size <= 512 or start + 62 + size >= end):
                return IndexResult.UNKNOWN
            name_end = start + 62 + size
            path = raw[start + 62:name_end]
            if _path(path.decode("ascii")) != path or path <= previous:
                return IndexResult.UNKNOWN
            offset = start + ((62 + size + 1 + 7) // 8) * 8
            if offset > end or any(raw[name_end:offset]):
                return IndexResult.UNKNOWN
            observed[path] = (mode, oid)
            previous = path
        # TREE is only a disposable cache; it never replaces entry validation.
        # Reject every other extension, duplicates, truncation and excess data.
        tree_seen = False
        while offset < end:
            if offset + 8 > end or tree_seen or raw[offset:offset + 4] != b"TREE":
                return IndexResult.UNKNOWN
            size = struct.unpack_from(">I", raw, offset + 4)[0]
            offset += 8
            if not 0 < size <= 256 * 1024 or offset + size > end:
                return IndexResult.UNKNOWN
            _tree(raw[offset:offset + size], observed)
            offset += size
            tree_seen = True
        for path in observed:
            parts = path.split(b"/")
            if any(b"/".join(parts[:i]) in observed for i in range(1, len(parts))):
                return IndexResult.UNKNOWN
        return IndexResult.MATCH if observed == expected else IndexResult.DIFFERENT
    except (ValueError, UnicodeError, struct.error):
        return IndexResult.UNKNOWN


def _tree(data, observed):
    """Validate bounded pre-order cache-tree encoding, ignoring cached OIDs.

    Negative entry count -1 is Git's invalidated cache node (no OID).
    Counts/paths are checked against the real entries, never used as authority.
    """
    position, nodes = 0, 0

    def node(parent, depth, root=False):
        nonlocal position, nodes
        nodes += 1
        if depth > 24 or nodes > _MAX_ENTRIES + 1:
            raise ValueError()
        stop = data.index(b"\0", position)
        name = data[position:stop]
        if root:
            if name:
                raise ValueError()
            path = b""
        else:
            if b"/" in name or _path(name.decode("ascii")) != name:
                raise ValueError()
            path = parent + name + b"/"
        position = stop + 1
        stop = data.index(b"\n", position)
        header = data[position:stop]
        if not re.fullmatch(rb"(?:-1|0|[1-9][0-9]{0,4}) (?:0|[1-9][0-9]{0,4})", header):
            raise ValueError()
        count, children = map(int, header.split())
        if children > _MAX_ENTRIES or count > _MAX_ENTRIES:
            raise ValueError()
        position = stop + 1
        if count >= 0:
            if position + 20 > len(data) or count != sum(p.startswith(path) for p in observed):
                raise ValueError()
            position += 20
        names = set()
        for _ in range(children):
            child = node(path, depth + 1)
            if child in names:
                raise ValueError()
            names.add(child)
        if not root and not any(p.startswith(path) for p in observed):
            raise ValueError()
        return name

    node(b"", 0, True)
    if position != len(data):
        raise ValueError()
