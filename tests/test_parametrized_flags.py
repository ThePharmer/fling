"""
test_parametrized_flags.py — Table-driven flag propagation tests.

Replaces 66 individual flag presence/absence tests across:
  - test_v31_cross_cutting_flags.py  (32 tests)
  - test_v31_deploy_flags.py          (6 tests)
  - test_v31_rollback_preview_flags.py (8 tests)
  - test_v32_dev_qol.py               (6 tests)
  - test_v32_tail_qol.py              (8 flag tests)
  - test_v33_routes_domains.py        (4 tests)

Run: python3 -m pytest tests/test_parametrized_flags.py -v
"""
import asyncio

import pytest
from unittest.mock import MagicMock, patch, mock_open

from server import deploy_worker, tail_worker, rollback_worker, delete_worker, preview_worker, dev_worker
from conftest import make_mock_proc, make_streaming_proc


# ---------------------------------------------------------------------------
# Caller helpers
# ---------------------------------------------------------------------------

async def _call_deploy(kwargs):
    """Invoke deploy_worker with full temp-file mocking; return captured args."""
    captured_args = []

    async def fake_exec(*args, **kw):
        captured_args.extend(args)
        return make_mock_proc(stdout_bytes=b"", returncode=0)

    with patch("server.asyncio.create_subprocess_exec", side_effect=fake_exec):
        with patch("builtins.open", mock_open(read_data="")):
            with patch("os.unlink"):
                with patch("tempfile.NamedTemporaryFile") as mock_tmp:
                    tmp_obj = MagicMock()
                    tmp_obj.name = "/tmp/fake.json"
                    mock_tmp.return_value.__enter__ = MagicMock(return_value=tmp_obj)
                    mock_tmp.return_value.__exit__ = MagicMock(return_value=False)
                    await deploy_worker(**kwargs)
    return captured_args


async def _call_tail(kwargs):
    """Invoke tail_worker (streaming); return captured args."""
    captured_args = []

    async def fake_exec(*args, **kw):
        captured_args.extend(args)
        return make_streaming_proc(lines=[])

    with patch("server.asyncio.create_subprocess_exec", side_effect=fake_exec):
        await tail_worker(**kwargs)
    return captured_args


async def _call_simple(func, kwargs):
    """Invoke a non-streaming tool function; return captured args."""
    captured_args = []

    async def fake_exec(*args, **kw):
        captured_args.extend(args)
        return make_mock_proc(stdout_bytes=b"ok", returncode=0)

    with patch("server.asyncio.create_subprocess_exec", side_effect=fake_exec):
        await func(**kwargs)
    return captured_args


async def _call_dev(kwargs):
    """Invoke dev_worker (streaming, needs ready line); return captured args."""
    captured_args = []

    async def fake_exec(*args, **kw):
        captured_args.extend(args)
        return make_streaming_proc(lines=[b"ready\n"])

    with patch("server.asyncio.create_subprocess_exec", side_effect=fake_exec):
        await dev_worker(**kwargs)
    return captured_args


# Dispatch table: key -> async callable(kwargs) -> list[str]
CALLERS = {
    "deploy":      lambda kw: _call_deploy(kw),
    "tail":        lambda kw: _call_tail(kw),
    "rollback":    lambda kw: _call_simple(rollback_worker, kw),
    "delete_real": lambda kw: _call_simple(delete_worker, kw),
    "delete_dry":  lambda kw: _call_simple(delete_worker, kw),
    "preview":     lambda kw: _call_simple(preview_worker, kw),
    "dev":         lambda kw: _call_dev(kw),
}


# ---------------------------------------------------------------------------
# Parametrize tables
# ---------------------------------------------------------------------------
#
# Each row:  (tool_key, kwargs, flag, expected_value_or_None)
#
#   tool_key       — key into CALLERS
#   kwargs         — dict passed to the function
#   flag           — CLI flag string, e.g. "--env"
#   expected_value — string value expected after the flag,
#                    or None for boolean (presence-only) flags
#
# The "present" table tests that the flag IS in captured args (and carries the
# right value when expected_value is not None).
#
# The "absent" table tests that the flag is NOT in captured args.
# ---------------------------------------------------------------------------

