# Fling V2  -  Implementation Design

> Expand Fling from "artifact → live URL" to "artifact → live app with storage, AI, and lifecycle management."

**Status:** Approved
**Date:** 2026-05-11
**Spec:** [flingv2spec.md](/srv/projects/fling/flingv2spec.md)
**Platform:** Claude Code skill (plugin distribution)
**Runtime:** Cloudflare Workers via Wrangler

---

## Table of Contents

1. [Design Decisions Summary](#design-decisions-summary)
2. [File Structure](#file-structure)
3. [SKILL.md Architecture](#skillmd-architecture)
4. [Pre-flight](#pre-flight)
5. [Subcommand Routing](#subcommand-routing)
6. [Deploy Target Detection](#deploy-target-detection)
7. [Detection Engine](#detection-engine)
8. [Scaffold & Deploy Flow](#scaffold--deploy-flow)
9. [deploy-templates.md Reference File](#deploy-templatesmd-reference-file)
10. [Subcommand Reference Files](#subcommand-reference-files)
11. [plugin.json](#pluginjson)
12. [README Updates](#readme-updates)
13. [allowed-tools Specification](#allowed-tools-specification)
14. [Config Constants](#config-constants)
15. [Spec Corrections](#spec-corrections)
16. [Testing Strategy](#testing-strategy)
17. [Success Criteria](#success-criteria)
18. [Deferrals (Not V2)](#deferrals-not-v2)

---

## Design Decisions Summary

Decisions made during brainstorming, with rationale:

| Decision | Choice | Rationale |
|---|---|---|
| Architecture | Approach B: deploy-flow split | Detection logic (decisions) in SKILL.md, templates (knowledge) in reference file. Matches Claude Code progressive disclosure pattern. |
| Binding detection | Tiered confidence | Unique method signatures auto-add, generic methods confirm. AI always confirms (HC-2). Research showed each binding type has zero-FP unique methods. |
| Spec limits | Use current CF docs | D1: 5B rows/month, 5GB storage. Spec values were outdated. |
| Auto-provisioning | Ship with targeted warnings | Still beta but defaults to true. Fling's use case (JSONC, single-env, CLI) is the reliable path. Warn specifically about D1 migrations and orphaned resources. |
| Framework builds | Autoconfig preferred | `--x-autoconfig` when wrangler >= 4.55.0. Fall back to explicit `[build]` block. |
| Dev server | Start and return | Don't block the Claude session. Tell user Ctrl+C to stop. |
| Research-driven additions | All three | Include `$schema` in config, validate binding names as JS identifiers, enforce single AI binding per Worker. |
| allowed-tools | Wrangler + read-only inspection | Pre-approve wrangler, cat, grep, jq. Exclude `npm run build` (prompts once per session). |

---

## File Structure

```
fling/
├── skills/
│   └── fling/
│       ├── SKILL.md                              # Routing + detection + core deploy (~150 lines)
│       └── references/
│           ├── deploy-templates.md               # All config templates (~100 lines)
│           ├── subcommands-tail.md               # /fling tail (~60 lines)
│           ├── subcommands-rollback.md           # /fling rollback (~70 lines)
│           ├── subcommands-delete.md             # /fling delete (~70 lines)
│           ├── subcommands-preview.md            # /fling preview (~60 lines)
│           └── subcommands-dev.md                # /fling dev (~50 lines)
├── .claude-plugin/
│   └── plugin.json
└── README.md
```

**Changes from V1:**
- `wrangler-templates.md` replaced by `deploy-templates.md` (superset containing all V2 templates)
- 5 new subcommand reference files added
- SKILL.md grows from 94 to ~150 lines (adds detection logic, subcommand routing, enhanced pre-flight)
- One reference file loads per invocation (subcommand path loads subcommand file; deploy path loads deploy-templates)

---

## SKILL.md Architecture

### Frontmatter

```yaml
---
name: fling
description: Deploy artifacts to Cloudflare Workers. Scaffolds wrangler config with auto-detected bindings (KV, D1, R2, AI), runs builds, deploys. Also: tail logs, preview, rollback, delete, dev server.
when_to_use: Use when the user says "fling this", "deploy to CF", "deploy to cloudflare", "make this live", "publish this", "ship it", "put this on the edge", wants a live URL, or says "fling tail/preview/rollback/delete/dev".
argument-hint: "[subcommand-or-name-or-path]"
arguments: [target]
disable-model-invocation: true
allowed-tools: >
  Bash(wrangler *)
  Bash(npx wrangler *)
  Bash(which wrangler)
  Bash(node -v)
  Bash(ls *)
  Bash(cat wrangler.toml)
  Bash(cat wrangler.jsonc)
  Bash(cat package.json)
  Bash(cat tsconfig.json)
  Bash(grep *)
  Bash(jq *)
  Bash(mkdir *)
  Bash(WRANGLER_OUTPUT_FILE_PATH=*)
---
```

Character budget: `description` + `when_to_use` = ~380 chars (limit: 1,536).

### Line Budget

```
Lines 1-18:    Frontmatter
Lines 19-48:   Pre-flight (wrangler, auth, version, tier, subdomain)
Lines 49-58:   Subcommand routing
Lines 59-78:   Deploy target detection
Lines 79-118:  Detection engine (bindings, build, SPA, cron, secrets)
Lines 119-128: Load deploy-templates.md + scaffold wrangler.jsonc
Lines 129-143: Confirm + billing warnings (HC-2)
Lines 144-155: Deploy + result handling
```

Target: ~150 lines. Budget ceiling: 200 lines.

---

## Pre-flight

Three `!` backtick injections run before any logic:

```markdown
!`which wrangler 2>/dev/null || echo "NOT_FOUND"`
!`wrangler --version 2>/dev/null | grep -oP '\d+\.\d+\.\d+' || echo "UNKNOWN"`
!`wrangler whoami --json 2>/dev/null || echo "NOT_AUTHED"`
```

**Gate logic:**
- NOT_FOUND → "Run `npm i -g wrangler` and try again." Stop.
- NOT_AUTHED → "Run `wrangler login` in your terminal first." Stop.

**Parse results:**
- `$WRANGLER_VERSION` from `--version` output. If UNKNOWN, warn and continue with V1 behavior only.
- `$TIER` (free vs paid) from `whoami --json` account plan. If detection fails, assume free (conservative).
- `$SUBDOMAIN` (workers.dev subdomain) from `whoami --json` for real URL in confirmation.

**Version gates:**

| Feature | Minimum Version | Fallback |
|---|---|---|
| Auto-provisioning (KV/D1/R2) | 4.45.0 | Tell user to create resources manually |
| `run_worker_first` as array | 4.20.0 | Use boolean `true` |
| Preview aliases | 4.21.0 | Version-prefixed URLs only |
| Framework autoconfig | 4.55.0 | Generate `[build]` block manually |

---

## Subcommand Routing

```markdown
If $target is one of: tail, rollback, delete, preview, dev
  → Read ${CLAUDE_SKILL_DIR}/references/subcommands-$target.md and follow those instructions.
  Stop processing the deploy flow below.

Otherwise → continue with deploy flow.
```

Simple string match on first argument. Subcommand path loads one reference file and exits. Deploy path continues below.

---

## Deploy Target Detection

Unchanged from V1 except step 5 (build step) is enhanced:

1. If `dist/` or `build/` exists → static asset directory
2. If `index.html` at root → use `.` as static asset directory
3. If single `.html` file → use `.` as static asset directory
4. If `src/index.ts` or `src/index.js` with fetch handler → Worker script
5. If `package.json` with `build` script but no `dist/`/`build/`:
   - If framework detected AND wrangler >= 4.55.0 → will use `--x-autoconfig` (continue)
   - If `@cloudflare/vite-plugin` in deps → build handled by plugin (continue)
   - Otherwise → "Run `npm run build` first." Stop.
6. If none match → ask user what to deploy

If `$target` is a path → use directly.
If `$target` looks like a name (no `/` or `.`) → project name, auto-detect directory.

---

## Detection Engine

Scans the Worker entry point and imported files for binding references. All detection is on `env.*` property accesses only  -  not local variables, not global objects.

### Binding Detection  -  Tiered Confidence

**HIGH CONFIDENCE  -  auto-add without confirmation:**

| Binding | Signal | Why unique |
|---|---|---|
| D1 | `env.X.prepare()` followed by `.bind()`/`.first()`/`.run()`/`.all()`/`.raw()` | Only D1 uses this chain |
| KV | `env.X.getWithMetadata()` | Unique to KVNamespace |
| R2 | `env.X.createMultipartUpload()` or `env.X.resumeMultipartUpload()` | Unique to R2Bucket |
| AI | `env.X.run("@cf/...")` | `@cf/` model prefix is definitive |
| Any | TypeScript type annotation in `Env` interface: `KVNamespace`, `D1Database`, `R2Bucket`, `Ai` | Explicit type = zero ambiguity |

**MEDIUM CONFIDENCE  -  confirm with user:**

| Binding | Signal | Why ambiguous |
|---|---|---|
| KV | `env.X.get()`/`.put()`/`.list()` without a high-confidence co-signal | `.get()/.put()` are generic JS methods |
| R2 | `env.X.get()`/`.put()`/`.head()` without a high-confidence co-signal | Same  -  could be Maps, caches |
| D1 | `env.X.exec()` alone (no `.prepare()` chain) | `.exec()` used by other libraries |

Confirm format: "Detected possible KV binding 'CACHE'. Include in config? (y/n)"

**AI always confirms regardless of confidence**  -  HC-2 billing warning is mandatory.

**For each detected binding:**
- Use the `env` property name as binding name (e.g., `env.CACHE` → binding `"CACHE"`)
- Validate binding name is a valid JS identifier (no hyphens  -  causes build failures)
- Only one AI binding per Worker  -  deduplicate if multiple AI references found
- If existing wrangler config already has the binding → skip

### Secret Detection (HC-1)

Any `env.X` where X contains KEY, SECRET, TOKEN, PASSWORD, CREDENTIAL, or AUTH (case-insensitive) triggers the secrets flow. Prefer false positives over false negatives.

**Response:** "Secret detected: X. Set it in a separate terminal: `wrangler secret put X`"

**Never run:** `cat .env*`, `printenv`, `env`, `set`, `wrangler secret put`, `echo $SECRET_*`, or any command surfacing secret values.

### Build Step Detection

If `package.json` exists, check `dependencies`/`devDependencies` for frameworks:
`next`, `astro`, `@sveltejs/kit`, `nuxt`, `vite`, `@angular/core`, `react-router`, `solid-start`, `@tanstack/start`

| Condition | Action |
|---|---|
| Framework found AND wrangler >= 4.55.0 | Flag for `--x-autoconfig` |
| `@cloudflare/vite-plugin` in deps | Skip `[build]` (plugin handles builds) |
| Framework found AND wrangler < 4.55.0 | Generate `[build]` block in config |
| No framework but `build` script exists | Generate `[build]` block in config |
| `workspaces` field in package.json | Warn about monorepo dependency resolution |

### SPA Detection

| Condition | Config |
|---|---|
| Deploying static assets AND SPA framework in package.json | `not_found_handling: "single-page-application"` |
| Worker with API routes alongside static assets | Full-stack mode: add `run_worker_first: ["/api/*"]` |

Full-stack mode includes a comment about navigation request bypass behavior.

### Cron Detection

If Worker script exports a `scheduled()` handler → prompt: "This Worker has a scheduled handler. Add a cron trigger? If yes, provide expression."

### Billing Warnings (HC-2)

Collected based on `$TIER` and detected bindings, displayed before confirmation:

| Condition | Warning |
|---|---|
| AI binding + any tier | "Workers AI: local dev bills neurons. 10K neurons/day free." |
| AI binding + paid tier | "Overage: $0.011 per 1K neurons." |
| AI binding + free tier | "When neurons exhausted, AI calls return errors." |
| Cron + free tier | "Free tier: 10ms CPU limit per cron invocation." |
| D1 provisioned | "D1 auto-provisioned  -  after deploy, run `wrangler d1 list --json` to get your database_id for migrations." |
| Deploy failure + provisioning | "Some resources may have been created. Check your Cloudflare dashboard for orphaned resources." |

---

## Scaffold & Deploy Flow

### Config Scaffolding

After detection, load templates:

```markdown
Read ${CLAUDE_SKILL_DIR}/references/deploy-templates.md for config templates.
```

**If no wrangler config exists:**
- Select template (static site, Worker script, or full-stack)
- Apply detected bindings, build config, SPA settings, cron triggers
- Write `wrangler.jsonc`

**If wrangler config already exists:**
- Do NOT overwrite
- If bindings detected but not in config → inform user: "Your wrangler config exists. These bindings appear to be missing: [list]. Add them manually."

### Name Derivation

1. Use `$target` if it's a name (not a path)
2. Otherwise use parent directory name
3. Sanitize: lowercase, strip non-alphanumeric except hyphens, collapse multiples, trim, truncate to 63 chars
4. Must match: `^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$`

### Confirmation

Display:
- Project name
- Deploy type (static / Worker / full-stack)
- Detected bindings (grouped by confidence: auto-added vs user-confirmed)
- Build step (if applicable)
- All collected billing warnings
- URL: `https://<name>.$SUBDOMAIN.workers.dev`

Ask: "Fling to `<name>.$SUBDOMAIN.workers.dev`? (y/n)"

### Build Execution

| Condition | Command |
|---|---|
| `--x-autoconfig` flagged | `wrangler deploy --x-autoconfig` (build implicit) |
| `[build]` block generated | Build runs automatically as part of `wrangler deploy` |
| Vite plugin detected | Build runs automatically via plugin |

`npm run build` is NOT pre-approved in `allowed-tools`  -  it prompts once per session.

### Deploy

```bash
WRANGLER_OUTPUT_FILE_PATH=/tmp/fling-deploy-out.json wrangler deploy
```

Parse structured JSON output for URL. Fallback to stdout regex for older wrangler.

**On success:**
- "Flung! Live at `<URL>`"
- If auto-provisioning created resources: "Wrangler created your [KV/D1/R2] resources and updated wrangler.jsonc with their IDs. Commit this file."
- If D1 provisioned: "For D1 migrations, run `wrangler d1 list --json` to get your database_id."

**On failure:**
- Surface wrangler error verbatim
- If provisioning-related: "Some resources may have been created. Check your Cloudflare dashboard for orphaned resources."

---

## deploy-templates.md Reference File

Target: ~100 lines. Contains all config templates merged into one file.

### Static Site Template

```jsonc
{
  "$schema": "./node_modules/wrangler/config-schema.json",
  "name": "{{PROJECT_NAME}}",
  "compatibility_date": "{{TODAY}}",
  "assets": {
    "directory": "{{ASSET_DIR}}"
  }
}
```

### Worker Script Template

```jsonc
{
  "$schema": "./node_modules/wrangler/config-schema.json",
  "name": "{{PROJECT_NAME}}",
  "main": "{{ENTRY_POINT}}",
  "compatibility_date": "{{TODAY}}"
}
```

### SPA Mode  -  add to `assets` block

```jsonc
"not_found_handling": "single-page-application"
```

### Full-Stack Mode  -  add to `assets` block

```jsonc
"not_found_handling": "single-page-application",
"run_worker_first": ["/api/*"]
// NOTE: Browser navigation requests bypass the Worker and serve index.html.
// API routes work for fetch() calls but not direct browser navigation.
// For Worker processing on all requests: "compatibility_flags": ["assets_navigation_has_no_effect"]
```

`run_worker_first` as array requires wrangler >= 4.20.0. Use boolean `true` for older versions.

### Binding Templates

```jsonc
// KV
"kv_namespaces": [{ "binding": "{{BINDING_NAME}}" }]

// D1
"d1_databases": [{ "binding": "{{BINDING_NAME}}", "database_name": "{{PROJECT_NAME}}-db" }]

// R2
"r2_buckets": [{ "binding": "{{BINDING_NAME}}", "bucket_name": "{{PROJECT_NAME}}-bucket" }]

// AI (one per Worker max)
"ai": { "binding": "{{BINDING_NAME}}" }
```

### Cron Triggers

```jsonc
"triggers": { "crons": ["{{CRON_EXPRESSION}}"] }
// Weekday numbering: 1=Sun through 7=Sat (not Unix 0=Sun)
// Free tier: 5 cron triggers per account, 10ms CPU limit
```

### Build Step

```jsonc
"build": {
  "command": "npm run build",
  "cwd": ".",
  "watch_dir": "src"
}
```

### Template Variables

| Variable | Description |
|---|---|
| `{{PROJECT_NAME}}` | Sanitized name matching `^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$` |
| `{{TODAY}}` | Date in YYYY-MM-DD format |
| `{{ASSET_DIR}}` | Relative path to static assets directory |
| `{{ENTRY_POINT}}` | Worker script path |
| `{{BINDING_NAME}}` | Detected env property name (must be valid JS identifier) |
| `{{CRON_EXPRESSION}}` | User-provided cron expression |

---

## Subcommand Reference Files

Each is self-contained, loaded only when that subcommand is invoked.

### subcommands-tail.md (~60 lines)

- If worker-name omitted → read `name` from wrangler config in cwd
- Run: `wrangler tail <worker-name>`
- Optional filters: `--status error`, `--method GET|POST`, `--search "string"`
- Gotchas: max 10 concurrent sessions, high-traffic enters sampling mode, WebSocket logs buffered until disconnect
- Tell user: "Streaming logs. Press Ctrl+C to stop."

### subcommands-rollback.md (~70 lines)

- If version-id provided → `wrangler rollback <version-id>`
- If omitted → `wrangler rollback` (reverts to previous)
- Display: "Rolled back to version `<id>`."
- Critical warnings (always show): only code is rolled back  -  routes, triggers, KV/D1/R2 data, and secrets are NOT reverted. Blocked by DO migrations or deleted resources. 100 versions retained max.

### subcommands-delete.md (~70 lines)

- If worker-name omitted → read from wrangler config in cwd
- Step 1: `wrangler delete --dry-run` → show what's affected
- Step 2: "This will delete Worker '<name>' and cannot be undone."
- Step 3: List associated resources that will NOT be auto-deleted
- Step 4: Confirm required
- Step 5: `wrangler delete`
- Step 6: Post-delete instructions for manual resource cleanup (`wrangler kv namespace delete`, `wrangler d1 delete`, `wrangler r2 bucket delete`). Note DNS records not cleaned up.

### subcommands-preview.md (~60 lines)

- Run: `wrangler versions upload`
- Parse for version ID and preview URL
- Display: "Preview at `<VERSION_PREFIX>-<WORKER_NAME>.$SUBDOMAIN.workers.dev`"
- If wrangler >= 4.21.0 → offer stable preview alias
- Promoting: "To deploy: `/fling` or `wrangler versions deploy <id>@100%`"
- Restrictions: `.workers.dev` only, no tail support, incompatible with DO, ES Modules only

### subcommands-dev.md (~50 lines)

- Run: `wrangler dev`
- Display: "Dev server running at http://localhost:8787"
- If port 8787 in use → suggest `--port 8788`
- Optional: `--tunnel` for public URL (warn: unreliable)
- Gotchas: Workers AI bills neurons in dev, KV/D1/R2 simulated locally by default
- Tell user: "Dev server running. Press Ctrl+C to stop."

---

## plugin.json

```json
{
  "version": "2.0.0",
  "name": "fling",
  "description": "Deploy artifacts from Claude Code to Cloudflare Workers in one command. Auto-detects bindings, builds, and deploys with lifecycle management.",
  "author": { "name": "ThePharmer" },
  "homepage": "https://github.com/thepharmer/fling",
  "repository": "https://github.com/thepharmer/fling",
  "license": "MIT",
  "skills": ["./skills/"]
}
```

Changes from V1: `version` → `2.0.0`, `description` expanded.

---

## README Updates

Key additions to the existing README:

### New Usage Section

```
### Lifecycle Commands (V2)

/fling tail                 # Stream real-time logs
/fling tail --status error  # Stream errors only
/fling preview              # Upload without deploying to production
/fling rollback             # Revert to previous version
/fling rollback <version>   # Revert to specific version
/fling delete               # Tear down a deployed Worker
/fling dev                  # Start local dev server
```

### New Detection Section

```
## What It Detects (V2)

Fling scans your Worker code and auto-configures:
- **KV, D1, R2 bindings**  -  detected from env.X method calls
- **Workers AI**  -  detected from env.AI.run("@cf/...") with billing warning
- **Secrets**  -  detected and flagged (you set them in a separate terminal)
- **Build steps**  -  framework detection, auto-build before deploy
- **SPA routing**  -  single-page-application mode for React/Vue/Svelte/Angular
- **Cron triggers**  -  detected from scheduled() handler
```

### Security Section

```
## Security

Fling never handles secret values. API keys, tokens, and passwords
never pass through Claude Code. When secrets are detected, you're
instructed to set them via `wrangler secret put` in a separate terminal.
```

### Updated What's Next

```
## What's Next (V3+)

- Durable Objects support
- Queue bindings
- Gradual rollouts (traffic splitting)
- D1 migration management
- /fling promote (preview → production)
- PostToolUse redaction hooks (bundled)
```

---

## allowed-tools Specification

### Pre-approved (in frontmatter)

| Pattern | Purpose |
|---|---|
| `Bash(wrangler *)` | All wrangler commands (deploy, tail, rollback, delete, dev, versions) |
| `Bash(npx wrangler *)` | Wrangler via npx |
| `Bash(which wrangler)` | Check wrangler installed |
| `Bash(node -v)` | Check Node version |
| `Bash(ls *)` | List files for target detection |
| `Bash(cat wrangler.toml)` | Read existing TOML config |
| `Bash(cat wrangler.jsonc)` | Read existing JSONC config |
| `Bash(cat package.json)` | Framework/build detection |
| `Bash(cat tsconfig.json)` | TypeScript Env interface detection |
| `Bash(grep *)` | Binding pattern scanning |
| `Bash(jq *)` | Parse JSON output |
| `Bash(mkdir *)` | Create directories |
| `Bash(WRANGLER_OUTPUT_FILE_PATH=*)` | Deploy with structured output |

### Explicitly excluded (HC-1)

| Command | Reason |
|---|---|
| `npm run build` | Executes arbitrary scripts  -  prompts once per session |
| `cat .env*`, `cat *.env` | Secret values |
| `printenv`, `env`, `set` | Environment variables with secrets |
| `wrangler secret put` | Interactive  -  value enters conversation |
| `echo $SECRET_*`, `echo $API_*` | Secret values |

---

## Config Constants

Updated from spec with current Cloudflare documentation values:

| Constant | Value | Source |
|---|---|---|
| `WRANGLER_MIN_VERSION_AUTOPROVISION` | `4.45.0` | CF changelog Oct 2025 |
| `WRANGLER_MIN_VERSION_PREVIEW_ALIAS` | `4.21.0` | CF docs |
| `WRANGLER_MIN_VERSION_AUTOCONFIG` | `4.55.0` | CF docs |
| `WRANGLER_MIN_VERSION_RUN_WORKER_FIRST_ARRAY` | `4.20.0` | CF docs |
| `FREE_TIER_AI_NEURONS_PER_DAY` | `10,000` | CF docs |
| `FREE_TIER_D1_READS_PER_MONTH` | `5 billion rows` | CF docs (corrected from spec) |
| `FREE_TIER_D1_STORAGE_GB` | `5` | CF docs (corrected from spec) |
| `FREE_TIER_CRON_TRIGGERS_PER_ACCOUNT` | `5` | CF docs |
| `FREE_TIER_CRON_CPU_MS` | `10` | CF docs |
| `PROJECT_NAME_REGEX` | `^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$` | CF docs |
| `SKILL_BODY_TARGET_LINES` | `200` | Architecture constraint |
| `REFERENCE_FILE_TARGET_LINES` | `100` | Architecture constraint |
| `DESCRIPTION_CHAR_LIMIT` | `1,536` | Claude Code hard cap |

---

## Spec Corrections

Differences between `flingv2spec.md` and this design, based on documentation and community research:

| Spec Claim | Correction | Source |
|---|---|---|
| D1 free: 50 queries/invocation, 500MB cap | 5B rows read/month, 5GB storage | Current CF docs (May 2026) |
| Auto-provisioning is "open beta, opt-in" | Still beta but defaults to `true`  -  no opt-in needed | CF docs, wrangler CLI flags |
| Binding detection: single signal vs multi | Tiered confidence using unique method signatures | Research: `@cloudflare/workers-types` API analysis |
| TOML works for auto-provisioning | TOML write-back silently broken for resource IDs | GitHub workers-sdk #13632 |
| D1 migrations work after auto-provision | Broken  -  `d1 migrations apply --remote` needs manual ID | GitHub workers-sdk #13632 |
| No `$schema` in generated config | Current best practice includes `$schema` for IDE support | CF docs |
| No binding name validation | Names must be valid JS identifiers (no hyphens) | CF docs, community reports |
| No AI binding limit mentioned | One AI binding per Worker enforced by Cloudflare | CF docs |
| Node.js requirement unspecified | Wrangler >= 4.85.0 requires Node.js 22+ | CF changelog |

---

## Testing Strategy

### Manual Acceptance Tests (24)

| # | Test | Input | Expected |
|---|---|---|---|
| 1 | Static file deploy | Single `index.html` | Live URL on workers.dev |
| 2 | dist/ folder deploy | `dist/` folder | Live URL |
| 3 | Worker script deploy | `src/index.ts` with fetch handler | Live URL |
| 4 | D1 high-confidence | Worker with `env.DB.prepare().bind()` | `d1_databases` auto-added |
| 5 | KV medium-confidence | Worker with `env.CACHE.get()` only | Confirm prompt shown |
| 6 | AI detection + billing | Worker with `env.AI.run("@cf/...")` | `ai` binding + HC-2 warning |
| 7 | Secret detection | Worker with `env.API_KEY` | HC-1: separate terminal instruction |
| 8 | TypeScript Env types | Typed `Env` interface with `KVNamespace` | Type annotation detection (highest confidence) |
| 9 | SPA mode | React app with `dist/` | `not_found_handling: "single-page-application"` |
| 10 | Full-stack mode | Worker + static assets with `/api/*` | `run_worker_first: ["/api/*"]` |
| 11 | Cron detection | Worker with `scheduled()` handler | Prompt for cron expression |
| 12 | Build detection | `package.json` with build script, no dist/ | Build step or "run build first" |
| 13 | Vite plugin | `@cloudflare/vite-plugin` in deps | No `[build]` block generated |
| 14 | Free tier + AI | Free account + AI binding | Billing warning before confirm |
| 15 | Old wrangler + binding | Wrangler < 4.45.0 + D1 binding | Fallback: manual resource creation |
| 16 | Existing config | `wrangler.toml` present | Used as-is, missing bindings reported |
| 17 | `/fling tail` | Deployed Worker | `wrangler tail` starts |
| 18 | `/fling preview` | Any deployable | Preview URL returned |
| 19 | `/fling rollback` | Previously deployed Worker | Rollback + warnings |
| 20 | `/fling delete` | Deployed Worker | Dry-run, confirm, orphan list |
| 21 | `/fling dev` | Any project | Dev server starts, returns |
| 22 | Real subdomain | Valid auth | URL shows `name.pharmer.workers.dev` |
| 23 | Multiple bindings | Worker with KV + D1 + secrets | All grouped by confidence in confirm |
| 24 | D1 auto-provision | D1 binding deployed | Targeted warning about migrations |

### Automated Validation (9)

1. YAML frontmatter parses without errors
2. All `references/*.md` files exist and are non-empty
3. `plugin.json` is valid JSON with correct `skills` path
4. No HC-1 prohibited commands in SKILL.md or reference files
5. `description` + `when_to_use` combined <= 1,536 characters
6. SKILL.md body <= 200 lines
7. Each reference file <= 100 lines
8. Every `${CLAUDE_SKILL_DIR}/references/*.md` in SKILL.md resolves to a real file
9. All binding names in templates are valid JS identifiers

---

## Success Criteria

### V1 Preservation (must not regress)

1. `/fling` deploys a single `index.html` and returns a live URL
2. `/fling` deploys a `dist/` folder and returns a live URL
3. `/fling` deploys a Worker script and returns a live URL
4. `/fling my-name` uses the provided name
5. `/fling ./path` deploys from the specified path
6. Missing wrangler / missing auth caught with clear errors
7. Existing `wrangler.toml` or `wrangler.jsonc` respected, not overwritten
8. New projects generate `wrangler.jsonc`

### V2 Detection & Scaffolding

9. KV/D1/R2 bindings auto-detected with tiered confidence
10. AI binding detected with mandatory billing warning (HC-2)
11. Secret references trigger HC-1 flow
12. SPA projects get `not_found_handling: "single-page-application"`
13. Buildable projects trigger build step
14. `scheduled()` handler prompts for cron expression
15. Generated `wrangler.jsonc` includes `$schema` field
16. Binding names validated as JS identifiers
17. Single AI binding enforced per Worker

### V2 Pre-flight

18. Wrangler version detected and features gated
19. Account tier detected and billing warnings surfaced
20. Real workers.dev subdomain in confirmation URL

### V2 Subcommands

21. `/fling tail` streams logs
22. `/fling preview` returns preview URL
23. `/fling rollback` reverts with warnings
24. `/fling delete` dry-run, confirm, orphan list
25. `/fling dev` starts and returns

### V2 Architecture

26. SKILL.md body <= 200 lines
27. Each reference file <= 100 lines
28. One reference file per invocation
29. All automated validation checks pass

---

## Deferrals (Not V2)

Unchanged from spec  -  V3+:

- Durable Objects, Queues, Hyperdrive, Workers for Platforms, Email Workers
- Environment blocks (`[env.staging]`)
- Gradual rollouts / traffic splitting
- D1 migration management (auto-running migrations)
- PostToolUse redaction hooks (bundled in skill)
- `/fling promote` (preview → production)

---

## Research Sources

Documentation and community research that informed this design:

- [Cloudflare Workers Docs](https://developers.cloudflare.com/workers/)  -  wrangler config, bindings, static assets, cron, pricing
- [Cloudflare Workers AI Docs](https://developers.cloudflare.com/workers-ai/)  -  binding config, neuron pricing, model names
- [Auto Resource Provisioning Changelog](https://developers.cloudflare.com/changelog/post/2025-10-24-automatic-resource-provisioning/)
- [Wrangler Auto-Config GA Changelog](https://developers.cloudflare.com/changelog/post/2026-02-25-wrangler-autoconfig-ga/)
- [`@cloudflare/workers-types` v4.20260511](https://www.npmjs.com/package/@cloudflare/workers-types)  -  binding API signatures
- [GitHub workers-sdk #13632](https://github.com/cloudflare/workers-sdk/issues/13632)  -  D1 auto-provision + TOML write-back bugs
- [GitHub workers-sdk #8721](https://github.com/cloudflare/workers-sdk/issues/8721)  -  KV re-provisioning
- [GitHub workers-sdk #11167](https://github.com/cloudflare/workers-sdk/issues/11167)  -  env block limitation
- [GitHub workers-sdk #10726](https://github.com/cloudflare/workers-sdk/issues/10726)  -  duplicate binding names
- [GitHub workerd #3559](https://github.com/cloudflare/workerd/discussions/3559)  -  JSONC vs TOML community discussion
- [Claude Code Skills Docs](https://code.claude.com/docs/en/skills)  -  SKILL.md format, `${CLAUDE_SKILL_DIR}`, allowed-tools
- [Claude Code Hooks Docs](https://code.claude.com/docs/en/hooks)  -  PostToolUse, updatedToolOutput
- [GitHub claude-code #14956](https://github.com/anthropics/claude-code/issues/14956)  -  allowed-tools Bash permission bug
