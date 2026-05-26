# /fling delete

Delete a deployed Worker and guide cleanup of associated resources.

**NEVER AUTO-DELETE SHARED RESOURCES (KV, D1, R2, DNS).**
Always list them, never remove them without explicit user confirmation per resource.

---

## Step 0: Resolve Worker name

If no name argument, read from wrangler config in cwd:
```bash
grep -o '"name":\s*"[^"]*"' wrangler.jsonc | head -1   # fallback: wrangler.toml
```
**ABORT if no name can be resolved.**

## Step 1: Dry run

```bash
wrangler delete --name "$WORKER_NAME" --dry-run
```

Show the user exactly what will be affected.

## Step 2: Display warning

> This will delete Worker '**\<name\>**' and **cannot be undone**.

## Step 3: List associated resources (**NOT** auto-deleted)

| Resource | How to find |
|---|---|
| KV namespaces | `wrangler kv namespace list` / check config bindings |
| D1 databases | `[[d1_databases]]` in config |
| R2 buckets | `[[r2_buckets]]` in config |
| DNS records | Dashboard > DNS > routes pointing to this worker |

**THESE RESOURCES PERSIST AFTER WORKER DELETION.**

## Step 4: Require confirmation

> Delete Worker '**\<name\>**'? This cannot be undone. (yes/no)

**DO NOT PROCEED WITHOUT "yes".**

## Step 5: Delete the Worker

```bash
wrangler delete --name "$WORKER_NAME"
```

## Step 6: Post-delete cleanup (**ask before each resource**)

KV namespaces:
```bash
wrangler kv namespace delete --namespace-id <id>
```

D1 databases:
```bash
wrangler d1 delete <database-name>
```

R2 buckets:
```bash
wrangler r2 bucket delete <bucket-name>
```

DNS records -- **manual cleanup required:**
> Cloudflare dashboard > domain > DNS > delete routes pointing to the deleted Worker.

---

**NEVER** delete KV/D1/R2 without per-resource user confirmation.
**NEVER** assume a resource is unused -- it may be shared across workers.
**NEVER** skip the dry-run step.
If any cleanup command fails, show the error and continue to next resource.