PRESENT_CASES = [
    # -----------------------------------------------------------------------
    # Cross-cutting: env — deploy, tail, rollback, delete (both paths),
    #                      preview, dev
    # -----------------------------------------------------------------------
    pytest.param(
        "deploy", {"script_path": "worker.js", "env": "staging"},
        "--env", "staging",
        id="deploy-env-staging",
    ),
    pytest.param(
        "tail", {"worker_name": "my-worker", "env": "production"},
        "--env", "production",
        id="tail-env-production",
    ),
    pytest.param(
        "rollback", {"confirmed": True, "env": "staging"},
        "--env", "staging",
        id="rollback-env-staging",
    ),
    pytest.param(
        "delete_real", {"worker_name": "my-worker", "dry_run": False, "env": "staging"},
        "--env", "staging",
        id="delete_real-env-staging",
    ),
    pytest.param(
        "delete_dry", {"worker_name": "my-worker", "dry_run": True, "env": "staging"},
        "--env", "staging",
        id="delete_dry-env-staging",
    ),
    pytest.param(
        "preview", {"env": "staging"},
        "--env", "staging",
        id="preview-env-staging",
    ),
    pytest.param(
        "dev", {"env": "staging"},
        "--env", "staging",
        id="dev-env-staging",
    ),

    # -----------------------------------------------------------------------
    # Cross-cutting: config — same 7 tools
    # -----------------------------------------------------------------------
    pytest.param(
        "deploy", {"script_path": "worker.js", "config": "/path/to/wrangler.toml"},
        "--config", "/path/to/wrangler.toml",
        id="deploy-config-present",
    ),
    pytest.param(
        "tail", {"worker_name": "my-worker", "config": "/custom/wrangler.toml"},
        "--config", "/custom/wrangler.toml",
        id="tail-config-present",
    ),
    pytest.param(
        "rollback", {"confirmed": True, "config": "/etc/wrangler.toml"},
        "--config", "/etc/wrangler.toml",
        id="rollback-config-present",
    ),
    pytest.param(
        "delete_real", {"worker_name": "my-worker", "dry_run": False, "config": "/path/wrangler.toml"},
        "--config", "/path/wrangler.toml",
        id="delete_real-config-present",
    ),
    pytest.param(
        "delete_dry", {"worker_name": "my-worker", "dry_run": True, "config": "/path/wrangler.toml"},
        "--config", "/path/wrangler.toml",
        id="delete_dry-config-present",
    ),
    pytest.param(
        "preview", {"config": "/custom/config.toml"},
        "--config", "/custom/config.toml",
        id="preview-config-present",
    ),
    pytest.param(
        "dev", {"config": "/my/wrangler.toml"},
        "--config", "/my/wrangler.toml",
        id="dev-config-present",
    ),

    # -----------------------------------------------------------------------
    # deploy-specific flags
    # -----------------------------------------------------------------------
    pytest.param(
        "deploy", {"script_path": "worker.js", "dry_run": True},
        "--dry-run", None,
        id="deploy-dry_run-true",
    ),
    pytest.param(
        "deploy", {"script_path": "worker.js", "keep_vars": True},
        "--keep-vars", None,
        id="deploy-keep_vars-true",
    ),
    pytest.param(
        "deploy", {"script_path": "worker.js", "secrets_file": ".dev.vars"},
        "--secrets-file", ".dev.vars",
        id="deploy-secrets_file-present",
    ),

    # -----------------------------------------------------------------------
    # rollback-specific: name, message
    # -----------------------------------------------------------------------
    pytest.param(
        "rollback", {"confirmed": True, "name": "my-worker"},
        "--name", "my-worker",
        id="rollback-name-present",
    ),
    pytest.param(
        "rollback", {"confirmed": True, "message": "emergency fix"},
        "--message", "emergency fix",
        id="rollback-message-present",
    ),

    # -----------------------------------------------------------------------
    # preview-specific: message, secrets_file
    # -----------------------------------------------------------------------
    pytest.param(
        "preview", {"message": "test build 42"},
        "--message", "test build 42",
        id="preview-message-present",
    ),
    pytest.param(
        "preview", {"secrets_file": ".dev.vars"},
        "--secrets-file", ".dev.vars",
        id="preview-secrets_file-present",
    ),

    # -----------------------------------------------------------------------
    # dev QoL flags: persist_to, test_scheduled, log_level
    # -----------------------------------------------------------------------
    pytest.param(
        "dev", {"persist_to": ".wrangler/state"},
        "--persist-to", ".wrangler/state",
        id="dev-persist_to-present",
    ),
    pytest.param(
        "dev", {"test_scheduled": True},
        "--test-scheduled", None,
        id="dev-test_scheduled-true",
    ),
    pytest.param(
        "dev", {"log_level": "debug"},
        "--log-level", "debug",
        id="dev-log_level-debug",
    ),

    # -----------------------------------------------------------------------
    # tail QoL flags: sampling_rate, ip_filter, header_filter, version_id
    # -----------------------------------------------------------------------
    pytest.param(
        "tail", {"worker_name": "my-worker", "sampling_rate": 0.5},
        "--sampling-rate", "0.5",
        id="tail-sampling_rate-0.5",
    ),
    pytest.param(
        "tail", {"worker_name": "my-worker", "ip_filter": "192.168.1.1"},
        "--ip", "192.168.1.1",
        id="tail-ip_filter-present",
    ),
    pytest.param(
        "tail", {"worker_name": "my-worker", "header_filter": "X-Custom-Header:value"},
        "--header", "X-Custom-Header:value",
        id="tail-header_filter-present",
    ),
    pytest.param(
        "tail", {"worker_name": "my-worker", "version_id": "abc-123"},
        "--version-id", "abc-123",
        id="tail-version_id-present",
    ),

    # -----------------------------------------------------------------------
    # routes/domain (v3.3)
    # -----------------------------------------------------------------------
    pytest.param(
        "deploy", {"script_path": "worker.js", "routes": "example.com/*"},
        "--routes", "example.com/*",
        id="deploy-routes-present",
    ),
    pytest.param(
        "deploy", {"script_path": "worker.js", "domain": "app.example.com"},
        "--domain", "app.example.com",
        id="deploy-domain-present",
    ),

    # -----------------------------------------------------------------------
    # Edge cases (new — within same behavioral contract)
    # -----------------------------------------------------------------------
    # sampling_rate=0 is falsy in Python but should still be included per contract
    pytest.param(
        "tail", {"worker_name": "my-worker", "sampling_rate": 0},
        "--sampling-rate", "0",
        id="tail-sampling_rate-zero-edge",
    ),
    # Multiple flags at once: env + config together on deploy
    pytest.param(
        "deploy", {"script_path": "worker.js", "env": "prod", "config": "/wrangler.toml"},
        "--env", "prod",
        id="deploy-env-and-config-env-present",
    ),
    pytest.param(
        "deploy", {"script_path": "worker.js", "env": "prod", "config": "/wrangler.toml"},
        "--config", "/wrangler.toml",
        id="deploy-env-and-config-config-present",
    ),
    # All three deploy-specific bool/value flags together
    pytest.param(
        "deploy", {"script_path": "worker.js", "dry_run": True, "keep_vars": True, "secrets_file": ".dev.vars"},
        "--dry-run", None,
        id="deploy-all-specific-dry_run",
    ),
    pytest.param(
        "deploy", {"script_path": "worker.js", "dry_run": True, "keep_vars": True, "secrets_file": ".dev.vars"},
        "--keep-vars", None,
        id="deploy-all-specific-keep_vars",
    ),
    pytest.param(
        "deploy", {"script_path": "worker.js", "dry_run": True, "keep_vars": True, "secrets_file": ".dev.vars"},
        "--secrets-file", ".dev.vars",
        id="deploy-all-specific-secrets_file",
    ),
]

