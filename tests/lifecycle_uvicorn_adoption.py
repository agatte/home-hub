"""Standalone Linux feasibility test for adoption of an admitted Unix listener."""

import argparse
import asyncio
import errno
import importlib.metadata
import io
import json
import os
import re
import secrets
import select
import shutil
import signal
import socket
import stat
import subprocess
import sys
import tempfile
import time
from contextlib import ExitStack, contextmanager, redirect_stdout
from pathlib import Path

BACKLOG = 4
TIMEOUT = 8
PINS = {"uvicorn": "0.44.0", "click": "8.1.8", "h11": "0.16.0"}
REJECTIONS = {
    "missing": "missing descriptor",
    "closed": "invalid descriptor",
    "bound-only": "listener is not listening",
    "wrong-socket": "descriptor identity mismatch",
    "replaced-path": "pathname identity mismatch",
    "stale-invocation": "invocation mismatch",
}
FAILED_STARTUP = 23
REJECTED = 24
FIXTURE = Path(__file__).resolve()
ENV = {"PATH": os.defpath, "LC_ALL": "C", "TZ": "UTC"}
ABSENT_NSCD_PROBE = re.compile(
    r"connect\([0-9]+<UNIX-STREAM:\[[0-9]+\]>, "
    r'\{sa_family=AF_UNIX, sun_path="/var/run/nscd/socket"\}, 110\)'
    r" += -1 ENOENT \(No such file or directory\)"
)


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def identity(info):
    return [info.st_dev, info.st_ino]


def path_identity(path):
    info = path.lstat()
    require(stat.S_ISSOCK(info.st_mode), f"Expected a socket at {path}")
    return identity(info)


def exchange(control, expected):
    received = control.recv(4096).decode()
    require(received == expected, f"Expected event {expected!r}, received {received!r}")


def emit(control, event):
    control.sendall(event.encode())


def admit(stack, selected, fd, invocation, path):
    if invocation != selected["invocation"]:
        raise ValueError("invocation mismatch")
    if fd is None:
        raise ValueError("missing descriptor")
    try:
        listener = stack.enter_context(socket.socket(fileno=fd))
    except OSError as exc:
        raise ValueError("invalid descriptor") from exc
    if identity(os.fstat(fd)) != selected["descriptor"]:
        raise ValueError("descriptor identity mismatch")
    if (
        listener.family != socket.AF_UNIX
        or listener.type != socket.SOCK_STREAM
        or listener.getsockname() != str(path)
    ):
        raise ValueError("listener address mismatch")
    if path_identity(path) != selected["pathname"]:
        raise ValueError("pathname identity mismatch")
    if listener.getsockopt(socket.SOL_SOCKET, socket.SO_ACCEPTCONN) != 1:
        raise ValueError("listener is not listening")
    return listener


