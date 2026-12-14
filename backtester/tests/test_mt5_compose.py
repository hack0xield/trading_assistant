"""The mt5, api and app services as `docker compose config` resolves them, with dummy secrets."""

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

PROJECT = Path(__file__).resolve().parent.parent
MT5_VARS = ("MT5_LOGIN", "MT5_PASSWORD", "MT5_SERVER")
# never taken from the host's environment
VARS = (*MT5_VARS, "WEB_BASE_URL", "JOB_WORKERS", "JOB_TIMEOUT_S", "AGENTS_WEBHOOK_URL")
DUMMY = {
    "MT5_LOGIN": "5012345",
    "MT5_PASSWORD": "dummy-pw",
    "MT5_SERVER": "MetaQuotes-Demo",
    "WEB_BASE_URL": "http://localhost:8000",
}

pytestmark = pytest.mark.skipif(shutil.which("docker") is None, reason="needs docker compose")


HOST_VARS = ("IMAGE_TAG", "APP_TAG", "MT5_TAG", "API_PORT", "RUN_MEMORY_MIB")
LIB_SETTINGS = ("DOCKER_CONTEXT", "SSH_TARGET", "WAIT_TIMEOUT", "API_PORT")


def compose_config(
    tmp_path: Path, values: dict[str, str], *services: str, profiles: tuple[str, ...] = ("cli",)
) -> subprocess.CompletedProcess[str]:
    env_file = tmp_path / "target.env"
    env_file.write_text("".join(f"{k}={v}\n" for k, v in values.items()))
    env = {k: v for k, v in os.environ.items() if k not in VARS + HOST_VARS}
    return subprocess.run(
        [
            "docker",
            "compose",
            "--env-file",
            str(env_file),
            *[arg for profile in profiles for arg in ("--profile", profile)],
            "config",
            "--format",
            "json",
            *services,
        ],
        cwd=PROJECT,
        env=env,
        capture_output=True,
        text=True,
    )


@pytest.fixture
def services(tmp_path: Path) -> dict:
    result = compose_config(tmp_path, DUMMY)
    assert result.returncode == 0, result.stderr
    config = json.loads(result.stdout)
    assert config["name"] == "backtester"
    assert sorted(config["services"]) == ["api", "app", "live", "mt5", "refdata", "worker"]
    return config["services"]


@pytest.fixture
def mt5(services: dict) -> dict:
    return services["mt5"]


@pytest.fixture
def app(services: dict) -> dict:
    return services["app"]


@pytest.fixture
def api(services: dict) -> dict:
    return services["api"]


@pytest.fixture
def refdata(services: dict) -> dict:
    return services["refdata"]


@pytest.fixture
def worker(services: dict) -> dict:
    return services["worker"]


@pytest.fixture
def live(services: dict) -> dict:
    return services["live"]


@pytest.mark.slow
def test_health_check_runs_mt5_check(mt5: dict) -> None:
    health = mt5["healthcheck"]
    assert health["test"] == ["CMD", "mt5-check"]
    assert (health["interval"], health["timeout"], health["retries"]) == ("30s", "20s", 3)
    assert (health["start_period"], health["start_interval"]) == ("3m0s", "5s")


@pytest.mark.slow
def test_port_only_debug_vnc_on_localhost(mt5: dict) -> None:
    assert [(p["host_ip"], p["published"], p["target"]) for p in mt5["ports"]] == [
        ("127.0.0.1", "5900", 5900)
    ]
    assert "network_mode" not in mt5


@pytest.mark.slow
def test_bridge_port_on_the_compose_network_only(services: dict) -> None:
    assert services["mt5"]["expose"] == ["8100"]
    for service in services.values():
        assert all(p["target"] != 8100 for p in service.get("ports", []))
        assert all(p.get("published") != "8100" for p in service.get("ports", []))


@pytest.mark.slow
def test_app_runs_bt_on_demand(app: dict) -> None:
    assert app["profiles"] == ["cli"]
    assert app["image"] == "backtester-app:current"
    assert app["init"] is True
    assert app["restart"] == "no"
    assert "ports" not in app
    assert app["environment"] == {
        "TZ": "UTC",
        "MT5_BRIDGE_URL": "http://mt5:8100",
        # `bt run` finds the account by them (B1-walking-skeleton AC-9, AC-48).
        "MT5_LOGIN": DUMMY["MT5_LOGIN"],
        "MT5_SERVER": DUMMY["MT5_SERVER"],
        # `bt run` prints the run link with it (B1-minimal-chart AC-7).
        "WEB_BASE_URL": DUMMY["WEB_BASE_URL"],
        # Empty without a line in the target file (B1-run-memory-warning AC-2).
        "RUN_MEMORY_MIB": "",
    }
    assert "env_file" not in app


