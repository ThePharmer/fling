---
name: fling
description: Deploy artifacts to Cloudflare Workers via MCP. Scaffolds wrangler config with auto-detected bindings (KV, D1, R2, AI, DO, Queues, Vectorize, Workflows), runs builds, deploys. Also: tail logs, preview, rollback, delete, dev server. Manual invocation only (/fling).
argument-hint: "[subcommand-or-name-or-path]"
arguments: [target]
disable-model-invocation: true
allowed-tools: >
  mcp__plugin_fling_fling__deploy_worker
  mcp__plugin_fling_fling__tail_worker
  mcp__plugin_fling_fling__rollback_worker
  mcp__plugin_fling_fling__delete_worker
  mcp__plugin_fling_fling__preview_worker
  mcp__plugin_fling_fling__dev_worker
  Bash(cat wrangler.toml)
  Bash(cat wrangler.jsonc)
  Bash(cat package.json)
  Bash(cat tsconfig.json)
  Bash(grep *)
  Bash(jq *)
  Bash(ls *)
  Bash(mkdir *)
  Bash(du *)
  Bash(find *)
  Bash(wc *)
---

## Pre-flight

!`python3 -c "import os; print('AUTH_OK' if os.environ.get('CLOUDFLARE_API_TOKEN') else 'NO_TOKEN')" 2>/dev/null || echo "NO_PYTHON"`

- NO_PYTHON → Python 3.10+ and `uv` are required. Stop.
- NO_TOKEN → advisory only, do NOT stop: this check runs in the user's shell, but a token
  configured via `/plugin` settings lives only in the MCP server's environment and is
  invisible here. Note: "No token visible in this shell — if you configured it via /plugin
  settings, that's fine; the deploy tool will fail clearly if it's actually missing."

## Subcommand routing

If $target is one of: **tail, rollback, delete, preview, dev**
→ Read `${CLAUDE_SKILL_DIR}/references/subcommands-$target.md` and follow those instructions. Stop here.

Otherwise → continue with deploy flow.

## Deploy target detection

Target: $target. If path → use directly. If name (no `/` or `.`) → project name, auto-detect below.

If $target is empty, detect:
1. `dist/` or `build/` exists → static asset directory
2. `index.html` at root → `.` as static asset directory
3. Single `.html` file → `.` as static asset directory
4. `src/index.ts` or `src/index.js` with fetch handler → Worker script
5. `package.json` with `build` script but no `dist/`/`build/`:
   - Framework detected → flag `$AUTOCONFIG=true`, continue
   - `@cloudflare/vite-plugin` in deps → build handled by plugin, continue
   - Otherwise → "Run `npm run build` first." Stop.
6. None match → ask user what to deploy

## Detection engine

### Binding detection

**HIGH confidence (auto-add):**

| Binding | Signal |
|---|---|
| D1 | `env.X.prepare()` chain (`.bind()`/`.first()`/`.run()`/`.all()`/`.raw()`) |
| KV | `env.X.getWithMetadata()` |
| R2 | `env.X.createMultipartUpload()` / `.resumeMultipartUpload()` |
| AI | `env.X.run("@cf/...")` |
| Durable Object | exported class `extends DurableObject`, OR `env.X.idFromName()`/`.idFromString()`, OR TS type `DurableObjectNamespace` |
| Queues | `env.X.send(`/`.sendBatch(`, OR TS type `Queue` |
| Vectorize | `env.X.query(`/`.insert(`/`.upsert(`, OR TS type `VectorizeIndex`/`Vectorize` |
| Workflows | exported class `extends WorkflowEntrypoint`, OR `env.X.create(`, OR TS type `Workflow` |
| Any | TS `Env` interface types: `KVNamespace`, `D1Database`, `R2Bucket`, `Ai`, `DurableObjectNamespace`, `Queue`, `VectorizeIndex`, `Workflow` |

**MEDIUM confidence (confirm with user):**

| Binding | Signal |
|---|---|
| KV | `env.X.get()`/`.put()`/`.list()` alone |
| R2 | `env.X.get()`/`.put()`/`.head()` alone |
| D1 | `env.X.exec()` alone |

AI ALWAYS confirms regardless of confidence  -  billing impact (HC-2).

Per binding: use env property name as binding name, validate as JS identifier, deduplicate AI to one per Worker, skip if already in existing config.

**Durable Objects & Workflows** also need the exported `class_name`. For a DO, scaffold the paired `migrations` entry (template 5a) using `new_sqlite_classes` — a DO binding without a migration fails the deploy. If the class is `extends DurableObject` (SQLite) use `new_sqlite_classes`; only use `new_classes` if you can confirm a legacy KV-backed DO. External DOs (binding has `script_name`) get no local migration.

### Secret detection

If env.X where X contains KEY/SECRET/TOKEN/PASSWORD/CREDENTIAL/AUTH:
- Scaffold the names into `secrets: { required: [...] }` (template 7a) so a deploy with
  unset secrets fails at deploy time instead of shipping `undefined` to production.
- Tell user: "Set in a separate terminal: `wrangler secret put X`". Warn that the deploy
  will fail cleanly until the secrets are set. NEVER run any command that surfaces secret values.

### Build detection

Check package.json for frameworks: next, astro, @sveltejs/kit, nuxt, vite, @angular/core, react-router, solid-start, @tanstack/start. Flag autoconfig vs build block vs vite plugin. Warn about monorepo workspaces.

### SPA detection

SPA framework + static assets → `not_found_handling: "single-page-application"`.
Worker + API routes → `run_worker_first` (array or boolean `true`).

### Cron detection

`scheduled()` handler found → prompt user for cron expression.

### Runtime compatibility detection