def worker(args):
    def police_socket_calls(event, values):
        if event in {"socket.bind", "socket.connect", "socket.getaddrinfo"} or (
            event == "socket.__new__" and values[1] not in {-1, socket.AF_UNIX}
        ):
            raise AssertionError(f"Unexpected worker audit event {event}")

    sys.addaudithook(police_socket_calls)
    case = args["case"]
    fd = args["fd"]
    scratch = Path.cwd()
    require(stat.S_IMODE(scratch.stat().st_mode) == 0o700, "Worker scratch must be private")
    fallback = scratch / "fallback.sock"
    require(not os.path.lexists(fallback), "Fallback pathname must be unused")
    with socket.socket(fileno=args["control"]) as control:
        control.settimeout(TIMEOUT)
        with ExitStack() as stack:
            if case == "closed":
                os.close(fd)
            try:
                listener = admit(
                    stack, args["selected"], fd, args["invocation"], scratch / "chosen.sock"
                )
            except ValueError as exc:
                emit(control, f"rejected {exc}")
                return REJECTED

            import uvicorn

            async def app(scope, receive, send):
                if scope["type"] == "lifespan":
                    require(await receive() == {"type": "lifespan.startup"}, "Missing startup")
                    loop = type(asyncio.get_running_loop())
                    if args["loop"] == "auto":
                        import uvloop

                        require(loop is uvloop.Loop, f"Expected uvloop.Loop, got {loop}")
                    else:
                        require(
                            loop is asyncio.SelectorEventLoop,
                            f"Expected SelectorEventLoop, got {loop}",
                        )
                    emit(control, f"startup {loop.__module__}.{loop.__name__}")
                    exchange(control, "release")
                    if case == "failed-startup":
                        await send(
                            {
                                "type": "lifespan.startup.failed",
                                "message": "intentional fixture failure",
                            }
                        )
                        return
                    await send({"type": "lifespan.startup.complete"})
                    require(await receive() == {"type": "lifespan.shutdown"}, "Missing shutdown")
                    await send({"type": "lifespan.shutdown.complete"})
                    emit(control, "shutdown complete")
                    return

                nonce = args["invocation"].encode()
                require(
                    scope["type"] == "http" and scope["path"] == f"/{nonce.decode()}",
                    "Unexpected request",
                )
                require((await receive())["type"] == "http.request", "Missing request")
                await send(
                    {
                        "type": "http.response.start",
                        "status": 200,
                        "headers": [(b"content-length", str(len(nonce)).encode())],
                    }
                )
                await send({"type": "http.response.body", "body": nonce})

            config = uvicorn.Config(
                app,
                loop=args["loop"],
                http="h11",
                ws="none",
                lifespan="on",
                interface="asgi3",
                uds=str(fallback),
                host=None,
                port=None,
                backlog=BACKLOG,
                reload=False,
                workers=1,
                access_log=False,
                timeout_graceful_shutdown=2,
            )
            server = uvicorn.Server(config)
            signal.signal(signal.SIGTERM, signal.SIG_DFL)
            server.run(sockets=[listener])
        require(
            case == "failed-startup" and server.should_exit and not server.started,
            "Unexpected server return",
        )
        emit(control, "failed startup holder closed")
        exchange(control, "reap")
        return FAILED_STARTUP


def make_listener(stack, path, listening=True):
    listener = stack.enter_context(socket.socket(socket.AF_UNIX, socket.SOCK_STREAM))
    listener.bind(str(path))
    if listening:
        listener.listen(BACKLOG)
    return listener


@contextmanager
def connect(path):
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
        client.settimeout(TIMEOUT)
        client.connect(str(path))
        yield client


def require_refusal(path):
    try:
        with connect(path):
            raise AssertionError(f"A holder still listens at {path}")
    except OSError as exc:
        require(exc.errno == errno.ECONNREFUSED, f"Expected ECONNREFUSED at {path}, got {exc}")


def check_response(client, nonce):
    deadline = time.monotonic() + TIMEOUT
    response = bytearray()
    while True:
        remaining = deadline - time.monotonic()
        require(remaining > 0 and len(response) < 4096, "Response deadline or size exceeded")
        client.settimeout(remaining)
        chunk = client.recv(4096)
        if not chunk:
            break
        response.extend(chunk)
    headers, _, body = response.partition(b"\r\n\r\n")
    require(
        headers.startswith(b"HTTP/1.1 200 ") and body == nonce.encode(),
        f"Unexpected response {response!r}",
    )


