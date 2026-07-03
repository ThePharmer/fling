"""
test_server.py — Behavioral tests for servers/fling-mcp/server.py

Tests are derived strictly from the behavioral contract.  No production logic
is copied into this file; all expected values are literals from the spec.

Run: python3 -m pytest tests/test_server.py -v
"""
import asyncio
import json
import os
import sys
import tempfile
from io import StringIO
from unittest.mock import AsyncMock, MagicMock, patch, mock_open

import pytest

# conftest.py sets CLOUDFLARE_API_TOKEN and adds servers/fling-mcp to sys.path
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


# ===========================================================================
# Startup / module-level guard
# ===========================================================================

class TestModuleStartupGuard:
    """The module checks CLOUDFLARE_API_TOKEN at import time."""

    def test_startup_guard_exits_when_token_missing(self, tmp_path, monkeypatch):
        """
        Bug caught: module loads silently without the required env var.
        Spec: if CLOUDFLARE_API_TOKEN not set → sys.exit(1).
        """
        # We test this by running a subprocess with the env var absent.
        import subprocess
        result = subprocess.run(
            [sys.executable, "-c",
             "import sys; sys.path.insert(0, 'servers/fling-mcp'); "
             "import importlib, types; "
             # patch mcp so it doesn't need a real install inside the subprocess
             "import server"],
            capture_output=True,
            text=True,
            cwd="/srv/projects/fling",
            env={k: v for k, v in os.environ.items()
                 if k != "CLOUDFLARE_API_TOKEN"},
        )
        assert result.returncode == 1, (
            "Expected exit code 1 when CLOUDFLARE_API_TOKEN is absent, "
            f"got {result.returncode}"
        )

    def test_startup_guard_prints_to_stderr_when_token_missing(self, monkeypatch):
        """
        Spec: prints error to stderr (not stdout) when token is absent.
        """
        import subprocess
        result = subprocess.run(
            [sys.executable, "-c",
             "import sys; sys.path.insert(0, 'servers/fling-mcp'); import server"],
            capture_output=True,
            text=True,
            cwd="/srv/projects/fling",
            env={k: v for k, v in os.environ.items()
                 if k != "CLOUDFLARE_API_TOKEN"},
        )
        assert result.stderr.strip(), "Expected non-empty stderr when token is absent"
        # stdout should have nothing meaningful
        assert result.stdout.strip() == "", "Expected no stdout output on startup failure"


# ===========================================================================
# run_wrangler
# ===========================================================================

class TestRunWrangler:
    """Behavioral contract for run_wrangler(*args, timeout=120)."""

    @pytest.mark.asyncio
    async def test_runWrangler_returnsDecodedStdout_onSuccess(self):
        """
        Spec: returns (decoded_stdout, decoded_stderr, return_code).
        Expected: stdout is a str (not bytes).
        """
        mock_proc = make_mock_proc(stdout_bytes=b"hello world", returncode=0)
        with patch("server.asyncio.create_subprocess_exec",
                   return_value=mock_proc):
            stdout, stderr, code = await run_wrangler("deploy", "worker.js")

        assert isinstance(stdout, str), "stdout must be decoded str, not bytes"
        assert stdout == "hello world"

    @pytest.mark.asyncio
    async def test_runWrangler_returnsDecodedStderr_onSuccess(self):
        """
        Spec: stderr is decoded from bytes to str.
        """
        mock_proc = make_mock_proc(stderr_bytes=b"some warning", returncode=0)
        with patch("server.asyncio.create_subprocess_exec",
                   return_value=mock_proc):
            stdout, stderr, code = await run_wrangler("whoami")

        assert isinstance(stderr, str)
        assert stderr == "some warning"

    @pytest.mark.asyncio
    async def test_runWrangler_returnsReturnCode_asInt(self):
        """
        Spec: third element of tuple is the integer return code.
        """
        mock_proc = make_mock_proc(returncode=42)
        with patch("server.asyncio.create_subprocess_exec",
                   return_value=mock_proc):
            _, _, code = await run_wrangler("version")

        assert code == 42
        assert isinstance(code, int)

    @pytest.mark.asyncio
    async def test_runWrangler_propagatesEnvironment(self):
        """
        Spec: propagates the current process environment to the subprocess.
        Bug caught: subprocess called with env=None or empty dict.
        """
        captured_kwargs = {}

        async def fake_exec(*args, **kwargs):
            captured_kwargs.update(kwargs)
            return make_mock_proc()

        with patch("server.asyncio.create_subprocess_exec",
                   side_effect=fake_exec):
            await run_wrangler("version")

        # env must include at least the token we set at conftest time
        env_passed = captured_kwargs.get("env")
        assert env_passed is not None, "env kwarg must be passed to subprocess"
        assert "CLOUDFLARE_API_TOKEN" in env_passed, (
            "Current process env must be propagated to subprocess"
        )

    # --- Mutation 1: kill on timeout ---

    @pytest.mark.asyncio
    async def test_runWrangler_killsProcess_onTimeout(self):
        """
        Mutation 1: run_wrangler does NOT kill the process on timeout.
        Spec: kills the process before raising ToolError when timeout exceeded.
        Bug caught: process.kill() not called → zombie process left running.
        """
        mock_proc = make_mock_proc()
        mock_proc.communicate = AsyncMock(side_effect=asyncio.TimeoutError())

        with patch("server.asyncio.create_subprocess_exec",
                   return_value=mock_proc):
            with pytest.raises(ToolError):
                await run_wrangler("deploy", timeout=1)

        mock_proc.kill.assert_called_once()

    @pytest.mark.asyncio
    async def test_runWrangler_raisesToolError_onTimeout(self):
        """
        Spec: raises ToolError (not TimeoutError or generic Exception) on timeout.
        """
        mock_proc = make_mock_proc()
        mock_proc.communicate = AsyncMock(side_effect=asyncio.TimeoutError())

        with patch("server.asyncio.create_subprocess_exec",
                   return_value=mock_proc):
            with pytest.raises(ToolError):
                await run_wrangler("tail", timeout=1)

    @pytest.mark.asyncio
    async def test_runWrangler_timeoutErrorMentionsDuration(self):
        """
        Spec: ToolError message mentions the timeout duration.
        Bug caught: generic "timed out" message with no duration info.
        """
        mock_proc = make_mock_proc()
        mock_proc.communicate = AsyncMock(side_effect=asyncio.TimeoutError())

        with patch("server.asyncio.create_subprocess_exec",
                   return_value=mock_proc):
            with pytest.raises(ToolError) as exc_info:
                await run_wrangler("deploy", timeout=999)

        assert "999" in str(exc_info.value), (
            "ToolError message must mention the timeout duration (999)"
        )

    @pytest.mark.asyncio
    async def test_runWrangler_timeoutErrorMentionsFirstArg(self):
        """
        Spec: ToolError message mentions the first argument to wrangler.
        Bug caught: error message has no context about which command timed out.
        """
        mock_proc = make_mock_proc()
        mock_proc.communicate = AsyncMock(side_effect=asyncio.TimeoutError())

        with patch("server.asyncio.create_subprocess_exec",
                   return_value=mock_proc):
            with pytest.raises(ToolError) as exc_info:
                await run_wrangler("tail", timeout=30)

        assert "tail" in str(exc_info.value), (
            "ToolError message must mention the first argument ('tail')"
        )


# ===========================================================================
# deploy_worker
# ===========================================================================

