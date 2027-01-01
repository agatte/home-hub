"""Local, one-shot radio sessions. No USB opens on import or health checks."""

from contextlib import contextmanager
import io
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import threading
import time
import wave
from contextlib import nullcontext

from . import rds

_LINUX = sys.platform.startswith("linux")
FREQUENCIES = {
    "fm": rds.FREQUENCIES,
    "air": (1_090_000_000,),
    "weather": tuple(range(162_400_000, 162_550_001, 25_000)),
    "picture": (437_550_000, 145_800_000),
    "sea": (162_000_000,),  # Center of the two AIS channels, 161.975 and 162.025 MHz
}
LIMITS = {"fm": 15, "air": 7200, "weather": 60, "picture": 240, "sea": 7200}
RATE = 24_000
_START_TIMEOUT = 8.0
_STALL_TIMEOUT = 3.0
_TUNER = threading.Lock()


class ReceiverError(RuntimeError):
    """Safe for display. Decoder output and device identifiers stay private."""

    def __init__(self, code, message):
        self.code = code
        super().__init__(message)


def _linux_tuner():
    """Read kernel device records and check file permissions without opening USB."""
    try:
        records = Path("/sys/bus/usb/devices").iterdir()
        nodes = []
        for entry in records:
            if ":" in entry.name:  # interface records repeat the device ID
                continue
            try:
                record = (entry / "uevent").read_text("ascii", errors="replace")
            except FileNotFoundError:  # Device disappeared during enumeration.
                continue
            if not re.search(r"^PRODUCT=0?bda/283[28]/", record, re.M | re.I):
                continue
            path = re.search(r"^DEVNAME=(bus/usb/\d{3}/\d{3})$", record, re.M)
            if not path:
                return "detected", "unknown", None
            nodes.append("/dev/" + path.group(1))
        if not nodes:
            return "absent", "unknown", None
        if len(nodes) > 1:
            return "detected", "multiple", None
        node = nodes[0]
        allowed = os.access(node, os.R_OK | os.W_OK)
        return "detected", "accessible" if allowed else "permission", node
    except OSError:
        return "unknown", "unknown", None


def _linux_bin(mode):
    if mode == "sea":
        ais = "/usr/bin/AIS-catcher"
        return ais if os.path.isfile(ais) else "/usr/local/bin/AIS-catcher"
    return "/usr/bin/rtl_adsb" if mode == "air" else "/usr/bin/rtl_fm"


def _linux_available(mode):
    path = _linux_bin(mode)
    return os.path.isfile(path) and os.access(path, os.X_OK)


def health():
    usb, driver = _linux_tuner()[:2] if _LINUX else ("absent", "unknown")
    return {
        "available": {m: _LINUX and _linux_available(m) for m in FREQUENCIES},
        "usb": usb,
        "driver": driver,
    }


def _command(mode, frequency, seconds):
    if (
        type(mode) is not str
        or mode not in FREQUENCIES
        or type(frequency) is not int
        or frequency not in FREQUENCIES[mode]
    ):
        raise ReceiverError("channel", "Choose one of the receiver channels.")
    if type(seconds) is not int or not 1 <= seconds <= LIMITS[mode]:
        raise ReceiverError("duration", "Choose a listen length within the channel limit.")
    if mode == "air":
        exe = _linux_bin(mode)
        return [exe, "-d", "0"]
    if mode == "sea":
        # A single local SDR, no servers, config file, sharing, web map or file output.
        exe = _linux_bin(mode)
        return [exe, "-d:0", "-c", "AB", "-o", "1", "-v", "5", "-T", str(seconds + 15)]
    exe = _linux_bin(mode)
    args = [exe, "-d", "0", "-M", "fm", "-f", str(frequency)]
    if mode == "fm":
        # Preserve the 57 kHz subcarrier. Only the repeated station label leaves the decoder.
        return args + ["-s", str(rds.RATE), "-"]
    if mode == "weather":
        args += ["-s", str(RATE), "-E", "deemp"]
    else:
        # More room for orbital Doppler before demodulation. Preserve the picture tones.
        args += ["-s", str(RATE * 2), "-r", str(RATE)]
    return args + ["-E", "dc", "-"]


