"""Recover one independently receipted HomeHub WD snapshot on Windows."""

import argparse
import asyncio
import base64
import contextlib
import ctypes
from ctypes import wintypes
import datetime
import hashlib
import hmac
import ipaddress
import json
import logging
import os
from pathlib import Path
import re
import select
import shutil
import socket
import sqlite3
import stat
import subprocess
import sys
import sysconfig
import time
import uuid

MIB = 1024**2
RESERVE = 128 * MIB
MAX_LEDGER = 128 * 1024
CHUNK = 16 * 1024
NAMESPACE = "/files/homehub-replica-v1"
SNAPSHOT = re.compile(r"home_hub_[0-9]{8}_[0-9]{6}\.db")
SNAPSHOT_FORMAT = "home_hub_%Y%m%d_%H%M%S.db"
HOST_KEY_ALGORITHM = "ecdsa-sha2-nistp256"
CLIENT_KEY_ALGORITHMS = (
    "ssh-ed25519", "ecdsa-sha2-nistp256", "ecdsa-sha2-nistp384",
    "ecdsa-sha2-nistp521", "ssh-rsa",
)
SIGNATURES = [algorithm for algorithm in CLIENT_KEY_ALGORITHMS if algorithm != "ssh-rsa"]
SIGNATURES += ["rsa-sha2-512", "rsa-sha2-256"]
REPARSE_POINT = 0x400


class RecoveryError(Exception):
    """A fixed, sanitized error message suitable for the operator."""


def win_call(library, name, result, *arguments):
    function = getattr(library, name)
    function.restype = result
    function.argtypes = arguments
    return function


def check_win(ok):
    if not ok:
        raise ctypes.WinError(ctypes.get_last_error())


def windows_path(value):
    # Reject DOS aliases, alternate data streams, device namespaces, UNC and
    # components which Win32 would normalize before opening.
    if not re.fullmatch(r"[A-Za-z]:\\[^\x00-\x1f<>:\"/|?*]*", value):
        raise RecoveryError("Expected a local absolute Windows path")
    parts = value[3:].split("\\")
    for part in parts:
        if (not part or part.endswith((" ", ".")) or re.fullmatch(
            r"CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(?:COM|LPT)[0-9¹²³]",
            part.split(".")[0].rstrip(), re.IGNORECASE,
        )):
            raise RecoveryError("Unsafe Windows path component")
    return Path(value)