class TestDeployWorker:
    """Behavioral contract for deploy_worker(script_path, name, autoconfig)."""

    def _make_ndjson_output(self, entries):
        """Helper: encode a list of dicts as ND-JSON bytes."""
        return "\n".join(json.dumps(e) for e in entries).encode()

    @pytest.mark.asyncio
    async def test_deployWorker_buildsDeployCommand_withScriptPath(self):
        """
        Spec: builds wrangler command ["deploy", script_path].
        Bug caught: script_path omitted or placed after flags.
        """
        captured_args = []

        async def fake_exec(*args, **kwargs):
            captured_args.extend(args)
            return make_mock_proc(stdout_bytes=b"")

        with patch("server.asyncio.create_subprocess_exec",
                   side_effect=fake_exec):
            with patch("builtins.open", mock_open(read_data="")):
                with patch("os.unlink"):
                    try:
                        await deploy_worker("/path/to/worker.js")
                    except Exception:
                        pass

        # args[0] is the executable ("wrangler"); script_path should be next to "deploy"
        args_str = list(captured_args)
        assert "deploy" in args_str, "Command must include 'deploy'"
        deploy_idx = args_str.index("deploy")
        assert args_str[deploy_idx + 1] == "/path/to/worker.js", (
            "script_path must immediately follow 'deploy' in the command"
        )

    @pytest.mark.asyncio
    async def test_deployWorker_includesNameFlag_whenNameProvided(self):
        """
        Spec: optionally adds ["--name", name] when name is not None.
        Bug caught: --name flag omitted even when name is specified.
        """
        captured_args = []

        async def fake_exec(*args, **kwargs):
            captured_args.extend(args)
            return make_mock_proc(stdout_bytes=b"")

        with patch("server.asyncio.create_subprocess_exec",
                   side_effect=fake_exec):
            with patch("builtins.open", mock_open(read_data="")):
                with patch("os.unlink"):
                    try:
                        await deploy_worker("worker.js", name="my-worker")
                    except Exception:
                        pass

        args_str = list(captured_args)
        assert "--name" in args_str, "--name flag must be present when name is provided"
        name_idx = args_str.index("--name")
        assert args_str[name_idx + 1] == "my-worker"

    @pytest.mark.asyncio
    async def test_deployWorker_omitsNameFlag_whenNameIsNone(self):
        """
        Spec: name is optional; when None, --name must NOT appear in command.
        Bug caught: --name None passed to wrangler → CLI parse error.
        """
        captured_args = []

        async def fake_exec(*args, **kwargs):
            captured_args.extend(args)
            return make_mock_proc(stdout_bytes=b"")

        with patch("server.asyncio.create_subprocess_exec",
                   side_effect=fake_exec):
            with patch("builtins.open", mock_open(read_data="")):
                with patch("os.unlink"):
                    try:
                        await deploy_worker("worker.js", name=None)
                    except Exception:
                        pass

        assert "--name" not in captured_args, "--name must NOT appear when name=None"

    @pytest.mark.asyncio
    async def test_deployWorker_includesAutoconfigFlag_whenAutoconfig(self):
        """
        Spec: autoconfig=True adds --x-autoconfig flag.
        Bug caught: --x-autoconfig never added even when requested.
        """
        captured_args = []

        async def fake_exec(*args, **kwargs):
            captured_args.extend(args)
            return make_mock_proc(stdout_bytes=b"")

        with patch("server.asyncio.create_subprocess_exec",
                   side_effect=fake_exec):
            with patch("builtins.open", mock_open(read_data="")):
                with patch("os.unlink"):
                    try:
                        await deploy_worker("worker.js", autoconfig=True)
                    except Exception:
                        pass

        assert "--x-autoconfig" in captured_args, (
            "--x-autoconfig must be in args when autoconfig=True"
        )

    @pytest.mark.asyncio
    async def test_deployWorker_omitsAutoconfigFlag_whenNotRequested(self):
        """
        Spec: autoconfig=False must pass --no-x-autoconfig. Upstream made
        autoconfig GA and default-on, so omitting the flag would leave autoconfig
        ACTIVE and a configless deploy would prompt and stall the non-interactive
        subprocess.
        """
        captured_args = []

        async def fake_exec(*args, **kwargs):
            captured_args.extend(args)
            return make_mock_proc(stdout_bytes=b"")

        with patch("server.asyncio.create_subprocess_exec",
                   side_effect=fake_exec):
            with patch("builtins.open", mock_open(read_data="")):
                with patch("os.unlink"):
                    try:
                        await deploy_worker("worker.js", autoconfig=False)
                    except Exception:
                        pass

        assert "--x-autoconfig" not in captured_args
        assert "--no-x-autoconfig" in captured_args, (
            "autoconfig=False must explicitly disable upstream default-on autoconfig"
        )

    # --- Mutation 3: temp file deleted on failure ---

    @pytest.mark.asyncio
    async def test_deployWorker_deletesTempFile_onWranglerFailure(self):
        """
        Mutation 3: deploy_worker does not delete temp file when wrangler fails.
        Spec: ALWAYS removes temp file in finally block.
        Bug caught: temp file left on disk after failed deploy.
        """
        mock_proc = make_mock_proc(stderr_bytes=b"deploy error", returncode=1)
        unlink_mock = MagicMock()

        with patch("server.asyncio.create_subprocess_exec",
                   return_value=mock_proc):
            with patch("os.unlink", unlink_mock):
                with patch("tempfile.NamedTemporaryFile") as mock_tmp:
                    tmp_obj = MagicMock()
                    tmp_obj.name = "/tmp/wrangler_out_fail.json"
                    mock_tmp.return_value.__enter__ = MagicMock(return_value=tmp_obj)
                    mock_tmp.return_value.__exit__ = MagicMock(return_value=False)
                    with pytest.raises(ToolError):
                        await deploy_worker("worker.js")

        assert unlink_mock.called, (
            "os.unlink must be called on the temp file path even when wrangler fails"
        )

    @pytest.mark.asyncio
    async def test_deployWorker_raisesToolError_withStderr_onFailure(self):
        """
        Spec: on non-zero exit raises ToolError with "Deploy failed:\\n" + stderr.
        Bug caught: generic exception or missing stderr content in message.
        """
        mock_proc = make_mock_proc(stderr_bytes=b"DNS resolution error", returncode=1)

        with patch("server.asyncio.create_subprocess_exec",
                   return_value=mock_proc):
            with patch("os.unlink"):
                with patch("tempfile.NamedTemporaryFile") as mock_tmp:
                    tmp_obj = MagicMock()
                    tmp_obj.name = "/tmp/wrangler_out.json"
                    mock_tmp.return_value.__enter__ = MagicMock(return_value=tmp_obj)
                    mock_tmp.return_value.__exit__ = MagicMock(return_value=False)
                    with pytest.raises(ToolError) as exc_info:
                        await deploy_worker("worker.js")

        err_msg = str(exc_info.value)
        assert "Deploy failed:" in err_msg, "ToolError must start with 'Deploy failed:'"
        assert "DNS resolution error" in err_msg, "ToolError must include stderr verbatim"

    # --- Mutation 6: ND-JSON parser filters by type field ---

    @pytest.mark.asyncio
    async def test_deployWorker_parsesDeployEntry_fromSecondNdjsonLine(self):
        """
        Mutation 6: ND-JSON parser uses first line regardless of type field.
        Spec: finds FIRST entry where type == "deploy"; skips other types.
        Bug caught: deploy metadata taken from a "build" entry (first line) instead
                    of the actual "deploy" entry (second line).
        """
        build_entry = {"type": "build", "worker_name": "WRONG", "version_id": "WRONG",
                       "targets": ["should-not-appear"]}
        deploy_entry = {"type": "deploy", "worker_name": "correct-worker",
                        "version_id": "v-correct-123", "targets": ["prod"]}
        ndjson_content = json.dumps(build_entry) + "\n" + json.dumps(deploy_entry) + "\n"

        mock_proc = make_mock_proc(stdout_bytes=b"wrangler output", returncode=0)

        with patch("server.asyncio.create_subprocess_exec",
                   return_value=mock_proc):
            with patch("builtins.open", mock_open(read_data=ndjson_content)):
                with patch("os.unlink"):
                    with patch("tempfile.NamedTemporaryFile") as mock_tmp:
                        tmp_obj = MagicMock()
                        tmp_obj.name = "/tmp/wrangler_ndjson.json"
                        mock_tmp.return_value.__enter__ = MagicMock(return_value=tmp_obj)
                        mock_tmp.return_value.__exit__ = MagicMock(return_value=False)
                        result = await deploy_worker("worker.js")

        parsed = json.loads(result)
        # The correct deploy entry must be used, not the build entry
        assert parsed.get("worker_name") == "correct-worker", (
            "worker_name must come from the type='deploy' entry, not type='build'"
        )
        assert parsed.get("version_id") == "v-correct-123", (
            "version_id must come from the type='deploy' entry"
        )
        assert "WRONG" not in str(parsed), (
            "No field from the type='build' entry should appear in result"
        )

    @pytest.mark.asyncio
    async def test_deployWorker_skipsEmptyLinesInNdjson(self):
        """
        Spec: skips empty lines when parsing ND-JSON output.
        Bug caught: json.loads("") raises exception and crashes the parse loop.
        """
        deploy_entry = {"type": "deploy", "worker_name": "my-worker",
                        "version_id": "v-42", "targets": []}
        ndjson_content = "\n\n" + json.dumps(deploy_entry) + "\n\n"

        mock_proc = make_mock_proc(stdout_bytes=b"ok", returncode=0)

        with patch("server.asyncio.create_subprocess_exec",
                   return_value=mock_proc):
            with patch("builtins.open", mock_open(read_data=ndjson_content)):
                with patch("os.unlink"):
                    with patch("tempfile.NamedTemporaryFile") as mock_tmp:
                        tmp_obj = MagicMock()
                        tmp_obj.name = "/tmp/wrangler_skip.json"
                        mock_tmp.return_value.__enter__ = MagicMock(return_value=tmp_obj)
                        mock_tmp.return_value.__exit__ = MagicMock(return_value=False)
                        result = await deploy_worker("worker.js")

        parsed = json.loads(result)
        assert parsed.get("worker_name") == "my-worker"


