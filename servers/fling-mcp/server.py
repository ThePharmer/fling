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
import re
import sys
import tempfile

if not os.environ.get("CLOUDFLARE_API_TOKEN"):
    print("CLOUDFLARE_API_TOKEN not set. Set via plugin config or environment.", file=sys.stderr)
    sys.exit(1)

mcp = FastMCP("fling")


def _protected_names() -> set[str]:
    """Worker names fling must never deploy over, roll back, or delete.

    Comma-separated in FLING_PROTECTED_WORKERS (plugin setting `protected_workers`).
    Read per-call so config changes apply without a server restart.
    """
    raw = os.environ.get("FLING_PROTECTED_WORKERS", "")
    return {n.strip() for n in raw.split(",") if n.strip()}


def _check_protected(worker_name: str | None, action: str) -> None:
    if worker_name and worker_name in _protected_names():
        raise ToolError(
            f"Refusing to {action} worker '{worker_name}': it is listed in "
            f"FLING_PROTECTED_WORKERS. Remove it from the protected list in "
            f"plugin settings if this is intentional."
        )


def _config_worker_name(script_path: str | None, config: str | None) -> str | None:
    """Best-effort: resolve the worker name wrangler would use from its config file.

    Checks the explicit --config path first, then wrangler.jsonc/wrangler.toml
    next to script_path, then the current directory. Returns None if not found —
    the guard then only applies to explicitly passed names.
    """
    candidates: list[str] = []
    if config:
        candidates.append(config)
    dirs = []
    if script_path:
        d = script_path if os.path.isdir(script_path) else os.path.dirname(script_path) or "."
        dirs.append(d)
    dirs.append(".")
    for d in dirs:
        candidates.extend([os.path.join(d, "wrangler.jsonc"), os.path.join(d, "wrangler.toml")])

    for path in candidates:
        try:
            with open(path) as f:
                text = f.read()
        except OSError:
            continue
        if path.endswith(".toml"):
            m = re.search(r'^\s*name\s*=\s*"([^"]+)"', text, re.MULTILINE)
        else:
            m = re.search(r'"name"\s*:\s*"([^"]+)"', text)
        if m:
            return m.group(1)
    return None


async def run_wrangler(*args: str, timeout: int = 120, extra_env: dict[str, str] | None = None) -> tuple[str, str, int]:
    subprocess_env = {**os.environ, **(extra_env or {})}
    proc = await asyncio.create_subprocess_exec(
        "wrangler", *args,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        env=subprocess_env,
    )
    try:
        stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=timeout)
    except asyncio.TimeoutError:
        proc.kill()
        await proc.wait()
        raise ToolError(f"wrangler {args[0]} timed out after {timeout}s")
    return stdout.decode(), stderr.decode(), proc.returncode