def _air_band(line):
    """Return -1 for rejected frames, None for no usable baro height, else a band."""
    if not re.fullmatch(rb"\*[0-9a-fA-F]{28};", line):
        return -1
    frame = bytes.fromhex(line[1:-1].decode("ascii"))
    tc = frame[4] >> 3
    if frame[0] >> 3 != 17 or tc not in (*range(1, 23), 28, 29, 31):
        return -1
    # Plain Mode S 112-bit radio frame error detection. Never repair bad data.
    remainder = int.from_bytes(frame, "big")
    while remainder.bit_length() >= 25:
        remainder ^= 0x1FFF409 << (remainder.bit_length() - 25)
    if remainder:
        return -1
    # Only Q=1 barometric, in 25 ft increments. GNSS heights have a different scale.
    if 9 <= tc <= 18:
        ac = frame[5] << 4 | frame[6] >> 4
        if ac & 0x10:
            feet = ((ac >> 5) * 16 + (ac & 15)) * 25 - 1000
            if feet >= 0:
                return min(feet // 10000, 5)
    return None


def _sea_report(line):
    """Accept only checksum-valid single-sentence public AIS position reports."""
    match = re.fullmatch(rb"!AIVDM,1,1,\d?,[AB],([1-3BC][0-W\x60-w]+),0\*([\da-fA-F]{2})", line)
    if not match:
        return False
    payload, expected = match.groups()
    if len(payload) != (52 if payload.startswith(b"C") else 28):
        return False
    checksum = 0
    for byte in line[1:-3]:
        checksum ^= byte
    return checksum == int(expected, 16)


def _audio_level(pcm):
    """Meter of demodulated audio, including noise, mapped from -60..0 dBFS."""
    samples = memoryview(pcm).cast("h")  # Ubuntu x64 is little-endian.
    power = sum(n * n for n in samples) / len(samples)
    if not power:
        return 0
    db = 10 * math.log10(power / (32768**2))
    return min(100, max(0, round((db + 60) * 100 / 60)))


class _Listen:
    def __init__(self, mode, frequency, seconds):
        self.mode = mode
        self.frequency = frequency
        self.seconds = seconds
        self.pcm = bytearray() if mode in ("weather", "picture") else None
        self.bins = [0] * seconds
        self.altitudes = [0] * 6 if mode == "air" else []
        self.count = 0
        self.partial = b""

    def feed(self, data, elapsed):
        if self.pcm is not None:
            size = RATE * 2
            before = len(self.pcm) // size
            self.pcm.extend(data[: self.seconds * size - len(self.pcm)])
            for i in range(before, len(self.pcm) // size):
                self.bins[i] = _audio_level(self.pcm[i * size : (i + 1) * size])
            return len(self.pcm) == self.seconds * size

        idx = min(self.seconds - 1, int(elapsed))
        *lines, tail = (self.partial + data).split(b"\n")
        self.partial = tail if len(tail) <= 128 else b"?"  # Poison an overlong line.
        for line in lines:
            line = line.rstrip(b"\r")
            if self.mode == "air":
                band = _air_band(line)
                if band == -1:
                    continue
                if band is not None:
                    self.altitudes[band] += 1
            elif not _sea_report(line):
                continue
            self.bins[idx] += 1
            self.count += 1
        return False

    def status(self, elapsed):
        if self.pcm is not None:
            elapsed = len(self.pcm) / (RATE * 2)
            extent = int(elapsed)  # Publish complete RMS intervals.
        else:
            elapsed = min(elapsed, self.seconds)
            extent = min(self.seconds, int(elapsed) + 1)
        return {
            "mode": self.mode,
            "frequency": self.frequency,
            "seconds": self.seconds,
            "elapsed": round(elapsed, 3),
            "count": self.count,
            "bins": self.bins[:extent],
            "altitudes": self.altitudes.copy(),
            "sample_rate": RATE if self.pcm is not None else 0,
        }

    def result(self):
        result = self.status(self.seconds)
        result["wav"] = None
        if self.pcm is not None:
            if len(self.pcm) != self.seconds * RATE * 2:
                raise ReceiverError("incomplete", "The radio stopped before the clip was complete.")
            stream = io.BytesIO()
            with wave.open(stream, "wb") as output:
                output.setparams((1, 2, RATE, 0, "NONE", "not compressed"))
                output.writeframes(self.pcm)
            result["wav"] = stream.getvalue()
        return result


# A fresh isolated interpreter sets Linux's parent-death signal before exec.
# This avoids preexec_fn in a threaded HTTP server and works from a zipapp.
# Normal exits always request SIGTERM to let librtlsdr restore the DVB driver.
_LINUX_EXEC = """
import ctypes, os, signal, sys
if ctypes.CDLL(None).prctl(1, signal.SIGKILL, 0, 0, 0) or os.getppid() != int(sys.argv[1]):
    sys.exit(90)
os.execv(sys.argv[2], sys.argv[2:])
"""


_HOLD_TIMEOUT = 3.0
_POWER_ERROR = "Night Mail could not keep the laptop awake. Check Ubuntu sleep permissions."


@contextmanager
def keep_awake(stop_event):
    """Hold only suspend, never display idle, screen lock or lid handling."""
    _check_stop(stop_event)
    # systemd-inhibit starts the helper only after logind grants the lock.
    # EOF releases it even if HomeHub is killed. Keep the radio's own
    # parent-death signal and graceful USB shutdown independent.
    try:
        guard = subprocess.Popen(
            [
                "/usr/bin/systemd-inhibit", "--what=sleep", "--mode=block",
                "--who=Night Mail", "--why=Recording a radio signal", "--",
                sys.executable, "-I", "-B", "-S", "-c",
                "import os; os.write(1, b'1'); os.read(0, 1)",
            ],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            close_fds=True, bufsize=0, start_new_session=True,
        )
    except OSError:
        raise ReceiverError("power", _POWER_ERROR) from None
    try:
        try:
            os.set_blocking(guard.stdout.fileno(), False)
            deadline = time.monotonic() + _HOLD_TIMEOUT
            while True:
                _check_stop(stop_event)
                if guard.poll() is not None or time.monotonic() >= deadline:
                    raise ReceiverError("power", _POWER_ERROR)
                if guard.stdout.read(1) == b"1":
                    break
                stop_event.wait(0.05)
        except OSError:
            raise ReceiverError("power", _POWER_ERROR) from None
        yield guard
    finally:
        guard.stdin.close()
        guard.stdout.close()
        try:
            guard.wait(timeout=1)
        except subprocess.TimeoutExpired:
            guard.kill()
            guard.wait(timeout=1)


def _launch(argv):
    if _LINUX:
        return subprocess.Popen(
            [sys.executable, "-I", "-B", "-S", "-c", _LINUX_EXEC, str(os.getpid()), *argv],
            cwd="/",
            env={"LC_ALL": "C", "PATH": "/usr/bin:/bin"},
            start_new_session=True,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            shell=False,
            bufsize=0,
            close_fds=True,
        )
    raise ReceiverError("tools", "Connect the receiver to the Ubuntu host.")


def _check_stop(event):
    if event.is_set():
        raise ReceiverError("cancelled", "Listening stopped. No new recording was kept.")


def _finish(process):
    try:
        if _LINUX and process.poll() is None:
            process.terminate()
            # Let both RTL tools run their SIGTERM handlers. Keep draining bounded
            # pipe chunks so a final write cannot block their device-release code.
            until = time.monotonic() + 1.25
            while process.poll() is None and time.monotonic() < until:
                for pipe in (process.stdout, process.stderr):
                    if not os.get_blocking(pipe.fileno()):
                        pipe.read(16384)
                time.sleep(0.01)
    finally:
        try:
            if process.poll() is None:
                process.kill()
            process.wait(timeout=2)
        finally:
            process.stdout.close()
            process.stderr.close()


_PERMISSION = "Reconnect the receiver while signed in on this Ubuntu desktop. Check USB access if it stays blocked."


def _read(process, session, event, update, usb_node=None, guard=None):
    for pipe in (process.stdout, process.stderr):
        os.set_blocking(pipe.fileno(), False)  # Python 3.12+ supports Windows pipes.
    launched = last_data = time.monotonic()
    started = None
    report_at = check_usb_at = launched
    tail = b""
    audio_mode = session.pcm is not None or session.mode == "fm"
    while True:
        _check_stop(event)
        now = time.monotonic()
        if guard is not None and now >= report_at and guard.poll() is not None:
            raise ReceiverError("power", _POWER_ERROR)
        if usb_node and now >= check_usb_at:
            if not os.path.exists(usb_node):
                raise ReceiverError(
                    "disconnected", "The receiver was disconnected. Plug it in and try again."
                )
            check_usb_at = now + 0.5
        err = process.stderr.read(8192)
        if err:
            diagnostic = tail + err.lower()
            # Never send raw stderr to the UI, a file or an exception.
            if _LINUX and (
                b"device permissions" in diagnostic or b"permission denied" in diagnostic
            ):
                raise ReceiverError("permission", _PERMISSION)
            if any(
                word in diagnostic
                for word in (
                    b"no supported devices",
                    b"failed to open",
                    b"failed to set",
                    b"cannot open",
                    b"cannot set",
                    b"library error",
                    b"lost device",
                    b"device disconnected",
                    b"usb_claim_interface",
                    b"rtlsdr: timeout",
                    b"device manager: no",
                    b"multiple devices match",
                    b"cannot claim",
                    b"no supported tuner",
                    b"detaching kernel driver failed",
                )
            ):
                if _LINUX:
                    raise ReceiverError(
                        "device", "Close other radio apps, then reconnect the receiver and retry."
                    )
                raise ReceiverError(
                    "device", "Check the USB permissions and close any other radio apps."
                )
            if started is None and not audio_mode:
                if (session.mode == "air" and b"sampling at 2000000 s/s" in diagnostic) or (
                    session.mode == "sea" and b"settings  :" in diagnostic
                ):
                    started = now
            tail = diagnostic[-64:]
        data = process.stdout.read(16384)
        if process.poll() is not None or data == b"":
            raise ReceiverError(
                "disconnected", "The radio program stopped. Check the receiver and try again."
            )
        if data:
            last_data = now
            if started is None and audio_mode:
                started = now
            elif started is None:
                # One good report also confirms startup. Banners or garbage alone
                # must never turn a failed start into a successful silent watch.
                session.feed(data, 0)
                if session.count:
                    started = now
                data = None
        if started is None:
            if now - launched >= _START_TIMEOUT:
                raise ReceiverError(
                    "timeout", "The receiver did not start. Check the USB connection."
                )
        else:
            elapsed = now - started
            if not audio_mode and elapsed >= session.seconds:
                return
            if audio_mode and (now - last_data > _STALL_TIMEOUT or elapsed > session.seconds + 5):
                raise ReceiverError(
                    "timeout", "Audio stopped arriving. Check the receiver and try again."
                )
            if data and session.feed(data, elapsed):
                return
            if update is not None and now >= report_at:
                update(session.status(elapsed))
                report_at = now + 0.25
        if not data and not err:
            event.wait(0.004 if session.mode == "fm" else 0.02)


def capture(mode, frequency, seconds, stop_event, on_update=None, *, held=None):
    """Run on a caller-owned worker only after a manual listen request.

    Frequency is integer Hz. A single tuner serves all modes. Events cancel a
    session and drop all partial data. The last returned dict includes wav bytes
    only for audio modes. Interim updates contain no audio or packet payloads.
    """
    argv = _command(mode, frequency, seconds)
    _check_stop(stop_event)
    if not _TUNER.acquire(blocking=False):
        raise ReceiverError("busy", "The receiver is already listening.")
    try:
        state = health()
        if not state["available"][mode]:
            raise ReceiverError(
                "tools",
                "Install AIS-catcher on the Latitude."
                if mode == "sea"
                else "Check Ubuntu’s rtl-sdr package on the Latitude.",
            )
        if state["usb"] == "absent":
            raise ReceiverError("absent", "Connect the receiver before listening.")
        if state["driver"] == "permission":
            raise ReceiverError("permission", _PERMISSION)
        if state["driver"] == "multiple":
            raise ReceiverError("device", "Leave one RTL-SDR receiver connected, then try again.")
        if mode == "sea" and state["usb"] != "detected":
            raise ReceiverError(
                "device", "Connect one RTL-SDR receiver for the two marine channels."
            )
        _check_stop(stop_event)
        session = rds.Listen(frequency, seconds) if mode == "fm" else _Listen(mode, frequency, seconds)
        usb_node = _linux_tuner()[2] if _LINUX else None
        # A watch keeps one lock across retunes, including the handoff between tools.
        with (keep_awake(stop_event) if held is None else nullcontext(held)) as guard:
            _check_stop(stop_event)
            process = _launch(argv)
            try:
                _read(process, session, stop_event, on_update, usb_node, guard)
            finally:
                _finish(process)
        _check_stop(stop_event)
        return session.result()
    except (OSError, subprocess.SubprocessError):
        raise ReceiverError(
            "process", "Check the Ubuntu radio package and USB connection."
        ) from None
    finally:
        _TUNER.release()