class WindowsPaths:
    def __init__(self):
        self.kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        self.security = ctypes.WinDLL("advapi32", use_last_error=True)
        self.close = win_call(self.kernel, "CloseHandle", wintypes.BOOL, wintypes.HANDLE)
        self.create = win_call(
            self.kernel, "CreateFileW", wintypes.HANDLE, wintypes.LPCWSTR,
            wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD,
            wintypes.DWORD, wintypes.HANDLE,
        )
        self.info = win_call(
            self.kernel, "GetFileInformationByHandleEx", wintypes.BOOL,
            wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD,
        )
        self.drive_type = win_call(
            self.kernel, "GetDriveTypeW", wintypes.UINT, wintypes.LPCWSTR,
        )

    def guard(self, stack, value, *, directory=False, private=False):
        path = windows_path(value)
        if self.drive_type(path.anchor) != 3:  # DRIVE_FIXED
            raise RecoveryError("Expected a fixed local drive")
        for candidate in (*reversed(path.parents), path):
            # FILE_READ_ATTRIBUTES | READ_CONTROL (only for the private root).
            access = 0x80 | (0x20000 if private and candidate == path else 0)
            # Share read/write, deny delete. OPEN_EXISTING, BACKUP_SEMANTICS and
            # OPEN_REPARSE_POINT inspect the object itself, including junctions.
            handle = self.create(str(candidate), access, 3, None, 3, 0x02200000, None)
            if handle == ctypes.c_void_p(-1).value:
                check_win(False)
            stack.callback(self.close, handle)
            attributes = (wintypes.DWORD * 2)()
            check_win(self.info(handle, 9, attributes, ctypes.sizeof(attributes)))
            if (attributes[0] & REPARSE_POINT
                    or bool(attributes[0] & 0x10) != (directory or candidate != path)):
                raise RecoveryError("Unsafe file type or reparse point")
        if private:
            filesystem = ctypes.create_unicode_buffer(32)
            volume_info = win_call(
                self.kernel, "GetVolumeInformationByHandleW", wintypes.BOOL,
                wintypes.HANDLE, wintypes.LPWSTR, wintypes.DWORD,
                ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
                wintypes.LPWSTR, wintypes.DWORD,
            )
            check_win(volume_info(handle, None, 0, None, None, None, filesystem, len(filesystem)))
            if filesystem.value != "NTFS":
                raise RecoveryError("Expected an NTFS restore volume")
            self.check_private_acl(handle)
        return path

    def check_private_acl(self, handle):
        """Accept only a protected, inheritable owner-only DACL (SYSTEM optional)."""
        pointer = ctypes.c_void_p
        dword = wintypes.DWORD
        bool_type = wintypes.BOOL
        byref = ctypes.byref

        # Get owner and DACL together from the held directory handle.
        descriptor = ctypes.create_string_buffer(65536 + 1024)
        length = dword()
        get_security = win_call(
            self.security, "GetKernelObjectSecurity", bool_type,
            wintypes.HANDLE, dword, pointer, dword, ctypes.POINTER(dword),
        )
        check_win(get_security(handle, 5, descriptor, len(descriptor), byref(length)))
        control, revision = wintypes.WORD(), dword()
        get_control = win_call(
            self.security, "GetSecurityDescriptorControl", bool_type,
            pointer, ctypes.POINTER(wintypes.WORD), ctypes.POINTER(dword),
        )
        check_win(get_control(descriptor, byref(control), byref(revision)))

        owner, acl = pointer(), pointer()
        owner_defaulted, acl_defaulted, present = bool_type(), bool_type(), bool_type()
        get_owner = win_call(
            self.security, "GetSecurityDescriptorOwner", bool_type,
            pointer, ctypes.POINTER(pointer), ctypes.POINTER(bool_type),
        )
        get_acl = win_call(
            self.security, "GetSecurityDescriptorDacl", bool_type, pointer,
            ctypes.POINTER(bool_type), ctypes.POINTER(pointer), ctypes.POINTER(bool_type),
        )
        check_win(get_owner(descriptor, byref(owner), byref(owner_defaulted)))
        check_win(get_acl(descriptor, byref(present), byref(acl), byref(acl_defaulted)))
        if not (owner and acl and present.value and control.value & 0x1000):
            raise RecoveryError("Restore root requires a protected owner DACL")

        token = wintypes.HANDLE()
        process = win_call(self.kernel, "GetCurrentProcess", wintypes.HANDLE)
        open_token = win_call(
            self.security, "OpenProcessToken", bool_type,
            wintypes.HANDLE, dword, ctypes.POINTER(wintypes.HANDLE),
        )
        check_win(open_token(process(), 8, byref(token)))  # TOKEN_QUERY
        try:
            token_user = ctypes.create_string_buffer(1024)
            token_info = win_call(
                self.security, "GetTokenInformation", bool_type,
                wintypes.HANDLE, ctypes.c_int, pointer, dword, ctypes.POINTER(dword),
            )
            check_win(token_info(token, 1, token_user, len(token_user), byref(length)))
            user_sid = pointer.from_buffer(token_user)
        finally:
            self.close(token)
        equal_sid = win_call(self.security, "EqualSid", bool_type, pointer, pointer)
        if not equal_sid(owner, user_sid):
            raise RecoveryError("Restore root must belong to the current user")

        system_sid = ctypes.create_string_buffer(68)  # SECURITY_MAX_SID_SIZE
        length = dword(len(system_sid))
        well_known_sid = win_call(
            self.security, "CreateWellKnownSid", bool_type,
            ctypes.c_int, pointer, pointer, ctypes.POINTER(dword),
        )
        check_win(well_known_sid(22, None, system_sid, byref(length)))  # WinLocalSystemSid
        get_ace = win_call(
            self.security, "GetAce", bool_type, pointer, dword, ctypes.POINTER(pointer),
        )
        ace_count = wintypes.WORD.from_address(acl.value + 4).value
        seen = set()
        for index in range(ace_count):
            ace = pointer()
            check_win(get_ace(acl, index, byref(ace)))
            kind, flags = (ctypes.c_ubyte * 2).from_address(ace.value)
            mask = dword.from_address(ace.value + 4).value
            sid = ace.value + 8
            if kind != 0 or flags != 3 or mask != 0x1F01FF:
                raise RecoveryError("Restore root has an unexpected access rule")
            if equal_sid(sid, owner):
                identity = "owner"
            elif equal_sid(sid, system_sid):
                identity = "system"
            else:
                raise RecoveryError("Restore root has an unexpected access rule")
            if identity in seen:
                raise RecoveryError("Restore root has an unexpected access rule")
            seen.add(identity)
        if "owner" not in seen:
            raise RecoveryError("Restore root is missing inheritable owner access")

    def publish(self, source, destination):
        # CPython on Windows uses MoveFileExW without MOVEFILE_REPLACE_EXISTING.
        os.rename(source, destination)


def same_file(left, right):
    return left.st_ino != 0 and os.path.samestat(left, right)


