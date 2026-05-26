# Fling V3: MCP Server for Secure Cloudflare Workers Deployment

## Problem

V2 uses `Bash(wrangler *)` with HC-1 defense-in-depth constraints. Research confirmed these are bypassable:
- Read tool has no hooks (`Read ~/.wrangler/config/default.toml` leaks OAuth tokens)
- `wrangler auth token --json` extracts credentials in one command (not blocked by HC-1)
- Shell variable expansion happens after hooks fire (scripts can bypass patterns)
- CLAUDE.md rules don't prevent leaks (confirmed by CVE-2025-59536, GitHub issues #58173, #44868, #11271)

The LLM should never have a path to the raw credential. An MCP server provides architectural isolation.

## Architecture

```
Claude Code ──MCP──► fling-mcp (has token) ──shell──► wrangler ──API──► Cloudflare
                     │
                     └─ token from: userConfig keychain, env var, or infra injection
                        never visible to LLM

Claude Code ──MCP──► bindings.mcp.cloudflare.com (OAuth, read-only)
                     └─ list workers, KV/D1/R2 CRUD, worker code inspection
```

## Credential Strategy

**Primary:** `userConfig` with `sensitive: true`  -  prompted at plugin install, stored in OS keychain (macOS/Windows) or `~/.claude/.credentials.json` with 0600 (headless Linux fallback).

**Security-conscious alternative (documented):** Users inject `CLOUDFLARE_API_TOKEN` via infrastructure wrapper before starting Claude Code:
- `pass show fling/cf-api-token | CLOUDFLARE_API_TOKEN=$(cat) claude`
- `op run --env-file=.env -- claude`
- `doppler run -- claude`
- CI: injected by platform (GitHub Actions secrets, etc.)

**MCP server credential resolution:** The server checks `CLOUDFLARE_API_TOKEN` in its own process env. The env var is populated by either `${user_config.cf_api_token}` injection from the plugin system, or by the user's infra wrapper. The server does not cascade or try multiple sources  -  it reads one env var.

## Plugin Structure

```
fling/
├── .claude-plugin/
│   └── plugin.json
├── .mcp.json
├── skills/
│   └── fling/
│       ├── SKILL.md                    ← updated: MCP tools instead of Bash(wrangler *)
│       └── references/
│           ├── deploy-templates.md     ← unchanged
│           ├── subcommands-tail.md     ← unchanged (wrangler commands now in MCP server)
│           ├── subcommands-rollback.md ← unchanged
│           ├── subcommands-delete.md   ← unchanged
│           ├── subcommands-preview.md  ← unchanged
│           └── subcommands-dev.md      ← unchanged
├── servers/
│   └── fling-mcp/
│       ├── server.py                   ← FastMCP server (6 tools)
│       └── requirements.txt           ← mcp>=1.0
├── scripts/
│   ├── validate.sh                    ← updated checks
│   └── test_validate.sh              ← updated tests
├── docs/
│   └── superpowers/specs/             ← design docs
└── README.md
```

## plugin.json

```json
{
  "name": "fling",
  "version": "3.0.0",
  "description": "Securely deploy to Cloudflare Workers. MCP-based credential isolation.",
  "author": { "name": "ThePharmer" },
  "homepage": "https://github.com/thepharmer/fling",
  "repository": "https://github.com/thepharmer/fling",
  "license": "MIT",
  "userConfig": {
    "cf_api_token": {
      "type": "string",
      "title": "Cloudflare API Token",
      "description": "Workers Scripts:Edit scope. Create at dash.cloudflare.com/profile/api-tokens. Leave blank if injecting via environment.",
      "sensitive": true
    }
  }
}
```

## .mcp.json

