# Fling - V1 Spec (Revised)

> Fling artifacts from Claude Code to Cloudflare Workers in one command.

## What It Is

A Claude Code skill that deploys AI-generated artifacts (HTML, JS, static sites) to Cloudflare Workers via Wrangler. One command: `/fling`. Output: a live URL.

## Who It's For

Developers using Claude Code who want to take something they just built in a session and make it live without leaving their terminal. No dashboard clicking, no manual scaffolding.

## V1 Scope - The Rule

If it's not required to go from "artifact on disk" to "live URL in terminal," it's not V1.

---

## Skill Definition

### SKILL.md Frontmatter

```yaml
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
```

### Key design decisions

- **`disable-model-invocation: true`**: Deployment has side effects. User-initiated only via `/fling`.
- **`allowed-tools`**: Pre-approves wrangler and filesystem inspection so Claude doesn't prompt for every bash call during deploy. **Note:** There is a [known bug (issue #14956)](https://github.com/anthropics/claude-code/issues/14956) where skill-scoped `allowed-tools` Bash permissions may still prompt for approval despite being listed. If this affects deploy UX, users may need to grant permissions manually on first run. Monitor this issue.
- **`arguments: [target]`**: Enables `$target` substitution in the skill body. `/fling my-app` makes `$target` = `my-app`. `/fling ./dist` makes `$target` = `./dist`. (Named arguments via the `arguments` frontmatter field; `$ARGUMENTS` is also available as the full raw string.)
- **No `context: fork`**: Fling needs access to the working directory and conversation context to know what was just built. Runs inline.
- **Concise body**: Skill content persists in context after invocation and counts against token budget on compaction. Keep it short  -  this is a one-shot action, not ongoing guidance.

---

## Skill Directory Structure

```
fling/
├── SKILL.md                          # Skill definition + instructions
└── references/
    └── wrangler-templates.md         # Config templates for static & worker deploys
```

