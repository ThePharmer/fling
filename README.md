# Fling

> `/fling` — Ship artifacts from Claude Code to Cloudflare Workers.

<!-- TODO: [30-second GIF: prompt -> generate -> /fling -> live URL] -->

## What It Does

One command to deploy anything Claude Code just built — HTML pages, frontend apps, Worker scripts — to a live Cloudflare Workers URL.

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

- **Node.js** installed
- **Wrangler** installed: `npm i -g wrangler`
- **Cloudflare account** (free tier works) + one-time login: `wrangler login`

## Usage

```
/fling                  # Auto-detect and deploy
/fling my-cool-app      # Deploy with a custom name
/fling ./dist           # Deploy a specific directory
```

## How It Works

1. Checks that Wrangler is installed and you're logged in to Cloudflare
2. Detects what to deploy — a `dist/` folder, `index.html`, or Worker script
3. Generates a `wrangler.jsonc` config if one doesn't exist
4. Asks you to confirm the deploy target and project name
5. Runs `wrangler deploy` and returns your live URL

## What's Next

- Custom domains (beyond workers.dev)
- KV/D1/R2 bindings
- Preview/staging environments
- Teardown/undeploy (`/unfling`)
- Project registry — track what you've flung

## License

MIT
