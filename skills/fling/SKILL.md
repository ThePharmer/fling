---
name: fling
description: Deploy artifacts to Cloudflare Workers via MCP. Scaffolds wrangler config with auto-detected bindings (KV, D1, R2, AI), runs builds, deploys. Also: tail logs, preview, rollback, delete, dev server.
when_to_use: Use when the user says "fling this", "deploy to CF", "deploy to cloudflare", "make this live", "publish this", "ship it", "put this on the edge", wants a live URL, or says "fling tail/preview/rollback/delete/dev".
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
---

## Pre-flight

!`python3 -c "import os; print('AUTH_OK' if os.environ.get('CLOUDFLARE_API_TOKEN') else 'NO_TOKEN')" 2>/dev/null || echo "NO_PYTHON"`

- NO_PYTHON → Python 3.10+ and `uv` are required. Stop.
- NO_TOKEN → Configure your Cloudflare API token via `/plugin` settings or set CLOUDFLARE_API_TOKEN env var. Stop.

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
| Any | TS `Env` interface types: `KVNamespace`, `D1Database`, `R2Bucket`, `Ai` |

**MEDIUM confidence (confirm with user):**

| Binding | Signal |
|---|---|
| KV | `env.X.get()`/`.put()`/`.list()` alone |
| R2 | `env.X.get()`/`.put()`/`.head()` alone |
| D1 | `env.X.exec()` alone |

AI ALWAYS confirms regardless of confidence  -  billing impact (HC-2).

Per binding: use env property name as binding name, validate as JS identifier, deduplicate AI to one per Worker, skip if already in existing config.

### Secret detection

If env.X where X contains KEY/SECRET/TOKEN/PASSWORD/CREDENTIAL/AUTH → tell user: "Set in a separate terminal: `wrangler secret put X`". NEVER run any command that surfaces secret values.

### Build detection

Check package.json for frameworks: next, astro, @sveltejs/kit, nuxt, vite, @angular/core, react-router, solid-start, @tanstack/start. Flag autoconfig vs build block vs vite plugin. Warn about monorepo workspaces.

### SPA detection

SPA framework + static assets → `not_found_handling: "single-page-application"`.
Worker + API routes → `run_worker_first` (array or boolean `true`).

### Cron detection

`scheduled()` handler found → prompt user for cron expression.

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