def run_case(scratch, loop, case):
    scratch.mkdir(mode=0o700)
    path = scratch / "chosen.sock"
    nonce = secrets.token_hex(12)
    with ExitStack() as stack:
        holder = make_listener(stack, path, listening=case != "bound-only")
        selected = {
            "invocation": nonce,
            "descriptor": identity(os.fstat(holder.fileno())),
            "pathname": path_identity(path),
        }
        candidate = holder
        if case == "wrong-socket":
            candidate = make_listener(stack, scratch / "other.sock")
        if case == "replaced-path":
            path.rename(scratch / "retired.sock")
            make_listener(stack, path)
        if case == "bound-only":
            require(
                holder.getsockopt(socket.SOL_SOCKET, socket.SO_ACCEPTCONN) == 0,
                "Control already listens",
            )
            require_refusal(path)

        control, peer = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        stack.enter_context(control)
        stack.enter_context(peer)
        control.settimeout(TIMEOUT)
        fd = None if case == "missing" else candidate.fileno()
        args = dict(
            case=case,
            loop=loop,
            fd=fd,
            control=peer.fileno(),
            selected=selected,
            invocation="stale" if case == "stale-invocation" else nonce,
        )
        passed = (peer.fileno(),) if fd is None else (peer.fileno(), fd)
        child = subprocess.Popen(
            [sys.executable, "-I", "-B", str(FIXTURE), "--worker", json.dumps(args)],
            cwd=scratch,
            env=ENV,
            pass_fds=passed,
            stdin=subprocess.DEVNULL,
        )
        peer.close()
        try:
            if case in REJECTIONS:
                exchange(control, f"rejected {REJECTIONS[case]}")
                expected_exit = REJECTED
            else:
                loop_class = (
                    "uvloop.Loop"
                    if loop == "auto"
                    else "asyncio.unix_events._UnixSelectorEventLoop"
                )
                exchange(control, f"startup {loop_class}")
                print(
                    f"{loop}/{case} selected {loop_class}, kernel listener {selected['descriptor'][1]}",
                    flush=True,
                )
                with connect(path) as client:
                    if case == "graceful":
                        client.sendall(
                            f"GET /{nonce} HTTP/1.1\r\nHost: fixture\r\nConnection: close\r\n\r\n".encode()
                        )
                        require(
                            not select.select([client], [], [], 0)[0],
                            "Client readable before lifespan release",
                        )
                    else:
                        holder.close()
                    emit(control, "release")
                    if case == "graceful":
                        check_response(client, nonce)
                if case == "failed-startup":
                    exchange(control, "failed startup holder closed")
                    require_refusal(path)  # Worker is still blocked at its reap barrier.
                    require(child.poll() is None, "Worker exited before the failure probe finished")
                    emit(control, "reap")
                    expected_exit = FAILED_STARTUP
                else:
                    child.send_signal(signal.SIGTERM)
                    exchange(control, "shutdown complete")
                    expected_exit = -signal.SIGTERM
            require(
                child.wait(timeout=TIMEOUT) == expected_exit,
                f"{case} reaped with {child.returncode}",
            )
            require(not os.path.lexists(scratch / "fallback.sock"), "Fallback pathname was created")
            if case == "bound-only":
                require(
                    holder.getsockopt(socket.SOL_SOCKET, socket.SO_ACCEPTCONN) == 0,
                    "First listen occurred",
                )
                require_refusal(path)
            if case == "graceful":
                require(
                    holder.getsockopt(socket.SOL_SOCKET, socket.SO_ACCEPTCONN) == 1,
                    "Duplicate stopped listening",
                )
                with connect(path):
                    pass
                holder.close()
                require_refusal(path)
            if case in {"graceful", "failed-startup"}:
                require(
                    path_identity(path) == selected["pathname"],
                    "Chosen socket pathname identity changed",
                )
            print(
                f"{loop}/{case} passed process and endpoint checks (wait={child.returncode})",
                flush=True,
            )
            return child.pid, selected["descriptor"][1], expected_exit
        finally:
            if child.poll() is None:
                child.kill()
                child.wait(timeout=TIMEOUT)


