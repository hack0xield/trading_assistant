"""The shared public proxy: the pinned Caddy image with `deploy/Caddyfile`, in front of one stub
upstream per app that records what reaches it.

`PUBLIC_HOST` is `backtester`'s address, read-only or open (B2-run-viewer AC-46, AC-47, AC-57,
B6-open-access AC-1-AC-4, A0-skeleton AC-47); `CHAT_HOST` is the assistant's (A0-skeleton AC-45,
AC-46, 6.7). The public cases run with and without a chat site beside them.

Caddy runs with `--network host` on plain HTTP addresses (`:<port>`, `http://<name>:<port>`), so it
asks Let's Encrypt for nothing. Requests go out as raw request lines, so no client tidies a path
first.
"""

import http.client
import json
import os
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
COMPOSE = PROJECT / "compose.yaml"
CADDYFILE = PROJECT / "deploy" / "Caddyfile"
IMAGE = re.search(r"FROM (caddy:\S+)", COMPOSE.read_text()).group(1)

needs_docker = pytest.mark.skipif(shutil.which("docker") is None, reason="needs docker")

READ_ONLY_MODES = [None, "read-only", ""]
READ_METHODS = ("GET", "HEAD")
CHAT_NAME = "chat.test"  # the `Host` that picks the chat site on the public site's port
# Every method, to any path but the health one (A0-skeleton AC-45).
CHAT_METHODS = ("GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS")
CHAT_PATHS = [
    "/",
    "/assets/index-abc123.js",
    "/api/version",
    "/api/chat?after=3",
    "/api/healthz",  # not the health path
    "/api/health/x",
    "/api/v1/health",  # private on `PUBLIC_HOST` only
    "/api/v1/runs",
    "/mcp",
]
# The health path as written, and by another case, a trailing slash, percent-encoding and a path
# that cleans to it (A0-skeleton AC-46, 6.7).
CHAT_HEALTH = [
    "/api/health",
    "/api/health?x=1",
    "/api/health/",
    "/API/HEALTH",
    "/Api/Health/",
    "/api/%68ealth",
    "/api%2Fhealth",
    "/%61pi/health",
    "//api/health",
    "/api//health",
    "/api/./health",
    "/api/x/../health",
]
# The webhook path by the same variants (A1-backtests-in-chat AC-30, D-8).
CHAT_WEBHOOK = [
    "/api/webhooks/backtester",
    "/api/webhooks/backtester?x=1",
    "/api/webhooks/backtester/",
    "/API/WEBHOOKS/BACKTESTER",
    "/Api/Webhooks/Backtester/",
    "/api/webhooks/%62acktester",
    "/api%2Fwebhooks%2Fbacktester",
    "/%61pi/webhooks/backtester",
    "//api/webhooks/backtester",
    "/api//webhooks/backtester",
    "/api/./webhooks/backtester",
    "/api/x/../webhooks/backtester",
]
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


@contextmanager
def running_stub() -> Iterator[Stub]:
    s = Stub()
    try:
        yield s
    finally:
        s.server.shutdown()


@pytest.fixture(scope="module")
def stub() -> Iterator[Stub]:
    """`backtester`'s upstream."""
    with running_stub() as s:
        yield s


@pytest.fixture(scope="module")
def chat_stub() -> Iterator[Stub]:
    """The assistant's upstream."""
    with running_stub() as s:
        yield s


@contextmanager
def running_proxy(stub: Stub, access: str | None, chat: Stub | None = None) -> Iterator[int]:
    """Caddy with `PUBLIC_ACCESS=access` (`None`: unset) in front of `stub`, and, given `chat`, a
    chat site in front of it on the same port, picked by `Host: chat.test`; yields the port."""
    port = free_port()
    name = f"proxy-test-{uuid.uuid4().hex[:8]}"
    env = {
        "PUBLIC_HOST": f":{port}",
        "PUBLIC_SITE": "on",
        "API_UPSTREAM": f"127.0.0.1:{stub.port}",
        "CHAT_HOST": "",
        "CHAT_SITE": "",
    }
    if chat is not None:
        env |= {
            "CHAT_HOST": f"http://{CHAT_NAME}:{port}",
            "CHAT_SITE": "on",
            "CHAT_UPSTREAM": f"127.0.0.1:{chat.port}",
        }
    if access is not None:
        env["PUBLIC_ACCESS"] = access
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
            *[arg for key, value in env.items() for arg in ("-e", f"{key}={value}")],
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


@pytest.fixture(
    scope="module",
    params=[*((mode, False) for mode in READ_ONLY_MODES), ("read-only", True)],
    ids=lambda p: f"access-{p[0]!r}{'-with-chat' if p[1] else ''}",
)
def proxy_port(request: pytest.FixtureRequest, stub: Stub, chat_stub: Stub) -> Iterator[int]:
    """The read-only proxy, once per setting that gives it (B6-open-access AC-4), and once with
    a chat site beside it (A0-skeleton AC-47)."""
    access, with_chat = request.param
    with running_proxy(stub, access, chat_stub if with_chat else None) as port:
        yield port


