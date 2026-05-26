"""
Phase 2 boundary and edge case tests.
Each test targets a specific mutation or behavioral contract edge case.
No production logic is duplicated — expected values are literals from the contract.
"""
import pytest
import json
import os
from unittest.mock import AsyncMock, MagicMock, patch, mock_open

from server import (
    run_wrangler,
    deploy_worker,
    tail_worker,
    rollback_worker,
    delete_worker,
    preview_worker,
    dev_worker,
)
from mcp.server.fastmcp.exceptions import ToolError
from conftest import make_mock_proc, make_streaming_proc


# ---------------------------------------------------------------------------
# M1: Path with spaces — deploy_worker config arg must not be split
# Bug: implementation splits the path string on whitespace into multiple args
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_deployWorker_configWithSpaces_passedAsSingleArg():
    """
    config="path with spaces/wrangler.toml" must appear as one value immediately
    after --config, not as three separate tokens.
    Catches: string-split bug that explodes a path into multiple args.
    """
    captured_args = []

    async def fake_exec(*args, **kwargs):
        captured_args.extend(args)
        return make_mock_proc(stdout_bytes=b"", returncode=0)

    with patch("server.asyncio.create_subprocess_exec", side_effect=fake_exec):
        with patch("builtins.open", mock_open(read_data=json.dumps({"output": []}))):
            with patch("os.unlink"):
                with patch("tempfile.NamedTemporaryFile") as mock_tmp:
                    tmp_obj = MagicMock()
                    tmp_obj.name = "/tmp/fake.json"
                    mock_tmp.return_value.__enter__ = MagicMock(return_value=tmp_obj)
                    mock_tmp.return_value.__exit__ = MagicMock(return_value=False)
                    await deploy_worker("worker.js", config="path with spaces/wrangler.toml")

    args = list(captured_args)
    assert "--config" in args, "--config flag must be present"
    config_idx = args.index("--config")
    assert args[config_idx + 1] == "path with spaces/wrangler.toml", (
        f"Config path must be a single argument 'path with spaces/wrangler.toml', "
        f"got args[{config_idx + 1}]={args[config_idx + 1]!r}"
    )


# ---------------------------------------------------------------------------
# M1 (tail_worker): search with spaces must be a single arg
# Bug: search string "TypeError: Cannot read" split into multiple tokens
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_tailWorker_searchWithSpaces_passedAsSingleArg():
    """
    search="TypeError: Cannot read" must appear as one value after --search,
    not split on the space.
    Catches: string-split bug in tail_worker search arg assembly.
    """
    captured_args = []

    async def fake_exec(*args, **kwargs):
        captured_args.extend(args)
        return make_streaming_proc(lines=[])

    with patch("server.asyncio.create_subprocess_exec", side_effect=fake_exec):
        await tail_worker("my-worker", search="TypeError: Cannot read", duration=1)

    args = list(captured_args)
    assert "--search" in args, "--search flag must be present"
    search_idx = args.index("--search")
    assert args[search_idx + 1] == "TypeError: Cannot read", (
        f"search value must be a single argument, got {args[search_idx + 1]!r}"
    )


# ---------------------------------------------------------------------------
# M1 (dev_worker): persist_to with spaces must be a single arg
# Bug: path "/tmp/test data/state" split on whitespace
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_devWorker_persistToWithSpaces_passedAsSingleArg():
    """
    persist_to="/tmp/test data/state" must appear as one value after --persist-to.
    Catches: string-split on space in dev_worker arg assembly.
    """
    captured_args = []

    async def fake_exec(*args, **kwargs):
        captured_args.extend(args)
        return make_streaming_proc(lines=[b"ready\n"])

    with patch("server.asyncio.create_subprocess_exec", side_effect=fake_exec):
        await dev_worker(persist_to="/tmp/test data/state")

    args = list(captured_args)
    assert "--persist-to" in args, "--persist-to flag must be present"
    idx = args.index("--persist-to")
    assert args[idx + 1] == "/tmp/test data/state", (
        f"persist_to must be a single argument, got {args[idx + 1]!r}"
    )


# ---------------------------------------------------------------------------
# M2: Empty string env treated as falsy — --env must NOT appear
# Bug: "" could be treated differently from None and produce --env ""
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_deployWorker_envEmptyString_envFlagAbsent():
    """
    env="" is falsy; --env must NOT appear in subprocess args.
    Catches: implementation that treats empty string as a valid env name.
    """
    captured_args = []

    async def fake_exec(*args, **kwargs):
        captured_args.extend(args)
        return make_mock_proc(stdout_bytes=b"", returncode=0)

    with patch("server.asyncio.create_subprocess_exec", side_effect=fake_exec):
        with patch("builtins.open", mock_open(read_data=json.dumps({"output": []}))):
            with patch("os.unlink"):
                with patch("tempfile.NamedTemporaryFile") as mock_tmp:
                    tmp_obj = MagicMock()
                    tmp_obj.name = "/tmp/fake.json"
                    mock_tmp.return_value.__enter__ = MagicMock(return_value=tmp_obj)
                    mock_tmp.return_value.__exit__ = MagicMock(return_value=False)
                    await deploy_worker("worker.js", env="")

    assert "--env" not in captured_args, (
        "env='' must not produce --env flag (empty string is falsy)"
    )


