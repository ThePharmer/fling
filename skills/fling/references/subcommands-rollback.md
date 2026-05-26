# /fling rollback

## Usage

With version ID:
```bash
wrangler rollback <version-id>
```

Without version ID (reverts to the immediately previous version):
```bash
wrangler rollback
```

## Expected output

```
Rolled back to version `<id>`.
```

## CRITICAL WARNINGS  -  SHOW ALL 6 BEFORE EVERY ROLLBACK

**NEVER execute a rollback without displaying all six warnings to the user first.**
These are non-negotiable. Present them as a numbered block, verbatim.

---

> **Before rolling back, be aware of these limitations:**
>
> 1. **ONLY CODE IS ROLLED BACK**  -  routes, custom domains, cron triggers,
>    and other configuration are **NOT reverted**. If the current version
>    added or changed a route, that route stays after rollback.
>
> 2. **KV / D1 / R2 DATA IS NOT REVERTED**  -  storage is independent of
>    deployments. Data written by the current version persists. Rolling
>    back code does not undo data mutations.
>
> 3. **SECRETS ARE NOT REVERTED**  -  `wrangler secret put` changes are
>    separate from code versions. A rollback will not restore previous
>    secret values.
>
> 4. **BLOCKED BY DURABLE OBJECT MIGRATIONS**  -  if the current version
>    introduced a DO migration (new class, rename, delete), rollback
>    **will fail**. You must create a new forward deployment instead.
>
> 5. **BLOCKED BY DELETED RESOURCES**  -  if bindings reference a KV
>    namespace, D1 database, or R2 bucket that has since been deleted,
>    the rolled-back version **will fail at runtime** because the
>    binding target no longer exists.
>
> 6. **100 VERSIONS RETAINED MAX**  -  Cloudflare keeps the last 100
>    versions. Oldest versions are pruned automatically. If the target
>    version has been pruned, rollback is impossible.

---

After displaying all six, ask:
```
Proceed with rollback? (y/n)
```

## Confirmation flow

1. Show all 6 warnings (above)  -  **NO EXCEPTIONS**
2. If version-id was provided, echo it back: "Rolling back to version `<id>`"
3. If version-id was omitted, state: "Rolling back to the previous version"
4. Wait for explicit `y` confirmation before running the command

## Error handling

| Symptom | Likely cause |
|---|---|
| `"can't rollback with durable object migrations"` | Warning #4  -  DO migration blocks rollback |
| Version ID not found | Version pruned (warning #6) or typo |
| Worker runs but errors at runtime | Deleted binding target (warning #5) |

Surface wrangler error output verbatim. Do not swallow errors.
