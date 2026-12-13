"""The public read-only proxy: the pinned Caddy image with `deploy/Caddyfile`, in front of a stub
upstream that records what reaches it (B2-run-viewer AC-46, AC-47, AC-57, plan 1.12, 1.13).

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
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

PROJECT = Path(__file__).resolve().parent.parent
CADDYFILE = PROJECT / "deploy" / "Caddyfile"
IMAGE = re.search(r"FROM (caddy:\S+)", (PROJECT / "compose.yaml").read_text()).group(1)

pytestmark = [
    pytest.mark.slow,
    pytest.mark.skipif(shutil.which("docker") is None, reason="needs docker"),
]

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
METHODS = ("POST", "PUT", "PATCH", "DELETE", "OPTIONS")
WRITE_PATHS = [
    "/api/v1/runs",
    "/api/v1/runs/abc",
    "/api/v1/runs/01JFZ0000000000000000000AB",
    "/api/v1/health",
    "/api/v1/jobs",  # the job start (B4-launcher AC-47)
    "/api/v1/jobs/01JFZ0000000000000000000AB",  # the job remove
    "/api/v1/strategies/sample_ma_cross/my_copy",  # the save as config
    "/api/v1/data/prices",
    "/api/v1/data/datasets",
    "/mcp",
    "/mcp/x",
    "/",
    "/x",
]


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Stub:
    """An HTTP server that answers 200 and keeps every request line it gets."""

    def __init__(self) -> None:
        self.seen: list[tuple[str, str]] = []
        seen = self.seen

        class Handler(BaseHTTPRequestHandler):
            def handle_any(self) -> None:
                seen.append((self.command, self.path))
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


@pytest.fixture(scope="module")
def proxy_port(stub: Stub) -> Iterator[int]:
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


def ask(port: int, method: str, path: str) -> int:
    """Status of one raw request, sent as written."""
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        conn.putrequest(method, path, skip_host=False, skip_accept_encoding=True)
        conn.putheader("Content-Length", "0")
        conn.endheaders()
        return conn.getresponse().status
    finally:
        conn.close()


@pytest.mark.parametrize("method", READ_METHODS)
@pytest.mark.parametrize("path", PASSED)
def test_proxy_passes_the_public_paths_to_api_by_get_and_head(
    proxy_port: int, stub: Stub, method: str, path: str
) -> None:
    before = len(stub.seen)
    status = ask(proxy_port, method, path)
    assert status == 200
    assert stub.seen[before:] == [(method, path)]


@pytest.mark.parametrize("method", READ_METHODS)
@pytest.mark.parametrize("path", REFUSED_404)
def test_proxy_private_paths_answer_404_and_never_reach_api(
    proxy_port: int, stub: Stub, method: str, path: str
) -> None:
    before = len(stub.seen)
    status = ask(proxy_port, method, path)
    assert (status, stub.seen[before:]) == (404, [])


@pytest.mark.parametrize("method", METHODS)
@pytest.mark.parametrize("path", WRITE_PATHS)
def test_proxy_method_other_than_get_or_head_answers_405_before_any_path_rule(
    proxy_port: int, stub: Stub, method: str, path: str
) -> None:
    before = len(stub.seen)
    status = ask(proxy_port, method, path)
    assert (status, stub.seen[before:]) == (405, [])


def test_proxy_logs_each_request_as_json() -> None:
    caddyfile = CADDYFILE.read_text()
    assert re.search(r"log \{[^}]*format json", caddyfile, re.S)
    assert "{$PUBLIC_HOST}" in caddyfile
    assert "{$API_UPSTREAM}" in caddyfile
