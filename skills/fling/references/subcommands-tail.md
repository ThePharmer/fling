# /fling tail

Stream live logs from a deployed Worker.

## Worker name

If worker-name is provided as `$target`, use it directly.

If omitted, resolve from wrangler config in cwd:
```bash
# jsonc
cat wrangler.jsonc 2>/dev/null | grep -o '"name"[[:space:]]*:[[:space:]]*"[^"]*"' | head -1 | cut -d'"' -f4

# toml fallback
cat wrangler.toml 2>/dev/null | grep '^name' | head -1 | sed 's/.*=[[:space:]]*"\?\([^"]*\)"\?/\1/'
```

If neither config exists, ask the user for the worker name.

## Command

```bash
wrangler tail <worker-name>
```

## Filters

Append any combination:

```bash
wrangler tail <worker-name> --status error
wrangler tail <worker-name> --method GET
wrangler tail <worker-name> --method POST
wrangler tail <worker-name> --search "string"
```

Multiple filters can combine:
```bash
wrangler tail <worker-name> --status error --method POST --search "timeout"
```

## Gotchas

- **Max 10 concurrent tail sessions per Worker** (dashboard + CLI combined). If you hit the limit, close other sessions first.
- **High-traffic Workers enter sampling mode**  -  not every request appears in output.
- **WebSocket log buffering**  -  logs may batch and flush only on disconnect; gaps during live streaming are normal.
- **Ctrl+C to stop.** The WebSocket connection stays open until interrupted.
- **DO NOT** parse tail output programmatically in this session  -  it streams indefinitely.

## Output

After starting the tail, tell the user:

> Streaming logs for `<worker-name>`. Press **Ctrl+C** to stop.
