# Fling Threat Model

> Last updated: 2026-05-26
> Covers: V3 (MCP credential isolation via stdio transport)

---

## Architecture

```
User's machine
├── Claude Code (LLM client)
│   ├── Reads/writes project files via Read/Edit/Bash tools
│   ├── Spawns MCP server as child process (stdio transport)
│   └── Communicates with MCP server via stdin/stdout (JSON-RPC)
│
├── fling-mcp (MCP server process)
│   ├── Inherits CLOUDFLARE_API_TOKEN from env (injected by Claude Code from userConfig)
│   ├── Runs wrangler commands as subprocesses
│   ├── Returns structured JSON results (never includes token)
│   └── Runs as SAME Unix user as Claude Code
│
└── wrangler (Cloudflare CLI)
    ├── Uses CLOUDFLARE_API_TOKEN to authenticate
    └── Deploys to Cloudflare Workers API
```

## What the MCP server protects against

The V3 MCP architecture removes the Cloudflare API token from the LLM's "happy path"  -  during normal operation, the token never appears in:

- Tool call arguments (LLM sends structured parameters like `script_path`, `name`)
- Tool call responses (server returns deploy URLs, version IDs, log lines)
- Wrangler stdout/stderr passed back to the LLM
- Any file the LLM reads during the skill's detection/scaffolding flow

### Threats mitigated

| Threat | V2 (Bash) | V3 (MCP) | Notes |
|--------|:---------:|:--------:|-------|
| `echo $CLOUDFLARE_API_TOKEN` | Leaks | **Blocked** | Token not in Claude Code's env |
| `wrangler auth token --json` | Leaks | **Blocked** | LLM doesn't call wrangler directly |
| Token in Bash tool output | Likely | **Mitigated** | MCP returns structured data, not raw stdout |
| `cat .env` / `cat .dev.vars` | Leaks if present | Same risk | Token might be in project files (user error) |
| Accidental exposure in conversation | Likely | **Mitigated** | Token is never in the message flow |
| Casual prompt injection | Easy | **Harder** | Attacker must know the side-channel paths below |

## What the MCP server does NOT protect against

The MCP server and Claude Code run as the **same Unix user** on the **same machine**. There is no process-level isolation.

### Remaining attack vectors

#### 1. /proc filesystem (CRITICAL)

```
# LLM can discover the MCP server PID:
Bash(ps aux | grep fling)

# Then read its environment, which contains the token:
Read /proc/<PID>/environ
# or
Bash(cat /proc/<PID>/environ)
```

`/proc/<PID>/environ` is readable by the process owner (same UID). Since Claude Code and the MCP server run as the same user, this is always accessible.

**Mitigation status:** None. The Read tool has no PreToolUse hooks (documented in project CLAUDE.md). Bash hooks could block `cat /proc/*/environ` patterns but this is bypassable via Read.

#### 2. Credential storage file (HIGH on headless Linux)

On desktop (macOS/Windows), `userConfig` with `sensitive: true` stores secrets in the OS keychain. But on headless Linux:

```
Read ~/.claude/.credentials.json
```

Falls back to plaintext JSON with 0600 permissions. The LLM runs as the same user, so it can read this file.

**Mitigation status:** None. No Read hooks exist.

#### 3. MCP server source code inspection (LOW)

```
Read ${CLAUDE_PLUGIN_ROOT}/servers/fling-mcp/server.py
Read ${CLAUDE_PLUGIN_ROOT}/.mcp.json
```

These reveal the architecture (env var name, how token is passed) but not the token value itself. However, they provide the knowledge needed to exploit vectors 1 and 2.

**Mitigation status:** Low risk. Source code doesn't contain secrets.

#### 4. Wrangler config files (MEDIUM)

```
Read ~/.wrangler/config/default.toml
```

If the user has also authenticated wrangler via `wrangler login` (OAuth), the OAuth refresh token is stored here. This is independent of Fling's MCP architecture.

**Mitigation status:** Not Fling's responsibility, but worth documenting. Users should prefer API tokens over OAuth for Fling.

#### 5. Process memory (THEORETICAL)