# ---------------------------------------------------------------------------
# M3: Error message prefixes — each ToolError must start with expected prefix
# Bug: prefix removed so callers cannot distinguish which operation failed
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_deleteWorker_failure_errorMessageStartsWithDeleteFailed():
    """
    ToolError on delete failure (dry_run=False) must start with "Delete failed:".
    Catches: missing or changed prefix that breaks caller error discrimination.
    """
    proc = make_mock_proc(stdout_bytes=b"", stderr_bytes=b"some error", returncode=1)

    with patch("server.asyncio.create_subprocess_exec", return_value=proc):
        with pytest.raises(ToolError) as exc_info:
            await delete_worker("my-worker", dry_run=False)

    assert exc_info.value.args[0].startswith("Delete failed:"), (
        f"ToolError must start with 'Delete failed:', got: {exc_info.value.args[0]!r}"
    )


@pytest.mark.asyncio
async def test_deleteWorker_dryRunFailure_errorMessageStartsWithExpectedPrefix():
    """
    ToolError on dry_run=True failure must start with "Failed to list deployments:".
    Catches: missing or wrong prefix for the dry-run listing error path.
    """
    proc = make_mock_proc(stdout_bytes=b"", stderr_bytes=b"listing error", returncode=1)

    with patch("server.asyncio.create_subprocess_exec", return_value=proc):
        with pytest.raises(ToolError) as exc_info:
            await delete_worker("my-worker", dry_run=True)

    assert exc_info.value.args[0].startswith("Failed to list deployments:"), (
        f"ToolError must start with 'Failed to list deployments:', got: {exc_info.value.args[0]!r}"
    )


@pytest.mark.asyncio
async def test_previewWorker_failure_errorMessageStartsWithPreviewUploadFailed():
    """
    ToolError on preview failure must start with "Preview upload failed:".
    Catches: missing or changed prefix.
    """
    proc = make_mock_proc(stdout_bytes=b"", stderr_bytes=b"upload error", returncode=1)

    with patch("server.asyncio.create_subprocess_exec", return_value=proc):
        with pytest.raises(ToolError) as exc_info:
            await preview_worker()

    assert exc_info.value.args[0].startswith("Preview upload failed:"), (
        f"ToolError must start with 'Preview upload failed:', got: {exc_info.value.args[0]!r}"
    )


@pytest.mark.asyncio
async def test_rollbackWorker_failure_errorMessageStartsWithRollbackFailed():
    """
    ToolError on rollback failure must start with "Rollback failed:".
    Catches: missing or changed prefix.
    """
    proc = make_mock_proc(stdout_bytes=b"", stderr_bytes=b"rollback error", returncode=1)

    with patch("server.asyncio.create_subprocess_exec", return_value=proc):
        with pytest.raises(ToolError) as exc_info:
            await rollback_worker(confirmed=True)

    assert exc_info.value.args[0].startswith("Rollback failed:"), (
        f"ToolError must start with 'Rollback failed:', got: {exc_info.value.args[0]!r}"
    )


# ---------------------------------------------------------------------------
# M4: extra_env override — extra_env values must win over os.environ
# Bug: merge order reversed so os.environ values shadow extra_env
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_runWrangler_extraEnvOverridesOsEnviron_subprocessGetsExtraEnvValue():
    """
    When the same key exists in both os.environ and extra_env, the subprocess
    environment must use extra_env's value (override semantics).
    Catches: merge where os.environ takes precedence over extra_env.
    """
    captured_kwargs = {}

    async def fake_exec(*args, **kwargs):
        captured_kwargs.update(kwargs)
        return make_mock_proc(stdout_bytes=b"ok", returncode=0)

    with patch.dict(os.environ, {"MY_OVERRIDE_KEY": "original-value"}):
        with patch("server.asyncio.create_subprocess_exec", side_effect=fake_exec):
            await run_wrangler(
                ["whoami"],
                extra_env={"MY_OVERRIDE_KEY": "overridden-value"},
            )

    env = captured_kwargs.get("env", {})
    assert env.get("MY_OVERRIDE_KEY") == "overridden-value", (
        f"extra_env must override os.environ for same key, "
        f"got {env.get('MY_OVERRIDE_KEY')!r}"
    )