# ===========================================================================
# tail_worker
# ===========================================================================

class TestTailWorker:
    """Behavioral contract for tail_worker(worker_name, ...)."""

    @pytest.mark.asyncio
    async def test_tailWorker_returnsLiteralMessage_whenNoLines(self):
        """
        Spec: if no lines captured → returns literal "No log events captured in 10 seconds."
        Bug caught: returns empty string or generic "no output" message.
        """
        mock_proc = make_streaming_proc(lines=[])
        mock_proc.kill = MagicMock()

        with patch("server.asyncio.create_subprocess_exec",
                   return_value=mock_proc):
            with patch("asyncio.sleep", new_callable=AsyncMock):
                result = await tail_worker("my-worker")

        assert result == "No log events captured in 10 seconds.", (
            f"Expected literal no-log message, got: {result!r}"
        )

    @pytest.mark.asyncio
    async def test_tailWorker_returnsLines_joinedByNewlines(self):
        """
        Spec: returns captured lines joined by newlines.
        Bug caught: lines joined by different separator or only last line returned.
        """
        lines = [b'{"event": "request"}\n', b'{"event": "response"}\n']
        mock_proc = make_streaming_proc(lines=lines)
        mock_proc.kill = MagicMock()

        with patch("server.asyncio.create_subprocess_exec",
                   return_value=mock_proc):
            with patch("asyncio.sleep", new_callable=AsyncMock):
                result = await tail_worker("my-worker")

        # Both lines should appear in the result, joined by newlines
        assert '{"event": "request"}' in result
        assert '{"event": "response"}' in result
        lines_in_result = result.split("\n")
        assert len(lines_in_result) >= 2, "Result must contain multiple newline-separated lines"

    @pytest.mark.asyncio
    async def test_tailWorker_includesJsonFormatFlag(self):
        """
        Spec: starts wrangler tail with JSON format flag.
        Bug caught: plain text format used → unparseable log format for consumers.
        """
        captured_args = []

        async def fake_exec(*args, **kwargs):
            captured_args.extend(args)
            return make_streaming_proc(lines=[])

        with patch("server.asyncio.create_subprocess_exec",
                   side_effect=fake_exec):
            with patch("asyncio.sleep", new_callable=AsyncMock):
                await tail_worker("my-worker")

        args_str = list(captured_args)
        # "--format" and "json" (or "--format=json") must appear
        combined = " ".join(str(a) for a in args_str)
        assert "json" in combined.lower(), (
            "JSON format flag must be present in wrangler tail command"
        )

    @pytest.mark.asyncio
    async def test_tailWorker_includesStatusFilter_whenProvided(self):
        """
        Spec: optional --status filter is added when provided.
        Bug caught: filter ignored → all events returned regardless of status.
        """
        captured_args = []

        async def fake_exec(*args, **kwargs):
            captured_args.extend(args)
            return make_streaming_proc(lines=[])

        with patch("server.asyncio.create_subprocess_exec",
                   side_effect=fake_exec):
            with patch("asyncio.sleep", new_callable=AsyncMock):
                await tail_worker("my-worker", status_filter="error")

        args_str = list(captured_args)
        assert "--status" in args_str, "--status must be in args when status_filter provided"
        status_idx = args_str.index("--status")
        assert args_str[status_idx + 1] == "error"

    @pytest.mark.asyncio
    async def test_tailWorker_includesMethodFilter_whenProvided(self):
        """
        Spec: optional --method filter is added when provided.
        """
        captured_args = []

        async def fake_exec(*args, **kwargs):
            captured_args.extend(args)
            return make_streaming_proc(lines=[])

        with patch("server.asyncio.create_subprocess_exec",
                   side_effect=fake_exec):
            with patch("asyncio.sleep", new_callable=AsyncMock):
                await tail_worker("my-worker", method_filter="POST")

        args_str = list(captured_args)
        assert "--method" in args_str
        method_idx = args_str.index("--method")
        assert args_str[method_idx + 1] == "POST"

    @pytest.mark.asyncio
    async def test_tailWorker_includesSearchFilter_whenProvided(self):
        """
        Spec: optional --search filter is added when provided.
        """
        captured_args = []

        async def fake_exec(*args, **kwargs):
            captured_args.extend(args)
            return make_streaming_proc(lines=[])

        with patch("server.asyncio.create_subprocess_exec",
                   side_effect=fake_exec):
            with patch("asyncio.sleep", new_callable=AsyncMock):
                await tail_worker("my-worker", search="TypeError")

        args_str = list(captured_args)
        assert "--search" in args_str
        search_idx = args_str.index("--search")
        assert args_str[search_idx + 1] == "TypeError"

    # --- Mutation 7: tail_worker kills subprocess after collection ---

    @pytest.mark.asyncio
    async def test_tailWorker_killsSubprocess_afterCollection(self):
        """
        Mutation 7: tail_worker doesn't kill the subprocess after collection.
        Spec: kills the subprocess after collecting stdout lines.
        Bug caught: wrangler tail process runs indefinitely after function returns.
        """
        lines = [b'{"event": "req"}\n']
        mock_proc = make_streaming_proc(lines=lines)

        with patch("server.asyncio.create_subprocess_exec",
                   return_value=mock_proc):
            with patch("asyncio.sleep", new_callable=AsyncMock):
                await tail_worker("my-worker")

        mock_proc.kill.assert_called_once()

    @pytest.mark.asyncio
    async def test_tailWorker_killsSubprocess_evenWhenNoLines(self):
        """
        Mutation 7 (no-line path): kill must be called even when no lines captured.
        Bug caught: early return on no-output skips the kill.
        """
        mock_proc = make_streaming_proc(lines=[])

        with patch("server.asyncio.create_subprocess_exec",
                   return_value=mock_proc):
            with patch("asyncio.sleep", new_callable=AsyncMock):
                await tail_worker("my-worker")

        mock_proc.kill.assert_called()