@pytest.mark.slow
def test_run_memory_mib_reaches_app_from_the_target_file(tmp_path: Path) -> None:
    result = compose_config(tmp_path, {**DUMMY, "RUN_MEMORY_MIB": "2300"}, "app")
    assert result.returncode == 0, result.stderr
    env = json.loads(result.stdout)["services"]["app"]["environment"]
    assert env["RUN_MEMORY_MIB"] == "2300"  # B1-run-memory-warning AC-1


@pytest.mark.slow
def test_ac48_app_mounts_the_price_cache_db_and_runs_volumes(app: dict) -> None:
    assert app["volumes"] == [
        {"type": "volume", "source": "price-cache", "target": "/app/data/price-cache"},
        {"type": "volume", "source": "db", "target": "/app/data/db"},
        {"type": "volume", "source": "runs", "target": "/app/runs"},
        # B1-reference-data D-7: `bt data` reads and writes dataset versions.
        {"type": "volume", "source": "datasets", "target": "/app/data/datasets"},
        # run-origin-2026-12-13 AC-2: `bt rerun` reads saved configs for a run's origin.
        {
            "type": "volume",
            "source": "saved-strategies",
            "target": "/app/data/saved-strategies",
            "read_only": True,
        },
    ]


@pytest.mark.slow
def test_ac48_volumes_are_named_and_declared(tmp_path: Path) -> None:
    result = compose_config(tmp_path, DUMMY)
    volumes = json.loads(result.stdout)["volumes"]
    for name in ("mt5-terminal", "price-cache", "db", "runs", "datasets"):
        assert volumes[name]["name"] == f"backtester_{name}"


@pytest.mark.slow
def test_ac48_app_never_gets_the_password(app: dict) -> None:
    assert "MT5_PASSWORD" not in app["environment"]
    assert DUMMY["MT5_PASSWORD"] not in json.dumps(app)


@pytest.mark.slow
@pytest.mark.parametrize("var", ["MT5_LOGIN", "MT5_SERVER"])
def test_ac48_app_refused_without_login_or_server(tmp_path: Path, var: str) -> None:
    values = {k: v for k, v in DUMMY.items() if k != var}
    result = compose_config(tmp_path, values, "app")
    assert result.returncode != 0
    assert f"{var} is missing or empty" in result.stderr


@pytest.mark.slow
@pytest.mark.parametrize("services", [(), ("app",), ("api",)], ids=["all", "app", "api"])
@pytest.mark.parametrize("how", ["missing", "empty"])
def test_ac10_target_without_web_base_url_refused(
    tmp_path: Path, how: str, services: tuple[str, ...]
) -> None:
    """B1-minimal-chart AC-10: every compose command of an ops script reads the whole file."""
    values = {k: v for k, v in DUMMY.items() if k != "WEB_BASE_URL"}
    if how == "empty":
        values["WEB_BASE_URL"] = ""
    result = compose_config(tmp_path, values, *services)
    assert result.returncode != 0
    assert "WEB_BASE_URL is missing or empty" in result.stderr


@pytest.mark.slow
def test_app_waits_for_a_healthy_mt5(app: dict) -> None:
    mt5 = app["depends_on"]["mt5"]
    assert mt5["condition"] == "service_healthy"
    assert mt5["restart"] is True


@pytest.mark.slow
def test_single_container(mt5: dict) -> None:
    assert mt5["container_name"] == "backtester-mt5"
    assert "replicas" not in mt5.get("deploy", {})
    assert "scale" not in mt5


@pytest.mark.slow
def test_credentials_only_through_environment(mt5: dict) -> None:
    assert "env_file" not in mt5
    assert {k: mt5["environment"][k] for k in MT5_VARS} == {k: DUMMY[k] for k in MT5_VARS}
    assert "WEB_BASE_URL" not in mt5["environment"]


@pytest.mark.slow
def test_reliability_and_observability_settings(mt5: dict) -> None:
    assert mt5["restart"] == "unless-stopped"
    assert mt5["init"] is True
    assert mt5["stop_grace_period"] == "1m0s"
    assert mt5["environment"]["TZ"] == "UTC"