# ---------------------------------------------------------------------------
# M5: sampling_rate=1.0 float formatting — must produce exactly "1.0"
# Bug: implementation converts to int or truncates, producing "1" instead of "1.0"
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_tailWorker_samplingRateOnePtZero_argValueIsExactlyOnePtZeroString():
    """
    sampling_rate=1.0 must produce "--sampling-rate" "1.0" (not "1").
    Catches: int() cast or truncation that strips the decimal part.
    """
    captured_args = []

    async def fake_exec(*args, **kwargs):
        captured_args.extend(args)
        return make_streaming_proc(lines=[])

    with patch("server.asyncio.create_subprocess_exec", side_effect=fake_exec):
        await tail_worker("my-worker", sampling_rate=1.0, duration=1)

    args = list(captured_args)
    assert "--sampling-rate" in args, "--sampling-rate flag must be present when sampling_rate=1.0"
    rate_idx = args.index("--sampling-rate")
    assert args[rate_idx + 1] == "1.0", (
        f"--sampling-rate value must be exactly '1.0' for sampling_rate=1.0, "
        f"got {args[rate_idx + 1]!r}"
    )


# ---------------------------------------------------------------------------
# Additional edge cases from the behavioral contract
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_deployWorker_secretsFileRelativePath_passedUnchanged():
    """
    secrets_file="./relative/path.env" must appear unchanged in subprocess args.
    Catches: path normalization that strips the "./" prefix.
    """
    captured_args = []

    async def fake_exec(*args, **kwargs):
        captured_args.extend(args)
        return make_mock_proc(stdout_bytes=b"", returncode=0)

    with patch("server.asyncio.create_subprocess_exec", side_effect=fake_exec):
        with patch("builtins.open", mock_open(read_data=json.dumps({"output": []}))):
            with patch("os.unlink"):
                with patch("tempfile.NamedTemporaryFile") as mock_tmp:
                    tmp_obj = MagicMock()
                    tmp_obj.name = "/tmp/fake.json"
                    mock_tmp.return_value.__enter__ = MagicMock(return_value=tmp_obj)
                    mock_tmp.return_value.__exit__ = MagicMock(return_value=False)
                    await deploy_worker("worker.js", secrets_file="./relative/path.env")

    assert "./relative/path.env" in captured_args, (
        "Relative secrets_file path must pass through unchanged"
    )


@pytest.mark.asyncio
async def test_deployWorker_nameWithSpecialChars_passedAsIs():
    """
    name="my-worker_v2.0" must appear verbatim in subprocess args after --name.
    Catches: sanitization that strips dots, underscores, or version suffixes.
    """
    captured_args = []

    async def fake_exec(*args, **kwargs):
        captured_args.extend(args)
        return make_mock_proc(stdout_bytes=b"", returncode=0)

    with patch("server.asyncio.create_subprocess_exec", side_effect=fake_exec):
        with patch("builtins.open", mock_open(read_data=json.dumps({"output": []}))):
            with patch("os.unlink"):
                with patch("tempfile.NamedTemporaryFile") as mock_tmp:
                    tmp_obj = MagicMock()
                    tmp_obj.name = "/tmp/fake.json"
                    mock_tmp.return_value.__enter__ = MagicMock(return_value=tmp_obj)
                    mock_tmp.return_value.__exit__ = MagicMock(return_value=False)
                    await deploy_worker("worker.js", name="my-worker_v2.0")

    args = list(captured_args)
    assert "--name" in args, "--name flag must be present"
    name_idx = args.index("--name")
    assert args[name_idx + 1] == "my-worker_v2.0", (
        f"Worker name must pass through as-is, got {args[name_idx + 1]!r}"
    )


@pytest.mark.asyncio
async def test_rollbackWorker_messageWithSpecialChars_passedAsIs():
    """
    message='fix: rollback due to bug #123' must appear verbatim in subprocess args.
    Catches: sanitization that strips special characters from the message.
    """
    captured_args = []

    async def fake_exec(*args, **kwargs):
        captured_args.extend(args)
        return make_mock_proc(stdout_bytes=b"done", returncode=0)

    with patch("server.asyncio.create_subprocess_exec", side_effect=fake_exec):
        await rollback_worker(
            confirmed=True,
            message="fix: rollback due to bug #123",
        )

    assert "fix: rollback due to bug #123" in captured_args, (
        "rollback message with special chars must pass through verbatim"
    )


