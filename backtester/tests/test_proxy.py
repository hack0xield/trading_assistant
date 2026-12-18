"""The public proxy, read-only or open: the pinned Caddy image with `deploy/Caddyfile`, in front
of a stub upstream that records what reaches it (B2-run-viewer AC-46, AC-47, AC-57, plan 1.12,
1.13; B6-open-access AC-1–AC-4).
The module's proxy runs once per `PUBLIC_ACCESS`: unset, `read-only` and empty give the read-only
handlers (AC-4), `open` passes every request through.

Caddy runs with `--network host` on `PUBLIC_HOST=:<port>`, so it serves plain HTTP and asks Let's
Encrypt for nothing. Requests go out as raw request lines, so no client tidies a path first.
"""

import http.client
import re
import shutil
import socket
import subprocess
import threading
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

PROJECT = Path(__file__).resolve().parent.parent
CADDYFILE = PROJECT / "deploy" / "Caddyfile"
IMAGE = re.search(r"FROM (caddy:\S+)", (PROJECT / "compose.yaml").read_text()).group(1)

needs_docker = pytest.mark.skipif(shutil.which("docker") is None, reason="needs docker")

READ_ONLY_MODES = [None, "read-only", ""]
READ_METHODS = ("GET", "HEAD")
PASSED = [
    "/api/v1/runs",
    "/api/v1/runs/",
    "/api/v1/runs/20261211T101500-ab12cd",
    "/api/v1/runs/20261211T101500-ab12cd/chart?timeframe=H1",
    "/api/v1/strategies",
    "/api/v1/strategies/sample_ma_cross/eurusd_h1",  # B4-api AC-36
    "/api/v1/strategy-types",
    # B2-data-view AC-29, D-2
    "/api/v1/data",
    "/api/v1/data/prices",
    "/api/v1/data/prices?profile=metaquotes-demo",
    "/api/v1/data/prices/metaquotes-demo/EURUSD/gaps?limit=10&offset=0",
    "/api/v1/data/datasets/trading_calendar/metaquotes-demo",
    "/",
    "/index.html",
    "/assets/index-abc123.js",
    "/runs/20261211T101500-ab12cd",  # a UI route
    "/apiary",  # outside `/api/`
    "/mcphelp",  # outside `/mcp`
]
REFUSED_404 = [
    "/mcp",
    "/mcp/",
    "/mcp/sse",
    "/api/",
    "/api/v1/health",
    "/api/v1/runsx",
    "/api/v1/datax",
    "/api/v1/datax/prices",
    "/api/v1/data/../health",
    "/api/v1/strategy-types/x",
    "/api/v1/instruments",
    "/api/v2/runs",
    "/API/V1/HEALTH",
    "/Mcp",
    "/api/v1/runs/../health",
    "//api/v1/health",
    "/api/v1/%68ealth",
    "/api/./v1/health",
    "/api%2Fv1%2Fhealth",
    "/api/v1/access",  # the write probe (B2-run-panels AC-42)
    "/api/v1/jobs",  # B4-jobs plan 7.3: never reaches `api`
    "/api/v1/jobs/01JFZ0000000000000000000AB",
    "/api/v1/jobs/x",
    "/api/v1/events",
    "/api/v1/events?after=3",
]
STREAM = "/api/v1/runs/01JFZ0000000000000000000AB/stream"  # B3-live-view D-2
MESSAGE = b'data: {"status":"running"}\n\n'
METHODS = ("POST", "DELETE")  # the methods of the API's writes; any but GET and HEAD is refused
START_STOP = [
    "/api/v1/live-runs",  # the live and signal start (B3-live-launcher AC-44)
    "/api/v1/runs/01JFZ0000000000000000000AB/stop",  # the stop request
]
WRITE_PATHS = [  # one path per path rule, and the writes the specs name
    "/api/v1/runs",
    "/api/v1/health",
    "/api/v1/jobs",  # the job start (B4-launcher AC-47)
    "/api/v1/jobs/01JFZ0000000000000000000AB",  # the job remove
    *START_STOP,
    "/api/v1/strategies/sample_ma_cross/my_copy",  # the save as config
    "/mcp",
    "/",
]
# The open proxy's one rule passes everything: a path of each read-only rule, the paths
# B6-open-access AC-1–AC-3 name, and one whose slashes Caddy merges.
OPEN_PATHS = [
    "/api/v1/runs",
    "/",
    "/api/v1/health",
    "/api/v1/access",
    "/api/v1/jobs",
    "/mcp",
    "//api/v1/health",
]


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Stub:
    """An HTTP server that answers 200 and keeps every request line it gets."""

    def __init__(self) -> None:
        self.seen: list[tuple[str, str]] = []
        self.requesters: list[str | None] = []  # the X-Requester of each request in `seen`
        # A GET of STREAM sends one SSE message, then holds the stream open until this is set.
        self.release = threading.Event()
        seen, requesters, release = self.seen, self.requesters, self.release

        class Handler(BaseHTTPRequestHandler):
            def handle_any(self) -> None:
                seen.append((self.command, self.path))
                requesters.append(self.headers.get("X-Requester"))
                if self.command == "GET" and self.path == STREAM:
                    self.send_response(200)
                    self.send_header("Content-Type", "text/event-stream")
                    self.send_header("Cache-Control", "no-cache")
                    self.end_headers()  # HTTP/1.0: the body ends when the connection closes
                    self.wfile.write(MESSAGE)
                    self.wfile.flush()
                    release.wait(10)
                    return
                body = b"" if self.command == "HEAD" else b"stub"
                self.send_response(200)
                self.send_header("Content-Length", "4")
                self.end_headers()
                self.wfile.write(body)

            do_GET = do_HEAD = do_POST = do_PUT = do_PATCH = do_DELETE = do_OPTIONS = handle_any

            def log_message(self, *args: object) -> None:
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", free_port()), Handler)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()


