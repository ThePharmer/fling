# Fling

> `/fling`  -  Ship artifacts from Claude Code to Cloudflare Workers.

<!-- TODO: [30-second GIF: prompt -> generate -> /fling -> live URL] -->

## What It Does

One command to deploy anything Claude Code just built  -  HTML pages, frontend apps, Worker scripts  -  to a live Cloudflare Workers URL. V3 uses an MCP server for secure credential isolation  -  your Cloudflare API token never enters the LLM context.

## Install

### Via Plugin Marketplace

```
/plugin marketplace add thepharmer/fling
/plugin install fling@thepharmer-fling
```

### Manual

Clone this repo, copy `skills/fling/` to `~/.claude/skills/`

### Local Development

```bash
claude --plugin-dir ./fling
```

## Prerequisites

- **Python 3.10+** installed
- **uv** (Python package runner): `curl -LsSf https://astral.sh/uv/install.sh | sh`
- **Node.js** installed
- **Wrangler** installed: `npm i -g wrangler`
- **Cloudflare API token** with Workers permissions (see [Creating a Scoped Token](#creating-a-scoped-api-token))

## Auth Setup

### Desktop (with keychain)

```
/plugin install fling@thepharmer-fling
```

You'll be prompted to enter your Cloudflare API token. It's stored in your OS keychain (marked `sensitive: true` in plugin config).

Then: `/fling`

### Headless Linux

Inject `CLOUDFLARE_API_TOKEN` via a secret manager:

```bash
# pass
CLOUDFLARE_API_TOKEN=$(pass show cloudflare/api-token) claude

# 1Password
op run --env-file=.env -- claude

# Doppler
doppler run -- claude
```

### CI (GitHub Actions)

```yaml
env:
  CLOUDFLARE_API_TOKEN: ${{ secrets.CF_API_TOKEN }}
```

### Creating a Scoped API Token

1. Go to [Cloudflare Dashboard → API Tokens](https://dash.cloudflare.com/profile/api-tokens)
2. Create a custom token with:
   - **Account / Workers Scripts** → Edit
   - **Account / Workers KV Storage** → Edit (if using KV)
   - **Account / Workers R2 Storage** → Edit (if using R2)
   - **Account / D1** → Edit (if using D1)
3. Copy the token and use it with `/plugin` settings or as `CLOUDFLARE_API_TOKEN`

## Usage

```
/fling                  # Auto-detect and deploy
/fling my-cool-app      # Deploy with a custom name
/fling ./dist           # Deploy a specific directory
```

### Lifecycle Commands

```
/fling tail                 # Stream real-time logs
/fling tail --status error  # Stream errors only
/fling preview              # Upload without deploying to production
/fling rollback             # Revert to previous version
/fling rollback <version>   # Revert to specific version
/fling delete               # Tear down a deployed Worker
/fling dev                  # Start local dev server
```

## How It Works

1. Checks that your Cloudflare API token is configured
2. Detects what to deploy  -  a `dist/` folder, `index.html`, or Worker script
3. Generates a `wrangler.jsonc` config if one doesn't exist
4. Asks you to confirm the deploy target and project name
5. Deploys via MCP tool and returns your live URL

## Architecture

```
┌──────────────────┐     MCP (stdio)     ┌──────────────────┐
│   Claude Code    │◄───────────────────►│  fling MCP server │
│   (LLM agent)   │  tool calls only     │  (server.py)      │
│                  │                      │                   │
│  Never sees the  │                      │  Holds CF_API_    │
│  API token       │                      │  TOKEN in process │
└──────────────────┘                      └────────┬──────────┘
                                                   │
                                          wrangler CLI calls
                                                   │
                                          ┌────────▼──────────┐
                                          │  Cloudflare API   │
                                          └───────────────────┘
```

The MCP server runs as a separate process. The LLM interacts through 6 typed tools (`deploy_worker`, `tail_worker`, `rollback_worker`, `delete_worker`, `preview_worker`, `dev_worker`)  -  never through raw shell commands that could leak credentials.

## What It Detects

Fling scans your Worker code and auto-configures:
- **KV, D1, R2 bindings**  -  detected from env.X method calls
- **Workers AI**  -  detected from env.AI.run("@cf/...") with billing warning
- **Secrets**  -  detected and flagged (you set them in a separate terminal)
- **Build steps**  -  framework detection, auto-build before deploy
- **SPA routing**  -  single-page-application mode for React/Vue/Svelte/Angular
- **Cron triggers**  -  detected from scheduled() handler

## Security

V3 uses MCP credential isolation: the Cloudflare API token lives in the MCP server process, never in the LLM context. The LLM cannot extract the token because:

1. The token is injected via `userConfig` (stored in OS keychain with `sensitive: true`)
2. The MCP server only exposes typed tool interfaces  -  no shell access
3. There are no `Bash(wrangler *)` permissions  -  all wrangler calls go through the server

Secret values (API keys in your code) are still never handled  -  you set them via `wrangler secret put` in a separate terminal.

## What's Next

- Durable Objects support
- Queue bindings
- Gradual rollouts (traffic splitting)
- D1 migration management
- /fling promote (preview -> production)
- Project analysis tool (V4 — move detection into MCP server)

## License

MIT