@mcp.tool()
async def deploy_worker(
    script_path: Annotated[str, Field(description="Path to the worker script or directory to deploy")],
    name: Annotated[str | None, Field(description="Worker name (defaults to wrangler.toml name)")] = None,
    autoconfig: Annotated[bool, Field(description="Allow wrangler autoconfig (GA, default-on upstream). False passes --no-x-autoconfig, preventing interactive prompts in this non-interactive subprocess")] = False,
    env: Annotated[str | None, Field(description="Wrangler environment to target (e.g. staging, production)")] = None,
    config: Annotated[str | None, Field(description="Path to wrangler config file")] = None,
    dry_run: Annotated[bool, Field(description="Preview what would be deployed without executing")] = False,
    keep_vars: Annotated[bool, Field(description="Preserve environment variables across deploys")] = False,
    secrets_file: Annotated[str | None, Field(description="Path to secrets file for bulk secret upload")] = None,
    routes: Annotated[str | None, Field(description="Route pattern (e.g. example.com/*)")] = None,
    domain: Annotated[str | None, Field(description="Custom domain for the Worker")] = None,
) -> str:
    """Deploy a Worker to Cloudflare. Parses deploy output for URL, version, and targets."""
    _check_protected(name or _config_worker_name(script_path, config), "deploy over")

    with tempfile.NamedTemporaryFile(suffix=".json", delete=False) as f:
        output_path = f.name

    try:
        args = ["deploy", script_path]
        if name:
            args.extend(["--name", name])
        # Autoconfig is GA and default-on in wrangler; when off we must disable it
        # explicitly or a configless deploy prompts for confirmation and stalls
        # this non-interactive subprocess until timeout.
        if autoconfig:
            args.append("--x-autoconfig")
        else:
            args.append("--no-x-autoconfig")
        if env:
            args.extend(["--env", env])
        if config:
            args.extend(["--config", config])
        if dry_run:
            args.append("--dry-run")
        if keep_vars:
            args.append("--keep-vars")
        if secrets_file:
            args.extend(["--secrets-file", secrets_file])
        if routes:
            args.extend(["--routes", routes])
        if domain:
            args.extend(["--domain", domain])

        stdout, stderr, rc = await run_wrangler(
            *args, extra_env={"WRANGLER_OUTPUT_FILE_PATH": output_path}
        )

        if rc != 0:
            raise ToolError(f"Deploy failed:\n{stderr}")

        result = {"stdout": stdout.strip()}

        # Provisioning ID keys wrangler may emit when a binding is auto-created
        # (id omitted in config). Collected so the skill can write them back into
        # wrangler.jsonc and close the provisioning loop. Schema-tolerant: we do
        # not assume a fixed entry "type", only the presence of an id-like key.
        _PROVISION_ID_KEYS = ("database_id", "namespace_id", "bucket_name", "index_name", "id")
        provisioned: list[dict] = []

        try:
            entries = []
            with open(output_path) as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        entries.append(json.loads(line))
                    except json.JSONDecodeError:
                        continue

            # First entry with type=="deploy" wins (deploy metadata).
            for entry in entries:
                if entry.get("type") == "deploy":
                    result["worker_name"] = entry.get("worker_name", "")
                    result["version_id"] = entry.get("version_id", "")
                    result["targets"] = entry.get("targets", [])
                    break

            # Collect any auto-provisioned resource IDs (distinct from the deploy
            # entry, which carries worker_name/version_id, not resource id keys).
            for entry in entries:
                if entry.get("type") == "deploy":
                    continue
                ids = {k: entry[k] for k in _PROVISION_ID_KEYS if entry.get(k)}
                if ids and (entry.get("binding") or entry.get("name")):
                    provisioned.append({
                        "binding": entry.get("binding") or entry.get("name"),
                        "resource": entry.get("resource") or entry.get("type"),
                        **ids,
                    })
        except FileNotFoundError:
            pass

        # Only surface the key when something was actually provisioned, so the
        # result shape is unchanged for the common (no-provisioning) deploy.
        if provisioned:
            result["provisioned"] = provisioned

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
    env: Annotated[str | None, Field(description="Wrangler environment to target (e.g. staging, production)")] = None,
    config: Annotated[str | None, Field(description="Path to wrangler config file")] = None,
    sampling_rate: Annotated[float | None, Field(description="Sampling rate between 0 and 1", ge=0, le=1)] = None,
    ip_filter: Annotated[str | None, Field(description="Filter by client IP address")] = None,
    header_filter: Annotated[str | None, Field(description="Filter by HTTP header (key:value)")] = None,
    version_id: Annotated[str | None, Field(description="Filter to a specific version ID")] = None,
    duration: Annotated[int, Field(description="Seconds to collect logs (default 10)", gt=0)] = 10,
) -> str:
    """Stream real-time logs from a deployed Worker."""
    args = ["tail", worker_name, "--format", "json"]
    if status_filter:
        args.extend(["--status", status_filter])
    if method_filter:
        args.extend(["--method", method_filter])
    if search:
        args.extend(["--search", search])
    if env:
        args.extend(["--env", env])
    if config:
        args.extend(["--config", config])
    if sampling_rate is not None:
        args.extend(["--sampling-rate", str(sampling_rate)])
    if ip_filter:
        args.extend(["--ip", ip_filter])
    if header_filter:
        args.extend(["--header", header_filter])
    if version_id:
        args.extend(["--version-id", version_id])

    proc = await asyncio.create_subprocess_exec(
        "wrangler", *args,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        env={**os.environ},
    )

    lines: list[str] = []
    stderr_buf: list[str] = []

    # Drain stderr concurrently: an undrained pipe fills (~64KB) and blocks
    # wrangler mid-write, silently freezing the tail.
    async def drain_stderr():
        assert proc.stderr is not None
        async for line in proc.stderr:
            if len(stderr_buf) < 200:
                stderr_buf.append(line.decode().strip())

    stderr_task = asyncio.create_task(drain_stderr())
    try:
        async def read_output():
            assert proc.stdout is not None
            async for line in proc.stdout:
                lines.append(line.decode().strip())

        await asyncio.wait_for(read_output(), timeout=duration)
    except asyncio.TimeoutError:
        pass
    finally:
        proc.kill()
        await proc.wait()
        stderr_task.cancel()

    # read_output ending before the timeout means wrangler exited on its own —
    # surface the failure instead of reporting "no log events".
    if proc.returncode not in (None, 0, -9) and not lines:
        raise ToolError(
            f"wrangler tail exited with code {proc.returncode}:\n" + "\n".join(stderr_buf)
        )

    if not lines:
        return f"No log events captured in {duration} seconds."
    return "\n".join(lines)