```json
{
  "mcpServers": {
    "fling-deploy": {
      "command": "python3",
      "args": ["${CLAUDE_PLUGIN_ROOT}/servers/fling-mcp/server.py"],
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

## MCP Server: 6 Write-Only Tools

Language: Python 3.10+ with official `mcp` SDK (FastMCP interface).

Each tool wraps a wrangler CLI command. The server holds `CLOUDFLARE_API_TOKEN` in its process env and passes it to wrangler. The LLM receives only structured results.

### Tool Definitions

#### 1. `deploy_worker`
- **Params:** `script_path` (str), `name` (str, optional), `autoconfig` (bool, optional)
- **Wraps:** `WRANGLER_OUTPUT_FILE_PATH=/tmp/fling-deploy-out.json wrangler deploy [script_path] [--name name] [--x-autoconfig]`
- **Returns:** `{ status, url, warnings[] }`  -  parsed from wrangler JSON output
- **Errors:** wrangler stderr verbatim + orphan resource warning if provisioning involved

#### 2. `tail_worker`
- **Params:** `worker_name` (str), `status_filter` (str, optional), `method_filter` (str, optional), `search` (str, optional)
- **Wraps:** `wrangler tail <worker_name> [--status error] [--method GET] [--search "string"]`
- **Returns:** streams log lines as they arrive (MCP notification pattern)
- **Note:** max 10 concurrent sessions per Worker. Server starts tail in background, returns immediately.

#### 3. `rollback_worker`
- **Params:** `version_id` (str, optional)
- **Wraps:** `wrangler rollback [version_id]`
- **Returns:** `{ status, rolled_back_to, warnings[] }`
- **Pre-flight:** server emits all 6 rollback warnings in the response before executing (unless `confirmed: true` param is passed)

#### 4. `delete_worker`
- **Params:** `worker_name` (str), `dry_run` (bool, default true)
- **Wraps:** `wrangler delete --name <worker_name> [--dry-run]`
- **Returns:** `{ status, affected_resources[], dry_run }`
- **Safety:** default is dry_run=true. LLM must explicitly pass dry_run=false. Server never auto-deletes KV/D1/R2.

#### 5. `preview_worker`
- **Params:** `preview_alias` (str, optional)
- **Wraps:** `wrangler versions upload [--preview-alias <alias>]`
- **Returns:** `{ version_id, preview_url, alias_url? }`

#### 6. `dev_worker`
- **Params:** `port` (int, default 8787), `tunnel` (bool, default false)
- **Wraps:** `wrangler dev [--port port] [--tunnel]`
- **Returns:** `{ status, url }`  -  starts in background, returns immediately
- **Note:** local only, no API token needed. Workers AI still bills neurons.

### Server Implementation (~200 lines)

```python
import asyncio
import json
import os
import sys
from mcp.server.fastmcp import FastMCP

mcp = FastMCP("fling-deploy")

async def run_wrangler(*args: str) -> tuple[str, str, int]:
    proc = await asyncio.create_subprocess_exec(
        "wrangler", *args,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        env={**os.environ},
    )
    stdout, stderr = await proc.communicate()
    return stdout.decode(), stderr.decode(), proc.returncode

@mcp.tool()
async def deploy_worker(script_path: str, name: str = "", autoconfig: bool = False) -> str:
    """Deploy a Cloudflare Worker via wrangler."""
    # Implementation: build args, call run_wrangler, parse output, return structured JSON
    ...

@mcp.tool()
async def tail_worker(worker_name: str, status_filter: str = "", method_filter: str = "", search: str = "") -> str:
    """Stream live logs from a deployed Worker."""
    ...

# ... remaining 4 tools follow same pattern

if __name__ == "__main__":
    if not os.environ.get("CLOUDFLARE_API_TOKEN"):
        print("CLOUDFLARE_API_TOKEN not set. Configure via plugin userConfig or environment.", file=sys.stderr)
        sys.exit(1)
    mcp.run(transport="stdio")
```

## SKILL.md Changes (V2 → V3)

### Frontmatter
```yaml
allowed-tools: >
  mcp__fling-deploy__deploy_worker
  mcp__fling-deploy__tail_worker
  mcp__fling-deploy__rollback_worker
  mcp__fling-deploy__delete_worker
  mcp__fling-deploy__preview_worker
  mcp__fling-deploy__dev_worker
  Bash(cat wrangler.toml)
  Bash(cat wrangler.jsonc)
  Bash(cat package.json)
  Bash(cat tsconfig.json)
  Bash(grep *)
  Bash(ls *)
```

### Pre-flight
Replace the 3 `!` backtick injections with a single check:
```
!`python3 -c "import os; print('AUTH_OK' if os.environ.get('CLOUDFLARE_API_TOKEN') else 'NO_TOKEN')" 2>/dev/null || echo "NO_PYTHON"`
```
- NO_PYTHON → tell user Python 3.10+ is required for fling-mcp
- NO_TOKEN → tell user to configure their CF API token via `/plugin` settings

Wrangler version detection and whoami parsing move into the MCP server's internal logic.

### Subcommand routing
Unchanged  -  still reads reference files for behavioral guidance.

### Deploy flow
Replace `wrangler deploy` bash commands with `deploy_worker` MCP tool call.
Binding detection (grep/cat local files) stays in the skill  -  it's code analysis, not API calls.
Config scaffolding stays in the skill  -  it writes local files.

### HC-1 constraints
Architecturally unnecessary with MCP isolation. Remove the explicit prohibited command list.
Keep the secret detection logic (env.X where X contains KEY/SECRET/TOKEN → "set in separate terminal") since that's about user guidance, not LLM restriction.

## Reference Files

Reference files are **unchanged**. They describe behavioral guidance (warnings, confirmation flows, gotchas) that the skill follows regardless of whether execution is via Bash or MCP tools. The wrangler commands in them serve as documentation of what the MCP server does internally.

## validate.sh Updates

### Modified checks:
- **Check 3:** plugin.json has `name` field ✓ (already updated in V2 fixes)
- **Check 3b (new):** plugin.json has `userConfig.cf_api_token` with `sensitive: true`
- **Check 10 (new):** `servers/fling-mcp/server.py` exists and is valid Python
- **Check 11 (new):** `.mcp.json` exists and is valid JSON with `fling-deploy` server

### Removed checks:
- HC-1 prohibited commands check becomes optional (defense-in-depth, not required)

## Documentation: Auth Setup Guide

Include in README.md:

### Quick start (desktop with keychain)
```
1. /plugin install thepharmer/fling
2. Enter your Cloudflare API token when prompted
3. /fling
```

### Headless Linux / servers
```
# Option A: pass (recommended)
apt install pass gnupg2
gpg --gen-key
pass init <gpg-key-id>
pass insert fling/cf-api-token

