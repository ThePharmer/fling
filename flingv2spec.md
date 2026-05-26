# Fling  -  V2 Spec

> Expand Fling from "artifact → live URL" to "artifact → live app with storage, AI, and lifecycle management."

**Status:** Superseded by V3
**Date:** 2026-05-11
**Depends on:** None (V1 files exist but are unreleased  -  this spec supersedes V1)
**Platform:** Claude Code skill (plugin distribution)
**Runtime:** Cloudflare Workers via Wrangler

---

## Table of Contents

1. [Purpose](#purpose)
2. [Glossary](#glossary)
3. [V2 Scope Rule](#v2-scope-rule)
4. [Hard Constraints](#hard-constraints)
5. [Skill Architecture  -  Progressive Disclosure](#skill-architecture--progressive-disclosure)
6. [Pre-flight Enhancements](#pre-flight-enhancements)
7. [Feature Specs  -  Critical](#feature-specs--critical)
8. [Feature Specs  -  High](#feature-specs--high)
9. [Feature Specs  -  Medium](#feature-specs--medium)
10. [Error Taxonomy](#error-taxonomy)
11. [Config Schema  -  Named Constants](#config-schema--named-constants)
12. [Known Constraints from V1](#known-constraints-from-v1)
13. [Testing Strategy](#testing-strategy)
14. [Success Criteria](#success-criteria)
15. [What Is NOT V2](#what-is-not-v2)
16. [Open Questions](#open-questions)

---

## Purpose

V1 Fling deploys static files and simple Worker scripts to a `workers.dev` URL. That covers the "make this live" use case but stops short of anything requiring state, scheduled execution, AI inference, or lifecycle management.

V2 extends Fling so that Claude Code sessions producing apps with databases, cron jobs, or AI features can deploy them just as frictionlessly. V2 also adds lifecycle commands (tail, rollback, teardown, preview) so users aren't stranded after their first deploy.

---

## Glossary

| Term | Definition |
|------|-----------|
| **Binding** | A Wrangler config entry that connects a Worker to a Cloudflare resource (KV, D1, R2, AI). Declared in `wrangler.jsonc`, resolved at deploy time. |
| **Auto-provisioning** | Wrangler v4.45+ feature: omit a resource ID from a binding and Wrangler creates the resource on deploy, writing the ID back to config. Open beta. |
| **Neuron** | Cloudflare's GPU-compute billing unit for Workers AI inference. 10,000/day free. |
| **Progressive disclosure** | Skill architecture pattern: SKILL.md contains routing logic; detailed instructions live in `references/` files loaded on demand. Minimizes context token cost. |
| **Subcommand** | The first positional argument to `/fling` that selects a mode: `tail`, `rollback`, `delete`, `preview`, `dev`. Absence defaults to deploy. |
| **Tier** | Cloudflare account plan: Free or Paid (Workers Paid). Determines resource limits. |

---

## V2 Scope Rule

V1's rule was: "If it's not required to go from artifact to live URL, it's not V1."

V2's rule: **If it can't be auto-scaffolded with zero pre-setup by the user (beyond `wrangler login`), it's not V2.** Auto-provisioning is the enabler  -  features that require manual resource creation via the CF dashboard are deferred to V3.

Exception: secrets always require user action outside Claude Code (hard constraint).

---

## Hard Constraints

### HC-1: Secrets Never Pass Through the LLM

Everything in the Claude Code conversation  -  including `!` backtick output, Bash tool results, and user input  -  is visible to the model and potentially logged. Secret values (API keys, tokens, passwords, connection strings) must NEVER flow through the skill in any form.

**The skill's role is detection and instruction only:**
1. Detect that secrets are needed (scan code for `env.SECRET_NAME` patterns)
2. Tell the user which secrets are needed
3. Tell them to run `wrangler secret put SECRET_NAME` in a **separate terminal**
4. Never offer to run the command, accept values as input, read `.env` files, or echo environment variables
5. Never run `printenv`, `env`, `cat .env`, or any command that surfaces secret values

**Prohibited commands in the skill:**
- `cat .env*`, `cat *.env`
- `printenv`, `env`, `set` (shell)
- `wrangler secret put` (interactive  -  value enters conversation if run via Bash tool)
- `echo $SECRET_*`, `echo $API_*`, `echo $DB_*`
- Any command piping secret values through stdout

**Defense-in-depth (recommended, not required for V2):** A PostToolUse hook (v2.1.121+) can scan Bash stdout for secret-pattern regexes and replace matches with `[REDACTED]` via `updatedToolOutput`. Document this in the README as optional hardening.

### HC-2: Warn Before Billing

Any feature with billing implications beyond the free tier must surface a warning before deploy. The user must confirm. Features with billing implications:
- Workers AI (local dev always bills; 10K neurons/day free then $0.011/1K)
- KV writes beyond 1K/day (free tier)
- D1 queries beyond free tier limits
- R2 Class A operations beyond 1M/month

---

## Skill Architecture  -  Progressive Disclosure

### Directory Structure

```
fling/
├── skills/
│   └── fling/
│       ├── SKILL.md                              # Routing logic + core deploy flow
│       └── references/
│           ├── wrangler-templates.md              # V1: static + worker config templates
│           ├── binding-templates.md               # V2: KV, D1, R2, AI binding templates
│           ├── subcommands-tail.md                # V2: /fling tail instructions
│           ├── subcommands-rollback.md            # V2: /fling rollback instructions
│           ├── subcommands-delete.md              # V2: /fling delete instructions
│           ├── subcommands-preview.md             # V2: /fling preview instructions
│           ├── subcommands-dev.md                 # V2: /fling dev instructions
│           ├── cron-templates.md                  # V2: cron trigger config + gotchas
│           └── spa-templates.md                   # V2: SPA + full-stack config
├── .claude-plugin/
│   └── plugin.json
└── README.md
```

### Routing Logic in SKILL.md

The SKILL.md body stays lean  -  it handles:
1. Pre-flight checks (wrangler, auth, version, tier)
2. Subcommand routing (if first arg is a known subcommand, read the reference file)
3. Core deploy flow (V1 behavior, enhanced with binding detection)

```
If $target is one of: tail, rollback, delete, preview, dev
  → Read ${CLAUDE_SKILL_DIR}/references/subcommands-$target.md and follow those instructions
Otherwise
  → Continue with deploy flow (V1 behavior + V2 enhancements)
```

### Token Budget

- SKILL.md body: target ≤ 200 lines (routing + core deploy)
- Each reference file: target ≤ 100 lines
- Only 1 reference file loads per invocation (the relevant subcommand or template)
- `description` + `when_to_use` combined: ≤ 1,536 characters (Claude Code hard cap)

---

## Pre-flight Enhancements

V1 pre-flight checks wrangler existence and auth. V2 adds version detection, tier detection, and subdomain resolution.

### Wrangler Version Detection

```
!`wrangler --version 2>/dev/null | grep -oP '\d+\.\d+\.\d+' || echo "UNKNOWN"`
```

Features gated by version:

| Feature | Minimum Wrangler Version | Fallback |
|---------|-------------------------|----------|
| Auto-provisioning (KV/D1/R2) | 4.45.0 | Tell user to create resources manually via `wrangler kv namespace create` etc. |
| Preview aliases | 4.21.0 | Use version-prefixed preview URLs (no stable alias) |
| Framework autoconfig | 4.55.0 | Generate `[build]` config manually |
| `run_worker_first` array patterns | 4.20.0 | Use boolean `run_worker_first = true` |
| Static asset file count 100K | 4.34.0 | Limit to 20K files (free tier default) |

If version is UNKNOWN, proceed with V1 behavior only and warn: "Couldn't detect wrangler version. Some V2 features may not be available."

### Account Tier Detection

```
!`wrangler whoami --json 2>/dev/null`
```

Parse the JSON output for account type. The `account` object includes plan information. If plan detection fails, assume free tier (conservative).

Surface tier-relevant warnings during deploy:

| Tier | Warning Triggers |
|------|-----------------|
| Free | Cron trigger added (10ms CPU limit), D1 binding (50 queries/invocation limit, 500MB DB cap), Workers AI (10K neurons/day hard cap, no overage  -  just stops), KV (1K writes/day) |
| Paid | Workers AI overage pricing ($0.011/1K neurons) |

Format: "Free tier detected. Your cron Worker has a 10ms CPU limit per invocation  -  most meaningful work needs a paid plan ($5/mo)."

### Subdomain Resolution

Extract the actual workers.dev subdomain from `wrangler whoami --json` output so the confirmation step shows the real URL:

```
https://my-app.pharmer.workers.dev
```

Instead of the V1 placeholder:

```
https://<name>.<subdomain>.workers.dev
```

---

## Feature Specs  -  Critical

### Auto Resource Provisioning

**What:** Omit resource IDs from binding configs; Wrangler creates resources on deploy and writes IDs back to `wrangler.jsonc`.

**Status:** Open beta (Wrangler v4.45.0+, October 2025).

**Supported resources:** KV namespaces, D1 databases, R2 buckets. NOT supported: Workers AI bindings (no resource to provision), Durable Objects, Queues, Hyperdrive.

**Skill behavior:**
1. When scaffolding a `wrangler.jsonc` with bindings, omit `id`/`database_id` fields
2. On deploy success, Wrangler mutates the config file  -  inform the user: "Wrangler created your [KV/D1/R2] resources and updated wrangler.jsonc with their IDs. Commit this file."
3. If deploy fails mid-provisioning, warn: "Some resources may have been created but deploy failed. Check your Cloudflare dashboard for orphaned resources."

**Restrictions:**
- Top-level bindings only. Does NOT work with `env.*` blocks (GitHub issue #11167, closed "not planned"). Fling V2 does not use environment blocks.
- Opt-out: user can add `--no-x-provision` to the deploy command

**Config precedence:** If a binding already has an ID, auto-provisioning is skipped for that binding. Existing resources are used as-is.

---

## Feature Specs  -  High

### Binding Detection and Scaffolding

**What:** When deploying a Worker script, scan the code for binding references and auto-add them to `wrangler.jsonc`.

**Detection patterns:**

| Binding | Code Pattern | Config Generated |
|---------|-------------|-----------------|
| KV | `env.KV`, `env.CACHE`, `env.STORE` or any `env.X` with `.get()`/`.put()`/`.list()` calls | `"kv_namespaces": [{ "binding": "X" }]` |
| D1 | `env.DB`, `env.DATABASE` or any `env.X` with `.prepare()`/`.exec()`/`.batch()` calls | `"d1_databases": [{ "binding": "X", "database_name": "..." }]` |
| R2 | `env.BUCKET`, `env.STORAGE` or any `env.X` with `.put()`/`.get()`/`.delete()` + `.body`/`.arrayBuffer()` | `"r2_buckets": [{ "binding": "X", "bucket_name": "..." }]` |
| AI | `env.AI` or any `env.X` with `.run()` on a model string `@cf/` | `"ai": { "binding": "X" }` |
| Secrets | `env.API_KEY`, `env.SECRET_*`, `env.TOKEN`, `env.*_KEY`, `env.*_SECRET` | No config  -  trigger HC-1 secrets flow |

**Behavior:**
1. If no `wrangler.jsonc` exists and the skill is scaffolding one, add detected bindings to the generated config
2. If `wrangler.jsonc` already exists, do NOT modify it  -  inform the user which bindings appear to be missing
3. Read templates from `${CLAUDE_SKILL_DIR}/references/binding-templates.md`
4. For AI bindings, display billing warning (HC-2) before adding

**Secret detection heuristic:** Any `env.X` reference where X contains KEY, SECRET, TOKEN, PASSWORD, CREDENTIAL, or AUTH (case-insensitive) triggers the secrets flow. Prefer false positives (warning about a non-secret) over false negatives (missing a real secret).

### Build Step Integration

**What:** Detect projects with a build step and configure `[build]` in `wrangler.jsonc`, or use `--x-autoconfig` for supported frameworks.

**Detection logic:**
1. Check `package.json` for framework indicators:
   - `dependencies` or `devDependencies` containing: `next`, `astro`, `@sveltejs/kit`, `nuxt`, `vite`, `@angular/core`, `react-router`, `solid-start`, `@tanstack/start`
2. If framework detected AND wrangler ≥ 4.55.0: suggest `wrangler deploy --x-autoconfig`
3. If framework detected AND wrangler < 4.55.0: generate `[build]` block with `npm run build`
4. **Exception  -  Vite plugin:** If `@cloudflare/vite-plugin` is in dependencies, do NOT generate a `[build]` block (the plugin handles builds internally)
5. If `package.json` has a `build` script but no recognized framework: generate `[build]` with `npm run build`
6. If no `package.json` or no `build` script: skip (V1 behavior)

**Config generated:**
```jsonc
{
  "build": {
    "command": "npm run build",
    "cwd": ".",
    "watch_dir": "src"
  }
}
```

**Gotchas to surface:**
- Build timeout: 20 minutes hard limit
- Monorepo: Wrangler only sees the directory where `wrangler deploy` runs  -  workspace-root dependencies may not resolve. Warn if `workspaces` field exists in `package.json`.

### SPA / Full-Stack Static Assets

**What:** Enhanced static asset configuration for single-page applications and full-stack Workers (static frontend + API backend).

**Detection logic:**
1. If deploying a `dist/` or `build/` directory AND `package.json` contains a SPA framework (React, Vue, Svelte, Angular): default to SPA mode
2. If the project has both static assets AND a Worker script with API routes: suggest full-stack mode

**SPA mode config:**
```jsonc
{
  "assets": {
    "directory": "{{ASSET_DIR}}",
    "not_found_handling": "single-page-application"
  }
}
```

**Full-stack mode config:**
```jsonc
{
  "assets": {
    "directory": "{{ASSET_DIR}}",
    "not_found_handling": "single-page-application",
    "run_worker_first": ["/api/*"]
  }
}
```

**Critical gotcha  -  navigation request bypass:** For `compatibility_date` ≥ 2025-04-01, browser navigation requests (`Sec-Fetch-Mode: navigate`) bypass the Worker and serve `index.html` directly. This means:
- Browser navigating to `/api/date` serves the SPA shell, NOT the API
- API routes only work for `fetch()` calls (non-navigation requests)
- OAuth callbacks that redirect to a Worker route will fail

Add a comment to generated `wrangler.jsonc`:
```jsonc
// NOTE: Browser navigation requests bypass the Worker and serve index.html directly.
// API routes work for fetch() calls but not direct browser navigation.
// If you need Worker processing for all requests, add the compat flag:
// "compatibility_flags": ["assets_navigation_has_no_effect"]
```

### Cron Triggers

**What:** Deploy Workers that run on a schedule.

**Detection logic:**
1. If the Worker script contains a `scheduled()` export handler, prompt: "This Worker has a scheduled handler. Add a cron trigger?"
2. If the user provides a cron expression via argument (e.g., `/fling --cron "*/5 * * * *"`), add it

**Config generated:**
```jsonc
{
  "triggers": {
    "crons": ["{{CRON_EXPRESSION}}"]
  }
}
```

**Gotchas to surface:**
- Free tier: 10ms CPU limit per invocation  -  warn that most meaningful work requires a paid plan
- Non-standard weekday numbering: 1=Sunday through 7=Saturday (not Unix 0=Sunday). Add comment to generated config.
- 5 cron triggers per account on free tier
- Changes take up to 15 minutes to propagate
- Local testing: `wrangler dev --test-scheduled` exposes `/__scheduled` endpoint

### Workers AI Binding

**What:** Add AI inference capability to a Worker.

**Config generated:**
```jsonc
{
  "ai": { "binding": "AI" }
}
```

**Mandatory warnings (HC-2):**
1. "Workers AI billing: local dev (`wrangler dev`) always hits the live API. Every `wrangler dev` session consumes your 10,000 neuron/day free allowance."
2. Free tier: "When neurons are exhausted, AI calls return errors  -  no graceful degradation."
3. Paid tier: "Overage is $0.011 per 1,000 neurons."

**Model name validation:** If code references a model string, verify it starts with `@cf/`. Common models: `@cf/meta/llama-3.1-8b-instruct`, `@cf/baai/bge-base-en-v1.5` (embeddings), `@cf/stabilityai/stable-diffusion-xl-base-1.0` (image gen).

### Tail / Logs

**What:** Stream real-time logs from a deployed Worker.

**Subcommand:** `/fling tail [worker-name]`

**Reference file:** `references/subcommands-tail.md`

**Behavior:**
1. If `worker-name` is omitted, use the `name` field from `wrangler.jsonc` / `wrangler.toml` in the current directory
2. Run: `wrangler tail <worker-name>`
3. Optional filters: `--status error`, `--method GET|POST`, `--search "string"`

**Gotchas:**
- Max 10 concurrent tail sessions per Worker
- High-traffic Workers enter sampling mode (some logs dropped)
- WebSocket handler logs are buffered until client disconnects  -  useless for live debugging of WS connections
- Tell user to press Ctrl+C to stop

---

## Feature Specs  -  Medium

### Preview Deployments

**What:** Upload a Worker version without deploying to production. Returns a preview URL for testing.

**Subcommand:** `/fling preview`

**Reference file:** `references/subcommands-preview.md`

**Behavior:**
1. Run: `wrangler versions upload`
2. Parse output for version ID and preview URL
3. Display: "Preview live at <VERSION_PREFIX>-<WORKER_NAME>.<SUBDOMAIN>.workers.dev"
4. If wrangler ≥ 4.21.0, offer: "Create a stable preview alias? (e.g., `staging-my-app`)"

**Promoting to production:** "To deploy this version to production, run `/fling` or `wrangler versions deploy <version-id>@100%`"

**Restrictions:**
- Preview URLs only work on `.workers.dev`, not custom domains
- No log support (`wrangler tail` doesn't work on preview versions)
- Incompatible with Durable Objects
- ES Modules syntax only (no Service Worker syntax)

### Rollback

**What:** Revert to a previous Worker version.

**Subcommand:** `/fling rollback [version-id]`

**Reference file:** `references/subcommands-rollback.md`

**Behavior:**
1. If no version-id: roll back to the version before the latest
2. If version-id provided: roll back to that specific version
3. Run: `wrangler rollback [version-id]`
4. Display: "Rolled back to version <id>. Code reverted, but routes/triggers and resource data are unchanged."

**Critical warnings:**
- Routes and cron triggers are NOT rolled back  -  only code
- KV/D1/R2 data is NOT reverted
- Secret values are NOT reverted (current secrets apply to rolled-back code)
- Blocked if Durable Object migrations occurred between versions
- Blocked if rolled-back code references a deleted resource
- 100 versions retained

### Teardown

**What:** Delete a deployed Worker and optionally its associated resources.

**Subcommand:** `/fling delete [worker-name]`

**Reference file:** `references/subcommands-delete.md`

**Behavior:**
1. Run: `wrangler delete --dry-run` first to show what will be affected
2. Display: "This will delete Worker '<name>' and cannot be undone."
3. List associated resources (KV namespaces, D1 databases, R2 buckets) that will NOT be auto-deleted
4. Ask: "Delete Worker '<name>'? Associated resources (KV/D1/R2) will remain and must be deleted separately. (y/n)"
5. On confirm: `wrangler delete`
6. Post-delete: "Worker deleted. To also delete associated resources, run these in a separate terminal:" followed by the specific `wrangler kv namespace delete`, `wrangler d1 delete`, `wrangler r2 bucket delete` commands

**Why not auto-delete resources:** Resources may be shared across Workers. Deleting them could break other deployments. Always require explicit user action.

**Custom domain cleanup:** "Note: Custom domain DNS records are NOT automatically cleaned up. Remove them via the Cloudflare dashboard."

### Custom Domains

**What:** Map a custom domain to a deployed Worker.

**Not a subcommand**  -  integrated into the deploy flow as an option.

**Behavior:**
1. After successful deploy, if user passed `--domain app.example.com`: add route to `wrangler.jsonc` and redeploy
2. Config addition:
   ```jsonc
   "routes": [{ "pattern": "app.example.com", "custom_domain": true }]
   ```
3. Validation: domain must be on a Cloudflare zone (using CF nameservers). If validation fails: "Custom domains require the domain to be on Cloudflare's nameservers. Add your domain at dash.cloudflare.com first."

**Gotchas to surface:**
- TLS provisioning can take minutes to hours (rarely, days)
- No wildcard domain support  -  each hostname needs a separate route entry
- CAA DNS records can block certificate issuance
- DNS records are NOT cleaned up on `wrangler delete`

### Dev Server

**What:** Start a local development server with simulated bindings.

**Subcommand:** `/fling dev`

**Reference file:** `references/subcommands-dev.md`

**Behavior:**
1. Run: `wrangler dev`
2. Display: "Dev server running at http://localhost:8787"
3. Optional: `--tunnel` flag creates a public `trycloudflare.com` URL for sharing

**Gotchas:**
- Workers AI: local dev always hits the live API (no local simulation)  -  bills neurons
- Port 8787 conflicts: no auto-fallback. If port is in use, suggest `--port 8788`
- Quick Tunnel (`--tunnel`) is unreliable  -  QUIC timeouts, DNS failures. Not suitable for production-like sharing.
- KV/D1/R2 are simulated locally by default (data does not persist to Cloudflare)

---

## Error Taxonomy

| Error | Source | Recoverable? | Skill Response |
|-------|--------|-------------|----------------|
| Wrangler not found | Pre-flight | No | "Run `npm i -g wrangler` and try again." Stop. |
| Not authenticated | Pre-flight | No | "Run `wrangler login` in your terminal first." Stop. |
| Wrangler version too old for feature | Pre-flight | Conditional | Disable the feature, warn, continue with V1 behavior |
| Free tier limit would be exceeded | Pre-flight | Conditional | Warn with specific limit. User confirms or cancels. |
| Auto-detect finds nothing | Deploy target | No | "Nothing to fling. Pass a path or make sure you have deployable artifacts." Stop. |
| Unbuilt project detected | Deploy target | No | "Run `npm run build` first." Stop. |
| Invalid project name | Scaffold | No | "Name '<name>' isn't valid. Names must match `^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$`." Stop. |
| Existing wrangler config | Scaffold | N/A | Use as-is. Do not overwrite. |
| Build step fails | Build | No | Surface build error verbatim. Stop. |
| Build timeout (>20min) | Build | No | "Build exceeded 20-minute limit." Stop. |
| Auto-provisioning fails mid-deploy | Deploy | Conditional | Warn about orphaned resources. Surface wrangler error. |
| Deploy fails (general) | Deploy | No | Surface wrangler error verbatim. |
| Secrets needed | Deploy | No (for skill) | Trigger HC-1 flow. Tell user to set secrets in separate terminal. |
| Rollback blocked (DO migration) | Rollback | No | "Rollback blocked: Durable Object migration occurred. Cannot revert past a DO migration." |
| Rollback blocked (deleted resource) | Rollback | No | "Rollback blocked: target version references a deleted resource." |
| Preview incompatible (DO) | Preview | No | "Preview URLs don't support Durable Objects. Use `wrangler deploy` instead." |
| Custom domain not on CF | Custom domain | No | "Domain must be on Cloudflare nameservers first." |
| Worker name collision | Deploy | N/A | Let wrangler handle. Note: "Updated existing worker '<name>'." |

---

## Config Schema  -  Named Constants

| Constant | Type | Default | Valid Range | Used By |
|----------|------|---------|-------------|---------|
| `WRANGLER_MIN_VERSION_AUTOPROVISION` | semver | `4.45.0` |  -  | Pre-flight version gate |
| `WRANGLER_MIN_VERSION_PREVIEW_ALIAS` | semver | `4.21.0` |  -  | Preview subcommand |
| `WRANGLER_MIN_VERSION_AUTOCONFIG` | semver | `4.55.0` |  -  | Build step framework detection |
| `WRANGLER_MIN_VERSION_RUN_WORKER_FIRST_ARRAY` | semver | `4.20.0` |  -  | SPA full-stack config |
| `WRANGLER_MIN_VERSION_STATIC_100K` | semver | `4.34.0` |  -  | Static asset file count |
| `PROJECT_NAME_MAX_LENGTH` | int | `63` | 1–63 | Name sanitization |
| `PROJECT_NAME_REGEX` | regex | `^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$` |  -  | Name validation |
| `DEPLOY_OUTPUT_PATH` | path | `/tmp/fling-deploy-out.json` |  -  | Structured output file |
| `FREE_TIER_KV_WRITES_PER_DAY` | int | `1000` |  -  | Tier warning |
| `FREE_TIER_D1_QUERIES_PER_INVOCATION` | int | `50` |  -  | Tier warning |
| `FREE_TIER_D1_DB_SIZE_MB` | int | `500` |  -  | Tier warning |
| `FREE_TIER_AI_NEURONS_PER_DAY` | int | `10000` |  -  | Tier warning |
| `FREE_TIER_CRON_TRIGGERS_PER_ACCOUNT` | int | `5` |  -  | Tier warning |
| `FREE_TIER_CRON_CPU_MS` | int | `10` |  -  | Tier warning |
| `BUILD_TIMEOUT_MINUTES` | int | `20` |  -  | Build step |
| `SKILL_BODY_TARGET_LINES` | int | `200` |  -  | Architecture constraint |
| `REFERENCE_FILE_TARGET_LINES` | int | `100` |  -  | Architecture constraint |

---

## Known Platform Constraints

Discovered during research and prototyping:

1. **`allowed-tools` bug (issue #14956):** Skill-scoped Bash permissions may still prompt for approval. Users may need to grant permissions manually on first run. Monitor this issue.
2. **`!` backtick output is always visible to the LLM.** No mechanism exists to run a command and keep its output private. This drove HC-1.
3. **`description` + `when_to_use` combined cap is 1,536 characters.** V2 must not exceed this with expanded trigger phrases.
4. **`WRANGLER_OUTPUT_FILE_PATH` structured output** may not be supported on older Wrangler versions. V1 has a stdout regex fallback. V2 inherits this.
5. **Reddit MCP tool produces fabricated results.** Do not use `reddit-searcher` subagent for research. Use `reddit-api-explorer` or web search with `site:reddit.com`.

---

## Testing Strategy

### Manual Acceptance Tests

Each test creates a temporary project directory, runs `/fling`, and verifies the output.

| # | Test | Input | Expected |
|---|------|-------|----------|
| 1 | Static file deploy | Single `index.html` | Live URL on workers.dev |
| 2 | dist/ folder deploy | `dist/` folder | Live URL |
| 3 | Worker script deploy | `src/index.ts` with fetch handler | Live URL |
| 4 | Build step detection | `package.json` with `build` script, no `dist/` | "Run `npm run build` first" |
| 5 | Build step integration | Vite project with `build` script | Builds then deploys, no `[build]` for Vite plugin projects |
| 6 | KV binding detection | Worker with `env.KV.get()` | `kv_namespaces` in generated config |
| 7 | D1 binding detection | Worker with `env.DB.prepare()` | `d1_databases` in generated config |
| 8 | AI binding detection | Worker with `env.AI.run("@cf/...")` | `ai` in generated config + billing warning |
| 9 | Secret detection | Worker with `env.API_KEY` | HC-1 message: set in separate terminal |
| 10 | SPA mode | React app with `dist/` | `not_found_handling: "single-page-application"` |
| 11 | Cron detection | Worker with `scheduled()` handler | Prompt for cron expression |
| 12 | Free tier warning | Free account + AI binding | Billing warning displayed |
| 13 | Old wrangler | Wrangler < 4.45.0 + binding | Graceful fallback, no auto-provisioning |
| 14 | `/fling tail` | Deployed Worker | `wrangler tail` starts |
| 15 | `/fling preview` | Any deployable | Preview URL returned |
| 16 | `/fling rollback` | Previously deployed Worker | Rollback succeeds, warnings displayed |
| 17 | `/fling delete` | Deployed Worker | Dry-run shown, confirmation required |
| 18 | `/fling dev` | Any project | Dev server starts at localhost:8787 |
| 19 | Existing wrangler config | `wrangler.toml` present | Used as-is, not overwritten |
| 20 | Subdomain in confirmation | Valid auth | Real URL shown (not placeholder) |

### Automated Validation

- YAML frontmatter parses without errors
- All `${CLAUDE_SKILL_DIR}/references/*.md` files exist and are non-empty
- `plugin.json` has valid JSON and correct `skills` path
- No prohibited commands appear in SKILL.md body (HC-1 check)
- `description` + `when_to_use` combined length ≤ 1,536 characters

---

## Success Criteria

V2 is done when:

1. `/fling` deploys a single `index.html`, a `dist/` folder, or a Worker script and returns a live URL
2. `/fling my-name` uses the provided name; `/fling ./path` deploys from the specified path
3. Missing wrangler and missing auth are caught with clear errors before deploy
4. Existing `wrangler.toml` or `wrangler.jsonc` is respected and not overwritten
5. New projects generate `wrangler.jsonc` (not toml)
6. `/fling` auto-detects KV, D1, R2, and AI bindings in Worker code and scaffolds them
7. `/fling` with a SPA project generates `not_found_handling: "single-page-application"`
8. `/fling` with a buildable project runs the build step before deploy
9. `/fling` with a `scheduled()` handler prompts for cron expression
10. Secret references trigger HC-1 flow (separate terminal instruction)
11. Free tier warnings appear before deploy when applicable
12. Wrangler version is detected and features are gated appropriately
13. Real workers.dev subdomain is shown in confirmation
14. `/fling tail` streams logs from a deployed Worker
15. `/fling preview` returns a preview URL without deploying
16. `/fling rollback` reverts to a previous version with appropriate warnings
17. `/fling delete` shows dry-run, requires confirmation, lists orphaned resources
18. `/fling dev` starts a local dev server
19. SKILL.md body is ≤ 200 lines
20. Each reference file is ≤ 100 lines

---

## What Is NOT V2

Deferred to V3+:

- **Durable Objects**  -  migration management is too complex to auto-scaffold
- **Queues**  -  advanced async pattern, unlikely in quick-deploy scenarios
- **Hyperdrive**  -  requires external PostgreSQL database
- **Workers for Platforms**  -  meta-platform feature
- **Email Workers**  -  requires domain-level Email Routing setup
- **Environment blocks** (`[env.staging]`)  -  auto-provisioning doesn't support them, adds complexity counter to "fling it" ethos
- **Gradual rollouts** (traffic splitting)  -  no native orchestration; scripting required
- **D1 migration management**  -  auto-running migrations is too dangerous; users should run `wrangler d1 migrations apply --remote` directly
- **PostToolUse redaction hooks**  -  recommended in README but not bundled in V2 skill
- **`/fling promote`**  -  promoting preview to production (deferred until preview is validated)

---

## Open Questions

1. **Auto-provisioning stability:** Beta since October 2025. Should V2 wait for GA, or ship with beta warnings? (Recommendation: ship with warnings  -  the feature is 7+ months old and the only known issue is env-block support, which V2 doesn't use.)

2. **Binding detection false positives:** The `env.X.get()` pattern could match non-KV code. Should detection require multiple signals (e.g., both `.get()` AND `.put()`) or is one sufficient? (Recommendation: single signal + confirmation prompt  -  "Detected KV binding 'CACHE'. Include in config? (y/n)")

3. **Framework autoconfig vs manual `[build]`:** Should V2 prefer `--x-autoconfig` (less control, more magic) or explicit `[build]` generation (more transparent)? (Recommendation: autoconfig when available, with `--x-autoconfig` flag shown in output so user understands what happened.)

4. **Dev server in skill context:** `/fling dev` starts a long-running process. Should the skill start it and return, or should it block? (Recommendation: start and return  -  tell user "Dev server running. Press Ctrl+C in the terminal to stop.")

5. **Preview URL format:** The `<VERSION_PREFIX>-<WORKER_NAME>` format is opaque. Should `/fling preview` also suggest a human-readable alias? (Recommendation: yes, if wrangler ≥ 4.21.0.)

---

## References

- [Fling V1 Spec](/srv/projects/fling/flingv1spec-revised.md)
- [Claude Code Skills Docs](https://code.claude.com/docs/en/skills)  -  `${CLAUDE_SKILL_DIR}`, `allowed-tools`, `arguments`, `disable-model-invocation`, `!` backtick syntax
- [Claude Code Hooks Docs](https://code.claude.com/docs/en/hooks)  -  PostToolUse `updatedToolOutput` (v2.1.121+)
- [Cloudflare Workers Docs](https://developers.cloudflare.com/workers/)
- [Wrangler Configuration](https://developers.cloudflare.com/workers/wrangler/configuration/)
- [Auto Resource Provisioning](https://developers.cloudflare.com/changelog/post/2025-10-24-automatic-resource-provisioning/)
- [Workers AI Pricing](https://developers.cloudflare.com/workers-ai/platform/pricing/)
- [D1 Limits](https://developers.cloudflare.com/d1/platform/limits/)
- [KV Limits](https://developers.cloudflare.com/kv/platform/limits/)
- [Static Assets SPA Routing](https://developers.cloudflare.com/workers/static-assets/routing/single-page-application/)
- [Cron Triggers](https://developers.cloudflare.com/workers/configuration/cron-triggers/)
- [Preview URLs](https://developers.cloudflare.com/workers/configuration/previews/)
- [Versions & Rollbacks](https://developers.cloudflare.com/workers/configuration/versions-and-deployments/rollbacks/)
- [allowed-tools bug #14956](https://github.com/anthropics/claude-code/issues/14956)
- [Auto-provisioning env block issue #11167](https://github.com/cloudflare/workers-sdk/issues/11167)
