"""Desktop camera privacy. No device or network work at import time."""
from concurrent.futures import Future
from contextlib import contextmanager
from queue import Empty, Queue
import threading
import time

import httpx


# One supervisor, one backend. The optional monitor listener can veto capture,
# never authorize it. No second subscription to the household WebSocket.
_listeners = set()
_lock = threading.Lock()
POLL_SECONDS = 0.8
LEASE_SECONDS = 2.0


def mode_update(data):
    with _lock:
        for listener in _listeners:
            listener(data)


class CameraPaused(Exception):
    """The camera's current awake interval ended."""


class SleepGate:
    """A single Sleep event invalidates every outstanding read and old tick."""

    def __init__(self):
        self._lock = threading.Lock()
        self._refresh = threading.Event()
        self._epoch = 0
        self._until = 0.0
        self._camera = None

    def _pause(self):
        self._epoch += 1
        self._until = 0.0
        if self._camera is not None:
            self._camera.interrupt()

    def _notify(self, data):
        with self._lock:
            if (
                not isinstance(data, dict) or data.get("mode") == "sleeping"
                or data.get("house_state") == "sleeping"
            ):
                self._pause()
            elif not self._until:
                self._refresh.set()

    def current(self):
        with self._lock:
            if time.monotonic() >= self._until:
                return None
            return self._epoch

    def remaining(self, epoch):
        with self._lock:
            if epoch != self._epoch:
                return 0.0
            return max(0.0, self._until - time.monotonic())

    def poll(self, client, url):
        with self._lock:
            epoch = self._epoch
            started = time.monotonic()
        try:
            response = client.get(url, timeout=1.0, headers={"Cache-Control": "no-cache"})
            response.raise_for_status()
            data = response.json()
            awake = isinstance(data, dict) and data.get("sleeping") is False
        except (httpx.HTTPError, ValueError):
            awake = False
        with self._lock:
            if epoch != self._epoch:
                return
            now = time.monotonic()
            if not awake or now - started >= POLL_SECONDS:
                self._pause()
                return
            if now >= self._until:
                self._pause()
            self._until = started + LEASE_SECONDS

    @contextmanager
    def watching(self, capture):
        done = threading.Event()

        def renew():
            while not done.is_set():
                self._refresh.clear()
                if capture.is_presence_enabled() or capture.is_emotion_enabled():
                    self.poll(capture._client, capture._mode_endpoint)
                else:
                    with self._lock:
                        self._pause()
                self._refresh.wait(POLL_SECONDS)

        with _lock:
            _listeners.add(self._notify)
        worker = threading.Thread(target=renew, name="camera-sleep", daemon=True)
        worker.start()
        try:
            yield
        finally:
            with _lock:
                _listeners.discard(self._notify)
            done.set()
            self._refresh.set()
            with self._lock:
                self._pause()
            worker.join(timeout=2.0)


class CameraHandle:
    """Serialize DirectShow on one thread, independent of inference and HTTP.

    Sleep queues a close, not a concurrent release during an OpenCV read.
    A native call already in progress must return before the driver can close.
    """

    def __init__(self, gate, epoch, open_camera):
        if epoch is None or epoch != gate.current():
            raise CameraPaused
        self._jobs = Queue()
        self._stopped = threading.Event()
        self._gate = gate
        self._epoch = epoch
        self._thread = threading.Thread(
            target=self._run, args=(open_camera,), name="camera-driver", daemon=True,
        )
        with gate._lock:
            if gate._camera is not None:
                raise RuntimeError("Previous camera still attached")
            gate._camera = self
        self._thread.start()

    def interrupt(self):
        if not self._stopped.is_set():
            self._stopped.set()
            self._jobs.put(None)

    def _run(self, open_camera):
        cap = None
        try:
            while remaining := self._gate.remaining(self._epoch):
                try:
                    job = self._jobs.get(timeout=remaining)
                except Empty:
                    continue
                if job is None or self._gate.current() != self._epoch:
                    break
                future, name, args = job
                try:
                    if cap is None:
                        cap = open_camera()
                    if self._gate.current() != self._epoch:
                        break
                    future.set_result(getattr(cap, name)(*args))
                except Exception as exc:
                    future.set_exception(exc)
                finally:
                    # Do not retain a Future holding the previous image while idle.
                    job = future = None
        finally:
            self._stopped.set()
            if cap is not None:
                cap.release()

    def _call(self, method, *args):
        if self._stopped.is_set():
            raise CameraPaused
        future = Future()
        self._jobs.put((future, method, args))
        while True:
            try:
                value = future.result(timeout=0.1)
                break
            except TimeoutError:
                if self._stopped.is_set():
                    raise CameraPaused
                if future.done():
                    value = future.result()
                    break
        if self._gate.current() != self._epoch:
            raise CameraPaused
        return value

    def isOpened(self):
        return self._call("isOpened")

    def read(self):
        return self._call("read")

    def set(self, prop, value):
        return self._call("set", prop, value)

    def release(self):
        self.interrupt()
        self._thread.join()
        with self._gate._lock:
            if self._gate._camera is self:
                self._gate._camera = None
