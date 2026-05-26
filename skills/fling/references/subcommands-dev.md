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

## Gotchas

- **Workers AI bills neurons even in dev mode.** AI bindings hit the real API; costs accrue.
- **KV / D1 / R2 are simulated locally** by default  -  they do NOT hit production data.
- **DO NOT** leave `wrangler dev` running in the foreground  -  it blocks the session indefinitely.

## Output

After starting the dev server, tell the user:

> Dev server running at http://localhost:8787. Press **Ctrl+C** to stop.
