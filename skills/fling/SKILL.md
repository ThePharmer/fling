---
name: fling
description: Deploy artifacts to Cloudflare Workers. Scaffolds wrangler config, runs wrangler deploy, returns a live URL. Use for static HTML, built frontend apps (dist/build folders), or simple Worker scripts.
when_to_use: Use when the user says "fling this", "deploy to CF", "deploy to cloudflare", "make this live", "publish this", "ship it", "put this on the edge", or wants a live URL for something they just built.
argument-hint: "[name-or-path]"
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
  Bash(mkdir *)
  Bash(WRANGLER_OUTPUT_FILE_PATH=*)
---

## Pre-flight

!`which wrangler 2>/dev/null || echo "NOT_FOUND"`
!`wrangler whoami --json 2>/dev/null || echo "NOT_AUTHED"`

If wrangler is NOT_FOUND, tell the user to run `npm i -g wrangler` and stop.
If auth check is NOT_AUTHED or returns an error, tell the user to run `wrangler login` and stop.

## Deploy target

The user's target is: $target

If $target is empty, detect what to deploy:
1. If `dist/` or `build/` exists, use that as static asset directory
2. If `index.html` exists at root, use `.` as static asset directory
3. If a single `.html` file exists, use `.` as static asset directory
4. If `src/index.ts` or `src/index.js` exists with an export default containing a fetch handler, treat as Worker script
5. If a `package.json` exists with a `build` script but no `dist/` or `build/` folder, tell the user: "Looks like you need to run `npm run build` first." and stop.
6. If none match, ask the user what to deploy

If $target is a path, use it directly. If it looks like a name (no `/` or `.`), use it as the project name and still auto-detect the deploy directory.

## Scaffold wrangler config

If no `wrangler.toml` or `wrangler.jsonc` exists, create a `wrangler.jsonc`.

Read templates from `${CLAUDE_SKILL_DIR}/references/wrangler-templates.md` for the correct format.

Derive the project name:
1. Use $target if it's a name (not a path)
2. Otherwise use the parent directory name
3. Sanitize: lowercase, strip non-alphanumeric characters except hyphens, collapse multiple hyphens, remove leading/trailing hyphens, truncate to 63 chars. Must match: `^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$`

If a wrangler config already exists (either .toml or .jsonc), use it as-is. Do not overwrite.

## Confirm

Show the user:
- Project name
- What's being deployed (directory or script)
- Expected URL pattern: `https://<name>.<subdomain>.workers.dev`

Ask: "Fling to <name>.workers.dev? (y/n)"

## Deploy

Run:
```bash
WRANGLER_OUTPUT_FILE_PATH=/tmp/fling-deploy-out.json wrangler deploy
```

Parse the structured output file for the deployed URL:
```bash
grep '"type":"deploy"' /tmp/fling-deploy-out.json | jq -r '.targets[0]'
```

If `WRANGLER_OUTPUT_FILE_PATH` is not supported (older wrangler), fall back to extracting the URL from stdout via regex.

## Secrets — NEVER handle secret values

Everything in this conversation — including tool output and `!` backtick injection — is visible to the LLM. Secret values (API keys, tokens, passwords) must NEVER pass through this skill.

If the deployed Worker needs secrets (e.g., code references `env.API_KEY`, `env.DATABASE_URL`):
1. Tell the user which secrets are needed
2. Tell them to run `wrangler secret put SECRET_NAME` **in a separate terminal** — not here
3. Do NOT offer to run the command, accept the value as input, read `.env` files, or echo environment variables
4. Do NOT run `printenv`, `env`, `cat .env`, or any command that would surface secret values

The skill's role is detection and instruction only. The user handles secret values entirely outside Claude Code.

## Result

On success: "Flung! Live at <URL>"
On failure: surface the wrangler error output verbatim. Do not swallow errors.