@mcp.tool()
async def rollback_worker(
    version_id: Annotated[str | None, Field(description="Specific version ID to roll back to")] = None,
    confirmed: Annotated[bool, Field(description="Must be true to execute. False returns warnings only.")] = False,
    env: Annotated[str | None, Field(description="Wrangler environment to target (e.g. staging, production)")] = None,
    config: Annotated[str | None, Field(description="Path to wrangler config file")] = None,
    name: Annotated[str | None, Field(description="Worker name (overrides wrangler.toml)")] = None,
    message: Annotated[str | None, Field(description="Rollback reason message")] = None,
) -> str:
    """Roll back a Worker to a previous version. Requires confirmed=true to execute."""
    _check_protected(name or _config_worker_name(None, config), "roll back")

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

    # version-id is a positional in wrangler's documented syntax: rollback [version-id]
    args = ["rollback"]
    if version_id:
        args.append(version_id)
    if env:
        args.extend(["--env", env])
    if config:
        args.extend(["--config", config])
    if name:
        args.extend(["--name", name])
    if message:
        args.extend(["--message", message])
    args.append("--yes")

    stdout, stderr, rc = await run_wrangler(*args)
    if rc != 0:
        raise ToolError(f"Rollback failed:\n{stderr}")

    return stdout.strip() or "Rollback completed successfully."


@mcp.tool()
async def delete_worker(
    worker_name: Annotated[str, Field(description="Name of the Worker to delete")],
    dry_run: Annotated[bool, Field(description="If true (default), only shows what would be deleted")] = True,
    env: Annotated[str | None, Field(description="Wrangler environment to target (e.g. staging, production)")] = None,
    config: Annotated[str | None, Field(description="Path to wrangler config file")] = None,
) -> str:
    """Delete a deployed Worker. Default is dry_run=true for safety."""
    _check_protected(worker_name, "delete")

    if dry_run:
        # deployments list takes no positional — the worker must be passed via --name
        args = ["deployments", "list", "--name", worker_name]
        if env:
            args.extend(["--env", env])
        if config:
            args.extend(["--config", config])
        stdout, stderr, rc = await run_wrangler(*args)
        if rc != 0:
            raise ToolError(f"Failed to list deployments:\n{stderr}")
        return f"DRY RUN — would delete worker '{worker_name}'.\nCurrent deployments:\n{stdout.strip()}\n\nSet dry_run=false to actually delete."

    # wrangler delete has no --yes; --force is the skip-prompt flag (and also
    # overrides the dependent-Workers check)
    args = ["delete", "--name", worker_name, "--force"]
    if env:
        args.extend(["--env", env])
    if config:
        args.extend(["--config", config])
    stdout, stderr, rc = await run_wrangler(*args)
    if rc != 0:
        raise ToolError(f"Delete failed:\n{stderr}")

    return stdout.strip() or f"Worker '{worker_name}' deleted."