def read_local(path, maximum):
    before = path.lstat()
    if (not stat.S_ISREG(before.st_mode) or before.st_nlink != 1
            or getattr(before, "st_file_attributes", 0) & REPARSE_POINT
            or not 0 < before.st_size <= maximum):
        raise RecoveryError("Unsafe local input")
    with path.open("rb", buffering=0) as stream:
        opened = os.fstat(stream.fileno())
        if not same_file(before, opened) or opened.st_size != before.st_size:
            raise RecoveryError("Local input changed")
        data = stream.read(opened.st_size)
        if len(data) != opened.st_size or stream.read(1):
            raise RecoveryError("Local input changed")
    return data


def hex_string(value, size):
    return isinstance(value, str) and len(value) == size and re.fullmatch(r"[0-9a-f]+", value)


def unique_fields(pairs):
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise RecoveryError("Duplicate ledger field")
    return fields


def reject_number(_):
    raise RecoveryError("Non-integer ledger number")


def source_offset(value):
    match = re.fullmatch(r"([+-])([01][0-9]|2[0-3]):([0-5][0-9]):([0-5][0-9])", value)
    if match is None or value == "-00:00:00":
        raise RecoveryError("Expected a source UTC offset in signed HH:MM:SS form")
    offset = datetime.timedelta(hours=int(match[2]), minutes=int(match[3]), seconds=int(match[4]))
    return -offset if match[1] == "-" else offset


def select_receipt(raw, trusted_hash, writer_profile, offset, artifact, now):
    if not hex_string(trusted_hash, 64) or not hmac.compare_digest(
        hashlib.sha256(raw).hexdigest(), trusted_hash,
    ):
        raise RecoveryError("Independent ledger hash mismatch")
    ledger = json.loads(
        raw.decode("utf-8"), object_pairs_hook=unique_fields,
        parse_float=reject_number, parse_constant=reject_number,
    )
    if raw != json.dumps(ledger, sort_keys=True, separators=(",", ":")).encode():
        raise RecoveryError("Noncanonical source ledger")
    if (not isinstance(ledger, dict) or set(ledger) != {"version", "profile", "receipts", "pending"}
            or type(ledger["version"]) is not int or ledger["version"] != 2
            or not hex_string(ledger["profile"], 64) or ledger["pending"] is not None
            or not isinstance(ledger["receipts"], dict) or not 0 < len(ledger["receipts"]) <= 128):
        raise RecoveryError("Invalid or unreconciled ledger")
    if not hex_string(writer_profile, 64) or not hmac.compare_digest(
        ledger["profile"], writer_profile,
    ):
        raise RecoveryError("Independent writer profile mismatch")
    if not artifact.endswith(".gpg") or not SNAPSHOT.fullmatch(artifact[:-4]):
        raise RecoveryError("Invalid ciphertext basename")

    stages, timestamps = set(), set()
    for name, item in ledger["receipts"].items():
        if not SNAPSHOT.fullmatch(name):
            raise RecoveryError("Invalid snapshot basename")
        recorded = datetime.datetime.strptime(name, SNAPSHOT_FORMAT)
        if not datetime.time(4, 30) <= recorded.time() < datetime.time(4, 50):
            raise RecoveryError("Snapshot outside backup window")
        if (not isinstance(item, dict) or set(item) != {
            "name", "snapshot_at", "verified_at", "stage", "cipher_size",
            "cipher_sha256", "plain_size", "plain_sha256",
        } or item["name"] != name or not hex_string(item["stage"], 32)
                or not all(type(item[k]) is int for k in
                           ("snapshot_at", "verified_at", "cipher_size", "plain_size"))
                or not 0 < item["snapshot_at"] <= item["verified_at"] <= now
                or not 0 < item["plain_size"] <= 512 * MIB
                or not 0 < item["cipher_size"] <= item["plain_size"] + 2 * MIB
                or not all(hex_string(item[k], 64) for k in ("cipher_sha256", "plain_sha256"))):
            raise RecoveryError("Invalid verification receipt")
        if item["stage"] in stages or item["snapshot_at"] in timestamps:
            raise RecoveryError("Ambiguous verification receipt")
        stages.add(item["stage"])
        timestamps.add(item["snapshot_at"])
    receipt = ledger["receipts"].get(artifact[:-4])
    if receipt is None:
        raise RecoveryError("Missing independent verification receipt")
    # The writer uses its local clock. Use the independently retained offset
    # for this receipt's epoch, since receipts can span different offsets.
    recorded = datetime.datetime.strptime(receipt["name"], SNAPSHOT_FORMAT)
    source_local = datetime.datetime(1970, 1, 1) + datetime.timedelta(
        seconds=receipt["snapshot_at"],
    ) + offset
    if source_local != recorded:
        raise RecoveryError("Independent source time does not match snapshot name")
    return receipt