@pytest.fixture(scope="module", params=[False, True], ids=["alone", "with-chat"])
def open_port(request: pytest.FixtureRequest, stub: Stub, chat_stub: Stub) -> Iterator[int]:
    with running_proxy(stub, "open", chat_stub if request.param else None) as port:
        yield port


@pytest.fixture(scope="module", params=["read-only", "open", ""], ids=lambda m: f"access-{m!r}")
def chat_port(request: pytest.FixtureRequest, stub: Stub, chat_stub: Stub) -> Iterator[int]:
    """Both sites, once per `PUBLIC_ACCESS`: the chat site never depends on it."""
    with running_proxy(stub, request.param, chat_stub) as port:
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


def ask_chat(port: int, method: str, path: str) -> int:
    """Status of one raw request for `CHAT_HOST`."""
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        conn.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
        conn.putheader("Host", f"{CHAT_NAME}:{port}")
        conn.putheader("Content-Length", "0")
        conn.endheaders()
        return conn.getresponse().status
    finally:
        conn.close()


@pytest.mark.parametrize("method", CHAT_METHODS)
@pytest.mark.parametrize("path", CHAT_PATHS)
@pytest.mark.slow
@needs_docker
def test_chat_host_passes_every_method_and_path_to_assistant_unchanged(
    chat_port: int, stub: Stub, chat_stub: Stub, method: str, path: str
) -> None:
    """A0-skeleton AC-45."""
    before, before_api = len(chat_stub.seen), len(stub.seen)
    assert ask_chat(chat_port, method, path) == 200
    assert chat_stub.seen[before:] == [(method, path)]
    assert stub.seen[before_api:] == []


@pytest.mark.parametrize("method", CHAT_METHODS)
@pytest.mark.parametrize("path", CHAT_HEALTH)
@pytest.mark.slow
@needs_docker
def test_chat_health_answers_404_and_reaches_no_upstream(
    chat_port: int, stub: Stub, chat_stub: Stub, method: str, path: str
) -> None:
    """A0-skeleton AC-46, 6.7."""
    before, before_api = len(chat_stub.seen), len(stub.seen)
    assert ask_chat(chat_port, method, path) == 404
    assert (chat_stub.seen[before:], stub.seen[before_api:]) == ([], [])


@pytest.mark.parametrize("method", CHAT_METHODS)
@pytest.mark.parametrize("path", CHAT_WEBHOOK)
@pytest.mark.slow
@needs_docker
def test_bc_ac30_chat_webhook_answers_404_and_reaches_no_upstream(
    chat_port: int, stub: Stub, chat_stub: Stub, method: str, path: str
) -> None:
    """The webhook stays on the `trading` network (A1-backtests-in-chat D-8)."""
    before, before_api = len(chat_stub.seen), len(stub.seen)
    assert ask_chat(chat_port, method, path) == 404
    assert (chat_stub.seen[before:], stub.seen[before_api:]) == ([], [])


@pytest.mark.parametrize(
    ("public", "chat"),
    [
        ("203.0.113.7.sslip.io", ""),
        ("", "chat.203.0.113.7.sslip.io"),
        ("203.0.113.7.sslip.io", "chat.203.0.113.7.sslip.io"),
        ("", ""),
    ],
    ids=["public-only", "chat-only", "both", "neither"],
)
@pytest.mark.slow
@needs_docker
def test_a_host_left_empty_serves_no_site(public: str, chat: str) -> None:
    """A0-skeleton AC-44: each host set is a site of its own on 443, and nothing else is served."""
    env = {
        "PUBLIC_HOST": public,
        "PUBLIC_SITE": "on" if public else "",
        "CHAT_HOST": chat,
        "CHAT_SITE": "on" if chat else "",
        "API_UPSTREAM": "backtester:8000",
        "CHAT_UPSTREAM": "assistant:8000",
    }
    adapted = subprocess.run(
        [
            "docker",
            "run",
            "--rm",
            "--network",
            "none",
            *[arg for key, value in env.items() for arg in ("-e", f"{key}={value}")],
            "-v",
            f"{CADDYFILE}:/etc/caddy/Caddyfile:ro",
            IMAGE,
            "caddy",
            "adapt",
            "--config",
            "/etc/caddy/Caddyfile",
        ],
        capture_output=True,
        text=True,
        timeout=300,
    )
    assert adapted.returncode == 0, adapted.stderr
    apps = json.loads(adapted.stdout).get("apps", {})
    servers = apps.get("http", {}).get("servers", {}).values()
    routes = [route for server in servers for route in server["routes"]]
    assert all(server["listen"] == [":443"] for server in servers)
    assert sorted(h for r in routes for m in r["match"] for h in m["host"]) == sorted(
        h for h in (public, chat) if h
    )