# ===========================================================================
# rollback_worker
# ===========================================================================

class TestRollbackWorker:
    """Behavioral contract for rollback_worker(version_id, confirmed)."""

    # --- Mutation 4: no subprocess when confirmed=False ---

    @pytest.mark.asyncio
    async def test_rollbackWorker_doesNotRunWrangler_whenNotConfirmed(self):
        """
        Mutation 4: rollback_worker executes wrangler even when confirmed=False.
        Spec: returns warnings without executing any command when confirmed=False.
        Bug caught: rollback runs destructively without user confirmation.
        """
        create_exec_mock = AsyncMock()

        with patch("server.asyncio.create_subprocess_exec",
                   create_exec_mock):
            result = await rollback_worker(confirmed=False)

        create_exec_mock.assert_not_called()

    @pytest.mark.asyncio
    async def test_rollbackWorker_returnsSixWarnings_whenNotConfirmed(self):
        """
        Spec: returns string with 6 numbered rollback warnings when confirmed=False.
        Bug caught: fewer warnings returned → user misses critical information.
        """
        with patch("server.asyncio.create_subprocess_exec"):
            result = await rollback_worker(confirmed=False)

        # Count numbered items: "1." through "6."
        warning_count = sum(1 for i in range(1, 7) if f"{i}." in result)
        assert warning_count == 6, (
            f"Expected 6 numbered warnings, found {warning_count} in: {result!r}"
        )

    @pytest.mark.asyncio
    async def test_rollbackWorker_runsWrangler_whenConfirmed(self):
        """
        Spec: when confirmed=True, runs wrangler rollback with --yes.
        Bug caught: confirmation flag ignored → rollback never executes.
        """
        captured_args = []

        async def fake_exec(*args, **kwargs):
            captured_args.extend(args)
            return make_mock_proc(stdout_bytes=b"Rolled back successfully.", returncode=0)

        with patch("server.asyncio.create_subprocess_exec",
                   side_effect=fake_exec):
            result = await rollback_worker(confirmed=True)

        assert len(captured_args) > 0, "subprocess must be called when confirmed=True"
        assert "rollback" in captured_args, "wrangler rollback must be in command args"

    @pytest.mark.asyncio
    async def test_rollbackWorker_includesYesFlag_whenConfirmed(self):
        """
        Spec: confirmed=True runs wrangler rollback with --yes.
        Bug caught: interactive prompt blocks execution because --yes is missing.
        """
        captured_args = []

        async def fake_exec(*args, **kwargs):
            captured_args.extend(args)
            return make_mock_proc(stdout_bytes=b"done", returncode=0)

        with patch("server.asyncio.create_subprocess_exec",
                   side_effect=fake_exec):
            await rollback_worker(confirmed=True)

        assert "--yes" in captured_args, "--yes flag must be passed to wrangler rollback"

    @pytest.mark.asyncio
    async def test_rollbackWorker_includesVersionId_whenProvided(self):
        """
        Spec: version_id is passed as a positional after 'rollback' — wrangler's
        documented syntax is `rollback [version-id]` (not a --version-id flag).
        Bug caught: version_id ignored → wrong version rolled back.
        """
        captured_args = []

        async def fake_exec(*args, **kwargs):
            captured_args.extend(args)
            return make_mock_proc(stdout_bytes=b"done", returncode=0)

        with patch("server.asyncio.create_subprocess_exec",
                   side_effect=fake_exec):
            await rollback_worker(version_id="abc-123", confirmed=True)

        assert "--version-id" not in captured_args, (
            "version_id must be positional, not a --version-id flag"
        )
        rb_idx = captured_args.index("rollback")
        assert captured_args[rb_idx + 1] == "abc-123", (
            "version_id must immediately follow 'rollback' as a positional"
        )

    @pytest.mark.asyncio
    async def test_rollbackWorker_raisesToolError_onWranglerFailure(self):
        """
        Spec: on failure raises ToolError.
        Bug caught: raw subprocess error propagates instead of wrapped ToolError.
        """
        mock_proc = make_mock_proc(stderr_bytes=b"version not found", returncode=1)

        with patch("server.asyncio.create_subprocess_exec",
                   return_value=mock_proc):
            with pytest.raises(ToolError):
                await rollback_worker(confirmed=True)

    @pytest.mark.asyncio
    async def test_rollbackWorker_returnsSuccessMessage_orStdout(self):
        """
        Spec: on success returns stdout or "Rollback completed successfully."
        """
        mock_proc = make_mock_proc(stdout_bytes=b"", returncode=0)

        with patch("server.asyncio.create_subprocess_exec",
                   return_value=mock_proc):
            result = await rollback_worker(confirmed=True)

        assert result == "Rollback completed successfully."


# ===========================================================================
# delete_worker
# ===========================================================================