Worker source imports a Node built-in (`import ... from "node:..."`, or bare `fs`/`path`/`crypto`/`stream`/`buffer`), OR a detected binding needs it (Hyperdrive + `pg`/`postgres`, or `aws-sdk`) → add `compatibility_flags: ["nodejs_compat"]` (template 9). Skip if already present in existing config.

### Observability

For any **Worker** deploy (has `main`, not asset-only), scaffold `observability: { enabled: true, head_sampling_rate: 1 }` (template 8) when no `observability` block exists. This is what makes `/fling tail` return logs — without it, tail attaches but sees nothing. Asset-only sites skip this.

## Config scaffolding

Read `${CLAUDE_SKILL_DIR}/references/deploy-templates.md` for templates.

- No wrangler config → scaffold `wrangler.jsonc` with detected bindings/build/SPA/cron.
- Existing config → do NOT overwrite. Inform user of any missing bindings to add manually.
- Name: $target if name, else parent dir. Sanitize: `^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$`.

## Route and domain detection

Check existing wrangler config for routes and custom domains:

```bash
# Routes
grep -o '"routes"[[:space:]]*:' wrangler.jsonc 2>/dev/null || grep '^routes' wrangler.toml 2>/dev/null
# Custom domains
grep -o '"custom_domains"[[:space:]]*:' wrangler.jsonc 2>/dev/null || grep 'custom_domains' wrangler.toml 2>/dev/null
```

If routes or custom domains are found:
- Display the actual domain/route in the confirmation prompt instead of `<name>.workers.dev`
- Example: "Fling to `app.example.com`? (y/n)" instead of "Fling to `my-app.workers.dev`? (y/n)"

If deploying a new project and the user mentions a custom domain:
- Ask: "Would you like to route this to a custom domain? (If so, the domain must already be configured in your Cloudflare account.)"
- Pass the domain via the `domain` parameter to `deploy_worker`

## Size pre-check (limit guardrail)

Before the confirmation prompt, catch deploys that will be rejected server-side.

**Static assets** (tier-independent limits — safe to enforce):
```bash
du -sb "$ASSET_DIR" | cut -f1            # total bytes
find "$ASSET_DIR" -type f | wc -l        # file count
```
- > 26214400 bytes (25 MiB) → warn: "Assets exceed the 25 MiB Workers Assets limit; deploy will fail. Trim or split the bundle."
- > 20000 files → warn: "Over the 20,000-file Workers Assets limit; deploy will fail."

**Worker script size** is tier-dependent. Check the declared tier first:

```bash
echo "${FLING_WORKERS_TIER:-unset}"
```

- `free` → warn if the script bundle likely exceeds **3 MiB compressed** (10 MiB uncompressed is a reasonable proxy when gzip size is unknown): "Script exceeds the free-plan compressed limit (3 MiB as of mid-2026); deploy will likely fail. Upgrade to Workers Paid or shrink the bundle."
- `paid` → warn only past **10 MiB compressed**.
- `unset` → do **not** hardcode a pass/fail number. If the bundle looks large, note: "Large Worker bundle — if you hit a size error on deploy, you're over your plan's compressed-script limit (3 MiB free / 10 MiB paid, as of mid-2026). Set the Workers Plan Tier in `/plugin` settings (or `FLING_WORKERS_TIER`) for exact pre-checks."

In every case wrangler's own deploy error remains the source of truth; surface it verbatim (see Deploy + result handling). Limits drift — if a warning contradicts a successful deploy, trust the deploy.

## Confirmation + billing warnings

Display: project name, deploy type, detected bindings (grouped HIGH/MEDIUM), build step, URL.

**Billing warnings (HC-2) by tier:**
- AI (any tier): "Workers AI: local dev bills neurons. 10K neurons/day free."
- AI + paid: "Overage: $0.011 per 1K neurons."
- AI + free: "When neurons exhausted, AI calls return errors."
- Cron + free: "Free tier: 10ms CPU limit per cron invocation."
- D1 provisioned: "D1 auto-provisioned  -  run `wrangler d1 list --json` for database_id after deploy."
- Deploy failure + provisioning: "Check Cloudflare dashboard for orphaned resources."

Ask: "Fling to `<name>.workers.dev`? (y/n)"

## Deploy + result handling

Use the `deploy_worker` MCP tool with the script path. Set `autoconfig=true` if $AUTOCONFIG is set.

Parse the result for URL and version info.

- Success: "Flung! Live at `<URL>`" + provisioning notices (D1 database_id, etc.).
- Failure: surface error verbatim + orphan resource warning if provisioning was involved.
- Protected-worker refusal (name is in the user's Protected Workers list): relay the error
  as intentional protection, NOT a bug. Suggest deploying under a different name. Do NOT
  suggest removing the name from the protected list unless the user asks how.

### Persisting auto-provisioned IDs

When a binding was scaffolded without an explicit id (D1/KV/R2/Vectorize), the resource is
auto-provisioned on first deploy. Close the loop so the next deploy reuses it instead of
re-provisioning:

1. **Re-read `wrangler.jsonc`.** Wrangler writes provisioned IDs back into the config itself
   on first deploy — if the id is now present, you're done; just tell the user it was pinned.
2. **Else use `result.provisioned`.** If the deploy result includes a `provisioned` array,
   write each `binding`'s id key (`database_id`/`namespace_id`/`bucket_name`/`index_name`)
   into the matching binding in `wrangler.jsonc`.
3. **If an id is still missing**, tell the user it will be auto-provisioned again next deploy
   unless pinned, and how to pin it (e.g. `wrangler d1 list`). Do not guess an id.

Confirm the updated `wrangler.jsonc` should be committed so the IDs persist.