@pytest.mark.asyncio
async def test_rollbackWorker_versionIdUuidFormat_passedAsIs():
    """
    version_id="550e8400-e29b-41d4-a716-446655440000" must appear verbatim in args.
    Catches: UUID parsing/normalization that changes the format.
    """
    captured_args = []

    async def fake_exec(*args, **kwargs):
        captured_args.extend(args)
        return make_mock_proc(stdout_bytes=b"done", returncode=0)

    with patch("server.asyncio.create_subprocess_exec", side_effect=fake_exec):
        await rollback_worker(
            confirmed=True,
            version_id="550e8400-e29b-41d4-a716-446655440000",
        )

    assert "550e8400-e29b-41d4-a716-446655440000" in captured_args, (
        "UUID-format version_id must pass through unchanged"
    )


@pytest.mark.asyncio
async def test_tailWorker_headerFilterWithColon_passedAsSingleArg():
    """
    header_filter="Authorization:Bearer token123" must appear as one arg after
    --header, not split at the colon.
    Catches: colon-split that produces two tokens from one value.
    """
    captured_args = []

    async def fake_exec(*args, **kwargs):
        captured_args.extend(args)
        return make_streaming_proc(lines=[])

    with patch("server.asyncio.create_subprocess_exec", side_effect=fake_exec):
        await tail_worker(
            "my-worker",
            header_filter="Authorization:Bearer token123",
            duration=1,
        )

    args = list(captured_args)
    assert "--header" in args, "--header flag must be present"
    header_idx = args.index("--header")
    assert args[header_idx + 1] == "Authorization:Bearer token123", (
        f"header_filter value must be a single arg, got {args[header_idx + 1]!r}"
    )


@pytest.mark.asyncio
async def test_tailWorker_ipFilterIPv6Loopback_passedUnchanged():
    """
    ip_filter="::1" (IPv6 loopback) must appear verbatim in subprocess args.
    Catches: IPv4 normalization or colon-split that corrupts IPv6 addresses.
    """
    captured_args = []

    async def fake_exec(*args, **kwargs):
        captured_args.extend(args)
        return make_streaming_proc(lines=[])

    with patch("server.asyncio.create_subprocess_exec", side_effect=fake_exec):
        await tail_worker("my-worker", ip_filter="::1", duration=1)

    assert "::1" in captured_args, (
        "IPv6 loopback '::1' must pass through unchanged as a single arg"
    )


@pytest.mark.asyncio
async def test_devWorker_portZero_producesZeroStringInArgs():
    """
    port=0 must produce "--port" "0" in subprocess args (OS assigns the port).
    Catches: falsy-check `if port:` that omits port=0, or int-to-string conversion error.
    """
    captured_args = []

    async def fake_exec(*args, **kwargs):
        captured_args.extend(args)
        return make_streaming_proc(lines=[b"ready\n"])

    with patch("server.asyncio.create_subprocess_exec", side_effect=fake_exec):
        await dev_worker(port=0)

    args = list(captured_args)
    assert "--port" in args, "--port flag must be present when port=0"
    port_idx = args.index("--port")
    assert args[port_idx + 1] == "0", (
        f"--port value must be '0' when port=0, got {args[port_idx + 1]!r}"
    )


@pytest.mark.asyncio
async def test_devWorker_logLevelNone_passedAsString():
    """
    log_level="none" must produce "--log-level" "none" in subprocess args.
    Catches: falsy-check `if log_level:` that drops the string "none" because
    some implementations might confuse it with Python None.
    """
    captured_args = []

    async def fake_exec(*args, **kwargs):
        captured_args.extend(args)
        return make_streaming_proc(lines=[b"ready\n"])

    with patch("server.asyncio.create_subprocess_exec", side_effect=fake_exec):
        await dev_worker(log_level="none")

    args = list(captured_args)
    assert "--log-level" in args, "--log-level flag must be present when log_level='none'"
    level_idx = args.index("--log-level")
    assert args[level_idx + 1] == "none", (
        f"--log-level value must be 'none', got {args[level_idx + 1]!r}"
    )


@pytest.mark.asyncio
async def test_tailWorker_samplingRateZeroPointZero_exactFloatString():
    """
    sampling_rate=0.0 must produce "--sampling-rate" "0.0" (float formatting, not "0").
    Catches: int() cast that converts 0.0 to 0.
    """
    captured_args = []

    async def fake_exec(*args, **kwargs):
        captured_args.extend(args)
        return make_streaming_proc(lines=[])

    with patch("server.asyncio.create_subprocess_exec", side_effect=fake_exec):
        await tail_worker("my-worker", sampling_rate=0.0, duration=1)

    args = list(captured_args)
    assert "--sampling-rate" in args, "--sampling-rate flag must be present when sampling_rate=0.0"
    rate_idx = args.index("--sampling-rate")
    assert args[rate_idx + 1] == "0.0", (
        f"--sampling-rate value must be exactly '0.0' for sampling_rate=0.0, "
        f"got {args[rate_idx + 1]!r}"
    )