def check_trace(lines, loop, case, inode, exit_code):
    terminal = (
        "+++ killed by SIGTERM +++"
        if exit_code == -signal.SIGTERM
        else f"+++ exited with {exit_code} +++"
    )
    require(lines and lines[-1] == terminal, f"Incomplete or wrong worker trace for {case}")
    listens, accepted, duplicates = [], [], []
    absent_nscd_probes = 0
    same_socket = re.compile(rf"^\w+\(\d+<UNIX(?:-STREAM)?:\[{inode}\b")
    for line in lines:
        if line.startswith(("socket(", "socketpair(")):
            require(
                line.split("(", 1)[1].startswith("AF_UNIX,"), f"Unexpected socket family: {line}"
            )
        if line.startswith(("bind(", "<... bind resumed>")):
            raise AssertionError(f"Worker attempted a bind: {line}")
        if line.startswith(("connect(", "<... connect resumed>")):
            require(ABSENT_NSCD_PROBE.fullmatch(line), f"Unexpected worker connection: {line}")
            absent_nscd_probes += 1
        if line.startswith("listen("):
            require(case == "graceful" and same_socket.match(line), f"Unexpected listen: {line}")
            require(
                re.search(rf", {BACKLOG}\)\s+= 0$", line),
                f"Unexpected listen backlog or result: {line}",
            )
            listens.append(line)
        if line.startswith(("accept(", "accept4(")):
            require(case == "graceful" and same_socket.match(line), f"Unexpected accept: {line}")
            if re.search(r"\)\s+= \d+", line):
                accepted.append(line)
        if line.startswith(("dup(", "dup2(", "dup3(", "pidfd_getfd(")) or (
            line.startswith("fcntl(") and "F_DUPFD" in line
        ):
            duplicates.append(line)
    if case == "graceful":
        require(
            len(accepted) == 1, f"Expected one successful accept on inode {inode}, saw {accepted}"
        )
        if loop == "asyncio":
            require(len(listens) == 1, f"Expected one asyncio repeat listen, saw {listens}")
    print(
        f"{loop}/{case} native repeat listens={len(listens)}, accepts={len(accepted)}, "
        f"duplications={len(duplicates)}, absent NSCD probes={absent_nscd_probes}"
    )
    for observation in listens + accepted + duplicates:
        print(f"  {observation}")


def trace_selftest():
    probe = (
        "connect(3<UNIX-STREAM:[16076]>, {sa_family=AF_UNIX, "
        'sun_path="/var/run/nscd/socket"}, 110) = -1 ENOENT (No such file or directory)'
    )
    terminal = "+++ exited with 23 +++"
    probes = [
        probe,
        probe.replace("3<UNIX-STREAM:[16076]", "12<UNIX-STREAM:[987]").replace(
            ") = -1", ")   = -1"
        ),
    ]
    for count in range(len(probes) + 1):
        with redirect_stdout(io.StringIO()) as output:
            check_trace(probes[:count] + [terminal], "asyncio", "failed-startup", 42, 23)
        require(
            output.getvalue().endswith(f"absent NSCD probes={count}\n"),
            f"Wrong NSCD probe count: {output.getvalue()!r}",
        )

    ip_connect = (
        "connect(3<TCP:[16076]>, {sa_family=AF_INET, sin_port=htons(9), "
        'sin_addr=inet_addr("127.0.0.1")}, 16) = -1 ENOENT (No such file or directory)'
    )
    cases = [
        (probe.split(" = ")[0] + " = 0", "Unexpected worker connection"),
        (
            probe.replace("ENOENT (No such file or directory)", "EACCES (Permission denied)"),
            "Unexpected worker connection",
        ),
        (probe.replace('socket"', 'socket.bak"'), "Unexpected worker connection"),
        (probe.split(" = ")[0] + " <unfinished ...>", "Unexpected worker connection"),
        (
            "<... connect resumed>) = -1 ENOENT (No such file or directory)",
            "Unexpected worker connection",
        ),
        (probe + " extra", "Unexpected worker connection"),
        (ip_connect, "Unexpected worker connection"),
        ("socket(AF_INET, SOCK_STREAM, IPPROTO_TCP) = 3", "Unexpected socket family"),
        (probe.replace("connect(", "bind("), "Worker attempted a bind"),
        ("listen(4<UNIX-STREAM:[42]>, 4) = 0", "Unexpected listen"),
    ]
    rejections = [([line, terminal], "failed-startup", 23, message) for line, message in cases]
    rejections.extend(
        [
            ([probe], "failed-startup", 23, "Incomplete or wrong worker trace"),
            (
                ["listen(4<UNIX-STREAM:[43]>, 4) = 0", "+++ killed by SIGTERM +++"],
                "graceful",
                -signal.SIGTERM,
                "Unexpected listen",
            ),
        ]
    )
    for lines, case, exit_code, message in rejections:
        try:
            check_trace(lines, "asyncio", case, 42, exit_code)
        except AssertionError as exc:
            require(str(exc).startswith(message), f"Unexpected rejection: {exc}")
        else:
            raise AssertionError(f"Unexpectedly accepted trace: {lines!r}")
    print(f"PASS: 3 trace count checks and {len(rejections)} trace rejection checks")
    return 0


