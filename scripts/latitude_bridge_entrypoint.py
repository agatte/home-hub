"""Fixed installed Linux bridge entrypoint; run only via the documented -I launcher."""

import json
import os
import stat
import sys
from datetime import datetime, timezone

# Installed code and all ancestors are provisioned root-owned and non-writable.
sys.path.insert(0, "/opt/homehub-bridge/lib")
try:
    from scripts import latitude_bridge_linux as storage
    from scripts import latitude_bridge_probes as probes
except Exception:
    storage = probes = None

_DIRECTORY = "/var/lib/homehub-bridge/snapshots"
_REPOSITORY = "/home/anthony/home-hub"
_LIFECYCLE = "/home/anthony/.local/state/home-hub"
_SYSTEMCTL = "/usr/bin/systemctl"
_FAILURE = b'{"error":"unavailable"}\n'
_SUCCESS = b'{"status":"published"}\n'


def _pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError()
        result[key] = value
    return result


def _config():
    # Walk using descriptors so symlinks cannot redirect any component.
    flags = os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW
    directory = os.open("/", flags | os.O_DIRECTORY)
    try:
        for part in (None, "etc", "homehub-bridge"):
            if part is not None:
                child = os.open(part, flags | os.O_DIRECTORY, dir_fd=directory)
                os.close(directory)
                directory = child
            info = os.fstat(directory)
            if (not stat.S_ISDIR(info.st_mode) or info.st_uid != 0 or info.st_gid != 0
                    or stat.S_IMODE(info.st_mode) != 0o755):
                raise ValueError()
        fd = os.open("identities.json", flags | os.O_NONBLOCK, dir_fd=directory)
        try:
            before = os.fstat(fd)
            if (not stat.S_ISREG(before.st_mode) or before.st_uid != 0 or before.st_gid != 0
                    or stat.S_IMODE(before.st_mode) != 0o644 or before.st_nlink != 1
                    or before.st_size > 256):
                raise ValueError()
            data = os.read(fd, 257)
            after = os.fstat(fd)
            if (len(data) > 256 or len(data) != before.st_size or
                    (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns,
                     before.st_ctime_ns) != (after.st_dev, after.st_ino, after.st_size,
                                            after.st_mtime_ns, after.st_ctime_ns)):
                raise ValueError()
        finally:
            os.close(fd)
    finally:
        os.close(directory)
    return _decode_config(data)


def _decode_config(data):
    obj = json.loads(data.decode("ascii"), object_pairs_hook=_pairs)
    if (type(obj) is not dict or set(obj) != {"publisher_uid", "reader_uid", "reader_gid"}
            or any(type(v) is not int or not 0 < v < 2**32 - 1 for v in obj.values())
            or obj["publisher_uid"] == obj["reader_uid"]):
        raise ValueError()
    return storage.Config(_DIRECTORY, **obj)


def main():
    response = _FAILURE
    code = 1
    try:
        if storage is None or probes is None or sys.platform != "linux" or len(sys.argv) != 1:
            raise ValueError()
        config = _config()
        uid = os.geteuid()
        if uid == config.reader_uid:
            command = os.environ.get("SSH_ORIGINAL_COMMAND", "").encode("ascii")
            if len(command) > 18 or command not in (b"status.v1", b"journal-summary.v1"):
                raise ValueError()
            if command == b"journal-summary.v1":
                response = storage.FAILURE
            else:
                response = storage.handle_read(config, command, now=datetime.now(timezone.utc))
            code = 0 if response != _FAILURE else 1
        elif uid == config.publisher_uid:
            snapshot = probes.collect_status(probes.Config(
                _REPOSITORY, _LIFECYCLE, _SYSTEMCTL, f"/run/user/{config.publisher_uid}"))
            storage.publish_snapshot(config, b"status.v1", snapshot, now=datetime.now(timezone.utc))
            response, code = _SUCCESS, 0
    except Exception:
        response, code = _FAILURE, 1
    try:
        sys.stdout.buffer.write(response)
        sys.stdout.buffer.flush()
    except Exception:
        return 1
    return code


if __name__ == "__main__":
    raise SystemExit(main())
