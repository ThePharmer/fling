# Fling Version Roadmap

> Last updated: 2026-05-26
> Architecture direction: Thick skill + thin MCP (now) → Thin skill + smart MCP (later) → MCP standalone (eventually)

---

## Version History

| Version | Theme | Status | Date |
|---------|-------|--------|------|
| V1 | Artifact → live URL | Superseded by V2 | 2026-05-11 |
| V2 | Bindings, lifecycle, detection | Implemented (spec never formally closed) | 2026-05-11 |
| V3 | MCP credential isolation | **Shipped** | 2026-05-19 |
| V3.1 | Flag pass-through (env, config, dry-run, etc.) | **Shipped** | 2026-05-26 |
| V3.2 | Tail & dev quality of life | **Shipped** | 2026-05-26 |
| V3.3 | Custom domains & routes | **Shipped** | 2026-05-26 |
| V3.4 | Formal closure | **Shipped** | 2026-05-26 |

---

## V3.x  -  Polish the Foundation

**Theme:** Make the existing 6 MCP tools production-grade before adding new ones.
**Architecture:** No structural changes. Skill stays thick, MCP stays thin.

### V3.1  -  Flag Pass-through

Add missing flags to existing MCP tools. Pure MCP server changes, no skill modifications.

| Priority | Change | Tool(s) | Effort |
|:--------:|--------|---------|--------|
| 1 | Add `env` parameter | All 6 tools | Low |
| 2 | Add `config` parameter | All 6 tools | Low |
| 3 | Add `dry_run` parameter | deploy_worker | Low |
| 4 | Add `name` parameter | rollback_worker, tail_worker | Low |
| 5 | Add `message` parameter | rollback_worker, preview_worker | Low |
| 6 | Add `keep_vars` parameter | deploy_worker | Low |
| 7 | Add `secrets_file` parameter | deploy_worker, preview_worker | Low |

**Why --env first despite the V2 deferral:** The V2 rationale was that auto-provisioning doesn't support env blocks. That's still true  -  but users with existing multi-environment configs can't use Fling at all today. Adding --env as a pass-through costs almost nothing and unblocks those users. The skill's scaffolding doesn't need to generate env blocks yet.