def read_pin(raw, host):
    line = raw.decode("ascii")
    line = line[:-2] if line.endswith("\r\n") else line.removesuffix("\n")
    fields = line.split(" ")
    if len(fields) != 3 or fields[0] != host or fields[1] != HOST_KEY_ALGORITHM:
        raise RecoveryError("Expected the independently enrolled ECDSA P-256 host pin")
    algorithm, encoded = fields[1:]
    blob = base64.b64decode(encoded, validate=True)
    if not blob or base64.b64encode(blob).decode("ascii") != encoded:
        raise RecoveryError("Invalid enrolled host key bytes")
    return algorithm, blob


def matching_host_key(key, algorithm, blob):
    return key is not None and key.get_algorithm() == algorithm and hmac.compare_digest(
        key.public_data, blob,
    )


class ConsoleKeyEvent(ctypes.Structure):
    # KEY_EVENT_RECORD uses fixed Win32 field widths, including WCHAR.
    _fields_ = [
        ("down", ctypes.c_int32), ("repeat", ctypes.c_uint16),
        ("virtual_key", ctypes.c_uint16), ("scan_code", ctypes.c_uint16),
        ("character", ctypes.c_uint16), ("modifiers", ctypes.c_uint32),
    ]


class ConsoleInputRecord(ctypes.Structure):
    # INPUT_RECORD's union also holds non-key records of at most this size.
    _fields_ = [("kind", ctypes.c_uint16), ("key", ConsoleKeyEvent)]


