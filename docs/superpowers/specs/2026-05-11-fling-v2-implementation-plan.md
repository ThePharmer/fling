# Fling V2 Implementation Plan

## Context

Fling V1 is a Claude Code skill plugin that deploys artifacts (HTML, dist folders, Worker scripts) to Cloudflare Workers via a single `/fling` command. V2 expands this to auto-detect bindings (KV, D1, R2, AI), scaffold config with billing warnings, and add lifecycle subcommands (tail, preview, rollback, delete, dev). The design spec at `docs/superpowers/specs/2026-05-11-fling-v2-design.md` is the authoritative source  -  it resolves all open questions from the original V2 spec and corrects outdated Cloudflare limits.

## File Operations Summary

| Operation | File | Lines |
|-----------|------|-------|
| CREATE | `skills/fling/references/deploy-templates.md` | ~100 |
| CREATE | `skills/fling/references/subcommands-tail.md` | ~60 |
| CREATE | `skills/fling/references/subcommands-rollback.md` | ~70 |
| CREATE | `skills/fling/references/subcommands-delete.md` | ~70 |
| CREATE | `skills/fling/references/subcommands-preview.md` | ~60 |
| CREATE | `skills/fling/references/subcommands-dev.md` | ~50 |
| REWRITE | `skills/fling/SKILL.md` | 94 → ~150 |
| MODIFY | `.claude-plugin/plugin.json` | version + description |
| MODIFY | `README.md` | add V2 sections |
| DELETE | `skills/fling/references/wrangler-templates.md` | replaced by deploy-templates.md |

## Reference File Style (from research)

Per Anthropic's official skill authoring docs and community best practices, reference files should be **terse, structured, runbook-style**:
- Code blocks and exact commands as primary content type
- Pattern: header → precondition/decision point → exact command → expected output/validation
- Bullet lists for constraints, numbered lists for sequential steps
- **Bold/CAPS for negative constraints** ("**NEVER** do X before Y")  -  load-bearing for destructive ops
- No concept explanations (Claude already knows what a rollback is)
- Repeat critical safety info near point of use, not just at the top
- Table of contents if near 100-line mark (Claude may do partial reads)