ABSENT_CASES = [
    # -----------------------------------------------------------------------
    # Cross-cutting: env absent — all 7 tools
    # -----------------------------------------------------------------------
    pytest.param(
        "deploy", {"script_path": "worker.js", "env": None},
        "--env",
        id="deploy-env-absent",
    ),
    pytest.param(
        "tail", {"worker_name": "my-worker", "env": None},
        "--env",
        id="tail-env-absent",
    ),
    pytest.param(
        "rollback", {"confirmed": True, "env": None},
        "--env",
        id="rollback-env-absent",
    ),
    pytest.param(
        "delete_real", {"worker_name": "my-worker", "dry_run": False, "env": None},
        "--env",
        id="delete_real-env-absent",
    ),
    pytest.param(
        "delete_dry", {"worker_name": "my-worker", "dry_run": True, "env": None},
        "--env",
        id="delete_dry-env-absent",
    ),
    pytest.param(
        "preview", {"env": None},
        "--env",
        id="preview-env-absent",
    ),
    pytest.param(
        "dev", {"env": None},
        "--env",
        id="dev-env-absent",
    ),

    # -----------------------------------------------------------------------
    # Cross-cutting: config absent — all 7 tools
    # -----------------------------------------------------------------------
    pytest.param(
        "deploy", {"script_path": "worker.js", "config": None},
        "--config",
        id="deploy-config-absent",
    ),
    pytest.param(
        "tail", {"worker_name": "my-worker", "config": None},
        "--config",
        id="tail-config-absent",
    ),
    pytest.param(
        "rollback", {"confirmed": True, "config": None},
        "--config",
        id="rollback-config-absent",
    ),
    pytest.param(
        "delete_real", {"worker_name": "my-worker", "dry_run": False, "config": None},
        "--config",
        id="delete_real-config-absent",
    ),
    pytest.param(
        "delete_dry", {"worker_name": "my-worker", "dry_run": True, "config": None},
        "--config",
        id="delete_dry-config-absent",
    ),
    pytest.param(
        "preview", {"config": None},
        "--config",
        id="preview-config-absent",
    ),
    pytest.param(
        "dev", {"config": None},
        "--config",
        id="dev-config-absent",
    ),

    # -----------------------------------------------------------------------
    # deploy-specific flags absent
    # -----------------------------------------------------------------------
    pytest.param(
        "deploy", {"script_path": "worker.js"},
        "--dry-run",
        id="deploy-dry_run-absent",
    ),
    pytest.param(
        "deploy", {"script_path": "worker.js"},
        "--keep-vars",
        id="deploy-keep_vars-absent",
    ),
    pytest.param(
        "deploy", {"script_path": "worker.js", "secrets_file": None},
        "--secrets-file",
        id="deploy-secrets_file-absent",
    ),

    # -----------------------------------------------------------------------
    # rollback-specific: name, message absent
    # -----------------------------------------------------------------------
    pytest.param(
        "rollback", {"confirmed": True},
        "--name",
        id="rollback-name-absent",
    ),
    pytest.param(
        "rollback", {"confirmed": True},
        "--message",
        id="rollback-message-absent",
    ),

    # -----------------------------------------------------------------------
    # preview-specific: message, secrets_file absent
    # -----------------------------------------------------------------------
    pytest.param(
        "preview", {},
        "--message",
        id="preview-message-absent",
    ),
    pytest.param(
        "preview", {},
        "--secrets-file",
        id="preview-secrets_file-absent",
    ),

    # -----------------------------------------------------------------------
    # dev QoL flags absent
    # -----------------------------------------------------------------------
    pytest.param(
        "dev", {},
        "--persist-to",
        id="dev-persist_to-absent",
    ),
    pytest.param(
        "dev", {},
        "--test-scheduled",
        id="dev-test_scheduled-absent",
    ),
    pytest.param(
        "dev", {},
        "--log-level",
        id="dev-log_level-absent",
    ),

    # -----------------------------------------------------------------------
    # tail QoL flags absent
    # -----------------------------------------------------------------------
    pytest.param(
        "tail", {"worker_name": "my-worker"},
        "--sampling-rate",
        id="tail-sampling_rate-absent",
    ),
    pytest.param(
        "tail", {"worker_name": "my-worker"},
        "--ip",
        id="tail-ip_filter-absent",
    ),
    pytest.param(
        "tail", {"worker_name": "my-worker"},
        "--header",
        id="tail-header_filter-absent",
    ),
    pytest.param(
        "tail", {"worker_name": "my-worker"},
        "--version-id",
        id="tail-version_id-absent",
    ),

    # -----------------------------------------------------------------------
    # routes/domain absent (v3.3)
    # -----------------------------------------------------------------------
    pytest.param(
        "deploy", {"script_path": "worker.js"},
        "--routes",
        id="deploy-routes-absent",
    ),
    pytest.param(
        "deploy", {"script_path": "worker.js"},
        "--domain",
        id="deploy-domain-absent",
    ),

    # -----------------------------------------------------------------------
    # Edge cases (new): empty-string values are treated the same as None
    # -----------------------------------------------------------------------
    pytest.param(
        "deploy", {"script_path": "worker.js", "env": ""},
        "--env",
        id="deploy-env-empty-string-absent",
    ),
    pytest.param(
        "tail", {"worker_name": "my-worker", "env": ""},
        "--env",
        id="tail-env-empty-string-absent",
    ),
    pytest.param(
        "preview", {"config": ""},
        "--config",
        id="preview-config-empty-string-absent",
    ),
    pytest.param(
        "dev", {"persist_to": ""},
        "--persist-to",
        id="dev-persist_to-empty-string-absent",
    ),
]