def controller(loop):
    evidence = {
        case: run_case(Path.cwd() / case, loop, case)
        for case in (*REJECTIONS, "failed-startup", "graceful")
    }
    Path("results.json").write_text(json.dumps([os.getpid(), evidence]), encoding="utf-8")


def main(loop, without_trace):
    require(sys.platform == "linux", "Native adoption requires Linux")
    require(
        sys.version_info[:2] == (3, 13) and sys.prefix != sys.base_prefix,
        "Use an isolated Python 3.13 venv",
    )
    pins = PINS | ({"uvloop": "0.22.1"} if loop == "auto" else {})
    for package, expected in pins.items():
        distribution = importlib.metadata.distribution(package)
        require(
            distribution.version == expected,
            f"{package} expected {expected}, got {distribution.version}",
        )
        require(
            Path(distribution.locate_file("")).is_relative_to(sys.prefix),
            f"{package} is outside the venv",
        )
    print(f"Python {sys.version.split()[0]}, {pins}, requested loop {loop}", flush=True)
    tracer = None if without_trace else shutil.which("strace")
    require(
        tracer or without_trace,
        "No runner-local strace. Use --without-trace for unqualified diagnostics only.",
    )
    with tempfile.TemporaryDirectory(prefix="lh-uv-", dir="/tmp") as tmp:
        scratch = Path(tmp)
        cmd = [sys.executable, "-I", "-B", str(FIXTURE), "--controller", loop]
        if tracer:
            cmd = [
                tracer,
                "-ff",
                "-yy",
                "-e",
                "trace=%network,dup,dup2,dup3,fcntl,pidfd_getfd",
                "-o",
                "trace",
                *cmd,
            ]
        process = subprocess.Popen(
            cmd, cwd=scratch, env=ENV, stdin=subprocess.DEVNULL, start_new_session=True
        )
        try:
            require(
                process.wait(timeout=120) == 0, f"Controller or tracer exited {process.returncode}"
            )
        finally:
            if process.poll() is None:
                os.killpg(process.pid, signal.SIGKILL)
                process.wait(timeout=TIMEOUT)
        if without_trace:
            print("UNQUALIFIED: native worker syscalls were not observed")
            return 2
        controller_pid, evidence = json.loads(
            (scratch / "results.json").read_text(encoding="utf-8")
        )
        traces = {int(path.suffix[1:]): path for path in scratch.glob("trace.*")}
        worker_pids = {result[0] for result in evidence.values()}
        require(
            set(evidence) == REJECTIONS.keys() | {"failed-startup", "graceful"},
            "Incomplete case evidence",
        )
        require(
            traces.keys() == worker_pids | {controller_pid},
            "Missing trace or unexpected traced process/thread",
        )
        for case, (pid, inode, exit_code) in evidence.items():
            check_trace(
                traces[pid].read_text(encoding="utf-8").splitlines(), loop, case, inode, exit_code
            )
    print(f"PASS: {loop} qualified for this exact hosted fixture configuration")
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--loop", choices=("asyncio", "auto"))
    mode.add_argument(
        "--trace-selftest", action="store_true", help="Check synthetic traces offline"
    )
    mode.add_argument("--controller", choices=("asyncio", "auto"), help=argparse.SUPPRESS)
    mode.add_argument("--worker", help=argparse.SUPPRESS)
    parser.add_argument(
        "--without-trace", action="store_true", help="Run diagnostics and exit unqualified"
    )
    options = parser.parse_args()
    if options.worker or options.controller:
        require(sys.platform == "linux", "Worker and controller require Linux")
    if options.worker:
        sys.exit(worker(json.loads(options.worker)))
    if options.trace_selftest:
        sys.exit(trace_selftest())
    if options.controller:
        controller(options.controller)
    else:
        sys.exit(main(options.loop, options.without_trace))