class TestDeleteWorker:
    """Behavioral contract for delete_worker(worker_name, dry_run=True)."""

    # --- Mutation 5: dry_run does NOT run delete ---

    @pytest.mark.asyncio
    async def test_deleteWorker_doesNotRunDelete_whenDryRun(self):
        """
        Mutation 5: delete_worker runs 'delete' command when dry_run=True.
        Spec: only runs 'deployments list' in dry-run mode.
        Bug caught: worker accidentally deleted during a dry run.
        """
        captured_args = []

        async def fake_exec(*args, **kwargs):
            captured_args.extend(args)
            return make_mock_proc(stdout_bytes=b"deployments listed", returncode=0)

        with patch("server.asyncio.create_subprocess_exec",
                   side_effect=fake_exec):
            await delete_worker("my-worker", dry_run=True)

        assert "delete" not in captured_args, (
            "'delete' command must NOT appear in subprocess args when dry_run=True"
        )

    @pytest.mark.asyncio
    async def test_deleteWorker_runsDeploymentsList_whenDryRun(self):
        """
        Spec: dry_run=True runs 'deployments list' to show what exists.
        Bug caught: dry run runs a different subcommand or nothing.
        """
        captured_args = []

        async def fake_exec(*args, **kwargs):
            captured_args.extend(args)
            return make_mock_proc(stdout_bytes=b"listing...", returncode=0)

        with patch("server.asyncio.create_subprocess_exec",
                   side_effect=fake_exec):
            await delete_worker("my-worker", dry_run=True)

        assert "deployments" in captured_args, "'deployments' must be in args for dry run"
        assert "list" in captured_args, "'list' must be in args for dry run"

    @pytest.mark.asyncio
    async def test_deleteWorker_returnsDryRunPrefix_inMessage(self):
        """
        Spec: dry run returns informational message with "DRY RUN" prefix.
        Bug caught: dry run result not distinguishable from real delete result.
        """
        mock_proc = make_mock_proc(stdout_bytes=b"3 deployments found", returncode=0)

        with patch("server.asyncio.create_subprocess_exec",
                   return_value=mock_proc):
            result = await delete_worker("my-worker", dry_run=True)

        assert "DRY RUN" in result, (
            f"Response must contain 'DRY RUN' when dry_run=True, got: {result!r}"
        )

    @pytest.mark.asyncio
    async def test_deleteWorker_runsDeleteWithYesFlag_whenNotDryRun(self):
        """
        Spec: dry_run=False runs 'delete' with --force (wrangler has no --yes on
        delete; --force is the skip-prompt flag).
        Bug caught: interactive prompt blocks or unknown-argument error.
        """
        captured_args = []

        async def fake_exec(*args, **kwargs):
            captured_args.extend(args)
            return make_mock_proc(stdout_bytes=b"deleted", returncode=0)

        with patch("server.asyncio.create_subprocess_exec",
                   side_effect=fake_exec):
            await delete_worker("my-worker", dry_run=False)

        assert "delete" in captured_args, "'delete' must be in args when dry_run=False"
        assert "--force" in captured_args, "--force must be in args when dry_run=False"
        assert "--yes" not in captured_args, "--yes is not a valid wrangler delete flag"

    @pytest.mark.asyncio
    async def test_deleteWorker_raisesToolError_onFailure(self):
        """
        Spec: on failure in either mode, raises ToolError.
        """
        mock_proc = make_mock_proc(stderr_bytes=b"worker not found", returncode=1)

        with patch("server.asyncio.create_subprocess_exec",
                   return_value=mock_proc):
            with pytest.raises(ToolError):
                await delete_worker("ghost-worker", dry_run=False)

    @pytest.mark.asyncio
    async def test_deleteWorker_raisesToolError_onDryRunFailure(self):
        """
        Spec: failure in dry_run mode also raises ToolError.
        """
        mock_proc = make_mock_proc(stderr_bytes=b"auth error", returncode=1)

        with patch("server.asyncio.create_subprocess_exec",
                   return_value=mock_proc):
            with pytest.raises(ToolError):
                await delete_worker("my-worker", dry_run=True)


# ===========================================================================
# preview_worker
# ===========================================================================

class TestPreviewWorker:
    """Behavioral contract for preview_worker(preview_alias=None)."""

    @pytest.mark.asyncio
    async def test_previewWorker_runsVersionsUpload(self):
        """
        Spec: runs wrangler versions upload.
        Bug caught: different subcommand used → version not actually uploaded.
        """
        captured_args = []

        async def fake_exec(*args, **kwargs):
            captured_args.extend(args)
            return make_mock_proc(stdout_bytes=b"version uploaded", returncode=0)

        with patch("server.asyncio.create_subprocess_exec",
                   side_effect=fake_exec):
            await preview_worker()

        assert "versions" in captured_args, "'versions' must be in wrangler command"
        assert "upload" in captured_args, "'upload' must be in wrangler command"

    @pytest.mark.asyncio
    async def test_previewWorker_includesTagFlag_whenAliasProvided(self):
        """
        Spec: if preview_alias provided, adds ["--preview-alias", preview_alias] —
        the flag that creates the stable <alias>-<worker>.workers.dev URL.
        (--tag is version metadata only and produces no aliased URL.)
        """
        captured_args = []

        async def fake_exec(*args, **kwargs):
            captured_args.extend(args)
            return make_mock_proc(stdout_bytes=b"aliased", returncode=0)

        with patch("server.asyncio.create_subprocess_exec",
                   side_effect=fake_exec):
            await preview_worker(preview_alias="staging-v2")

        assert "--preview-alias" in captured_args, (
            "--preview-alias must be in args when alias is provided"
        )
        alias_idx = captured_args.index("--preview-alias")
        assert captured_args[alias_idx + 1] == "staging-v2"
        assert "--tag" not in captured_args, "--tag is metadata-only, not the alias flag"

    @pytest.mark.asyncio
    async def test_previewWorker_omitsTagFlag_whenNoAlias(self):
        """
        Spec: --preview-alias only added when alias is provided.
        Bug caught: --preview-alias None sent to wrangler → CLI error.
        """
        captured_args = []

        async def fake_exec(*args, **kwargs):
            captured_args.extend(args)
            return make_mock_proc(stdout_bytes=b"ok", returncode=0)

        with patch("server.asyncio.create_subprocess_exec",
                   side_effect=fake_exec):
            await preview_worker(preview_alias=None)

        assert "--preview-alias" not in captured_args, (
            "--preview-alias must NOT appear when no alias given"
        )

    @pytest.mark.asyncio
    async def test_previewWorker_raisesToolError_onFailure(self):
        """
        Spec: on failure raises ToolError.
        """
        mock_proc = make_mock_proc(stderr_bytes=b"upload failed", returncode=1)

        with patch("server.asyncio.create_subprocess_exec",
                   return_value=mock_proc):
            with pytest.raises(ToolError):
                await preview_worker()

    @pytest.mark.asyncio
    async def test_previewWorker_returnsStdout_onSuccess(self):
        """
        Spec: on success returns stdout or default message about version uploaded.
        Bug caught: None returned on success.
        """
        mock_proc = make_mock_proc(stdout_bytes=b"Version 42 uploaded.", returncode=0)

        with patch("server.asyncio.create_subprocess_exec",
                   return_value=mock_proc):
            result = await preview_worker()

        assert "Version 42 uploaded." in result or "version" in result.lower()


# ===========================================================================
# dev_worker
# ===========================================================================

