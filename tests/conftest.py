import os
import sys

os.environ["CLOUDFLARE_API_TOKEN"] = "test-token-for-testing"

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "servers", "fling-mcp"))

import pytest
from unittest.mock import AsyncMock, MagicMock


def make_mock_proc(stdout_bytes=b"", stderr_bytes=b"", returncode=0, pid=99999):
    mock_proc = AsyncMock()
    mock_proc.communicate = AsyncMock(return_value=(stdout_bytes, stderr_bytes))
    mock_proc.returncode = returncode
    mock_proc.pid = pid
    mock_proc.kill = MagicMock()
    mock_proc.wait = AsyncMock()

    lines = stdout_bytes.splitlines(keepends=True) if stdout_bytes else []

    async def _stdout_iter():
        for line in lines:
            yield line

    mock_proc.stdout = _stdout_iter()
    return mock_proc


def make_streaming_proc(lines, stderr_bytes=b"", returncode=0, pid=99998):
    mock_proc = AsyncMock()
    mock_proc.communicate = AsyncMock(return_value=(b"".join(lines), stderr_bytes))
    mock_proc.returncode = returncode
    mock_proc.pid = pid
    mock_proc.kill = MagicMock()
    mock_proc.wait = AsyncMock()

    async def _stdout_iter():
        for line in lines:
            yield line

    mock_proc.stdout = _stdout_iter()
    return mock_proc


@pytest.fixture
def clean_env(monkeypatch):
    monkeypatch.delenv("WRANGLER_OUTPUT_FILE_PATH", raising=False)
    yield