@pytest.mark.slow
def test_volume_holds_terminal_folder_and_config_on_tmpfs(mt5: dict) -> None:
    assert mt5["volumes"] == [
        {
            "type": "volume",
            "source": "mt5-terminal",
            "target": "/home/mt5/.wine/drive_c/Program Files/MetaTrader 5",
        }
    ]
    assert mt5["tmpfs"] == ["/run/mt5:uid=10001,gid=10001,mode=0700"]


@pytest.mark.slow
@pytest.mark.parametrize("services", [(), ("api",)], ids=["all", "api-alone"])
@pytest.mark.parametrize("var", MT5_VARS)
@pytest.mark.parametrize("how", ["missing", "empty"])
def test_ac4_missing_or_empty_credential_refused(
    tmp_path: Path, var: str, how: str, services: tuple[str, ...]
) -> None:
    values = {k: v for k, v in DUMMY.items() if k != var}
    if how == "empty":
        values[var] = ""
    result = compose_config(tmp_path, values, *services)
    assert result.returncode != 0
    assert f"{var} is missing or empty" in result.stderr
    assert DUMMY["MT5_PASSWORD"] not in result.stderr


def example_values(target: str) -> dict[str, str]:
    lines = (PROJECT / f"deploy/targets/{target}.env.example").read_text().splitlines()
    return dict(line.split("=", 1) for line in lines if line and not line.startswith("#"))


def test_ac19_example_target_files_name_every_variable_with_empty_secrets() -> None:
    assert example_values("local") == {
        "DOCKER_CONTEXT": "default",
        "API_PORT": "8000",
        "WAIT_TIMEOUT": "300",
        "MT5_LOGIN": "",
        "MT5_PASSWORD": "",
        "MT5_SERVER": "MetaQuotes-Demo",
        "WEB_BASE_URL": "http://localhost:8000",  # B1-minimal-chart AC-11
        "BACKUP_DIR": "",  # B1-run-store D-10
        "PUBLIC_HOST": "",  # B2-run-viewer AC-48
        "PUBLIC_ACCESS": "",  # B6-open-access AC-8
        "RESTIC_PASSWORD": "",
        "RUN_MEMORY_MIB": "8192",  # B1-run-memory-warning AC-3, D-3
        "JOB_WORKERS": "4",  # B4-jobs AC-39
        "JOB_TIMEOUT_S": "900",
        "AGENTS_WEBHOOK_URL": "",
    }
    assert example_values("server") == {
        "DOCKER_CONTEXT": "server",
        "SSH_TARGET": "vultr-trading-app",
        "API_PORT": "8000",
        "WAIT_TIMEOUT": "300",
        "MT5_LOGIN": "",
        "MT5_PASSWORD": "",
        "MT5_SERVER": "MetaQuotes-Demo",
        "PUBLIC_HOST": "<server-ip>.sslip.io",  # B2-run-viewer AC-49
        "PUBLIC_ACCESS": "",  # B6-open-access AC-8
        "WEB_BASE_URL": "https://<server-ip>.sslip.io",
        "BACKUP_DIR": "",
        "RESTIC_PASSWORD": "",
        "RUN_MEMORY_MIB": "2300",
        "JOB_WORKERS": "2",
        "JOB_TIMEOUT_S": "900",
        "AGENTS_WEBHOOK_URL": "",
    }
    assert int(example_values("local")["RUN_MEMORY_MIB"]) > int(
        example_values("server")["RUN_MEMORY_MIB"]
    )


def test_ac19_example_files_cover_compose_and_script_variables() -> None:
    compose = (PROJECT / "compose.yaml").read_text()
    compose_vars = set(re.findall(r"\$\{([A-Z_][A-Z0-9_]*)", compose))
    # APP_TAG and MT5_TAG come from deploy.sh, not from the target file (plan 1.3).
    needed = (compose_vars - {"APP_TAG", "MT5_TAG"}) | (set(LIB_SETTINGS) - {"SSH_TARGET"})
    assert needed <= set(example_values("local"))
    assert needed | {"SSH_TARGET"} <= set(example_values("server"))


@pytest.mark.slow
def test_images_run_the_current_tag_and_build_the_deploy_tag(services: dict) -> None:
    assert services["mt5"]["image"] == "backtester-mt5:current"
    assert services["mt5"]["build"]["tags"] == ["backtester-mt5:dev"]
    for name in ("api", "app", "live", "refdata", "worker"):
        assert services[name]["image"] == "backtester-app:current"
        assert services[name]["build"]["tags"] == ["backtester-app:dev"]
        assert services[name]["build"]["args"] == {"APP_VERSION": "dev"}


