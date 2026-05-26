# Fling V3: MCP Server Implementation Plan

## Context

Fling V2 uses `Bash(wrangler *)` commands with HC-1 defense-in-depth constraints, but research confirmed these are bypassable (Read tool has no hooks, `wrangler auth token --json` extracts creds, shell expansion happens after hooks fire). V3 introduces an MCP server that holds the Cloudflare API token in a separate process  -  the LLM never has a path to the raw credential.

## Spec Corrections (found during research)

| Spec Claim | Actual | Impact |
|---|---|---|
| MCP tool names: `mcp__fling-deploy__deploy_worker` | Plugin tools use `mcp__plugin_<plugin>_<server>__<tool>`. Official convention: server name = plugin name. So: `mcp__plugin_fling_fling__deploy_worker` | SKILL.md allowed-tools, .mcp.json server key name |
| Server name: `fling-deploy` | Official plugins use server name = plugin name (sentry/sentry, context7/context7, serena/serena). Shorter names also avoid 64-char tool name limit (#20983) | Server key in .mcp.json should be `"fling"` not `"fling-deploy"` |
| `requirements.txt`: `mcp>=1.0` | `mcp>=1.25,<2` (current PyPI: mcp-1.27.1, May 2026) | requirements.txt version pin |
| `WRANGLER_OUTPUT_FILE_PATH` produces single JSON | Produces **ND-JSON** (one JSON object per line, filter by `"type"` field) | server.py deploy parsing logic |
| `mcp.run(transport="stdio")` | `mcp.run()`  -  stdio is the default, no arg needed | Minor cleanup |
| Python deps via SessionStart hook + pip | No real plugin does this. Real Python MCP plugins use `uvx` (Serena pattern) or `uv run` with inline script deps | Dependency strategy revised to use `uv` |

## Dependency Strategy Decision

**Research finding:** Zero real plugins use the SessionStart + pip install pattern from the docs. The ecosystem standardized on `uv`/`uvx` for Python MCP servers (Serena pattern).

**Approach**: Use `uv run` with PEP 723 inline script metadata. The server.py file declares its own dependencies:

```python
# /// script
# requires-python = ">=3.10"
# dependencies = ["mcp>=1.25,<2", "pydantic>=2.0"]
# ///
```

The `.mcp.json` uses `uv run` which auto-resolves deps into an isolated cache:

```json
"command": "uv", "args": ["run", "${CLAUDE_PLUGIN_ROOT}/servers/fling-mcp/server.py"]
```

Zero manual `pip install`. A `pyproject.toml` is still shipped for users who prefer `pip install .` or `uvx --from`. Prerequisite: `uv` installed (`curl -LsSf https://astral.sh/uv/install.sh | sh`).

## Files to Create (4)

### 1. `servers/fling-mcp/server.py` (~200 lines)

FastMCP server with 6 tools wrapping wrangler CLI. Uses PEP 723 inline script metadata for `uv run`:

```python
# /// script
# requires-python = ">=3.10"
# dependencies = ["mcp>=1.25,<2", "pydantic>=2.0"]
# ///

from mcp.server.fastmcp import FastMCP
from typing import Annotated
from pydantic import Field
import asyncio, json, os, sys, tempfile

mcp = FastMCP("fling")

async def run_wrangler(*args: str, timeout: int = 120) -> tuple[str, str, int]:
    proc = await asyncio.create_subprocess_exec(
        "wrangler", *args,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        env={**os.environ},  # propagates CLOUDFLARE_API_TOKEN
    )
    stdout, stderr = await proc.communicate()
    return stdout.decode(), stderr.decode(), proc.returncode
```

**Tools:**
1. `deploy_worker(script_path, name?, autoconfig?)`  -  uses tempfile for WRANGLER_OUTPUT_FILE_PATH, parses ND-JSON line-by-line filtering `type=="deploy"` to extract `worker_name`, `version_id`, `targets`
2. `tail_worker(worker_name, status_filter?, method_filter?, search?)`  -  starts wrangler tail, collects output for ~10s, returns captured lines
3. `rollback_worker(version_id?, confirmed?)`  -  if not confirmed, returns 6 warnings without executing; if confirmed, runs rollback
4. `delete_worker(worker_name, dry_run=True)`  -  default dry_run=True for safety
5. `preview_worker(preview_alias?)`  -  wraps `wrangler versions upload`
6. `dev_worker(port=8787, tunnel=False)`  -  starts in background, returns immediately

**Error handling:** `raise ToolError("message")` on wrangler failures with stderr verbatim.

**Startup guard:** Exit with error if `CLOUDFLARE_API_TOKEN` not set.

### 2. `servers/fling-mcp/pyproject.toml`

```toml
[project]
name = "fling-mcp"
version = "3.0.0"
requires-python = ">=3.10"
dependencies = ["mcp>=1.25,<2", "pydantic>=2.0"]

[project.scripts]
fling-mcp = "server:main"
```

Enables both `pip install .` and future `uvx` support. Replaces `requirements.txt` from spec.

### 3. `.mcp.json` (plugin root)

```json
{
  "mcpServers": {
    "fling": {
      "command": "uv",
      "args": ["run", "${CLAUDE_PLUGIN_ROOT}/servers/fling-mcp/server.py"],
      "env": {
        "CLOUDFLARE_API_TOKEN": "${user_config.cf_api_token}"
      }
    },
    "cloudflare-bindings": {
      "type": "http",
      "url": "https://bindings.mcp.cloudflare.com/mcp"
    }
  }
}
```

Server name is `"fling"` (matching plugin name, per official convention). `uv run` reads PEP 723 inline metadata from server.py and auto-installs deps. Both servers included  -  mixing stdio + HTTP in one `.mcp.json` is an established pattern used by Cloudflare's own plugin.

### 4. `servers/fling-mcp/__init__.py` (empty)

Required for Python package structure if using pip install from subdirectory.

## Files to Modify (5)

### 5. `.claude-plugin/plugin.json`

- Bump `version` to `"3.0.0"`
- Update `description` to reflect MCP architecture
- Add `userConfig.cf_api_token` with `sensitive: true`
- No SessionStart hook (real plugins don't use this pattern)

### 6. `skills/fling/SKILL.md`

**Frontmatter changes:**
- Replace `Bash(wrangler *)` / `Bash(npx wrangler *)` with 6 MCP tool names:
  ```
  mcp__plugin_fling_fling__deploy_worker
  mcp__plugin_fling_fling__tail_worker
  mcp__plugin_fling_fling__rollback_worker
  mcp__plugin_fling_fling__delete_worker
  mcp__plugin_fling_fling__preview_worker
  mcp__plugin_fling_fling__dev_worker
  ```
- Keep local file Bash tools: `cat wrangler.toml`, `cat wrangler.jsonc`, `cat package.json`, `cat tsconfig.json`, `grep *`, `jq *`, `ls *`, `mkdir *`
- Remove: `Bash(which wrangler)`, `Bash(node -v)`, `Bash(WRANGLER_OUTPUT_FILE_PATH=*)`

**Pre-flight:** Replace 3 `!` backtick injections with single check:
```
!`python3 -c "import os; print('AUTH_OK' if os.environ.get('CLOUDFLARE_API_TOKEN') else 'NO_TOKEN')" 2>/dev/null || echo "NO_PYTHON"`
```
- `NO_PYTHON` → Python 3.10+ required, stop
- `NO_TOKEN` → configure via `/plugin` settings or env var, stop
- Remove version gates table (moves to MCP server internal logic)
- Remove wrangler whoami parsing

**Deploy flow:** Replace `WRANGLER_OUTPUT_FILE_PATH=... wrangler deploy` with `deploy_worker` MCP tool call.

**HC-1:** Remove prohibited command list (architecturally unnecessary). Keep secret detection guidance (user-facing advice).

**Estimated body:** ~115 lines (down from 120), well within 200-line limit.

### 7. `scripts/validate.sh`

- Rename header to "Fling V3 Validation"
- Add `warn()` helper (informational, doesn't increment FAIL)
- **Check 3b (new):** `plugin.json` has `userConfig.cf_api_token` with `sensitive: true`
- **Check 4 (modified):** HC-1 hits become warnings, not failures
- **Check 10 (new):** `servers/fling-mcp/server.py` exists and passes `ast.parse()`
- **Check 11 (new):** `.mcp.json` valid JSON with `fling` server key
- Total checks: 12 (9 original + 3 new)

### 8. `scripts/test_validate.sh`

- Update `create_valid_fixture` to include `servers/fling-mcp/server.py`, `.mcp.json`, and updated `plugin.json`
- Update expected pass count (9 → 12)
- Add ~10 new test functions for checks 3b, 10, 11, and HC-1 warning behavior
- Update header check string

### 9. `README.md`

- Add Prerequisites: Python 3.10+, `uv` (astral.sh/uv), Cloudflare API token
- Add Auth Setup Guide:
  - Quick start (desktop with keychain): `/plugin install`, enter token, `/fling`
  - Headless Linux: `pass`/`op run`/`doppler run` for `CLOUDFLARE_API_TOKEN` injection
  - CI: GitHub Actions `${{ secrets.CF_API_TOKEN }}`
- Add "Creating a scoped API token" section
- Update Security section to explain MCP credential isolation
- Add Architecture diagram (text)
- Update "What's Next" section

## Files Unchanged

- All 6 `skills/fling/references/*.md`  -  behavioral guidance, not execution method
- No other existing files affected

## Implementation Sequence

```
Phase 1: MCP Server (no dependencies)
  ├─ 1A: servers/fling-mcp/pyproject.toml
  ├─ 1B: servers/fling-mcp/__init__.py
  └─ 1C: servers/fling-mcp/server.py

Phase 2: Plugin Config (depends on Phase 1)
  ├─ 2A: .mcp.json
  └─ 2B: .claude-plugin/plugin.json

Phase 3: SKILL.md (depends on Phase 2)
  └─ 3: skills/fling/SKILL.md

Phase 4: Validation (depends on Phases 1-3)
  ├─ 4A: scripts/validate.sh
  └─ 4B: scripts/test_validate.sh

Phase 5: Documentation (depends on all)
  └─ 5: README.md
```

Within each phase, lettered tasks can run in parallel.

## Verification

1. `python3 -c "import ast; ast.parse(open('servers/fling-mcp/server.py').read())"`  -  valid Python
2. `python3 -c "import json; json.load(open('.mcp.json'))"`  -  valid JSON
3. `python3 -c "import json; d=json.load(open('.claude-plugin/plugin.json')); assert d['userConfig']['cf_api_token']['sensitive']"`  -  sensitive config present
4. `bash scripts/validate.sh`  -  all 12 checks pass
5. `bash scripts/test_validate.sh`  -  all tests pass
6. `claude --plugin-dir .`  -  plugin loads, MCP server starts (requires CLOUDFLARE_API_TOKEN)
7. Manual: `/fling` on a static `index.html`  -  deploys via MCP tool

## Key Risks

| Risk | Severity | Mitigation |
|---|---|---|
| MCP tool name wrong → 0 tools available | CRITICAL | Naming verified against live `mcp__plugin_*` tools in system. Validate with `claude --plugin-dir .` |
| ND-JSON parsing fails | HIGH | Parse line-by-line, filter by `type` field |
| `uv` not on host | MEDIUM | Pre-flight check catches it. README documents install: `curl -LsSf https://astral.sh/uv/install.sh \| sh`. Fallback: `pip install mcp pydantic` + change .mcp.json command to `python3` |
| userConfig prompt bugs (#39455, #39827) | MEDIUM | Env var injection documented as alternative |
| 2KB keychain limit | LOW | CF token is ~40 chars |