**Note on --env + auto-provisioning:** Wrangler's --x-provision doesn't work with `[env.*]` blocks (GitHub #11167, closed "not planned"). Users deploying with --env must have pre-created resources. The skill should warn about this when env is specified.

### V3.2  -  Tail & Dev Quality of Life

| Priority | Change | Tool(s) | Effort |
|:--------:|--------|---------|--------|
| 1 | Add `sampling_rate` parameter | tail_worker | Low |
| 2 | Add `ip_filter`, `header_filter` parameters | tail_worker | Low |
| 3 | Add `version_id` filter | tail_worker | Low |
| 4 | Add `persist_to` parameter | dev_worker | Low |
| 5 | Add `test_scheduled` parameter | dev_worker | Low |
| 6 | Add `log_level` parameter | dev_worker | Low |
| 7 | Configurable tail duration (default 10s) | tail_worker | Low |

### V3.3  -  Custom Domains & Routes

| Priority | Change | Location | Effort |
|:--------:|--------|----------|--------|
| 1 | Detect existing routes/custom_domains in wrangler config | Skill | Low |
| 2 | Display actual domain (not just workers.dev) in confirmation | Skill | Low |
| 3 | Add `routes` and `domain` parameters to deploy | deploy_worker | Low |
| 4 | Scaffold routes config for new projects (ask user) | Skill | Medium |

### V3.4  -  Formal Closure

- Update V2 spec status from "Draft" to "Superseded by V3"
- Check off V3 implementation plan items
- Update plugin.json version to 3.4.0
- Tag release

### V3.5  -  CF-Skills Hardening, Guardrails & Wrangler-Flag Fixes

*Shipped 2026-07-03 (branch `fling-v3.5`). Scope grew from a cloudflare/skills gap analysis plus the V4 journal's Session-1 findings (Open Question 1.13 resolved: fix shipped wrangler bugs here, not in V4).*

- Skill: DO/Queues/Vectorize/Workflows binding detection; `nodejs_compat` detection; observability scaffolding (makes `tail` useful); size pre-checks (assets limits + plan-aware script limit via `workers_tier` setting); `.dev.vars` guidance; Smart Placement gated on D1/DO; `secrets.required` scaffolding; R2 template drops `bucket_name` (journal 1.6); manual-only frontmatter cleanup (journal 1.16); pre-flight token check now advisory (journal 1.11)
- Server: protected-workers guardrail (`FLING_PROTECTED_WORKERS` refuses deploy-over/rollback/delete); auto-provisioned ID collection (`result.provisioned`); wrangler-flag fixes from journal 1.1–1.5 + 1.7 (delete `--force`/`--name`, `--no-x-autoconfig`, `--preview-alias`, dev `--tunnel` not `--remote`, stderr/stdout pipe draining + early-exit detection, kill+wait, positional rollback version, `targets` defaults to `[]`)
- Docs: README positioning vs official cloudflare/skills; verified scoped-token guidance; production-worker protection section

### Known Issues (from V3.x review)

| # | Severity | Issue | Status | Notes |
|:-:|----------|-------|--------|-------|
| 1 | HIGH | `deploy_worker` os.environ race condition under concurrent calls | **Fixed** | `run_wrangler` now accepts `extra_env` kwarg; deploy_worker no longer mutates global state |
| 2 | MEDIUM | No bounds validation on `sampling_rate` (0-1) or `duration` (>0) | **Fixed** | Added Pydantic `ge`/`le`/`gt` constraints |
| 3 | MEDIUM | V3.x flag-propagation tests are tautological (verify list.extend, not behavior) | **Fixed** | Replaced 66 repetitive tests with parametrized table-driven tests + 34 new behavioral gap/boundary/edge-case tests. Mutation score improved from 40% to ~80%. 2 tautological tests removed. |
| 4 | HIGH | `dev_worker` never kills the subprocess  -  leaks wrangler processes | Partial | V3.5 fixed the adjacent failure modes (pipe-fill freeze via stdout/stderr drains, startup-failure detection, kill+wait in run_wrangler). Process tracking/lifecycle management still deferred to V4 Phase A |
| 7 | HIGH | `delete_worker` used nonexistent `--yes` and positional `deployments list` arg | **Fixed (V3.5)** | Journal 1.1: now `--force` + `--name` |
| 8 | HIGH | `autoconfig=False` was a no-op after upstream made autoconfig default-on | **Fixed (V3.5)** | Journal 1.2: now passes `--no-x-autoconfig`; prevents non-interactive prompt stall |
| 9 | MEDIUM | `preview_alias` mapped to `--tag` (metadata) instead of `--preview-alias` | **Fixed (V3.5)** | Journal 1.3 |
| 10 | MEDIUM | `dev_worker` tunnel param passed `--remote` (production bindings) | **Fixed (V3.5)** | Journal 1.4: now `--tunnel` (Quick Tunnel) |
| 11 | MEDIUM | R2 template's `bucket_name` defeated auto-provisioning | **Fixed (V3.5)** | Journal 1.6: binding-only shape |
| 5 | LOW | `--yes` flag ordering inconsistent between rollback and delete | **Fixed** | Standardized: optional flags first, then `--yes` |
| 6 | LOW | Duration tests assert on return string, not `wait_for` timeout arg | **Fixed** | Tests now mock `asyncio.wait_for` and verify timeout value directly |

---

## V4  -  The Smart Server

**Theme:** Start moving intelligence into the MCP server. The skill begins to thin out.
**Architecture:** MCP server gains analysis and resource management tools. Skill delegates detection to MCP where available but retains fallback logic.

### V4.0  -  Project Analysis Tool

The foundational change. Add an `analyze_project` tool that does what the skill currently does via grep/cat:

```
analyze_project(path) → {
  deploy_type: "static" | "worker" | "spa" | "fullstack",
  entry_point: "src/index.ts",
  framework: "next" | "astro" | null,
  bindings: [{ type: "D1", name: "DB", confidence: "high" }],
  secrets: ["API_KEY", "AUTH_TOKEN"],
  cron: "*/5 * * * *" | null,
  existing_config: { ... } | null,
  warnings: ["AI binding detected  -  10K neurons/day free tier"]
}
```

**Why this matters:** Once detection lives in the MCP server, it's testable, portable, and consistent across clients. The skill can call this tool instead of doing ad-hoc grep/cat, and non-Claude-Code clients can use it too.

**File access model:** The server reads project files directly via Python (canonical MCP pattern  -  see Resolved Questions). Access restricted to project directory via CLI args or MCP Roots protocol.

**Skill change:** Hard cutover. Skill's grep-based detection is removed entirely. Skill calls `analyze_project` and uses the structured result to drive confirmation + scaffolding. Old detection logic stays in git as reference. **Cutover gate:** tests pass, every detection case covered, one successful e2e run.

### V4.1  -  Config Generation Tool

```
generate_config(name, deploy_type, bindings, ...) → wrangler.jsonc content
```

Moves scaffolding logic from skill templates into the MCP server. The skill calls this tool and writes the file, or the tool writes it directly.

### V4.2  -  Gradual Rollouts

| Change | Location | Effort |
|--------|----------|--------|
| Add `deploy_version` tool (traffic splitting) | MCP server | Medium |
| Add `list_versions` tool | MCP server | Low |
| Add `promote` subcommand routing | Skill | Low |

Completes the upload → split traffic → promote flow. `preview_worker` already does `versions upload`; this adds the deploy step.

### V4.3  -  Resource Management (D1, KV, R2)

| Change | Location | Effort |
|--------|----------|--------|
| `create_d1_database` tool | MCP server | Medium |
| `list_d1_databases` tool | MCP server | Low |
| `execute_d1_query` tool | MCP server | Medium |
| `create_kv_namespace` tool | MCP server | Medium |
| `list_kv_namespaces` tool | MCP server | Low |
| `create_r2_bucket` tool | MCP server | Medium |
| `list_r2_buckets` tool | MCP server | Low |

Closes the gap where Fling detects bindings but can't provision resources. The skill's scaffolding flow can now auto-create resources during deploy.

### V4.4  -  Additional Binding Detection

> **Note (2026-07-03):** V3.5 already added skill-side (grep-based) detection for Durable Objects, Queues, Vectorize, and Workflows. V4.4's job is now porting those signals into `analyze_project` (per the V4.0 hard cutover), plus the still-uncovered ones below (Service Bindings, Email).

Extend `analyze_project` to detect:

| Binding | Detection Signal | Effort |
|---------|-----------------|--------|
| Durable Objects | Class extends DurableObject, DurableObjectState type | Medium |
| Service Bindings | env.X.fetch() patterns, WorkerEntrypoint | Medium |
| Queues | env.X.send() / queue() handler | Low |
| Workflows | WorkflowEntrypoint extends, step.do() | Low |
| Email | email() handler | Low |

---

## V5  -  Thin Skill, Smart Server

**Theme:** The MCP server handles most logic. The skill is a trigger and UX layer.
**Architecture:** Skill is ~50 lines: trigger phrases, subcommand routing, and a thin confirmation wrapper around MCP tools.

### V5.0  -  Orchestration Tool

```
fling(target, options) → {
  analysis: { ... },
  proposed_config: "...",
  warnings: [...],
  confirmation_prompt: "Fling to my-app.workers.dev?"
}
```

A high-level tool that orchestrates analyze → scaffold → confirm. The skill just displays the result and asks for confirmation, then calls `deploy_worker`.

### V5.1  -  Pages Support

| Change | Location | Effort |
|--------|----------|--------|
| `deploy_pages` tool | MCP server | Medium |
| Pages project detection in `analyze_project` | MCP server | Medium |
| `pages_build_output_dir` scaffolding | MCP server | Low |

### V5.2  -  Observability Expansion

| Change | Location | Effort |
|--------|----------|--------|
| Configurable tail duration (already in 3.2) | MCP server | Done |
| `list_deployments` tool | MCP server | Low |
| `deployment_status` tool | MCP server | Low |
| Logpush configuration in scaffolding | MCP server | Medium |
| Observability config in `generate_config` | MCP server | Low |

### V5.3  -  TypeScript & DX

| Change | Location | Effort |
|--------|----------|--------|
| `generate_types` tool (wraps `wrangler types`) | MCP server | Low |
| Auto-suggest types generation after config changes | Skill | Low |
| `nodejs_compat` flag detection and scaffolding | MCP server | Medium |
| Compatibility flags recommendations | MCP server | Medium |

### V5.4  -  Environments in Scaffolding

Now that the MCP server is smart enough, add environment block generation:

| Change | Location | Effort |
|--------|----------|--------|
| `generate_config` supports env blocks | MCP server | Medium |
| Environment-aware resource provisioning | MCP server | High |
| Skill asks "Do you want staging + production?" during first scaffold | Skill | Low |

**Why wait until V5:** Auto-provisioning still won't work with env blocks. But by V5, the MCP server can create resources explicitly (V4.3) and wire them into env-specific config. The skill's question becomes actionable.

---

## V5.5  -  Optional HTTP Streamable Transport

**Theme:** Give security-conscious users real credential isolation by running the MCP server as a separate process.
**Architecture:** The MCP server supports both stdio (default) and HTTP Streamable transport. Users choose their security/convenience tradeoff.

### Why this matters

Stdio transport means the MCP server runs as the same Unix user as Claude Code. The API token is accessible via `/proc/<PID>/environ` and credential files (see `docs/threat-model.md`). HTTP Streamable running as a different user provides true process-level isolation  -  the LLM cannot read the token through any path.

### What ships

| Change | Effort | Notes |
|--------|--------|-------|
| Add `--transport http --port <port>` flag to server.py | Medium | Server already uses FastMCP which supports both transports |
| Document local HTTP Streamable setup (different user) | Low | `sudo -u fling-svc fling-mcp --transport http --port 9473` |
| Document `.mcp.json` config for HTTP mode | Low | `{ "type": "http", "url": "http://localhost:9473/mcp" }` |
| Document container-based setup (Docker) | Low | `docker run -v /project:/project:ro -e CLOUDFLARE_API_TOKEN=... fling-mcp` |
| Project file access in HTTP mode | Medium | Server reads files from `--project-dir` arg; client passes project path per-call |

### User choice

| Mode | Config | Security | Setup Effort |
|------|--------|----------|:------------:|
| **Stdio** (default) | `"command": "uv", "args": [...]` | Token hidden from happy path; same-user `/proc` exposure | Zero |
| **Local HTTP** (different user) | `"type": "http", "url": "http://localhost:9473/mcp"` | True process isolation; token not accessible by LLM | Medium (separate user, service setup) |
| **Container HTTP** | `"type": "http", "url": "http://localhost:9473/mcp"` | Full isolation; project files mounted read-only | Medium (Docker required) |

Stdio remains the default. HTTP Streamable is opt-in for users who need stronger isolation.

---

## V6+  -  MCP Standalone

**Theme:** The MCP server works without any skill. Any MCP client can "fling."
**Architecture:** Rich tool descriptions + MCP prompts replace the skill entirely. Supports both stdio and HTTP Streamable transports.

| Feature | Notes |
|---------|-------|
| MCP Prompts for guided flows | Replace skill's workflow orchestration |
| Self-contained tool descriptions | LLMs can discover the workflow from tool docs |
| Skill becomes optional shortcut | "fling this" trigger for Claude Code users |
| Registry publication | npm/PyPI package, MCP registry listing |
| CI/CD mode | Headless deployment without interactive confirmation |
| Containers, Workflows, Pipelines | Add as adoption grows |
| Client-brokered filesystem access | Adopt SEP-1708 when spec lands  -  remote server requests files through client |

---

## Priority Shift from Original Report

The original comparison report recommended priorities purely based on user impact. With the architectural direction factored in, priorities shift:

| Original # | Feature | New Priority | Reason for Change |
|:----------:|---------|:------------:|-------------------|
| 1 | --env on all tools | **Still #1** (V3.1) | Quick win, unblocks multi-env users |
| 2 | --config on all tools | **Still #2** (V3.1) | Quick win, same rationale |
| 3 | --dry-run on deploy | **Still #3** (V3.1) | Quick win |
| 4 | versions deploy | **Moved to V4.2** | Depends on list_versions; bundle with gradual rollout story |
| 5 | D1 create/list/execute | **Moved to V4.3** | Bundle with resource management; MCP server should own this |
| 6 | KV namespace create/list | **Moved to V4.3** | Same |
| 7 | R2 bucket create/list | **Moved to V4.3** | Same |
| 8 | Durable Objects detection | **Moved to V4.4** | Extend analyze_project, not the skill |
| 9 | wrangler types | **Moved to V5.3** | Nice-to-have, not blocking |
| 10 | Custom domains/routes | **Promoted to V3.3** | Low effort, high visibility, pure skill + flag work |
| NEW | analyze_project tool | **V4.0  -  top V4 priority** | Foundational for the architecture migration |
| NEW | generate_config tool | **V4.1** | Second foundational piece |

**The V3.x series is all quick wins**  -  flag pass-throughs and skill-level improvements. No architectural changes. Ship fast.

**V4 is the architectural pivot**  -  `analyze_project` is the single most important new tool because everything else builds on it.

---

## Resolved Questions

> Decided 2026-05-26. These were open questions that blocked V4 planning.

### 1. `analyze_project` file access: Direct reading via Python

MCP servers reading files directly is the **canonical pattern**  -  the official MCP filesystem server (maintained by Anthropic) does exactly this. MCP is currently a stateful protocol (mandatory init handshake), so "stateless" is not a constraint. The server will restrict file access to the project directory via CLI args or the MCP Roots protocol.

**Sources:** [MCP Architecture](https://modelcontextprotocol.io/docs/concepts/architecture), [Filesystem Server](https://github.com/modelcontextprotocol/servers/tree/main/src/filesystem), [Resources Spec](https://modelcontextprotocol.io/specification/latest/server/resources)

### 2. Skill detection cutover: Hard cutover at V4.0, no fallback

Strangler fig pattern says: remove the fallback when the new system has proven equivalence. But the old system (a prompt) is untestable by definition  -  keeping it as fallback undermines the migration. The old skill text stays in git as reference.

**Cutover gate:** Tests pass + MCP tools cover every detection case the skill described + one successful end-to-end run.

### 3. Resource auto-creation: Auto-create with confirmation

During deploy, if a binding references a resource that doesn't exist, offer to create it. User confirms each resource individually. Matches user expectations from wrangler's `--x-provision` but with explicit consent.

### 4. Skill testing: Wait for V4

The MCP server has 78 tests. The skill has zero. Since detection logic is moving to testable Python in V4, don't invest in testing the prompt layer. Test the Python implementation instead.

### 5. Publishing strategy: Still open

PyPI package? npm wrapper? MCP registry listing? Deferred until V5+ when the MCP server stands alone. Not blocking any current work.

> The four below were the V4 journal's Session-1 open questions (1.13–1.16). Decided by spec author 2026-07-03.

### 6. Wrangler-flag bug fixes: fixed in V3.5, not V4 (journal 1.13)

The journal's "V3.5 hotfix adds release overhead" objection became moot once the V3.5 branch existed for the cloudflare/skills hardening work. All five fixes (journal 1.1–1.5, 1.7) shipped in V3.5; V4 builds on a working server.

### 7. generate_config vs `wrangler setup`: keep generate_config for all (journal 1.14)

One code path, no extra subprocess, covers non-framework Workers/static plus binding/cron/secrets shapes `wrangler setup` doesn't. Revisit delegation in V5.

### 8. `secrets.required`: yes, emit it (journal 1.15)

Generated configs declare detected secret names as `secrets.required` — unset secrets become a clear deploy-time error instead of `undefined` in production. Values still never pass through the LLM (HC-1). Already scaffolded skill-side in V3.5 (template 7a); generate_config inherits it in V4.1.

### 9. Skill invocation: manual-only (journal 1.16)

`disable-model-invocation: true` stays — deploys are side-effectful and an explicit `/fling` is the intent. The unreachable `when_to_use` trigger list was removed from frontmatter in V3.5.