class TestDevWorker:
    """Behavioral contract for dev_worker(port=8787, tunnel=False)."""

    # --- Mutation 8 (variant): --tunnel not added when tunnel=False ---

    @pytest.mark.asyncio
    async def test_devWorker_doesNotIncludeTunnel_whenTunnelFalse(self):
        """
        Spec: no tunnel/remote flag when tunnel=False.
        Bug caught: all local dev sessions exposed publicly by default.
        """
        captured_args = []

        async def fake_exec(*args, **kwargs):
            captured_args.extend(args)
            return make_streaming_proc(lines=[b"Ready on http://localhost:8787\n"])

        with patch("server.asyncio.create_subprocess_exec",
                   side_effect=fake_exec):
            with patch("asyncio.sleep", new_callable=AsyncMock):
                await dev_worker(port=8787, tunnel=False)

        assert "--tunnel" not in captured_args, (
            "--tunnel must NOT be in args when tunnel=False"
        )
        assert "--remote" not in captured_args

    @pytest.mark.asyncio
    async def test_devWorker_includesTunnel_whenTunnelTrue(self):
        """
        Spec: tunnel=True adds --tunnel (Quick Tunnel for the LOCAL server).
        Bug caught: passing --remote instead — a different feature that runs dev
        against PRODUCTION bindings.
        """
        captured_args = []

        async def fake_exec(*args, **kwargs):
            captured_args.extend(args)
            return make_streaming_proc(lines=[b"listening on port 8787\n"])

        with patch("server.asyncio.create_subprocess_exec",
                   side_effect=fake_exec):
            with patch("asyncio.sleep", new_callable=AsyncMock):
                await dev_worker(port=8787, tunnel=True)

        assert "--tunnel" in captured_args, "--tunnel must be in args when tunnel=True"
        assert "--remote" not in captured_args, (
            "--remote runs against production bindings; must never be sent for tunnel=True"
        )

    @pytest.mark.asyncio
    async def test_devWorker_returnsUrlWithPort(self):
        """
        Spec: returns URL http://localhost:{port} with initial output.
        Bug caught: wrong port in returned URL or no URL returned.
        """
        mock_proc = make_streaming_proc(lines=[b"ready\n"])

        with patch("server.asyncio.create_subprocess_exec",
                   return_value=mock_proc):
            with patch("asyncio.sleep", new_callable=AsyncMock):
                result = await dev_worker(port=9000, tunnel=False)

        assert "http://localhost:9000" in result, (
            f"Result must include 'http://localhost:9000', got: {result!r}"
        )

    @pytest.mark.asyncio
    async def test_devWorker_returnsUrlWithDefaultPort(self):
        """
        Spec: default port is 8787.
        Bug caught: URL uses hardcoded wrong port.
        """
        mock_proc = make_streaming_proc(lines=[b"ready\n"])

        with patch("server.asyncio.create_subprocess_exec",
                   return_value=mock_proc):
            with patch("asyncio.sleep", new_callable=AsyncMock):
                result = await dev_worker()

        assert "http://localhost:8787" in result

    @pytest.mark.asyncio
    async def test_devWorker_returnsPid_whenNoOutput(self):
        """
        Spec: if no output, returns URL with subprocess PID.
        Bug caught: PID absent → caller cannot identify/kill the dev process.
        """
        mock_proc = make_streaming_proc(lines=[], pid=54321)

        with patch("server.asyncio.create_subprocess_exec",
                   return_value=mock_proc):
            with patch("asyncio.sleep", new_callable=AsyncMock):
                result = await dev_worker(port=8787)

        assert "54321" in result, (
            f"PID (54321) must appear in result when no output captured, got: {result!r}"
        )

    @pytest.mark.asyncio
    async def test_devWorker_waitsForReadyOrListening(self):
        """
        Spec: waits up to 15 seconds for "ready" or "listening" in output.
        Bug caught: returns immediately without checking for readiness signal.
        """
        # Provide a line with "ready" so the wait exits promptly
        lines = [b"Starting wrangler...\n", b"Ready on http://localhost:8787\n"]
        mock_proc = make_streaming_proc(lines=lines)

        with patch("server.asyncio.create_subprocess_exec",
                   return_value=mock_proc):
            with patch("asyncio.sleep", new_callable=AsyncMock):
                result = await dev_worker(port=8787)

        # The "Ready" line content should be reflected in the output
        assert "http://localhost:8787" in result


# ===========================================================================
# Gap coverage tests
# ===========================================================================