Reading `/proc/<PID>/mem` requires ptrace permissions (typically root or same user with `YAMA` disabled). On most Linux systems with default security, this is not exploitable by the LLM.

**Mitigation status:** Blocked by default kernel security on most systems.

## Threat summary

| Vector | Severity | Exploitable by LLM? | Mitigation |
|--------|----------|:--------------------:|------------|
| `/proc/<PID>/environ` | Critical | Yes (same user, no Read hooks) | None currently |
| `~/.claude/.credentials.json` | High (headless only) | Yes (same user, no Read hooks) | Desktop users get OS keychain |
| Token in project `.env` files | Medium | Yes | User education; skill warns about secrets |
| `~/.wrangler/config/default.toml` | Medium | Yes | Not Fling's attack surface |
| `/proc/<PID>/mem` | Low | Usually no (kernel protections) | Default YAMA ptrace_scope |
| MCP protocol leakage | None | No | Token never in MCP responses |

## Security model characterization

**V3's MCP architecture is defense-in-depth against accidental exposure, not a security boundary against a determined adversary.**

The key improvement over V2: the token is never encountered during normal LLM operation. This eliminates the most common leak scenarios (Bash output, wrangler stdout, conversation context). A prompt injection attack would need specific knowledge of the `/proc` filesystem or credential file locations to extract the token.

This matches the security posture of most MCP servers in the ecosystem  -  stdio transport assumes same-user trust.

## Paths to stronger isolation

### Option A: Local HTTP Streamable server running as a different user

```
# MCP server runs as dedicated user 'fling-svc':
sudo -u fling-svc fling-mcp --port 9473

# Claude Code connects via HTTP:
{ "type": "http", "url": "http://localhost:9473/mcp" }
```

**Provides:**
- `/proc/<PID>/environ` not readable (different UID)
- Credential file not accessible (different home directory)
- True process-level isolation

**Requires:**
- Separate user account setup
- The MCP server needs read access to project files (group permissions or bind mount)
- More complex installation

**Status:** Researching feasibility. See open question below.

### Option B: Container isolation

```
docker run -v /path/to/project:/project:ro \
  -e CLOUDFLARE_API_TOKEN=$(pass show fling/cf-api-token) \
  fling-mcp
```

**Provides:**
- Full process isolation (separate PID namespace)
- Token only accessible inside container
- Project files mounted read-only

**Requires:**
- Docker installed
- Container image built and maintained
- Volume mount complexity for project files
- Wrangler installed inside container

**Status:** Viable for security-conscious users. Not the default path.

### Option C: Client-brokered filesystem access (future MCP spec)

SEP-1708 proposes a model where remote MCP servers request file operations (`files/read`, `files/write`) through the client, which brokers access. This would allow an HTTP Streamable server to access local files without direct filesystem access.

**Status:** Proposal stage. Not yet in MCP spec.

### Option D: Read/Glob tool hooks (Claude Code enhancement)

Adding PreToolUse hooks for Read and Glob tools would allow blocking access to sensitive paths like `/proc/*/environ` and `~/.claude/.credentials.json`.

**Status:** Documented as a gap in project CLAUDE.md. Depends on Claude Code adding hook support for these tools.

## Recommendations

### For V3.x (current)

1. **Document the limitations honestly** (this file)
2. **Recommend API tokens over OAuth**  -  API tokens are scoped; OAuth tokens are broad
3. **Recommend minimum-permission API tokens**  -  Workers only, not Global API Key
4. **Advise security-conscious users** to inject tokens via `pass`/`op run`/`doppler run` rather than `userConfig` on headless Linux

### For V4+

5. **Investigate Option A** (local HTTP Streamable as different user)  -  could provide real isolation with moderate complexity
6. **Offer Option B** (container mode) as a documented alternative for enterprise/security-conscious deployments
7. **Monitor SEP-1708**  -  client-brokered filesystem access would be ideal for Fling's architecture

### Not recommended

- Trying to block `/proc` access via prompt instructions (CLAUDE.md rules are not a security boundary  -  confirmed by CVE-2025-59536)
- Encrypting the token at rest and decrypting in the MCP server (same-user key access makes this security theater)
- Custom ptrace protections (too platform-specific, fragile)