# Start Claude Code with token injected
CLOUDFLARE_API_TOKEN=$(pass show fling/cf-api-token) claude

# Option B: 1Password CLI
op run --env-file=.env -- claude

# Option C: Doppler
doppler run -- claude
```

### CI / containers
```yaml
# GitHub Actions example
- run: claude -p "/fling"
  env:
    CLOUDFLARE_API_TOKEN: ${{ secrets.CF_API_TOKEN }}
```

### Creating a scoped API token
1. Go to dash.cloudflare.com/profile/api-tokens
2. Create Custom Token
3. Permissions: Workers Scripts → Edit
4. (Optional) Account Resources: Include → specific account
5. Copy the token  -  you won't see it again

## Implementation Phases

### Phase 1: MCP Server (servers/fling-mcp/)
- [ ] `server.py` with 6 tools
- [ ] `requirements.txt`
- [ ] Unit tests for tool parameter validation
- [ ] Integration test: deploy a hello-world worker

### Phase 2: Plugin Restructuring
- [ ] Update `plugin.json` with `userConfig`
- [ ] Create `.mcp.json` with both servers
- [ ] Verify plugin loads with `claude --plugin-dir .`

### Phase 3: SKILL.md Update
- [ ] Switch `allowed-tools` to MCP tool names
- [ ] Replace pre-flight injections
- [ ] Update deploy flow to use MCP tools
- [ ] Keep binding detection (grep/cat) as-is
- [ ] Keep config scaffolding as-is
- [ ] Remove HC-1 prohibited command list
- [ ] Keep secret detection guidance

### Phase 4: Validation & Tests
- [ ] Update `validate.sh` with new checks
- [ ] Update `test_validate.sh`
- [ ] End-to-end test: install plugin, configure token, deploy worker

### Phase 5: Documentation
- [ ] README.md: auth setup guide (desktop, headless, CI)
- [ ] README.md: scoped token creation guide
- [ ] README.md: architecture diagram

## Prerequisites
- Python 3.10+ on the host
- `pip install mcp` or `uv add mcp`
- wrangler installed globally or in PATH
- Cloudflare API token with Workers Scripts:Edit scope

## Risks

| Risk | Severity | Mitigation |
|------|----------|------------|
| Python not available on host | HIGH | Document prerequisite. Consider TypeScript fallback. |
| `userConfig` plaintext fallback on headless Linux | MEDIUM | Document `pass`/`op run`/`doppler run` alternative. |
| MCP server process crash loses wrangler context | LOW | Each tool call is stateless  -  re-run is safe. |
| Official CF MCP server OAuth requires browser | LOW | Works in most dev environments. Skip for CI. |
| wrangler version incompatibility | LOW | Server checks `wrangler --version` internally. |
| 2KB keychain limit with multiple plugins | LOW | CF token is ~40 chars  -  well within limit. |

## References
- [Claude Code Plugins Reference  -  userConfig](https://code.claude.com/docs/en/plugins-reference)
- [MCP Python SDK  -  FastMCP interface](https://github.com/modelcontextprotocol/python-sdk)
- [Cloudflare API Token Permissions](https://developers.cloudflare.com/fundamentals/api/reference/permissions/)
- [CVE-2025-59536  -  Claude Code credential exfiltration](https://research.checkpoint.com/2026/rce-and-api-token-exfiltration-through-claude-code-project-files-cve-2025-59536/)
- Fling V2 Design Spec: `docs/superpowers/specs/2026-05-11-fling-v2-design.md`
- Fling V2 Implementation Plan: `docs/superpowers/specs/2026-05-11-fling-v2-implementation-plan.md`