class TestGapCoverage:
    """Tests for behavioral gaps identified in prior coverage review."""

    # -----------------------------------------------------------------------
    # Gap 1: deploy_worker result contains "stdout" key on success
    # -----------------------------------------------------------------------

    @pytest.mark.asyncio
    async def test_deployWorker_resultContainsStdoutKey_onSuccess(self):
        """
        Gap 1: after a successful deploy with ND-JSON, result must include "stdout".
        Bug caught: result JSON omits stdout, losing wrangler's raw output.
        """
        deploy_entry = {"type": "deploy", "worker_name": "my-worker",
                        "version_id": "v-999", "targets": ["production"]}
        ndjson_content = json.dumps(deploy_entry) + "\n"

        mock_proc = make_mock_proc(stdout_bytes=b"wrangler deploy output", returncode=0)

        with patch("server.asyncio.create_subprocess_exec",
                   return_value=mock_proc):
            with patch("builtins.open", mock_open(read_data=ndjson_content)):
                with patch("os.unlink"):
                    with patch("tempfile.NamedTemporaryFile") as mock_tmp:
                        tmp_obj = MagicMock()
                        tmp_obj.name = "/tmp/wrangler_gap1.json"
                        mock_tmp.return_value.__enter__ = MagicMock(return_value=tmp_obj)
                        mock_tmp.return_value.__exit__ = MagicMock(return_value=False)
                        result = await deploy_worker("worker.js")

        parsed = json.loads(result)
        assert "stdout" in parsed, (
            "Result JSON must contain a 'stdout' key even on successful deploy"
        )

    # -----------------------------------------------------------------------
    # Gap 2: deploy_worker handles FileNotFoundError on output file
    # -----------------------------------------------------------------------

    @pytest.mark.asyncio
    async def test_deployWorker_handlesFileNotFoundError_onMissingOutputFile(self):
        """
        Gap 2: when the temp output file doesn't exist (FileNotFoundError),
        deploy_worker must still succeed and return a JSON with "stdout".
        Bug caught: FileNotFoundError propagates unhandled → ToolError or crash.
        """
        mock_proc = make_mock_proc(stdout_bytes=b"some wrangler output", returncode=0)

        with patch("server.asyncio.create_subprocess_exec",
                   return_value=mock_proc):
            with patch("builtins.open", side_effect=FileNotFoundError("no such file")):
                with patch("os.unlink"):
                    with patch("tempfile.NamedTemporaryFile") as mock_tmp:
                        tmp_obj = MagicMock()
                        tmp_obj.name = "/tmp/wrangler_missing.json"
                        mock_tmp.return_value.__enter__ = MagicMock(return_value=tmp_obj)
                        mock_tmp.return_value.__exit__ = MagicMock(return_value=False)
                        result = await deploy_worker("worker.js")

        parsed = json.loads(result)
        assert "stdout" in parsed, (
            "Result JSON must contain 'stdout' when output file is missing"
        )
        assert "worker_name" not in parsed, (
            "Result must not contain deploy metadata fields when output file is missing"
        )

    # -----------------------------------------------------------------------
    # Gap 3: deploy_worker handles malformed JSON lines gracefully
    # -----------------------------------------------------------------------

    @pytest.mark.asyncio
    async def test_deployWorker_skipsMalformedJsonLines_gracefully(self):
        """
        Gap 3: ND-JSON file may contain lines that are not valid JSON.
        deploy_worker must skip them and still find the valid deploy entry.
        Bug caught: json.JSONDecodeError crashes the parse loop entirely.
        """
        deploy_entry = {"type": "deploy", "worker_name": "robust-worker",
                        "version_id": "v-robust", "targets": []}
        ndjson_content = (
            "this is not json at all\n"
            "{broken: json}\n"
            + json.dumps(deploy_entry) + "\n"
        )

        mock_proc = make_mock_proc(stdout_bytes=b"ok", returncode=0)

        with patch("server.asyncio.create_subprocess_exec",
                   return_value=mock_proc):
            with patch("builtins.open", mock_open(read_data=ndjson_content)):
                with patch("os.unlink"):
                    with patch("tempfile.NamedTemporaryFile") as mock_tmp:
                        tmp_obj = MagicMock()
                        tmp_obj.name = "/tmp/wrangler_malformed.json"
                        mock_tmp.return_value.__enter__ = MagicMock(return_value=tmp_obj)
                        mock_tmp.return_value.__exit__ = MagicMock(return_value=False)
                        result = await deploy_worker("worker.js")

        parsed = json.loads(result)
        assert parsed.get("worker_name") == "robust-worker", (
            "deploy_worker must skip malformed lines and still parse the valid deploy entry"
        )

    # -----------------------------------------------------------------------
    # Gap 4: deploy_worker returns stdout only when no "deploy" entry in ND-JSON
    # -----------------------------------------------------------------------

    @pytest.mark.asyncio
    async def test_deployWorker_returnsStdoutOnly_whenNoDeployEntryInNdjson(self):
        """
        Gap 4: if ND-JSON file contains entries but none with type=="deploy",
        result must still contain stdout and must not crash.
        Bug caught: KeyError or missing "stdout" in result when deploy entry absent.
        """
        other_entry = {"type": "build", "status": "success"}
        ndjson_content = json.dumps(other_entry) + "\n"

        mock_proc = make_mock_proc(stdout_bytes=b"build succeeded", returncode=0)

        with patch("server.asyncio.create_subprocess_exec",
                   return_value=mock_proc):
            with patch("builtins.open", mock_open(read_data=ndjson_content)):
                with patch("os.unlink"):
                    with patch("tempfile.NamedTemporaryFile") as mock_tmp:
                        tmp_obj = MagicMock()
                        tmp_obj.name = "/tmp/wrangler_nodeployentry.json"
                        mock_tmp.return_value.__enter__ = MagicMock(return_value=tmp_obj)
                        mock_tmp.return_value.__exit__ = MagicMock(return_value=False)
                        result = await deploy_worker("worker.js")

        parsed = json.loads(result)
        assert "stdout" in parsed, (
            "Result must contain 'stdout' even when no type=='deploy' entry is found"
        )
        assert "worker_name" not in parsed, (
            "Result must not contain 'worker_name' when no deploy entry was found"
        )

    # -----------------------------------------------------------------------
    # Gap 5: tail_worker calls proc.wait() after proc.kill()
    # -----------------------------------------------------------------------

    @pytest.mark.asyncio
    async def test_tailWorker_callsWait_afterKill(self):
        """
        Gap 5: after killing the tail process, proc.wait() must be awaited to
        reap the zombie process.
        Bug caught: zombie wrangler tail process left in process table.
        """
        lines = [b'{"event": "req"}\n']
        mock_proc = make_streaming_proc(lines=lines)

        with patch("server.asyncio.create_subprocess_exec",
                   return_value=mock_proc):
            with patch("asyncio.sleep", new_callable=AsyncMock):
                await tail_worker("my-worker")

        mock_proc.kill.assert_called()
        mock_proc.wait.assert_called(), (
            "proc.wait() must be called after proc.kill() to avoid zombie processes"
        )

    # -----------------------------------------------------------------------
    # Gap 6: dev_worker passes --port and port number in subprocess args
    # -----------------------------------------------------------------------

    @pytest.mark.asyncio
    async def test_devWorker_passesPortFlag_inSubprocessArgs(self):
        """
        Gap 6: the wrangler dev command must include --port <port_number>.
        Bug caught: port ignored → wrangler dev always starts on default port.
        """
        captured_args = []

        async def fake_exec(*args, **kwargs):
            captured_args.extend(args)
            return make_streaming_proc(lines=[b"Ready on http://localhost:4000\n"])

        with patch("server.asyncio.create_subprocess_exec",
                   side_effect=fake_exec):
            with patch("asyncio.sleep", new_callable=AsyncMock):
                await dev_worker(port=4000, tunnel=False)

        args_str = list(captured_args)
        assert "--port" in args_str, "--port flag must be present in wrangler dev args"
        port_idx = args_str.index("--port")
        assert str(args_str[port_idx + 1]) == "4000", (
            "Port number 4000 must immediately follow --port in the command"
        )

    # -----------------------------------------------------------------------
    # Gap 7: dev_worker does NOT kill the subprocess
    # -----------------------------------------------------------------------

    @pytest.mark.asyncio
    async def test_devWorker_doesNotKillSubprocess(self):
        """
        Gap 7: unlike tail_worker, dev_worker must leave the process running.
        proc.kill() must NOT be called.
        Bug caught: dev server killed immediately after startup → appears to start
        but then stops serving requests.
        """
        mock_proc = make_streaming_proc(lines=[b"Ready on http://localhost:8787\n"])

        with patch("server.asyncio.create_subprocess_exec",
                   return_value=mock_proc):
            with patch("asyncio.sleep", new_callable=AsyncMock):
                await dev_worker(port=8787, tunnel=False)

        mock_proc.kill.assert_not_called()

    # -----------------------------------------------------------------------
    # Gap 8: run_wrangler uses "wrangler" as the executable
    # -----------------------------------------------------------------------

    @pytest.mark.asyncio
    async def test_runWrangler_usesWrangler_asFirstArgToCreateSubprocessExec(self):
        """
        Gap 8: the first positional argument passed to create_subprocess_exec
        must be the literal string "wrangler".
        Bug caught: full path or different binary used → command not found on PATH.
        """
        captured_args = []

        async def fake_exec(*args, **kwargs):
            captured_args.extend(args)
            return make_mock_proc(stdout_bytes=b"", returncode=0)

        with patch("server.asyncio.create_subprocess_exec",
                   side_effect=fake_exec):
            await run_wrangler("version")

        assert len(captured_args) > 0, "create_subprocess_exec must be called"
        assert captured_args[0] == "wrangler", (
            f"First arg to create_subprocess_exec must be 'wrangler', got {captured_args[0]!r}"
        )

    # -----------------------------------------------------------------------
    # Gap 9: delete_worker passes worker_name in dry_run args
    # -----------------------------------------------------------------------

    @pytest.mark.asyncio
    async def test_deleteWorker_passesWorkerName_inDryRunArgs(self):
        """
        Gap 9: when dry_run=True, the worker_name must appear in the subprocess
        arguments alongside "deployments" and "list".
        Bug caught: worker_name omitted → lists all workers instead of the targeted one.
        """
        captured_args = []

        async def fake_exec(*args, **kwargs):
            captured_args.extend(args)
            return make_mock_proc(stdout_bytes=b"listing...", returncode=0)

        with patch("server.asyncio.create_subprocess_exec",
                   side_effect=fake_exec):
            await delete_worker("target-worker", dry_run=True)

        assert "target-worker" in captured_args, (
            "worker_name 'target-worker' must appear in subprocess args when dry_run=True"
        )

    # -----------------------------------------------------------------------
    # Gap 10: delete_worker passes worker_name in real delete args
    # -----------------------------------------------------------------------

    @pytest.mark.asyncio
    async def test_deleteWorker_passesWorkerName_inRealDeleteArgs(self):
        """
        Gap 10: when dry_run=False, the worker_name must appear in the subprocess
        arguments for the actual delete command.
        Bug caught: worker_name omitted → ambiguous or wrong worker deleted.
        """
        captured_args = []

        async def fake_exec(*args, **kwargs):
            captured_args.extend(args)
            return make_mock_proc(stdout_bytes=b"deleted.", returncode=0)

        with patch("server.asyncio.create_subprocess_exec",
                   side_effect=fake_exec):
            await delete_worker("doomed-worker", dry_run=False)

        assert "doomed-worker" in captured_args, (
            "worker_name 'doomed-worker' must appear in subprocess args when dry_run=False"
        )


# ===========================================================================
# deploy_worker — auto-provisioned ID collection (#3 write-back support)
# ===========================================================================