# ---------------------------------------------------------------------------
# Test functions
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
@pytest.mark.parametrize("tool_key,kwargs,flag,expected_value", PRESENT_CASES)
async def test_flag_present(tool_key, kwargs, flag, expected_value):
    """Flag must appear in subprocess args, and carry the right value when applicable."""
    captured = await CALLERS[tool_key](kwargs)
    assert flag in captured, (
        f"{tool_key}: expected '{flag}' in args but got: {captured}"
    )
    if expected_value is not None:
        idx = captured.index(flag)
        assert captured[idx + 1] == expected_value, (
            f"{tool_key}: expected '{flag} {expected_value}' but got "
            f"'{flag} {captured[idx + 1]}'"
        )


@pytest.mark.asyncio
@pytest.mark.parametrize("tool_key,kwargs,flag", ABSENT_CASES)
async def test_flag_absent(tool_key, kwargs, flag):
    """Flag must NOT appear in subprocess args."""
    captured = await CALLERS[tool_key](kwargs)
    assert flag not in captured, (
        f"{tool_key}: expected '{flag}' to be absent but found it in: {captured}"
    )


# ---------------------------------------------------------------------------
# Tail duration tests (behavioral, not flag-presence — preserved from V3.2)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_tailWorker_usesCustomDuration():
    mock_proc = make_streaming_proc(lines=[])
    mock_proc.kill = MagicMock()
    with patch("server.asyncio.create_subprocess_exec", return_value=mock_proc):
        with patch("server.asyncio.wait_for", side_effect=asyncio.TimeoutError()) as mock_wait:
            result = await tail_worker("my-worker", duration=5)
    mock_wait.assert_called_once()
    assert mock_wait.call_args[1].get("timeout") == 5 or mock_wait.call_args[0][1] == 5
    assert "5 seconds" in result


@pytest.mark.asyncio
async def test_tailWorker_defaultDuration_is10():
    mock_proc = make_streaming_proc(lines=[])
    mock_proc.kill = MagicMock()
    with patch("server.asyncio.create_subprocess_exec", return_value=mock_proc):
        with patch("server.asyncio.wait_for", side_effect=asyncio.TimeoutError()) as mock_wait:
            result = await tail_worker("my-worker")
    mock_wait.assert_called_once()
    assert mock_wait.call_args[1].get("timeout") == 10 or mock_wait.call_args[0][1] == 10
    assert "10 seconds" in result