@pytest.mark.slow
def test_deploy_tags_reach_the_build(tmp_path: Path) -> None:
    env_file = tmp_path / "target.env"
    env_file.write_text("".join(f"{k}={v}\n" for k, v in DUMMY.items()))
    env = {k: v for k, v in os.environ.items() if k not in VARS + HOST_VARS}
    env |= {"APP_TAG": "abc1234", "MT5_TAG": "def5678-dirty"}
    result = subprocess.run(
        ["docker", "compose", "--env-file", str(env_file), "config", "--format", "json"],
        cwd=PROJECT,
        env=env,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    services = json.loads(result.stdout)["services"]
    assert services["mt5"]["image"] == "backtester-mt5:current"
    assert services["mt5"]["build"]["tags"] == ["backtester-mt5:def5678-dirty"]
    assert services["api"]["build"]["tags"] == ["backtester-app:abc1234"]
    assert services["api"]["build"]["args"] == {"APP_VERSION": "abc1234"}


@pytest.mark.slow
def test_api_runs_uvicorn_as_a_long_running_service(api: dict) -> None:
    assert "profiles" not in api
    assert api["restart"] == "unless-stopped"
    assert api["init"] is True
    assert api["stop_grace_period"] == "30s"
    assert api["command"] == [
        "uvicorn",
        "--factory",
        "backtester.entrypoints.api:create_app",
        "--host",
        "0.0.0.0",
        "--port",
        "8000",
        "--no-access-log",
        "--timeout-graceful-shutdown",
        "20",
    ]


@pytest.mark.slow
def test_api_mounts_runs_read_write_where_bt_run_writes_them(api: dict, app: dict) -> None:
    """B1-minimal-chart AC-19: the app service's `runs` mount is where `bt run` writes; it is
    read-write so a delete can remove a run (B2-run-panels D-5)."""
    runs = {"type": "volume", "source": "runs", "target": "/app/runs"}
    assert runs in api["volumes"]
    [app_runs] = [v for v in app["volumes"] if v["source"] == "runs"]
    assert app_runs["target"] == runs["target"]


@pytest.mark.slow
def test_api_mounts_db_read_write_for_the_readonly_index(api: dict) -> None:
    """B2-run-viewer D-4: `db` is read-write; lists read through a read-only connection, and a
    delete removes its index row (B2-run-panels D-5)."""
    assert {"type": "volume", "source": "db", "target": "/app/data/db"} in api["volumes"]


@pytest.mark.slow
def test_api_mounts_the_price_cache_and_datasets_read_only_where_app_writes_them(
    api: dict, app: dict
) -> None:
    """B2-data-view AC-14: the data view reads both volumes at the paths `bt` writes them, which
    are the API's default `BT_CACHE_DIR` and `BT_DATASETS_DIR` in the image's `/app`."""
    for source, target in (
        ("price-cache", "/app/data/price-cache"),
        ("datasets", "/app/data/datasets"),
    ):
        mount = {"type": "volume", "source": source, "target": target, "read_only": True}
        assert mount in api["volumes"]
        [written] = [v for v in app["volumes"] if v["source"] == source]
        assert written["target"] == target and not written.get("read_only")


@pytest.mark.slow
def test_saved_strategies_volume_is_written_by_api_and_read_by_backup(
    tmp_path: Path, services: dict
) -> None:
    """B4-launcher AC-31, AC-36, D-1: only `api` (read-write) and `backup` (read-only) mount it."""
    target = "/app/data/saved-strategies"
    result = compose_config(tmp_path, {**DUMMY, "BACKUP_DIR": "/srv/backup"}, profiles=("backup",))
    assert result.returncode == 0, result.stderr
    config = json.loads(result.stdout)
    assert config["volumes"]["saved-strategies"]["name"] == "backtester_saved-strategies"
    mounted = {
        name: [v for v in s.get("volumes", []) if v.get("source") == "saved-strategies"]
        for name, s in config["services"].items()
    }
    assert mounted["api"] == [{"type": "volume", "source": "saved-strategies", "target": target}]
    assert [(v["target"], v["read_only"]) for v in mounted["backup"]] == [(target, True)]
    assert {n for n, v in mounted.items() if v} == {"api", "backup"}


def test_image_creates_the_saved_strategies_folder_owned_by_app() -> None:
    """AC-31: a fresh volume takes the owner of its mount point, so uid 10001 can write it."""
    dockerfile = (PROJECT / "Dockerfile").read_text()
    assert "/app/data/saved-strategies" in dockerfile.split("install -d -o app -g app")[1][:200]


@pytest.mark.slow
def test_api_gets_no_mt5_credentials(api: dict) -> None:
    assert api["environment"] == {
        "TZ": "UTC",
        "MT5_BRIDGE_URL": "http://mt5:8100",
        # The account a started live run targets (B3-live-launcher D-1); never the password.
        "MT5_LOGIN": DUMMY["MT5_LOGIN"],
        "MT5_SERVER": DUMMY["MT5_SERVER"],
        # The run links of `GET /api/v1/runs` and the summary (B4-api AC-6, AC-9).
        "WEB_BASE_URL": DUMMY["WEB_BASE_URL"],
        "PUBLIC_HOST": "",  # B6-open-access AC-3
    }
    assert "env_file" not in api


@pytest.mark.slow
def test_api_waits_for_a_healthy_mt5(api: dict) -> None:
    mt5 = api["depends_on"]["mt5"]
    assert mt5["condition"] == "service_healthy"
    assert mt5["restart"] is True


@pytest.mark.slow
def test_ac22_api_health_check_passes_only_on_a_200_health_endpoint(api: dict) -> None:
    health = api["healthcheck"]
    test = health["test"]
    assert test[:3] == ["CMD", "python", "-c"]
    assert "http://127.0.0.1:8000/api/v1/health" in test[3]
    assert "timeout=12" in test[3]
    assert "!= 200" in test[3]
    assert (health["interval"], health["timeout"], health["retries"]) == ("30s", "15s", 3)
    assert (health["start_period"], health["start_interval"]) == ("30s", "2s")


@pytest.mark.slow
def test_ac22_health_check_command_exit_codes() -> None:
    """The health check's Python line exits 0 on 200 and non-zero on 503 or no answer."""
    import http.server
    import threading

    class Handler(http.server.BaseHTTPRequestHandler):
        status = 200

        def do_GET(self) -> None:  # noqa: N802
            self.send_response(Handler.status)
            self.end_headers()

        def log_message(self, *args: object) -> None:
            pass

    httpd = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    raw = (PROJECT / "compose.yaml").read_text()
    line = re.search(r'- "(import sys, urllib.*?)"\n', raw).group(1)
    line = line.replace("127.0.0.1:8000", f"127.0.0.1:{httpd.server_address[1]}")
    try:
        assert subprocess.run(["python3", "-c", line], capture_output=True).returncode == 0
        Handler.status = 503
        assert subprocess.run(["python3", "-c", line], capture_output=True).returncode != 0
    finally:
        httpd.shutdown()
        httpd.server_close()
    assert subprocess.run(["python3", "-c", line], capture_output=True).returncode != 0


@pytest.mark.slow
def test_ac23_only_the_api_port_and_debug_vnc_are_published_on_localhost(services: dict) -> None:
    published = {
        name: [(p["host_ip"], p["published"], p["target"]) for p in s.get("ports", [])]
        for name, s in services.items()
    }
    assert published == {
        "mt5": [("127.0.0.1", "5900", 5900)],
        "api": [("127.0.0.1", "8000", 8000)],
        "app": [],
        "refdata": [],
        "worker": [],
        "live": [],
    }


@pytest.mark.slow
def test_ac23_api_port_comes_from_the_target_file(tmp_path: Path) -> None:
    result = compose_config(tmp_path, {**DUMMY, "API_PORT": "8123"})
    assert result.returncode == 0, result.stderr
    ports = json.loads(result.stdout)["services"]["api"]["ports"]
    assert [(p["host_ip"], p["published"], p["target"]) for p in ports] == [
        ("127.0.0.1", "8123", 8000)
    ]


# B1-reference-data AC-38, AC-44, AC-52, D-7, plan 1.13


@pytest.mark.slow
def test_refdata_is_a_long_running_service(refdata: dict) -> None:
    assert refdata["command"] == ["python", "-m", "backtester.entrypoints.refdata"]
    assert refdata["restart"] == "unless-stopped"
    assert refdata["init"] is True
    assert refdata["stop_grace_period"] == "30s"
    assert "profiles" not in refdata


@pytest.mark.slow
def test_refdata_gets_only_its_own_variables(refdata: dict) -> None:
    assert refdata["environment"] == {
        "TZ": "UTC",
        "MT5_BRIDGE_URL": "http://mt5:8100",
        "MT5_LOGIN": DUMMY["MT5_LOGIN"],
        "MT5_SERVER": DUMMY["MT5_SERVER"],
    }
    assert "env_file" not in refdata
    assert DUMMY["MT5_PASSWORD"] not in json.dumps(refdata)


@pytest.mark.slow
def test_refdata_mounts_the_datasets_price_cache_and_db_volumes(refdata: dict) -> None:
    # B1-market-data D-10: the calendar rebuild reads and fills the M1 cache, at the path of
    # BT_CACHE_DIR's default.
    assert refdata["volumes"] == [
        {"type": "volume", "source": "datasets", "target": "/app/data/datasets"},
        {"type": "volume", "source": "price-cache", "target": "/app/data/price-cache"},
        {"type": "volume", "source": "db", "target": "/app/data/db"},
    ]
    assert "BT_CACHE_DIR" not in refdata["environment"]


@pytest.mark.slow
def test_refdata_waits_for_and_restarts_with_a_healthy_mt5(refdata: dict) -> None:
    assert refdata["depends_on"]["mt5"] == {
        "condition": "service_healthy",
        "restart": True,
        "required": True,
    }


@pytest.mark.slow
def test_refdata_health_check_reads_the_last_snapshot(refdata: dict) -> None:
    health = refdata["healthcheck"]
    assert health["test"] == ["CMD", "python", "-m", "backtester.entrypoints.refdata", "--health"]
    assert (health["start_period"], health["start_interval"]) == ("1m0s", "5s")
    assert health["retries"] == 3


@pytest.mark.slow
@pytest.mark.parametrize("var", ["MT5_LOGIN", "MT5_SERVER"])
def test_refdata_refused_without_login_or_server(tmp_path: Path, var: str) -> None:
    values = {k: v for k, v in DUMMY.items() if k != var}
    result = compose_config(tmp_path, values, "refdata")
    assert result.returncode != 0
    assert f"{var} is missing or empty" in result.stderr


# B4-jobs AC-40, AC-43


@pytest.mark.slow
def test_worker_is_a_long_running_service(worker: dict) -> None:
    assert worker["command"] == ["python", "-m", "backtester.entrypoints.worker"]
    assert worker["restart"] == "unless-stopped"
    assert worker["init"] is True
    assert worker["stop_grace_period"] == "30s"
    assert "profiles" not in worker
    assert "env_file" not in worker
    assert DUMMY["MT5_PASSWORD"] not in json.dumps(worker)


@pytest.mark.slow
def test_worker_environment_comes_from_the_target_file(tmp_path: Path) -> None:
    values = {
        **DUMMY,
        "RUN_MEMORY_MIB": "8192",
        "JOB_WORKERS": "4",
        "JOB_TIMEOUT_S": "900",
        "AGENTS_WEBHOOK_URL": "http://agents:9/hook",
    }
    result = compose_config(tmp_path, values, "worker")
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["services"]["worker"]["environment"] == {
        "TZ": "UTC",
        "MT5_BRIDGE_URL": "http://mt5:8100",
        "MT5_LOGIN": DUMMY["MT5_LOGIN"],
        "MT5_SERVER": DUMMY["MT5_SERVER"],
        "WEB_BASE_URL": DUMMY["WEB_BASE_URL"],
        "RUN_MEMORY_MIB": "8192",
        "JOB_WORKERS": "4",
        "JOB_TIMEOUT_S": "900",
        "AGENTS_WEBHOOK_URL": "http://agents:9/hook",
    }


@pytest.mark.slow
def test_worker_mounts_the_app_volumes_read_write(worker: dict, services: dict) -> None:
    # The worker reads no saved config (a job's origin is read at submit), so
    # only the volumes `app` writes are shared.
    writable = [v for v in services["app"]["volumes"] if not v.get("read_only")]
    assert worker["volumes"] == writable
    assert not any(v.get("read_only") for v in worker["volumes"])


@pytest.mark.slow
def test_worker_waits_for_mt5_but_does_not_restart_with_it(worker: dict) -> None:
    mt5_dep = worker["depends_on"]["mt5"]
    assert mt5_dep["condition"] == "service_healthy"
    assert mt5_dep.get("restart") is not True


@pytest.mark.slow
def test_worker_health_check_reads_the_heartbeat(worker: dict) -> None:
    health = worker["healthcheck"]
    assert health["test"] == ["CMD", "python", "-m", "backtester.entrypoints.worker", "--health"]
    assert (health["interval"], health["start_period"], health["start_interval"]) == (
        "30s",
        "30s",
        "2s",
    )


@pytest.mark.slow
@pytest.mark.parametrize("var", ["MT5_LOGIN", "MT5_SERVER", "WEB_BASE_URL"])
def test_worker_refused_without_a_required_variable(tmp_path: Path, var: str) -> None:
    values = {k: v for k, v in DUMMY.items() if k != var}
    result = compose_config(tmp_path, values, "worker")
    assert result.returncode != 0
    assert f"{var} is missing or empty" in result.stderr


# B2-run-viewer AC-45, AC-48, AC-49, plan 1.12


@pytest.fixture
def proxy(tmp_path: Path) -> dict:
    result = compose_config(
        tmp_path, {**DUMMY, "PUBLIC_HOST": "1.2.3.4.sslip.io"}, profiles=("cli", "public")
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)["services"]["proxy"]


@pytest.mark.slow
def test_proxy_publishes_80_and_443_on_every_interface(proxy: dict) -> None:
    ports = [(p.get("host_ip"), p["published"], p["target"]) for p in proxy["ports"]]
    assert ports == [(None, "80", 80), (None, "443", 443)]


@pytest.mark.slow
def test_proxy_is_pinned_caddy_with_the_public_host_and_the_api_upstream(proxy: dict) -> None:
    assert proxy["image"] == "backtester-proxy:current"
    assert re.match(r"FROM caddy:\d+\.\d+\.\d+-alpine\n", proxy["build"]["dockerfile_inline"])
    assert proxy["environment"] == {
        "TZ": "UTC",
        "PUBLIC_HOST": "1.2.3.4.sslip.io",
        "PUBLIC_ACCESS": "read-only",
        "API_UPSTREAM": "api:8000",
    }
    assert proxy["restart"] == "unless-stopped"
    assert proxy["depends_on"] == {"api": {"condition": "service_started", "required": True}}


@pytest.mark.slow
@pytest.mark.parametrize(
    ("given", "mode"),
    [({"PUBLIC_ACCESS": "open"}, "open"), ({"PUBLIC_ACCESS": ""}, "read-only"), ({}, "read-only")],
)
def test_proxy_mode_is_open_only_when_the_target_says_so(
    tmp_path: Path, given: dict[str, str], mode: str
) -> None:
    """B6-open-access AC-7: an empty or missing value means `read-only`; `api` gets the host."""
    values = {**DUMMY, "PUBLIC_HOST": "1.2.3.4.sslip.io", **given}
    result = compose_config(tmp_path, values, profiles=("cli", "public"))
    assert result.returncode == 0, result.stderr
    services = json.loads(result.stdout)["services"]
    assert services["proxy"]["environment"]["PUBLIC_ACCESS"] == mode
    assert services["api"]["environment"]["PUBLIC_HOST"] == "1.2.3.4.sslip.io"


@pytest.mark.slow
def test_proxy_keeps_certificates_in_a_named_volume_and_checks_for_one(proxy: dict) -> None:
    assert proxy["volumes"] == [{"type": "volume", "source": "caddy-data", "target": "/data"}]
    test = proxy["healthcheck"]["test"]
    assert test[0] == "CMD-SHELL"
    assert "/data/caddy/certificates" in test[1]
    assert "$PUBLIC_HOST.crt" in test[1]  # compose escaped `$$`; the shell reads the variable


@pytest.mark.slow
def test_proxy_builds_the_caddyfile_into_its_image_from_a_context_without_secrets(
    proxy: dict,
) -> None:
    build = proxy["build"]
    assert Path(build["context"]) == PROJECT / "deploy"
    assert "COPY Caddyfile /etc/caddy/Caddyfile" in build["dockerfile_inline"]
    assert build["labels"] == {"backtester.image": "proxy"}
    ignore = (PROJECT / "deploy" / ".dockerignore").read_text().splitlines()
    assert [line for line in ignore if line and not line.startswith("#")] == ["*", "!Caddyfile"]


@pytest.mark.slow
def test_no_service_mounts_a_path_of_the_deploying_machine(tmp_path: Path) -> None:
    """Through an SSH context a bind mount or a `configs:`/`secrets:` file is a path on the
    server's own disk (skill deploy-ops 5.1); a `configs:` file was one and broke the proxy."""
    values = {**DUMMY, "PUBLIC_HOST": "1.2.3.4.sslip.io", "BACKUP_DIR": "/srv/backup"}
    result = compose_config(tmp_path, values, profiles=("cli", "public", "backup"))
    assert result.returncode == 0, result.stderr
    config = json.loads(result.stdout)
    assert "proxy" in config["services"]
    assert not config.get("configs") and not config.get("secrets")
    for name, service in config["services"].items():
        assert not service.get("configs") and not service.get("secrets"), name
        for volume in service.get("volumes", []):
            if volume["type"] == "bind":
                assert not volume["source"].startswith(str(PROJECT)), (name, volume["source"])


@pytest.mark.slow
def test_private_deploy_has_no_proxy_without_public_host_and_no_public_port(tmp_path: Path) -> None:
    result = compose_config(tmp_path, DUMMY, profiles=("cli",))
    assert result.returncode == 0, result.stderr
    services = json.loads(result.stdout)["services"]
    assert "proxy" not in services
    for service in services.values():
        for port in service.get("ports", []):
            assert port["host_ip"] == "127.0.0.1"


@pytest.mark.slow
def test_trading_network_is_external_and_joined_by_api_and_worker_only(
    tmp_path: Path, services: dict
) -> None:
    """B4-mcp AC-23–AC-28: only `api` and `worker` join `trading`; no port is published for it."""
    result = compose_config(tmp_path, DUMMY, profiles=("cli", "backup", "public"))
    assert result.returncode == 0, result.stderr
    config = json.loads(result.stdout)
    assert config["networks"]["trading"]["external"] is True
    assert config["networks"]["trading"]["name"] == "trading"
    assert set(services["api"]["networks"]) == {"default", "trading"}
    assert services["api"]["networks"]["trading"]["aliases"] == ["backtester"]
    assert set(services["worker"]["networks"]) == {"default", "trading"}
    on_trading = {n for n, s in config["services"].items() if "trading" in s.get("networks", {})}
    assert on_trading == {"api", "worker"}


@pytest.mark.slow
def test_trading_network_publishes_no_new_port(services: dict) -> None:
    published = {
        name: [(p["host_ip"], p["published"], p["target"]) for p in s.get("ports", [])]
        for name, s in services.items()
    }
    assert published["api"] == [("127.0.0.1", "8000", 8000)]
    assert published["mt5"] == [("127.0.0.1", "5900", 5900)]
    assert not published["worker"] and not published["refdata"] and not published["app"]
    assert not published["live"]


# B3-live-runner AC-35, AC-50, D-2


@pytest.mark.slow
def test_live_is_a_long_running_service_on_the_app_image(live: dict) -> None:
    assert live["command"] == ["python", "-m", "backtester.entrypoints.live"]
    assert live["restart"] == "unless-stopped"
    assert live["init"] is True
    assert live["stop_grace_period"] == "30s"
    assert "profiles" not in live
    assert "env_file" not in live
    assert DUMMY["MT5_PASSWORD"] not in json.dumps(live)
    assert "trading" not in live.get("networks", {})


@pytest.mark.slow
def test_live_environment_comes_from_the_target_file(tmp_path: Path) -> None:
    result = compose_config(tmp_path, DUMMY, "live")
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["services"]["live"]["environment"] == {
        "TZ": "UTC",
        "MT5_BRIDGE_URL": "http://mt5:8100",
        "MT5_LOGIN": DUMMY["MT5_LOGIN"],
        "MT5_SERVER": DUMMY["MT5_SERVER"],
        "WEB_BASE_URL": DUMMY["WEB_BASE_URL"],
    }


@pytest.mark.slow
def test_live_mounts_the_app_volumes_read_write(live: dict, worker: dict) -> None:
    assert live["volumes"] == worker["volumes"]


@pytest.mark.slow
def test_live_waits_for_mt5_but_does_not_restart_with_it(live: dict) -> None:
    mt5_dep = live["depends_on"]["mt5"]
    assert mt5_dep["condition"] == "service_healthy"
    assert mt5_dep.get("restart") is not True


@pytest.mark.slow
def test_live_health_check_reads_the_heartbeat(live: dict) -> None:
    health = live["healthcheck"]
    assert health["test"] == ["CMD", "python", "-m", "backtester.entrypoints.live", "--health"]


@pytest.mark.slow
@pytest.mark.parametrize("var", ["MT5_LOGIN", "MT5_SERVER", "WEB_BASE_URL"])
def test_live_refused_without_a_required_variable(tmp_path: Path, var: str) -> None:
    values = {k: v for k, v in DUMMY.items() if k != var}
    result = compose_config(tmp_path, values, "live")
    assert result.returncode != 0
    assert f"{var} is missing or empty" in result.stderr