@mcp.tool()
async def preview_worker(
    preview_alias: Annotated[str | None, Field(description="Optional alias for the preview version")] = None,
    env: Annotated[str | None, Field(description="Wrangler environment to target (e.g. staging, production)")] = None,
    config: Annotated[str | None, Field(description="Path to wrangler config file")] = None,
    message: Annotated[str | None, Field(description="Version upload message")] = None,
    secrets_file: Annotated[str | None, Field(description="Path to secrets file")] = None,
) -> str:
    """Upload a new version without deploying to production."""
    # --preview-alias creates the stable <alias>-<worker>.workers.dev URL
    # (--tag is version metadata only). Beta limits: workers.dev only, no DOs.
    args = ["versions", "upload"]
    if preview_alias:
        args.extend(["--preview-alias", preview_alias])
    if env:
        args.extend(["--env", env])
    if config:
        args.extend(["--config", config])
    if message:
        args.extend(["--message", message])
    if secrets_file:
        args.extend(["--secrets-file", secrets_file])

    stdout, stderr, rc = await run_wrangler(*args)
    if rc != 0:
        raise ToolError(f"Preview upload failed:\n{stderr}")

    return stdout.strip() or "Version uploaded (not deployed to production)."


@mcp.tool()
async def dev_worker(
    port: Annotated[int, Field(description="Local dev server port")] = 8787,
    tunnel: Annotated[bool, Field(description="Expose the local dev server via a Cloudflare Quick Tunnel public URL")] = False,
    env: Annotated[str | None, Field(description="Wrangler environment to target (e.g. staging, production)")] = None,
    config: Annotated[str | None, Field(description="Path to wrangler config file")] = None,
    persist_to: Annotated[str | None, Field(description="Path to persist local state (KV, D1, R2 data)")] = None,
    test_scheduled: Annotated[bool, Field(description="Expose /__scheduled endpoint for cron testing")] = False,
    log_level: Annotated[str | None, Field(description="Log level: debug, info, log, warn, error, none")] = None,
) -> str:
    """Start a local dev server. Returns immediately — server runs in background."""
    # --tunnel is a Quick Tunnel for the LOCAL server; --remote would instead run
    # on Cloudflare's network against PRODUCTION bindings — a different feature.
    args = ["dev", "--port", str(port)]
    if tunnel:
        args.append("--tunnel")
    if env:
        args.extend(["--env", env])
    if config:
        args.extend(["--config", config])
    if persist_to:
        args.extend(["--persist-to", persist_to])
    if test_scheduled:
        args.append("--test-scheduled")
    if log_level:
        args.extend(["--log-level", log_level])

    proc = await asyncio.create_subprocess_exec(
        "wrangler", *args,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        env={**os.environ},
    )

    initial_output: list[str] = []
    stderr_buf: list[str] = []

    async def drain_stderr():
        assert proc.stderr is not None
        async for line in proc.stderr:
            if len(stderr_buf) < 200:
                stderr_buf.append(line.decode().strip())

    asyncio.create_task(drain_stderr())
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

    # A dead process here means startup failed — report it instead of a fake URL.
    if proc.returncode is not None and proc.returncode != 0:
        raise ToolError(
            f"wrangler dev failed to start (exit {proc.returncode}):\n"
            + "\n".join((initial_output + stderr_buf)[-20:])
        )

    # Keep draining stdout in the background: once the ~64KB pipe buffer fills,
    # wrangler blocks on write and the dev server silently freezes.
    async def drain_stdout():
        assert proc.stdout is not None
        async for _ in proc.stdout:
            pass

    asyncio.create_task(drain_stdout())

    url = f"http://localhost:{port}"
    if initial_output:
        return f"Dev server starting at {url}\n" + "\n".join(initial_output[-5:])
    return f"Dev server starting at {url} (PID {proc.pid})"


def main():
    mcp.run()


if __name__ == "__main__":
    main()
