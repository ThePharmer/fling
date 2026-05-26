# /// script
# requires-python = ">=3.10"
# dependencies = ["mcp>=1.25,<2", "pydantic>=2.0"]
# ///

from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from typing import Annotated
from pydantic import Field
import asyncio
import json
import os
import sys
import tempfile

if not os.environ.get("CLOUDFLARE_API_TOKEN"):
    print("CLOUDFLARE_API_TOKEN not set. Set via plugin config or environment.", file=sys.stderr)
    sys.exit(1)

mcp = FastMCP("fling")


async def run_wrangler(*args: str, timeout: int = 120) -> tuple[str, str, int]:
    proc = await asyncio.create_subprocess_exec(
        "wrangler", *args,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        env={**os.environ},
    )
    try:
        stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=timeout)
    except asyncio.TimeoutError:
        proc.kill()
        raise ToolError(f"wrangler {args[0]} timed out after {timeout}s")
    return stdout.decode(), stderr.decode(), proc.returncode


@mcp.tool()
async def deploy_worker(
    script_path: Annotated[str, Field(description="Path to the worker script or directory to deploy")],
    name: Annotated[str | None, Field(description="Worker name (defaults to wrangler.toml name)")] = None,
    autoconfig: Annotated[bool, Field(description="Use --x-autoconfig for framework detection")] = False,
) -> str:
    """Deploy a Worker to Cloudflare. Parses deploy output for URL, version, and targets."""
    with tempfile.NamedTemporaryFile(suffix=".json", delete=False) as f:
        output_path = f.name

    try:
        args = ["deploy", script_path]
        if name:
            args.extend(["--name", name])
        if autoconfig:
            args.append("--x-autoconfig")

        env_backup = os.environ.copy()
        os.environ["WRANGLER_OUTPUT_FILE_PATH"] = output_path
        try:
            stdout, stderr, rc = await run_wrangler(*args)
        finally:
            os.environ.clear()
            os.environ.update(env_backup)

        if rc != 0:
            raise ToolError(f"Deploy failed:\n{stderr}")

        result = {"stdout": stdout.strip()}

        try:
            with open(output_path) as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        entry = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if entry.get("type") == "deploy":
                        result["worker_name"] = entry.get("worker_name", "")
                        result["version_id"] = entry.get("version_id", "")
                        result["targets"] = entry.get("targets", {})
                        break
        except FileNotFoundError:
            pass

        return json.dumps(result, indent=2)
    finally:
        try:
            os.unlink(output_path)
        except OSError:
            pass


@mcp.tool()
async def tail_worker(
    worker_name: Annotated[str, Field(description="Name of the deployed Worker to tail")],
    status_filter: Annotated[str | None, Field(description="Filter by status: ok, error, canceled")] = None,
    method_filter: Annotated[str | None, Field(description="Filter by HTTP method: GET, POST, etc.")] = None,
    search: Annotated[str | None, Field(description="Search string to filter log messages")] = None,
) -> str:
    """Stream real-time logs from a deployed Worker for ~10 seconds."""
    args = ["tail", worker_name, "--format", "json"]
    if status_filter:
        args.extend(["--status", status_filter])
    if method_filter:
        args.extend(["--method", method_filter])
    if search:
        args.extend(["--search", search])

    proc = await asyncio.create_subprocess_exec(
        "wrangler", *args,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        env={**os.environ},
    )

    lines: list[str] = []
    try:
        async def read_output():
            assert proc.stdout is not None
            async for line in proc.stdout:
                lines.append(line.decode().strip())

        await asyncio.wait_for(read_output(), timeout=10)
    except asyncio.TimeoutError:
        pass
    finally:
        proc.kill()
        await proc.wait()

    if not lines:
        return "No log events captured in 10 seconds."
    return "\n".join(lines)


@mcp.tool()
async def rollback_worker(
    version_id: Annotated[str | None, Field(description="Specific version ID to roll back to")] = None,
    confirmed: Annotated[bool, Field(description="Must be true to execute. False returns warnings only.")] = False,
) -> str:
    """Roll back a Worker to a previous version. Requires confirmed=true to execute."""
    warnings = [
        "1. Rollback replaces the current production version immediately.",
        "2. Any in-flight requests to the current version may be dropped.",
        "3. Durable Object migrations cannot be rolled back.",
        "4. Cron triggers will run against the rolled-back version.",
        "5. Bindings (KV, D1, R2) from the target version will be restored.",
        "6. This action is logged but cannot be undone except by another deploy.",
    ]

    if not confirmed:
        return "Rollback warnings (set confirmed=true to proceed):\n" + "\n".join(warnings)

    args = ["rollback"]
    if version_id:
        args.extend(["--version-id", version_id])
    args.append("--yes")

    stdout, stderr, rc = await run_wrangler(*args)
    if rc != 0:
        raise ToolError(f"Rollback failed:\n{stderr}")

    return stdout.strip() or "Rollback completed successfully."


@mcp.tool()
async def delete_worker(
    worker_name: Annotated[str, Field(description="Name of the Worker to delete")],
    dry_run: Annotated[bool, Field(description="If true (default), only shows what would be deleted")] = True,
) -> str:
    """Delete a deployed Worker. Default is dry_run=true for safety."""
    if dry_run:
        stdout, stderr, rc = await run_wrangler("deployments", "list", worker_name)
        if rc != 0:
            raise ToolError(f"Failed to list deployments:\n{stderr}")
        return f"DRY RUN — would delete worker '{worker_name}'.\nCurrent deployments:\n{stdout.strip()}\n\nSet dry_run=false to actually delete."

    stdout, stderr, rc = await run_wrangler("delete", worker_name, "--yes")
    if rc != 0:
        raise ToolError(f"Delete failed:\n{stderr}")

    return stdout.strip() or f"Worker '{worker_name}' deleted."


@mcp.tool()
async def preview_worker(
    preview_alias: Annotated[str | None, Field(description="Optional alias for the preview version")] = None,
) -> str:
    """Upload a new version without deploying to production."""
    args = ["versions", "upload"]
    if preview_alias:
        args.extend(["--tag", preview_alias])

    stdout, stderr, rc = await run_wrangler(*args)
    if rc != 0:
        raise ToolError(f"Preview upload failed:\n{stderr}")

    return stdout.strip() or "Version uploaded (not deployed to production)."


@mcp.tool()
async def dev_worker(
    port: Annotated[int, Field(description="Local dev server port")] = 8787,
    tunnel: Annotated[bool, Field(description="Expose via Cloudflare tunnel")] = False,
) -> str:
    """Start a local dev server. Returns immediately — server runs in background."""
    args = ["dev", "--port", str(port)]
    if tunnel:
        args.append("--remote")

    proc = await asyncio.create_subprocess_exec(
        "wrangler", *args,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        env={**os.environ},
    )

    initial_output: list[str] = []
    try:
        async def read_startup():
            assert proc.stdout is not None
            async for line in proc.stdout:
                decoded = line.decode().strip()
                initial_output.append(decoded)
                if "ready" in decoded.lower() or "listening" in decoded.lower():
                    break

        await asyncio.wait_for(read_startup(), timeout=15)
    except asyncio.TimeoutError:
        pass

    url = f"http://localhost:{port}"
    if initial_output:
        return f"Dev server starting at {url}\n" + "\n".join(initial_output[-5:])
    return f"Dev server starting at {url} (PID {proc.pid})"


def main():
    mcp.run()


if __name__ == "__main__":
    main()