Uses `${CLAUDE_SKILL_DIR}` to reference templates so paths resolve correctly whether installed as personal skill, project skill, or plugin. (Officially documented variable  -  resolves to the directory containing the skill's SKILL.md file.)

---

## SKILL.md Body (Draft)

```markdown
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

## Result

On success: "Flung! Live at <URL>"
On failure: surface the wrangler error output verbatim. Do not swallow errors.
```

---

## references/wrangler-templates.md

```markdown
# Wrangler Templates for Fling

## Static Site Deploy

Use when deploying HTML/CSS/JS files or a built frontend app.

jsonc:
{
  "name": "{{PROJECT_NAME}}",
  "compatibility_date": "{{TODAY_YYYY-MM-DD}}",
  "assets": {
    "directory": "{{ASSET_DIR}}"
  }
}

Equivalent toml (for reference only  -  generate jsonc for new projects):
name = "{{PROJECT_NAME}}"
compatibility_date = "{{TODAY_YYYY-MM-DD}}"

[assets]
directory = "{{ASSET_DIR}}"

## Worker Script Deploy

Use when deploying a JS/TS file with a fetch handler.

jsonc:
{
  "name": "{{PROJECT_NAME}}",
  "main": "{{ENTRY_POINT}}",
  "compatibility_date": "{{TODAY_YYYY-MM-DD}}"
}

## Template variables

- {{PROJECT_NAME}}: Sanitized project name (lowercase, alphanumeric + hyphens only, max 63 chars, no leading/trailing hyphens)
- {{TODAY_YYYY-MM-DD}}: Today's date in YYYY-MM-DD format
- {{ASSET_DIR}}: Path to the static assets directory (relative to wrangler.jsonc)
- {{ENTRY_POINT}}: Path to the Worker script entry point

## Why jsonc over toml

Cloudflare recommends wrangler.jsonc for new projects as of Wrangler v3.91.0+.
Some newer Wrangler features are only available to projects using JSON config.
```

---

## Prerequisites (Documented in README, Not Solved by Fling)

Fling does NOT handle these. The README tells users to do them once:

- Node.js installed
- `npm install -g wrangler` (or have it in project devDeps)
- `wrangler login` (one-time auth to Cloudflare)
- A Cloudflare account (free tier works)

The dynamic context injection checks for wrangler AND auth at invocation time and gives clear errors if either is missing.

---

## Error Handling

| Scenario | Detection | Response |
|---|---|---|
| `wrangler` not in PATH | `!`which wrangler`` returns NOT_FOUND | "Wrangler not found. Run `npm i -g wrangler` and try again." |
| Not authenticated | `!`wrangler whoami --json`` returns non-zero / NOT_AUTHED | "Not logged in to Cloudflare. Run `wrangler login` first." |
| Unbuilt project detected | `package.json` has `build` script, no `dist/` or `build/` | "Looks like you need to run `npm run build` first." |
| No deployable artifact found | Auto-detection finds nothing | "Nothing to fling. Pass a path, or make sure you have an index.html, dist/, or Worker script." |
| Invalid project name | Sanitized name fails regex | "Project name '<name>' isn't valid for Cloudflare Workers. Names must be alphanumeric with hyphens, max 63 chars." |
| Deploy fails | `wrangler deploy` non-zero exit | Surface wrangler's error output verbatim. Don't swallow it. |
| Name collision on CF | Wrangler overwrites existing Worker | Let wrangler handle it. Note in output: "Updated existing worker <name>." |

---

## Distribution

### Primary: Claude Code Plugin

```
fling/                          # Plugin root (GitHub repo)
├── skills/
│   └── fling/
│       ├── SKILL.md
│       └── references/
│           └── wrangler-templates.md
└── README.md
```

Install (two-step marketplace model):
```bash
# Step 1: Add the marketplace (one-time)
/plugin marketplace add thepharmer/fling

# Step 2: Install the plugin
/plugin install fling@thepharmer-fling
```

Or for local development/testing:
```bash
claude --plugin-dir ./fling
```

### Secondary: Manual Copy

Clone repo, copy `skills/fling/` into `~/.claude/skills/` for personal use or `.claude/skills/` for project use.

---

## What Is NOT V1

These are future PRs, not V1 scope:

- **Custom domains**  -  V1 is workers.dev subdomains only
- **KV/D1/R2 bindings**  -  V1 is static/simple Workers only
- **Preview/staging environments**  -  V1 deploys to production
- **Versioning/rollback**  -  V1 is fire-and-forget
- **Build step**  -  V1 assumes already-built output. No `npm run build` (but V1 detects the missing build and tells you)
- **CI/CD integration**  -  V1 is interactive, terminal-only
- **Teardown/undeploy** (`/unfling`?)  -  V1 doesn't manage lifecycle
- **MCP server wrapper**  -  Deploy from Claude.ai without Claude Code
- **Project registry**  -  Track what you've flung and where
- **`context: fork`**  -  Could run deploys in a subagent later for isolation

---

## README Structure

```
# Fling

> `/fling`  -  Ship artifacts from Claude Code to Cloudflare Workers.

[30-second GIF: prompt -> generate -> /fling -> live URL]

## What It Does
One sentence.

## Install

### Via Plugin Marketplace
/plugin marketplace add thepharmer/fling
/plugin install fling@thepharmer-fling

### Manual
Clone this repo, copy `skills/fling/` to `~/.claude/skills/`

## Prerequisites
Three bullets: Node, Wrangler, CF account.

## Usage
/fling
/fling my-cool-app
/fling ./dist

## How It Works
Five numbered steps. No jargon.

## What's Next
Bullet list of planned features. Link to issues.

## License
MIT
```

---

## Success Criteria

V1 is done when:

1. `/fling` deploys a single `index.html` to workers.dev and returns a live URL
2. `/fling` deploys a `dist/` folder to workers.dev and returns a live URL
3. `/fling` deploys a simple Worker script to workers.dev and returns a live URL
4. `/fling my-name` uses the provided name for the Worker
5. `/fling ./path` deploys from the specified path
6. Missing wrangler is caught with a clear error before attempting deploy
7. Missing auth is caught with a clear error before attempting deploy
8. Existing `wrangler.toml` or `wrangler.jsonc` is respected and not overwritten
9. New projects generate `wrangler.jsonc` (not toml)
10. README exists with install instructions and the GIF
11. Repo is public on GitHub as a Claude Code plugin

---

## Research Notes (Informing This Spec)

These findings from official docs and community research shaped the revisions above:

### Sources
- [Claude Code Skills docs](https://code.claude.com/docs/en/skills)  -  `${CLAUDE_SKILL_DIR}`, `allowed-tools`, `arguments`, `disable-model-invocation`, `!` backtick syntax all confirmed
- [Claude Code Plugin docs](https://code.claude.com/docs/en/plugins)  -  marketplace two-step install model
- [Cloudflare Wrangler Configuration](https://developers.cloudflare.com/workers/wrangler/configuration/)  -  jsonc preference, `[assets]` syntax
- [Cloudflare workers.dev routing](https://developers.cloudflare.com/workers/configuration/routing/workers-dev/)  -  name validation rules
- [Wrangler structured output (Nov 2025)](https://developers.cloudflare.com/changelog/post/2025-11-03-wrangler-output-file/)  -  `WRANGLER_OUTPUT_FILE_PATH`
- [Wrangler `whoami` command](https://developers.cloudflare.com/workers/wrangler/commands/general/)  -  `--json` flag for reliable auth check
- [allowed-tools bug #14956](https://github.com/anthropics/claude-code/issues/14956)  -  skill Bash permissions may still prompt

### Key Changes from Original Spec
1. **Auth pre-flight added**: `wrangler whoami --json` catches auth issues before deploy attempt
2. **Config format**: Generate `wrangler.jsonc` instead of `wrangler.toml` (Cloudflare recommendation since v3.91.0)
3. **URL extraction**: Use `WRANGLER_OUTPUT_FILE_PATH` structured JSON output instead of fragile stdout regex
4. **Name sanitization tightened**: Explicit regex, no underscores allowed (Cloudflare only allows `[a-z0-9-]`)
5. **Build detection**: Detects `package.json` with build script but missing output folder  -  tells user to build first
6. **Plugin install syntax**: Updated to two-step marketplace model per official docs
7. **allowed-tools bug noted**: Issue #14956 may cause permission prompts despite pre-approval

### Community Validation
- [Curated skills lists](https://github.com/travisvn/awesome-claude-skills)  -  active community ecosystem; potential distribution channel
- Note: Reddit research via MCP tool produced fabricated results (post IDs mapped to unrelated content). No Reddit-sourced claims are included in this spec.