@pytest.fixture(scope="module")
def stub() -> Iterator[Stub]:
    s = Stub()
    yield s
    s.server.shutdown()


@contextmanager
def running_proxy(stub: Stub, access: str | None) -> Iterator[int]:
    """Caddy with `PUBLIC_ACCESS=access` (`None`: unset) in front of `stub`; yields its port."""
    port = free_port()
    name = f"bt-proxy-test-{uuid.uuid4().hex[:8]}"
    started = subprocess.run(
        [
            "docker",
            "run",
            "-d",
            "--rm",
            "--name",
            name,
            "--network",
            "host",
            "-e",
            f"PUBLIC_HOST=:{port}",
            "-e",
            f"API_UPSTREAM=127.0.0.1:{stub.port}",
            *([] if access is None else ["-e", f"PUBLIC_ACCESS={access}"]),
            "-v",
            f"{CADDYFILE}:/etc/caddy/Caddyfile:ro",
            IMAGE,
        ],
        capture_output=True,
        text=True,
        timeout=300,
    )
    assert started.returncode == 0, started.stderr
    try:
        deadline = time.monotonic() + 30
        while True:
            try:
                socket.create_connection(("127.0.0.1", port), timeout=1).close()
                break
            except OSError:
                if time.monotonic() > deadline:
                    logs = subprocess.run(["docker", "logs", name], capture_output=True, text=True)
                    pytest.fail(f"proxy did not start: {logs.stdout}{logs.stderr}")
                time.sleep(0.2)
        yield port
    finally:
        subprocess.run(["docker", "rm", "-f", name], capture_output=True)


@pytest.fixture(scope="module", params=READ_ONLY_MODES, ids=lambda m: f"access-{m!r}")
def proxy_port(request: pytest.FixtureRequest, stub: Stub) -> Iterator[int]:
    """The read-only proxy, once per setting that gives it (B6-open-access AC-4)."""
    with running_proxy(stub, request.param) as port:
        yield port


@pytest.fixture(scope="module")
def open_port(stub: Stub) -> Iterator[int]:
    with running_proxy(stub, "open") as port:
        yield port


def ask(port: int, method: str, path: str, headers: dict[str, str] | None = None) -> int:
    """Status of one raw request, sent as written."""
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        conn.putrequest(method, path, skip_host=False, skip_accept_encoding=True)
        conn.putheader("Content-Length", "0")
        for name, value in (headers or {}).items():
            conn.putheader(name, value)
        conn.endheaders()
        return conn.getresponse().status
    finally:
        conn.close()


@pytest.mark.parametrize("method", READ_METHODS)
@pytest.mark.parametrize("path", PASSED)
@pytest.mark.slow
@needs_docker
def test_proxy_passes_the_public_paths_to_api_by_get_and_head(
    proxy_port: int, stub: Stub, method: str, path: str
) -> None:
    before = len(stub.seen)
    status = ask(proxy_port, method, path)
    assert status == 200
    assert stub.seen[before:] == [(method, path)]