Sources: [Anthropic skill best practices](https://platform.claude.com/docs/en/agents-and-tools/agent-skills/best-practices), [Claude Code skills docs](https://code.claude.com/docs/en/skills), Anthropic's own reference files in github.com/anthropics/skills.

## Phase 1  -  Reference Files (6 tasks, all parallel)

All six reference files are independent. Each is self-contained and loaded only when its subcommand/flow is invoked. Hard ceiling: 100 lines per file. Use runbook style described above.

### Task 1A: `references/deploy-templates.md`

Replaces `wrangler-templates.md`. Must contain all 7 template sections:

1. **Static Site**  -  jsonc with `$schema`, `name`, `compatibility_date`, `assets.directory`
2. **Worker Script**  -  jsonc with `$schema`, `name`, `main`, `compatibility_date`
3. **SPA Mode**  -  `not_found_handling: "single-page-application"` addition to assets block
4. **Full-Stack Mode**  -  `not_found_handling` + `run_worker_first: ["/api/*"]` with navigation bypass comment. Note: `run_worker_first` as array requires wrangler >= 4.20.0; use boolean `true` for older.
5. **Binding Templates**  -  KV (`kv_namespaces`), D1 (`d1_databases` with `database_name`), R2 (`r2_buckets` with `bucket_name`), AI (`ai`  -  one per Worker max)
6. **Cron Triggers**  -  `triggers.crons` with weekday numbering note (1=Sun) and free tier limits
7. **Build Step**  -  `build.command`, `build.cwd`, `build.watch_dir`

Include template variables table. All base templates must include `$schema: "./node_modules/wrangler/config-schema.json"`.

Source: design doc lines 341–431.

### Task 1B: `references/subcommands-tail.md`

- Worker name resolution: if omitted, read `name` from wrangler config in cwd
- Command: `wrangler tail <worker-name>`
- Filters: `--status error`, `--method GET|POST`, `--search "string"`
- Gotchas: max 10 concurrent sessions, high-traffic sampling mode, WebSocket log buffering, Ctrl+C to stop
- Output: "Streaming logs. Press Ctrl+C to stop."

Source: design doc lines 438–444, V2 spec lines 358–376.

### Task 1C: `references/subcommands-rollback.md`

- Version-id argument: if provided → `wrangler rollback <version-id>`, if omitted → `wrangler rollback` (previous)
- Output: "Rolled back to version `<id>`."
- **Critical warnings (always show all 6):**
  1. Only code is rolled back  -  routes, triggers NOT reverted
  2. KV/D1/R2 data NOT reverted
  3. Secrets NOT reverted
  4. Blocked by Durable Object migrations
  5. Blocked by deleted resources
  6. 100 versions retained max

Source: design doc lines 448–451, V2 spec lines 402–424.

### Task 1D: `references/subcommands-delete.md`

- Worker name from config if omitted
- 6-step flow: (1) `wrangler delete --dry-run`, (2) cannot-be-undone warning, (3) list resources NOT auto-deleted, (4) confirmation required, (5) `wrangler delete`, (6) post-delete cleanup commands for KV/D1/R2 + DNS note
- Never auto-delete shared resources

Source: design doc lines 455–461, V2 spec lines 428–443.

### Task 1E: `references/subcommands-preview.md`

- Command: `wrangler versions upload`
- Parse version ID and preview URL
- Preview URL format: `<VERSION_PREFIX>-<WORKER_NAME>.$SUBDOMAIN.workers.dev`
- If wrangler >= 4.21.0 → offer stable preview alias
- Promote: "To deploy: `/fling` or `wrangler versions deploy <id>@100%`"
- Restrictions: .workers.dev only, no tail support, incompatible with DO, ES Modules only

Source: design doc lines 465–470, V2 spec lines 381–400.

### Task 1F: `references/subcommands-dev.md`

- Command: `wrangler dev`
- Default port 8787; if in use → suggest `--port 8788`
- Optional `--tunnel` with unreliability warning
- Gotchas: Workers AI bills neurons in dev, KV/D1/R2 simulated locally by default
- "Start and return"  -  don't block Claude session
- Output: "Dev server running at http://localhost:8787. Press Ctrl+C to stop."

Source: design doc lines 474–479, V2 spec lines 466–483.

## Phase 2  -  SKILL.md Rewrite (1 task, sequential after Phase 1)

Complete rewrite of `skills/fling/SKILL.md`. This is the highest-risk file with the tightest constraints.

### Constraints
- Body (after frontmatter `---`) ≤ 200 lines, target ~150
- `description` + `when_to_use` combined ≤ 1,536 chars
- Use `>` (folded scalar) for `allowed-tools`  -  matches V1 convention
- No HC-1 prohibited commands as executable backtick injections or in allowed-tools
- All `${CLAUDE_SKILL_DIR}/references/*.md` paths must resolve to real files

### Frontmatter Updates (lines 1–18)
- `description`: "Deploy artifacts to Cloudflare Workers. Scaffolds wrangler config with auto-detected bindings (KV, D1, R2, AI), runs builds, deploys. Also: tail logs, preview, rollback, delete, dev server."
- `when_to_use`: "Use when the user says "fling this", "deploy to CF", "deploy to cloudflare", "make this live", "publish this", "ship it", "put this on the edge", wants a live URL, or says "fling tail/preview/rollback/delete/dev"."
- `argument-hint`: "[subcommand-or-name-or-path]"
- `allowed-tools`: Add `cat package.json`, `cat tsconfig.json`, `grep *`, `jq *` to V1 set

### Pre-flight (lines 19–48)
Three `!` backtick injections:
```
!`which wrangler 2>/dev/null || echo "NOT_FOUND"`
!`wrangler --version 2>/dev/null | grep -oP '\d+\.\d+\.\d+' || echo "UNKNOWN"`
!`wrangler whoami --json 2>/dev/null || echo "NOT_AUTHED"`
```
- NOT_FOUND → tell user to install, stop
- NOT_AUTHED → tell user to login, stop
- Parse `$WRANGLER_VERSION` from --version output. If UNKNOWN, warn, continue with V1 behavior
- Parse `$TIER` (free/paid) from whoami JSON account plan. If detection fails, assume free
- Parse `$SUBDOMAIN` from whoami JSON for real URL in confirmation
- Version gates table: auto-provisioning ≥ 4.45.0, run_worker_first array ≥ 4.20.0, preview aliases ≥ 4.21.0, framework autoconfig ≥ 4.55.0

### Subcommand Routing (lines 49–58)
```
If $target is one of: tail, rollback, delete, preview, dev
  → Read ${CLAUDE_SKILL_DIR}/references/subcommands-$target.md and follow those instructions.
  Stop processing the deploy flow below.
Otherwise → continue with deploy flow.
```

### Deploy Target Detection (lines 59–78)
Preserve V1 6-step detection, enhance step 5:
- If framework detected AND wrangler >= 4.55.0 → flag for `--x-autoconfig`
- If `@cloudflare/vite-plugin` in deps → build handled by plugin
- Otherwise → "Run `npm run build` first." Stop.

### Detection Engine (lines 79–118)
**Binding detection  -  tiered confidence:**
- HIGH (auto-add): D1 `.prepare()` chain, KV `.getWithMetadata()`, R2 `.createMultipartUpload()`/`.resumeMultipartUpload()`, AI `env.X.run("@cf/...")`, TypeScript Env interface types
- MEDIUM (confirm): KV `.get()`/`.put()`/`.list()` alone, R2 `.get()`/`.put()`/`.head()` alone, D1 `.exec()` alone
- AI always confirms regardless of confidence (HC-2 billing)
- Use `env` property name as binding name, validate as JS identifier, deduplicate AI to one per Worker

**Secret detection (HC-1):** env.X where X contains KEY/SECRET/TOKEN/PASSWORD/CREDENTIAL/AUTH → "Set it in a separate terminal: `wrangler secret put X`". Never run prohibited commands.

**Build step detection:** Check package.json deps for framework list (next, astro, @sveltejs/kit, nuxt, vite, @angular/core, react-router, solid-start, @tanstack/start). Flag autoconfig vs build block vs vite plugin. Warn about monorepo workspaces.

**SPA detection:** SPA framework + static assets → `not_found_handling`. Worker + API routes → `run_worker_first`.

**Cron detection:** `scheduled()` handler → prompt for cron expression.

### Config Scaffolding (lines 119–128)
- Load `${CLAUDE_SKILL_DIR}/references/deploy-templates.md`
- If no wrangler config → scaffold `wrangler.jsonc` with detected bindings/build/SPA/cron
- If existing config → do NOT overwrite; inform user of missing bindings

### Confirmation + Billing Warnings (lines 129–143)
Display: project name, deploy type, detected bindings (grouped by confidence), build step, billing warnings, URL with real subdomain.

Billing warnings (HC-2) collected by tier:
- AI + any tier: "Workers AI: local dev bills neurons. 10K neurons/day free."
- AI + paid: "Overage: $0.011 per 1K neurons."
- AI + free: "When neurons exhausted, AI calls return errors."
- Cron + free: "Free tier: 10ms CPU limit per cron invocation."
- D1 provisioned: "D1 auto-provisioned  -  run `wrangler d1 list --json` for database_id after deploy."
- Deploy failure + provisioning: "Check Cloudflare dashboard for orphaned resources."

Ask: "Fling to `<name>.$SUBDOMAIN.workers.dev`? (y/n)"

### Deploy + Result Handling (lines 144–155)
- `WRANGLER_OUTPUT_FILE_PATH=/tmp/fling-deploy-out.json wrangler deploy` (add `--x-autoconfig` if flagged)
- Parse JSON output for URL, fallback to stdout regex
- On success: "Flung! Live at `<URL>`" + provisioning notices
- On failure: surface error verbatim + orphan resource warning if provisioning was involved

## Phase 3  -  Metadata Updates (3 tasks, parallel after Phase 2)

### Task 3A: Update `plugin.json`
- `version`: "1.0.0" → "2.0.0"
- `description`: "Deploy artifacts from Claude Code to Cloudflare Workers in one command. Auto-detects bindings, builds, and deploys with lifecycle management."

### Task 3B: Update `README.md`
Add after existing "Usage" section:
- **Lifecycle Commands (V2)**  -  tail, preview, rollback, delete, dev with examples
- **What It Detects (V2)**  -  KV/D1/R2 bindings, AI, secrets, build steps, SPA, cron

Add new section:
- **Security**  -  secrets never pass through Claude Code

Replace "What's Next" with V3+ items: DO, Queues, gradual rollouts, D1 migrations, promote, PostToolUse hooks.

### Task 3C: Delete `wrangler-templates.md`
Safe to delete after SKILL.md no longer references it (now references `deploy-templates.md`).

## Phase 4  -  Validation Script + Checks

### Task 4A: Create `scripts/validate.sh`

Create a reusable validation script that runs all 9 automated checks. Should be executable, exit non-zero on any failure, and output pass/fail per check.

Run the 9 automated validation checks from the design spec:

1. YAML frontmatter parses without errors
2. All `references/*.md` files exist and are non-empty (expect exactly 6: deploy-templates + 5 subcommands)
3. `plugin.json` is valid JSON with correct `skills` path
4. No HC-1 prohibited commands in SKILL.md or reference files (as executable `!` injections  -  prose mentions are OK)
5. `description` + `when_to_use` combined ≤ 1,536 characters
6. SKILL.md body ≤ 200 lines
7. Each reference file ≤ 100 lines
8. Every `${CLAUDE_SKILL_DIR}/references/*.md` path in SKILL.md resolves to a real file
9. All binding names in templates are valid JS identifiers

## Verification

After implementation, verify end-to-end:

1. **Smoke test `/fling`** on a static `index.html`  -  should produce a live URL (V1 preservation)
2. **Test `/fling tail`**  -  should route to subcommand reference, run `wrangler tail`
3. **Test binding detection**  -  Worker with `env.DB.prepare().bind()` should auto-detect D1
4. **Test HC-1**  -  Worker referencing `env.API_KEY` should trigger separate-terminal instruction, never run prohibited commands
5. **Test HC-2**  -  Worker with AI binding should show billing warning before confirmation
6. **Run all 9 automated validation checks**  -  all must pass

## Critical Files

- `docs/superpowers/specs/2026-05-11-fling-v2-design.md`  -  authoritative design spec (use over V2 spec for conflicts)
- `flingv2spec.md`  -  supplementary detail for gotchas, error taxonomy, feature behavior
- `skills/fling/SKILL.md`  -  core skill file (highest risk, tightest constraints)
- `skills/fling/references/deploy-templates.md`  -  consolidated config templates
- `skills/fling/references/subcommands-{tail,rollback,delete,preview,dev}.md`  -  lifecycle subcommands

## Risk Mitigation

| Risk | Severity | Mitigation |
|------|----------|------------|
| SKILL.md exceeds 200-line ceiling | HIGH | Use tables over prose for detection rules; templates live in reference file, not SKILL.md |
| HC-1 validation false positive on documented prohibited commands | MEDIUM | Validation checks for `!` backtick injections only, not prose mentions |
| deploy-templates.md exceeds 100 lines | MEDIUM | Minimize comments in templates; use inline JSONC comments |
| YAML `allowed-tools` multiline parsing | LOW | Use `>` folded scalar matching V1 convention |
| Interrupted upgrade breaks V1 | LOW | Delete wrangler-templates.md last (Phase 3C) |