def compose_service(env: dict[str, str], tmp_path: Path) -> dict:
    """The `proxy` service as compose reads `compose.yaml` with `env`; needs no daemon."""
    env_file = tmp_path / "test.env"
    env_file.write_text("".join(f"{k}={v}\n" for k, v in env.items()))
    config = subprocess.run(
        ["docker", "compose", "-f", COMPOSE, "--env-file", env_file, "config", "--format", "json"],
        env={
            "PATH": os.environ["PATH"],
            "HOME": os.environ["HOME"],
            "DOCKER_HOST": f"unix://{tmp_path}/no.sock",
        },
        capture_output=True,
        text=True,
        check=True,
        timeout=60,
    )
    parsed = json.loads(config.stdout)
    assert parsed["name"] == "proxy"
    assert parsed["networks"]["trading"] == {"name": "trading", "external": True, "ipam": {}}
    return parsed["services"]["proxy"]


@pytest.mark.parametrize(
    ("hosts", "sites"),
    [
        ({"PUBLIC_HOST": "a.test"}, ("on", "")),
        ({"PUBLIC_HOST": "", "CHAT_HOST": "chat.a.test"}, ("", "on")),
        ({"PUBLIC_HOST": "a.test", "CHAT_HOST": "chat.a.test"}, ("on", "on")),
    ],
    ids=["public-only", "chat-only", "both"],
)
@pytest.mark.slow
@needs_docker
def test_compose_runs_the_proxy_for_the_hosts_set(
    hosts: dict[str, str], sites: tuple[str, str], tmp_path: Path
) -> None:
    """A0-skeleton AC-44, AC-47, D-1."""
    service = compose_service(hosts, tmp_path)
    env = service["environment"]
    assert (env["PUBLIC_SITE"], env["CHAT_SITE"]) == sites
    assert env["PUBLIC_ACCESS"] == "read-only"
    assert env["API_UPSTREAM"] == "backtester:8000"
    assert env["CHAT_UPSTREAM"] == "assistant:8000"
    assert service["image"] == "proxy-caddy:current"
    assert service["build"]["tags"] == ["proxy-caddy:dev"]
    assert list(service["networks"]) == ["trading"]
    ports = [(p["published"], p["target"], p.get("host_ip")) for p in service["ports"]]
    assert ports == [("80", 80, None), ("443", 443, None)]
    assert [(v["source"], v["target"]) for v in service["volumes"]] == [("caddy-data", "/data")]


@pytest.mark.parametrize(
    ("given", "mode"),
    [({"PUBLIC_ACCESS": "open"}, "open"), ({"PUBLIC_ACCESS": ""}, "read-only"), ({}, "read-only")],
    ids=["open", "empty", "missing"],
)
@pytest.mark.slow
@needs_docker
def test_proxy_mode_is_open_only_when_the_target_says_so(
    given: dict[str, str], mode: str, tmp_path: Path
) -> None:
    """B6-open-access AC-7 (A0-skeleton AC-47): deploy.sh passes the target file as compose's
    `--env-file`; an empty or missing value means `read-only`."""
    service = compose_service({"PUBLIC_HOST": "a.test", **given}, tmp_path)
    assert service["environment"]["PUBLIC_ACCESS"] == mode


@pytest.mark.parametrize(
    ("public", "chat", "certificates", "healthy"),
    [
        ("a.test", "", ["a.test"], True),
        ("", "chat.a.test", ["chat.a.test"], True),
        ("a.test", "chat.a.test", ["a.test", "chat.a.test"], True),
        ("a.test", "chat.a.test", ["a.test"], False),
        ("a.test", "chat.a.test", ["chat.a.test"], False),
        ("a.test", "", [], False),
        ("", "", ["a.test"], False),
        # Caddy stores a certificate under the lower-case host name.
        ("A.Test", "Chat.A.Test", ["a.test", "chat.a.test"], True),
    ],
)
@pytest.mark.slow
@needs_docker
def test_proxy_is_healthy_with_a_certificate_on_disk_for_each_host_set(
    public: str, chat: str, certificates: list[str], healthy: bool, tmp_path: Path
) -> None:
    """The health check of `compose.yaml`, run by the shell over a certificates folder."""
    kind, command = compose_service({"PUBLIC_HOST": public}, tmp_path)["healthcheck"]["test"]
    assert kind == "CMD-SHELL"
    for host in certificates:
        folder = tmp_path / "certificates" / "acme" / host
        folder.mkdir(parents=True)
        (folder / f"{host}.crt").touch()
    command = command.replace("$$", "$").replace(
        "/data/caddy/certificates", str(tmp_path / "certificates")
    )
    result = subprocess.run(
        ["sh", "-c", command],
        env={"PATH": os.environ["PATH"], "PUBLIC_HOST": public, "CHAT_HOST": chat},
        timeout=30,
    )
    assert (result.returncode == 0) is healthy


def test_proxy_logs_each_request_as_json() -> None:
    caddyfile = CADDYFILE.read_text()
    assert len(re.findall(r"log \{[^}]*format json", caddyfile, re.S)) == 2  # one per site
    for name in ("PUBLIC_HOST", "CHAT_HOST", "API_UPSTREAM", "CHAT_UPSTREAM"):
        assert f"{{${name}}}" in caddyfile
