# /fling dev

Start a local dev server for the Worker in cwd.

## Command

```bash
wrangler dev
```

Default port: **8787**.

If port is already in use:
```bash
wrangler dev --port 8788
```

## Public URL (optional)

```bash
wrangler dev --tunnel
```

**WARNING:** `--tunnel` is unreliable  -  tunnels drop intermittently and URLs change between restarts. Only use when the user explicitly needs a public URL.

## Start and return

Run `wrangler dev` in the background so the Claude session is **NOT blocked**.
Do not wait for the process to exit  -  start it and return immediately.

```bash
# Example: run in background
wrangler dev &
```

## Local secrets

Secrets set with `wrangler secret put` live **only in the deployed Worker** — they are NOT
available to `wrangler dev`. For local runs, put them in a `.dev.vars` file at the project root
(dotenv format), which wrangler loads automatically in dev:

```
# .dev.vars  (gitignore this — never commit)
API_KEY=local-dev-value
DB_PASSWORD=local-dev-value
```

If the Worker reads a secret (a binding whose name contains KEY/SECRET/TOKEN/PASSWORD/
CREDENTIAL/AUTH) and no `.dev.vars` exists, warn the user it will be `undefined` locally and
tell them to create one. Confirm `.dev.vars` is in `.gitignore`; never print real secret values.

## Gotchas

- **Workers AI bills neurons even in dev mode.** AI bindings hit the real API; costs accrue.
- **KV / D1 / R2 are simulated locally** by default  -  they do NOT hit production data.
- **DO NOT** leave `wrangler dev` running in the foreground  -  it blocks the session indefinitely.
- **Secrets are not loaded from the deployed Worker.** Use `.dev.vars` (see above).

## Output

After starting the dev server, tell the user:

> Dev server running at http://localhost:8787. Press **Ctrl+C** to stop.