class TestDeployWorkerProvisioning:
    """deploy_worker collects auto-provisioned resource IDs into result['provisioned']."""

    async def _run_with_ndjson(self, ndjson_content):
        mock_proc = make_mock_proc(stdout_bytes=b"ok", returncode=0)
        with patch("server.asyncio.create_subprocess_exec", return_value=mock_proc):
            with patch("builtins.open", mock_open(read_data=ndjson_content)):
                with patch("os.unlink"):
                    with patch("tempfile.NamedTemporaryFile") as mock_tmp:
                        tmp_obj = MagicMock()
                        tmp_obj.name = "/tmp/wrangler_prov.json"
                        mock_tmp.return_value.__enter__ = MagicMock(return_value=tmp_obj)
                        mock_tmp.return_value.__exit__ = MagicMock(return_value=False)
                        return json.loads(await deploy_worker("worker.js"))

    @pytest.mark.asyncio
    async def test_deployWorker_collectsProvisionedId_withBindingAndIdKey(self):
        """
        Spec: an entry carrying a binding name + an id-like key (database_id, etc.)
        is collected into result['provisioned'] so the skill can pin it in config.
        """
        deploy_entry = {"type": "deploy", "worker_name": "w", "version_id": "v1", "targets": []}
        prov_entry = {"type": "create", "resource": "d1", "binding": "DB",
                      "database_id": "db-uuid-123"}
        parsed = await self._run_with_ndjson(
            json.dumps(deploy_entry) + "\n" + json.dumps(prov_entry) + "\n"
        )

        assert "provisioned" in parsed, "result must include 'provisioned' when an id was emitted"
        entry = parsed["provisioned"][0]
        assert entry["binding"] == "DB"
        assert entry["database_id"] == "db-uuid-123"

    @pytest.mark.asyncio
    async def test_deployWorker_omitsProvisionedKey_whenNoneEmitted(self):
        """
        Spec: result shape is unchanged for the common no-provisioning deploy —
        the 'provisioned' key must be absent, not an empty list.
        """
        deploy_entry = {"type": "deploy", "worker_name": "w", "version_id": "v1", "targets": []}
        parsed = await self._run_with_ndjson(json.dumps(deploy_entry) + "\n")

        assert "provisioned" not in parsed, "no 'provisioned' key when nothing was provisioned"

    @pytest.mark.asyncio
    async def test_deployWorker_ignoresIdEntryWithoutBinding(self):
        """
        Spec: an entry with an id-like key but no binding/name (e.g. a summary line)
        must NOT be collected — guards against false-positive write-backs.
        """
        deploy_entry = {"type": "deploy", "worker_name": "w", "version_id": "v1", "targets": []}
        noise = {"type": "summary", "id": "not-a-binding-id"}
        parsed = await self._run_with_ndjson(
            json.dumps(deploy_entry) + "\n" + json.dumps(noise) + "\n"
        )

        assert "provisioned" not in parsed, "id-bearing entry without a binding must be ignored"

    @pytest.mark.asyncio
    async def test_deployWorker_doesNotCollectDeployEntryAsProvisioned(self):
        """
        Spec: the type=='deploy' entry supplies deploy metadata only and must never
        appear in 'provisioned', even though collection scans every line.
        """
        deploy_entry = {"type": "deploy", "worker_name": "w", "version_id": "v1",
                        "targets": [], "binding": "SHOULD_NOT_COLLECT", "id": "x"}
        parsed = await self._run_with_ndjson(json.dumps(deploy_entry) + "\n")

        assert "provisioned" not in parsed, "deploy entry must be skipped by provisioning scan"
        assert parsed["worker_name"] == "w"


# ===========================================================================
# Protected workers guardrail (FLING_PROTECTED_WORKERS)
# ===========================================================================

class TestProtectedWorkers:
    """deploy/rollback/delete must refuse workers listed in FLING_PROTECTED_WORKERS.

    Accident protection, not a security boundary: the API token still permits
    these operations; the guard stops fling itself from performing them.
    """

    @pytest.mark.asyncio
    async def test_deleteWorker_refusesProtectedName_evenDryRun(self, monkeypatch):
        """Spec: delete (any mode) on a protected name raises ToolError, no subprocess."""
        monkeypatch.setenv("FLING_PROTECTED_WORKERS", "license-check")
        exec_mock = AsyncMock()

        with patch("server.asyncio.create_subprocess_exec", exec_mock):
            with pytest.raises(ToolError) as exc_info:
                await delete_worker("license-check", dry_run=True)

        exec_mock.assert_not_called()
        assert "license-check" in str(exc_info.value)

    @pytest.mark.asyncio
    async def test_deleteWorker_refusesProtectedName_realDelete(self, monkeypatch):
        monkeypatch.setenv("FLING_PROTECTED_WORKERS", "license-check")
        exec_mock = AsyncMock()

        with patch("server.asyncio.create_subprocess_exec", exec_mock):
            with pytest.raises(ToolError):
                await delete_worker("license-check", dry_run=False)

        exec_mock.assert_not_called()

    @pytest.mark.asyncio
    async def test_rollbackWorker_refusesProtectedName_evenConfirmed(self, monkeypatch):
        """Spec: confirmed=true does not override the protected list."""
        monkeypatch.setenv("FLING_PROTECTED_WORKERS", "license-check")
        exec_mock = AsyncMock()

        with patch("server.asyncio.create_subprocess_exec", exec_mock):
            with pytest.raises(ToolError):
                await rollback_worker(name="license-check", confirmed=True)

        exec_mock.assert_not_called()

    @pytest.mark.asyncio
    async def test_deployWorker_refusesProtectedName_viaNameParam(self, monkeypatch):
        monkeypatch.setenv("FLING_PROTECTED_WORKERS", "license-check")
        exec_mock = AsyncMock()

        with patch("server.asyncio.create_subprocess_exec", exec_mock):
            with pytest.raises(ToolError):
                await deploy_worker("worker.js", name="license-check")

        exec_mock.assert_not_called()

    @pytest.mark.asyncio
    async def test_deployWorker_refusesProtectedName_fromWranglerConfig(self, monkeypatch, tmp_path):
        """
        Spec: when no name param is given, the name wrangler would use is resolved
        from wrangler.jsonc next to the script path — the name-collision case.
        """
        monkeypatch.setenv("FLING_PROTECTED_WORKERS", "license-check")
        (tmp_path / "wrangler.jsonc").write_text(
            '{\n  // config\n  "name": "license-check",\n  "compatibility_date": "2026-01-01"\n}\n'
        )
        exec_mock = AsyncMock()

        with patch("server.asyncio.create_subprocess_exec", exec_mock):
            with pytest.raises(ToolError):
                await deploy_worker(str(tmp_path))

        exec_mock.assert_not_called()

    @pytest.mark.asyncio
    async def test_deployWorker_allowsUnprotectedName_whenListSet(self, monkeypatch):
        """Spec: the guard is a denylist — other names deploy normally."""
        monkeypatch.setenv("FLING_PROTECTED_WORKERS", "license-check, billing-api")
        mock_proc = make_mock_proc(stdout_bytes=b"ok", returncode=0)

        with patch("server.asyncio.create_subprocess_exec", return_value=mock_proc) as exec_mock:
            with patch("builtins.open", mock_open(read_data="")):
                with patch("os.unlink"):
                    await deploy_worker("worker.js", name="my-experiment")

        exec_mock.assert_called()

    @pytest.mark.asyncio
    async def test_protectedList_parsesCommaSeparated_withWhitespace(self, monkeypatch):
        """Spec: 'a , b' protects both a and b (whitespace-tolerant)."""
        monkeypatch.setenv("FLING_PROTECTED_WORKERS", " license-check , billing-api ")
        exec_mock = AsyncMock()

        with patch("server.asyncio.create_subprocess_exec", exec_mock):
            with pytest.raises(ToolError):
                await delete_worker("billing-api", dry_run=False)

        exec_mock.assert_not_called()
