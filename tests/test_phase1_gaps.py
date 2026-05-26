"""
Gap-filling tests targeting specific mutations and behavioral contracts.
Each test targets a specific bug that would cause it to fail.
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
# Mutation 1: deploy_worker doesn't pass extra_env to run_wrangler
# Bug: WRANGLER_OUTPUT_FILE_PATH never reaches subprocess environment
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_deployWorker_outputFilePath_presentInSubprocessEnv():
    """
    WRANGLER_OUTPUT_FILE_PATH must be in the env dict passed to create_subprocess_exec.
    Catches: deploy_worker calling run_wrangler without extra_env kwarg.
    """
    captured_kwargs = {}

    async def fake_exec(*args, **kwargs):
        captured_kwargs.update(kwargs)
        return make_mock_proc(stdout_bytes=b"", returncode=0)

    output_file_contents = json.dumps({"output": []})

    with patch("server.asyncio.create_subprocess_exec", side_effect=fake_exec):
        with patch("builtins.open", mock_open(read_data=output_file_contents)):
            with patch("os.unlink"):
                with patch("tempfile.NamedTemporaryFile") as mock_tmp:
                    tmp_obj = MagicMock()
                    tmp_obj.name = "/tmp/fake_output.json"
                    mock_tmp.return_value.__enter__ = MagicMock(return_value=tmp_obj)
                    mock_tmp.return_value.__exit__ = MagicMock(return_value=False)
                    await deploy_worker("worker.js")

    env = captured_kwargs.get("env", {})
    assert "WRANGLER_OUTPUT_FILE_PATH" in env, (
        "WRANGLER_OUTPUT_FILE_PATH must be passed in subprocess env"
    )
    assert env["WRANGLER_OUTPUT_FILE_PATH"] != "", (
        "WRANGLER_OUTPUT_FILE_PATH must be a non-empty path"
    )


# ---------------------------------------------------------------------------
# Mutation 2: tail_worker uses falsy check for sampling_rate
# Bug: `if sampling_rate:` drops sampling_rate=0 because 0 is falsy
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_tailWorker_samplingRateZero_flagIncludedInArgs():
    """
    sampling_rate=0 is a valid value and must appear as --sampling-rate 0 in args.
    Catches: `if sampling_rate:` guard that silently drops 0.
    """
    captured_args = []

    async def fake_exec(*args, **kwargs):
        captured_args.extend(args)
        return make_streaming_proc(lines=[])

    with patch("server.asyncio.create_subprocess_exec", side_effect=fake_exec):
        await tail_worker("my-worker", sampling_rate=0, duration=1)

    args_str = list(captured_args)
    assert "--sampling-rate" in args_str, (
        "--sampling-rate flag must be present when sampling_rate=0"
    )
    rate_index = args_str.index("--sampling-rate")
    assert args_str[rate_index + 1] == "0", (
        "--sampling-rate value must be '0' when sampling_rate=0"
    )


@pytest.mark.asyncio
async def test_tailWorker_samplingRateNone_flagOmittedFromArgs():
    """
    sampling_rate=None means the flag must NOT appear in subprocess args.
    Ensures None-check distinguishes absence from zero.
    """
    captured_args = []

    async def fake_exec(*args, **kwargs):
        captured_args.extend(args)
        return make_streaming_proc(lines=[])

    with patch("server.asyncio.create_subprocess_exec", side_effect=fake_exec):
        await tail_worker("my-worker", sampling_rate=None, duration=1)

    assert "--sampling-rate" not in captured_args, (
        "--sampling-rate flag must be absent when sampling_rate=None"
    )


# ---------------------------------------------------------------------------
# Mutation 3: rollback_worker returns stdout without .strip()
# Bug: trailing newline preserved in return value
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_rollbackWorker_confirmed_outputIsStripped():
    """
    When wrangler returns b'Rolled back to v42\n', result must be 'Rolled back to v42'
    (no trailing newline).
    Catches: missing .strip() on stdout return.
    """
    proc = make_mock_proc(stdout_bytes=b"Rolled back to v42\n", returncode=0)

    with patch("server.asyncio.create_subprocess_exec", return_value=proc):
        result = await rollback_worker(confirmed=True)

    assert result == "Rolled back to v42", (
        f"Expected stripped string 'Rolled back to v42', got {result!r}"
    )


@pytest.mark.asyncio
async def test_rollbackWorker_confirmedEmptyStdout_returnsFallbackMessage():
    """
    When wrangler returns empty stdout, result must be the fallback success message.
    Catches: fallback path not reached or wrong message.
    """
    proc = make_mock_proc(stdout_bytes=b"", returncode=0)

    with patch("server.asyncio.create_subprocess_exec", return_value=proc):
        result = await rollback_worker(confirmed=True)

    assert result == "Rollback completed successfully.", (
        f"Expected fallback message, got {result!r}"
    )


# ---------------------------------------------------------------------------
# Mutation 4: delete_worker fallback message missing worker name
# Bug: fallback doesn't interpolate worker_name into the message
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_deleteWorker_dryRunFalseEmptyStdout_fallbackContainsWorkerName():
    """
    When dry_run=False and stdout is empty, result must contain the worker name.
    Catches: hardcoded fallback that omits worker_name.
    """
    proc = make_mock_proc(stdout_bytes=b"", returncode=0)

    with patch("server.asyncio.create_subprocess_exec", return_value=proc):
        result = await delete_worker("my-test-worker", dry_run=False)

    assert "my-test-worker" in result, (
        f"Fallback delete message must include worker name 'my-test-worker', got {result!r}"
    )


@pytest.mark.asyncio
async def test_deleteWorker_dryRunFalseEmptyStdout_exactFallbackFormat():
    """
    Exact format: "Worker '{worker_name}' deleted."
    Catches: wrong quoting, missing period, or wrong word.
    """
    proc = make_mock_proc(stdout_bytes=b"", returncode=0)

    with patch("server.asyncio.create_subprocess_exec", return_value=proc):
        result = await delete_worker("alpha-worker", dry_run=False)

    assert result == "Worker 'alpha-worker' deleted.", (
        f"Expected exact fallback message, got {result!r}"
    )


@pytest.mark.asyncio
async def test_deleteWorker_dryRunFalseNonEmptyStdout_returnsStrippedStdout():
    """
    When dry_run=False and wrangler returns non-empty stdout, result is stdout.strip().
    Catches: fallback used even when stdout has content.
    """
    proc = make_mock_proc(stdout_bytes=b"Deleted worker successfully\n", returncode=0)

    with patch("server.asyncio.create_subprocess_exec", return_value=proc):
        result = await delete_worker("some-worker", dry_run=False)

    assert result == "Deleted worker successfully", (
        f"Expected stripped stdout, got {result!r}"
    )


# ---------------------------------------------------------------------------
# Mutation 5: preview_worker fallback message wrong or missing
# Bug: returns None or empty string when stdout is empty
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_previewWorker_emptyStdout_returnsFallbackMessage():
    """
    When wrangler returns empty stdout, result must be the exact fallback string.
    Catches: returning None, empty string, or wrong fallback text.
    """
    proc = make_mock_proc(stdout_bytes=b"", returncode=0)

    with patch("server.asyncio.create_subprocess_exec", return_value=proc):
        result = await preview_worker()

    assert result == "Version uploaded (not deployed to production).", (
        f"Expected fallback message, got {result!r}"
    )


@pytest.mark.asyncio
async def test_previewWorker_nonEmptyStdout_returnsStrippedStdout():
    """
    When wrangler returns non-empty stdout, result is stdout.strip().
    Catches: fallback used even when stdout has content.
    """
    proc = make_mock_proc(stdout_bytes=b"Uploaded version v5\n", returncode=0)

    with patch("server.asyncio.create_subprocess_exec", return_value=proc):
        result = await preview_worker()

    assert result == "Uploaded version v5", (
        f"Expected stripped stdout, got {result!r}"
    )


# ---------------------------------------------------------------------------
# Mutation 6: interaction bug when multiple flags set simultaneously
# Bug: setting multiple flags causes one to overwrite another in arg assembly
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_deployWorker_allOptionalFlags_allAppearInSubprocessArgs():
    """
    All optional flags must appear in subprocess args when all are supplied at once.
    Catches: flag assembly interaction bugs where one flag clobbers another.
    """
    captured_args = []

    async def fake_exec(*args, **kwargs):
        captured_args.extend(args)
        return make_mock_proc(stdout_bytes=b"", returncode=0)

    output_file_contents = json.dumps({"output": []})

    with patch("server.asyncio.create_subprocess_exec", side_effect=fake_exec):
        with patch("builtins.open", mock_open(read_data=output_file_contents)):
            with patch("os.unlink"):
                with patch("tempfile.NamedTemporaryFile") as mock_tmp:
                    tmp_obj = MagicMock()
                    tmp_obj.name = "/tmp/fake_output.json"
                    mock_tmp.return_value.__enter__ = MagicMock(return_value=tmp_obj)
                    mock_tmp.return_value.__exit__ = MagicMock(return_value=False)
                    await deploy_worker(
                        "worker.js",
                        name="my-worker",
                        env="staging",
                        config="wrangler.toml",
                        dry_run=True,
                        keep_vars=True,
                        secrets_file="secrets.env",
                        routes=["example.com/api/*"],
                        domain="api.example.com",
                    )

    args_str = list(captured_args)
    # Each flag must appear in the assembled command
    assert "--name" in args_str, "--name flag must be present"
    assert "my-worker" in args_str, "worker name value must be present"
    assert "--env" in args_str, "--env flag must be present"
    assert "staging" in args_str, "env value must be present"
    assert "--config" in args_str, "--config flag must be present"
    assert "wrangler.toml" in args_str, "config value must be present"
    assert "--dry-run" in args_str, "--dry-run flag must be present"
    assert "--keep-vars" in args_str, "--keep-vars flag must be present"
    assert "--secrets-file" in args_str or "--var" in args_str or "secrets.env" in args_str, (
        "secrets_file value or flag must be present"
    )


# ---------------------------------------------------------------------------
# Mutation 7: dev_worker "listening" keyword not detected
# Bug: only "ready" triggers exit, not "listening"
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_devWorker_listeningKeyword_triggersReturnWithOutput():
    """
    A line containing 'Listening' (capital L) must trigger exit and appear in output.
    Catches: only checking for 'ready', not 'listening' (case-insensitive).
    """
    lines = [
        b"Starting dev server...\n",
        b"Listening on port 8787\n",
    ]
    mock_proc = make_streaming_proc(lines=lines, pid=12345)

    with patch("server.asyncio.create_subprocess_exec", return_value=mock_proc):
        result = await dev_worker(port=8787)

    assert "Listening on port 8787" in result, (
        f"'Listening on port 8787' must appear in result when that line triggered exit, got: {result!r}"
    )


@pytest.mark.asyncio
async def test_devWorker_listeningKeyword_lowercaseVariant_triggersReturn():
    """
    'listening' (lowercase) must also trigger exit.
    Catches: case-sensitive check that only matches exact case.
    """
    lines = [
        b"listening on 127.0.0.1:8787\n",
    ]
    mock_proc = make_streaming_proc(lines=lines, pid=22222)

    with patch("server.asyncio.create_subprocess_exec", return_value=mock_proc):
        result = await dev_worker(port=8787)

    assert "http://localhost:8787" in result, (
        f"Result must contain URL when listening line detected, got: {result!r}"
    )


# ---------------------------------------------------------------------------
# Mutation 8: dev_worker doesn't truncate to last 5 lines
# Bug: returns all initial output instead of last 5
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_devWorker_moreThanFiveLines_truncatesToLastFive():
    """
    With 8 output lines (last contains 'ready'), result must contain at most 6 total lines
    (1 URL line + 5 output lines), and must NOT contain the first 3 output lines.
    Catches: returning all output instead of only the last 5.
    """
    lines = [
        b"line-1-should-not-appear\n",
        b"line-2-should-not-appear\n",
        b"line-3-should-not-appear\n",
        b"line-4-keep\n",
        b"line-5-keep\n",
        b"line-6-keep\n",
        b"line-7-keep\n",
        b"line-8-ready\n",
    ]
    mock_proc = make_streaming_proc(lines=lines, pid=55555)

    with patch("server.asyncio.create_subprocess_exec", return_value=mock_proc):
        result = await dev_worker(port=8787)

    result_lines = result.splitlines()

    # At most 6 lines: 1 URL header + 5 output lines
    assert len(result_lines) <= 6, (
        f"Result must have at most 6 lines (1 URL + 5 output), got {len(result_lines)}: {result!r}"
    )

    # First 3 output lines must NOT be present
    assert "line-1-should-not-appear" not in result, (
        "line-1 must be truncated from output"
    )
    assert "line-2-should-not-appear" not in result, (
        "line-2 must be truncated from output"
    )
    assert "line-3-should-not-appear" not in result, (
        "line-3 must be truncated from output"
    )

    # The last line must be present (it triggered the stop)
    assert "line-8-ready" in result, (
        "line-8 (the 'ready' trigger line) must appear in result"
    )


@pytest.mark.asyncio
async def test_devWorker_exactlyFiveLines_allIncluded():
    """
    With exactly 5 output lines (last contains 'ready'), all 5 must appear.
    Catches: off-by-one that drops line 5 when there are exactly 5.
    """
    lines = [
        b"line-a\n",
        b"line-b\n",
        b"line-c\n",
        b"line-d\n",
        b"line-e-ready\n",
    ]
    mock_proc = make_streaming_proc(lines=lines, pid=44444)

    with patch("server.asyncio.create_subprocess_exec", return_value=mock_proc):
        result = await dev_worker(port=8787)

    for label in ["line-a", "line-b", "line-c", "line-d", "line-e-ready"]:
        assert label in result, (
            f"'{label}' must appear in result when only 5 lines exist, got: {result!r}"
        )