@pytest.mark.parametrize("method", READ_METHODS)
@pytest.mark.parametrize("path", REFUSED_404)
@pytest.mark.slow
@needs_docker
def test_proxy_private_paths_answer_404_and_never_reach_api(
    proxy_port: int, stub: Stub, method: str, path: str
) -> None:
    before = len(stub.seen)
    status = ask(proxy_port, method, path)
    assert (status, stub.seen[before:]) == (404, [])


@pytest.mark.parametrize("method", METHODS)
@pytest.mark.parametrize("path", WRITE_PATHS)
@pytest.mark.slow
@needs_docker
def test_proxy_method_other_than_get_or_head_answers_405_before_any_path_rule(
    proxy_port: int, stub: Stub, method: str, path: str
) -> None:
    before = len(stub.seen)
    status = ask(proxy_port, method, path)
    assert (status, stub.seen[before:]) == (405, [])


@pytest.mark.parametrize("path", START_STOP)
@pytest.mark.slow
@needs_docker
def test_proxy_ac_44_never_passes_a_start_or_stop_request_to_api(
    proxy_port: int, stub: Stub, path: str
) -> None:
    """B3-live-launcher AC-44: the read-only proxy answers 405 and `api` sees nothing."""
    before = len(stub.seen)
    statuses = [ask(proxy_port, "POST", path, {"X-Requester": "admin"}) for _ in range(2)]
    assert (statuses, stub.seen[before:]) == ([405, 405], [])


@pytest.mark.parametrize("path", START_STOP)
@pytest.mark.slow
@needs_docker
def test_open_proxy_ac_45_passes_a_start_or_stop_request_unchanged(
    open_port: int, stub: Stub, path: str
) -> None:
    """B3-live-launcher AC-45, B6-open-access AC-1."""
    before = len(stub.seen)
    assert ask(open_port, "POST", path, {"X-Requester": "tg-1001"}) == 200
    assert stub.seen[before:] == [("POST", path)]
    assert stub.requesters[before:] == ["tg-1001"]


@pytest.mark.slow
@needs_docker
def test_proxy_ac_26_passes_a_run_stream_message_before_the_stream_ends(
    proxy_port: int, stub: Stub
) -> None:
    """B3-live-view AC-26, D-2: the upstream holds the stream open after its first message, so
    the message arrives only if the proxy passes it unbuffered."""
    stub.release.clear()
    conn = http.client.HTTPConnection("127.0.0.1", proxy_port, timeout=5)
    try:
        conn.request("GET", STREAM, headers={"Accept": "text/event-stream"})
        r = conn.getresponse()
        assert r.status == 200
        assert r.getheader("Content-Type", "").startswith("text/event-stream")
        got = b""
        while MESSAGE not in got:  # a buffering proxy times out here
            chunk = r.read1(1024)
            assert chunk, got
            got += chunk
        assert not stub.release.is_set()  # the stream is still open
        stub.release.set()
        assert got + r.read() == MESSAGE
        assert stub.seen[-1] == ("GET", STREAM)
    finally:
        stub.release.set()
        conn.close()


@pytest.mark.parametrize("method", [*READ_METHODS, *METHODS])
@pytest.mark.parametrize("path", OPEN_PATHS)
@pytest.mark.slow
@needs_docker
def test_open_proxy_passes_every_method_and_path_to_api_unchanged(
    open_port: int, stub: Stub, method: str, path: str
) -> None:
    """B6-open-access AC-1–AC-3: `/api/v1/access`, `/mcp` and the writes reach `api`."""
    before = len(stub.seen)
    status = ask(open_port, method, path, {"X-Requester": "tg-1001"})
    assert status == 200
    # Caddy merges repeated slashes before it proxies, whatever the mode
    assert stub.seen[before:] == [(method, re.sub(r"/{2,}", "/", path))]
    assert stub.requesters[before:] == ["tg-1001"]


def test_proxy_logs_each_request_as_json() -> None:
    caddyfile = CADDYFILE.read_text()
    assert re.search(r"log \{[^}]*format json", caddyfile, re.S)
    assert "{$PUBLIC_HOST}" in caddyfile
    assert "{$API_UPSTREAM}" in caddyfile