def read_hidden_console(kernel, input_handle, output_handle, output, deadline, *, task=None):
    get_mode = win_call(
        kernel, "GetConsoleMode", wintypes.BOOL, wintypes.HANDLE,
        ctypes.POINTER(wintypes.DWORD),
    )
    flush_input = win_call(kernel, "FlushConsoleInputBuffer", wintypes.BOOL, wintypes.HANDLE)
    wait = win_call(
        kernel, "WaitForSingleObject", wintypes.DWORD, wintypes.HANDLE, wintypes.DWORD,
    )
    read = win_call(
        kernel, "ReadConsoleInputW", wintypes.BOOL, wintypes.HANDLE,
        ctypes.POINTER(ConsoleInputRecord), wintypes.DWORD, ctypes.POINTER(wintypes.DWORD),
    )
    mode = wintypes.DWORD()
    if not get_mode(input_handle, ctypes.byref(mode)) or mode.value & 0x0200:
        raise RecoveryError("SSH unlock requires native Windows console input")
    if not get_mode(output_handle, ctypes.byref(mode)):
        raise RecoveryError("SSH unlock requires native Windows console output")
    if not flush_input(input_handle):
        raise RecoveryError("SSH unlock could not prepare console input")

    # Low-level input events bypass the console's echo and line editor.
    # Keep UTF-16 code units bounded, including pasted or repeated keys.
    units = bytearray()
    event, count = ConsoleInputRecord(), wintypes.DWORD()
    try:
        print("SSH identity passphrase (hidden, Esc cancels): ", end="", file=output, flush=True)
        while True:
            check_deadline(deadline)
            state = wait(input_handle, 100)
            # asyncio.run handles Ctrl-C by requesting main-task cancellation.
            # Check explicitly while this synchronous console read owns the loop.
            if task is not None and task.cancelling():
                raise RecoveryError("SSH unlock cancelled")
            if state == 258:  # WAIT_TIMEOUT
                continue
            if state != 0 or not read(input_handle, ctypes.byref(event), 1, ctypes.byref(count)):
                raise RecoveryError("SSH unlock console input failed")
            if count.value != 1:
                raise RecoveryError("SSH unlock console input ended")
            key = event.key
            unit = key.character
            if event.kind != 1 or not key.down:
                continue
            if key.virtual_key == 27 or unit in (3, 4, 26, 27):  # Escape or Ctrl-C/D/Z
                raise RecoveryError("SSH unlock cancelled")
            if not unit:
                continue
            if unit in (10, 13):
                check_deadline(deadline)
                if not units:
                    raise RecoveryError("SSH unlock requires nonempty input")
                try:
                    return units.decode("utf-16-le")
                except UnicodeError:
                    raise RecoveryError("SSH unlock received invalid console text") from None
            if unit == 8:  # Backspace, including a complete surrogate pair.
                for _ in range(min(key.repeat, len(units) // 2)):
                    low = len(units) >= 2 and 0xDC <= units[-1] <= 0xDF
                    del units[-2:]
                    if low and len(units) >= 2 and 0xD8 <= units[-1] <= 0xDB:
                        del units[-2:]
                continue
            if unit < 32 or unit == 127 or not 0 < key.repeat <= 1024 - len(units) // 2:
                raise RecoveryError("SSH unlock received invalid or overlong console input")
            units.extend(unit.to_bytes(2, "little") * key.repeat)
    finally:
        # Discard queued input before handing the console back to the shell.
        if not flush_input(input_handle):
            raise RecoveryError("SSH unlock could not clear queued console input")
        print(file=output, flush=True)


def prompt_ssh_passphrase(deadline):
    if (os.name != "nt" or sys.stdin is None or sys.stdin is not sys.__stdin__
            or sys.stderr is None or sys.stderr is not sys.__stderr__):
        raise RecoveryError("SSH unlock requires a direct Windows console")
    import msvcrt

    try:
        return read_hidden_console(
            ctypes.WinDLL("kernel32", use_last_error=True),
            msvcrt.get_osfhandle(sys.stdin.fileno()), msvcrt.get_osfhandle(sys.stderr.fileno()),
            sys.stderr, deadline, task=asyncio.current_task(),
        )
    except KeyboardInterrupt:
        raise RecoveryError("SSH unlock cancelled") from None
    except (OSError, ValueError):
        raise RecoveryError("SSH unlock console is unavailable") from None


def load_ssh_identity(ssh, identity, *, unlock, deadline, prompt):
    key_errors = (ssh.KeyImportError, ssh.KeyEncryptionError)
    try:
        key = ssh.import_private_key(identity)
    except key_errors:
        if not unlock:
            raise RecoveryError(
                "Explicit PC identity could not be loaded. Protected identities need the local prompt",
            ) from None
    else:
        if unlock:
            raise RecoveryError("Selected identity loads without a passphrase. SSH unlock stopped")
        return key

    check_deadline(deadline)
    passphrase = prompt(deadline)
    try:
        check_deadline(deadline)
        if not isinstance(passphrase, str) or not passphrase:
            raise RecoveryError("SSH unlock requires nonempty console input")
        return ssh.import_private_key(identity, passphrase=passphrase)
    except key_errors:
        raise RecoveryError("SSH identity unlock failed") from None
    finally:
        del passphrase


@contextlib.asynccontextmanager
async def open_remote(args, pin, identity, deadline, *, ssh=None, prompt=prompt_ssh_passphrase):
    algorithm, blob = pin
    if algorithm != HOST_KEY_ALGORITHM:
        raise RecoveryError("Expected the independently enrolled ECDSA P-256 host pin")

    if ssh is None:
        import asyncssh as ssh

        if ssh.__version__ != "2.24.2":
            raise RecoveryError("Expected the reviewed AsyncSSH version")

    encoded_pin = algorithm.encode() + b" " + base64.b64encode(blob)
    namespace = f"{NAMESPACE}/{args.artifact}"
    connection = None
    try:
        expected_key = ssh.import_public_key(encoded_pin)
        if not matching_host_key(expected_key, *pin):
            raise RecoveryError("Invalid enrolled host key")
        key = load_ssh_identity(
            ssh, identity, unlock=args.prompt_for_ssh_passphrase, deadline=deadline, prompt=prompt,
        )
        if key.get_algorithm() not in CLIENT_KEY_ALGORITHMS:
            raise RecoveryError("Unsupported explicit SSH identity")

        class ExplicitClient(ssh.SSHClient):
            offered = False

            def public_key_auth_requested(self):
                if self.offered:
                    return None
                self.offered = True
                return [key]

        check_deadline(deadline)
        # Deliver a pending Ctrl-C from synchronous key import before starting SSH.
        await asyncio.sleep(0)
        async with asyncio.timeout_at(deadline):
            connection = await ssh.connect(
                args.host, port=22, family=socket.AF_INET, username=args.user,
                local_addr=(args.bind_address, 0), config=None, tunnel=None,
                proxy_command=None, canonicalize_hostname=False,
                known_hosts=([expected_key], [], []), x509_trusted_certs=None,
                x509_trusted_cert_paths=None, server_host_key_algs=[HOST_KEY_ALGORITHM],
                # AsyncSSH treats an empty agent path as a potential Windows
                # agent. client_keys=None disables agent/default key loading.
                client_factory=ExplicitClient, client_keys=None, client_certs=[],
                agent_path=None, agent_identities=None,
                pkcs11_provider=None, agent_forwarding=False, password=None,
                public_key_auth=True, preferred_auth=["publickey"], disable_trivial_auth=True,
                password_auth=False, kbdint_auth=False, host_based_auth=False,
                gss_auth=False, gss_kex=False, gss_host=None,
                signature_algs=SIGNATURES,
                kex_algs=["curve25519-sha256", "curve25519-sha256@libssh.org",
                          "ecdh-sha2-nistp256", "ecdh-sha2-nistp384", "ecdh-sha2-nistp521",
                          "diffie-hellman-group14-sha256", "diffie-hellman-group16-sha512"],
                encryption_algs=["aes128-ctr", "aes192-ctr", "aes256-ctr",
                                 "aes128-gcm@openssh.com", "aes256-gcm@openssh.com"],
                mac_algs=["hmac-sha2-256-etm@openssh.com", "hmac-sha2-512-etm@openssh.com",
                          "hmac-sha2-256", "hmac-sha2-512"],
                compression_algs=["none"],
                connect_timeout=15, login_timeout=15,
                window=32 * 1024, max_pktsize=16 * 1024,
            )
            if not matching_host_key(connection.get_server_host_key(), *pin):
                raise RecoveryError("Peer host key mismatch")
            sftp = await connection.start_sftp_client(env={}, send_env=[], sftp_version=3)
            if sftp.version != 3:
                sftp.exit()
                raise RecoveryError("Expected negotiated SFTP version 3")
            remote = await sftp.open(namespace, "rb", block_size=None)
            # On failure the connection is aborted rather than waiting for a
            # peer to acknowledge CLOSE after the deadline.
            yield remote.read
            await remote.close()
            sftp.exit()
            await sftp.wait_closed()
            connection.close()
            await connection.wait_closed()
    except Exception as exc:
        if isinstance(exc, (RecoveryError, TimeoutError)):
            raise
        raise RecoveryError("SSH identity, negotiation or transfer failed") from None
    finally:
        if connection is not None:
            connection.abort()
            with contextlib.suppress(TimeoutError):
                async with asyncio.timeout(2):
                    await connection.wait_closed()


def check_deadline(deadline):
    if time.monotonic() >= deadline:
        raise TimeoutError


def available_space(root):
    if os.name != "nt":
        return shutil.disk_usage(root).free
    # shutil.disk_usage uses total free bytes on Windows, which can exceed a
    # caller's quota. Use the caller-available result instead.
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    free_space = win_call(
        kernel, "GetDiskFreeSpaceExW", wintypes.BOOL, wintypes.LPCWSTR,
        ctypes.POINTER(ctypes.c_ulonglong), ctypes.c_void_p, ctypes.c_void_p,
    )
    available = ctypes.c_ulonglong()
    check_win(free_space(str(root), ctypes.byref(available), None, None))
    return available.value


def require_space(root, outstanding):
    if available_space(root) < RESERVE + outstanding:
        raise RecoveryError("Insufficient restore disk reserve")


async def copy_exact(read, fd, size, expected, root, other_budget, deadline):
    remaining = size
    while remaining:
        check_deadline(deadline)
        require_space(root, remaining + other_budget)
        requested = min(CHUNK, remaining)
        data = await read(requested)
        if not isinstance(data, bytes) or not 0 < len(data) <= requested:
            raise RecoveryError("Artifact shorter than receipt or response exceeded read bound")
        view = memoryview(data)
        while view:
            check_deadline(deadline)
            require_space(root, remaining + other_budget)
            count = os.write(fd, view)
            if not 0 < count <= len(view):
                raise RecoveryError("Incomplete local write")
            remaining -= count
            view = view[count:]
    check_deadline(deadline)
    if await read(1) != b"":
        raise RecoveryError("Artifact exceeds receipt size")
    check_deadline(deadline)
    require_space(root, other_budget)
    os.fsync(fd)
    verify_file(fd, size, expected, deadline)


def verify_file(fd, size, expected, deadline):
    if os.fstat(fd).st_size != size:
        raise RecoveryError("Artifact size mismatch after local write")
    os.lseek(fd, 0, os.SEEK_SET)
    digest = hashlib.sha256()
    remaining = size
    while remaining:
        check_deadline(deadline)
        data = os.read(fd, min(CHUNK, remaining))
        if not data:
            raise RecoveryError("Artifact shortened after local write")
        digest.update(data)
        remaining -= len(data)
    if os.read(fd, 1) or not hmac.compare_digest(digest.hexdigest(), expected):
        raise RecoveryError("Artifact digest mismatch")
    check_deadline(deadline)


def windows_pipe_available(fd):
    import msvcrt

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    peek = win_call(
        kernel, "PeekNamedPipe", wintypes.BOOL, wintypes.HANDLE, ctypes.c_void_p,
        wintypes.DWORD, ctypes.c_void_p, ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p,
    )
    available = wintypes.DWORD()
    if peek(msvcrt.get_osfhandle(fd), None, 0, None, ctypes.byref(available), None):
        return available.value
    error = ctypes.get_last_error()
    if error in (109, 232):  # Broken pipe / no writer.
        return None
    raise ctypes.WinError(error)


async def decrypt(args, cipher_fd, plain_fd, receipt, root, deadline, *, popen):
    os.lseek(cipher_fd, 0, os.SEEK_SET)
    command = [
        str(args.gpg), "--no-options", "--homedir", str(args.gpg_home),
        "--batch", "--no-tty", "--no-autostart", "--pinentry-mode", "error",
        "--no-auto-key-retrieve", "--no-auto-key-import", "--disable-dirmngr",
        "--no-symkey-cache", "--output", "-", "--decrypt", "-",
    ]
    process = popen(
        command, stdin=cipher_fd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        bufsize=0, close_fds=True, cwd=str(args.gpg.parent),
    )
    try:
        fd = process.stdout.fileno()

        async def read(size):
            while True:
                check_deadline(deadline)
                if os.name == "nt":
                    available = windows_pipe_available(fd)
                    if available is None:
                        return b""
                    if available:
                        return os.read(fd, min(size, available))
                elif select.select([fd], [], [], 0)[0]:
                    return os.read(fd, size)
                await asyncio.sleep(0.01)

        await copy_exact(
            read, plain_fd, receipt["plain_size"], receipt["plain_sha256"], root, 0, deadline,
        )
        if process.wait(timeout=max(0, deadline - time.monotonic())):
            raise RecoveryError("GPG decryption failed")
    finally:
        try:
            if process.poll() is None:
                process.kill()
                process.wait(timeout=2)
        finally:
            process.stdout.close()


def quick_check(path, fd, deadline):
    check_deadline(deadline)
    os.lseek(fd, 0, os.SEEK_SET)
    header = os.read(fd, 100)
    page_size = int.from_bytes(header[16:18], "big")
    page_size = 65536 if page_size == 1 else page_size
    pages = int.from_bytes(header[28:32], "big")
    if (len(header) != 100 or header[:16] != b"SQLite format 3\x00"
            or not 512 <= page_size <= 65536 or page_size & (page_size - 1)
            or header[18:20] != b"\x01\x01" or page_size * pages != os.fstat(fd).st_size):
        raise RecoveryError("Invalid standalone SQLite snapshot")
    try:
        with contextlib.closing(sqlite3.connect(
            path.as_uri() + "?mode=ro&immutable=1", uri=True, timeout=0,
        )) as db:
            db.execute("PRAGMA trusted_schema=OFF")
            db.execute("PRAGMA temp_store=MEMORY")
            db.set_progress_handler(lambda: time.monotonic() >= deadline, 1000)
            if db.execute("PRAGMA quick_check(1)").fetchall() != [("ok",)]:
                raise RecoveryError("SQLite quick_check failed")
    except sqlite3.Error:
        check_deadline(deadline)
        raise RecoveryError("SQLite quick_check failed") from None
    check_deadline(deadline)


class Staging:
    def __init__(self, root):
        self.path = root / f".homehub-recovery-{uuid.uuid4().hex}"
        # Python 3.13 gives mode 0700 special Windows ACL semantics. Inherit
        # the ACL already verified on the private root.
        self.path.mkdir(mode=0o777 if os.name == "nt" else 0o700)
        self.identity = self.path.lstat()
        self.files = {}

    def create(self, name):
        path = self.path / name
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_RDWR | getattr(os, "O_BINARY", 0), 0o600)
        try:
            self.files[path] = os.fstat(fd)
        except BaseException:
            os.close(fd)
            raise
        return fd

    def check(self, path, info, *, directory=False):
        current = path.lstat()
        expected_type = stat.S_ISDIR if directory else stat.S_ISREG
        if (not same_file(current, info) or not expected_type(current.st_mode)
                or getattr(current, "st_file_attributes", 0) & REPARSE_POINT
                or (not directory and current.st_nlink != 1)):
            raise RecoveryError("Staging identity changed. Inspect private staging locally")

    def remove(self, path):
        self.check(path, self.files[path])
        path.unlink()
        del self.files[path]

    def cleanup(self):
        self.check(self.path, self.identity, directory=True)
        for path in list(self.files):
            self.remove(path)
        self.path.rmdir()


def check_destination(destination, deadline):
    check_deadline(deadline)
    # Also resolve the exact Windows path in case it is an alternate name.
    if os.path.lexists(destination):
        raise RecoveryError("Restore destination or related file already exists")
    name = destination.name.casefold()
    prefixes = (name + "-", name + ".")
    with os.scandir(destination.parent) as entries:
        for entry in entries:
            check_deadline(deadline)
            candidate = entry.name.casefold()
            if candidate == name or candidate.startswith(prefixes):
                raise RecoveryError("Restore destination or related file already exists")


async def recover(args, root, receipt, pin, identity, remote, popen, paths, deadline):
    destination = root / "restored.db"
    check_destination(destination, deadline)
    require_space(root, receipt["cipher_size"] + receipt["plain_size"])
    stage = Staging(root)
    try:
        with contextlib.ExitStack() as files:
            cipher_fd = stage.create("cipher.gpg")
            files.callback(os.close, cipher_fd)
            async with remote(args, pin, identity, min(deadline, time.monotonic() + 90)) as read:
                await copy_exact(
                    read, cipher_fd, receipt["cipher_size"], receipt["cipher_sha256"],
                    root, receipt["plain_size"], deadline,
                )
            require_space(root, receipt["plain_size"])
            plain_fd = stage.create("plain.db")
            files.callback(os.close, plain_fd)
            await decrypt(
                args, cipher_fd, plain_fd, receipt, root, min(deadline, time.monotonic() + 90),
                popen=popen,
            )
            plain = stage.path / "plain.db"
            stage.check(plain, stage.files[plain])
            quick_check(plain, plain_fd, min(deadline, time.monotonic() + 30))
        stage.remove(stage.path / "cipher.gpg")
        stage.check(plain, stage.files[plain])
        require_space(root, 0)
        check_destination(destination, deadline)
        check_deadline(deadline)
        paths.publish(plain, destination)
        del stage.files[plain]
    finally:
        try:
            stage.cleanup()
        except OSError:
            raise RecoveryError("Private staging cleanup incomplete. Inspect locally") from None


class RecoveryParser(argparse.ArgumentParser):
    def error(self, _message):
        self.exit(2, "Recovery stopped. Invalid command arguments. See --help\n")


def main(argv=None, *, paths=None, remote=open_remote, popen=subprocess.Popen, seconds=240):
    parser = RecoveryParser(description=__doc__, allow_abbrev=False)
    for field in ("ledger", "ledger-sha256", "writer-profile", "source-utc-offset", "artifact",
                  "restore-root", "host", "bind-address", "user", "host-pin", "identity",
                  "gpg", "gpg-home"):
        parser.add_argument("--" + field, required=True)
    parser.add_argument("--owner-preflight-complete", action="store_true")
    parser.add_argument(
        "--prompt-for-ssh-passphrase", action="store_true",
        help="unlock the selected SSH identity using the hidden local Windows console",
    )
    args = parser.parse_args(argv)

    try:
        if not args.owner_preflight_complete:
            raise RecoveryError("Owner storage, custody and compatibility preflight required")
        if paths is None:
            if (os.name != "nt" or sys.implementation.name != "cpython"
                    or sys.version_info[:3] != (3, 13, 15) or sysconfig.get_platform() != "win-amd64"
                    or sysconfig.get_config_var("Py_GIL_DISABLED")):
                raise RecoveryError("Expected reviewed Windows x64 CPython 3.13.15")
            if not sys.flags.isolated:
                raise RecoveryError("Run with Python isolated mode (-I)")
            paths = WindowsPaths()
        deadline = time.monotonic() + seconds
        ipaddress.IPv4Address(args.host)
        ipaddress.IPv4Address(args.bind_address)
        if not re.fullmatch(r"[a-z_][a-z0-9_-]{0,31}", args.user):
            raise RecoveryError("Invalid explicit SFTP account")

        with contextlib.ExitStack() as guards:
            root = paths.guard(guards, args.restore_root, directory=True, private=True)
            ledger = paths.guard(guards, args.ledger)
            receipt = select_receipt(
                read_local(ledger, MAX_LEDGER), args.ledger_sha256, args.writer_profile,
                source_offset(args.source_utc_offset), args.artifact, int(time.time()),
            )
            pin = read_pin(read_local(paths.guard(guards, args.host_pin), 4096), args.host)
            identity = read_local(paths.guard(guards, args.identity), 64 * 1024)
            args.gpg = paths.guard(guards, args.gpg)
            if args.gpg.suffix.lower() != ".exe":
                raise RecoveryError("Expected approved GPG executable")
            args.gpg_home = paths.guard(guards, args.gpg_home, directory=True)
            asyncio.run(recover(args, root, receipt, pin, identity, remote, popen, paths, deadline))
    except RecoveryError as exc:
        print(f"Recovery stopped. {exc}", file=sys.stderr)
    except (TimeoutError, subprocess.TimeoutExpired):
        print("Recovery stopped. Deadline exceeded", file=sys.stderr)
    except FileExistsError:
        print("Recovery stopped. A local destination already exists", file=sys.stderr)
    except (OSError, ValueError, RecursionError, sqlite3.Error, ImportError, KeyboardInterrupt):
        print("Recovery stopped. Invalid input or local recovery failure", file=sys.stderr)
    else:
        print("Verified recovery published as restored.db")
        return 0
    return 1


if __name__ == "__main__":
    logging.disable(logging.CRITICAL)
    sys.exit(main())
