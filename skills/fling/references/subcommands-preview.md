# /fling preview

## Command

```bash
wrangler versions upload
```

Parse stdout for version ID and preview URL:
```
Version ID:  abc123def
Preview URL: https://abc123def-my-worker.my-subdomain.workers.dev
```

## Preview URL format

```
https://<VERSION_PREFIX>-<WORKER_NAME>.$SUBDOMAIN.workers.dev
```

- `VERSION_PREFIX`  -  first segment of the version ID emitted by `wrangler versions upload`
- `WORKER_NAME`  -  the `name` field from `wrangler.jsonc`
- `$SUBDOMAIN`  -  the account's workers.dev subdomain (from `wrangler whoami`)

## Stable preview alias (wrangler >= 4.21.0)

If wrangler version is 4.21.0+, offer a named preview alias:
```bash
wrangler versions upload --preview-alias <ALIAS_NAME>
```
This creates a persistent URL at `<ALIAS_NAME>-<WORKER_NAME>.$SUBDOMAIN.workers.dev` that survives re-uploads. Alias names must be lowercase letters, numbers, and dashes, starting with a letter.

Without `--preview-alias`, every upload still generates an auto-prefixed preview URL  -  the alias just adds a human-readable, stable alternative.

## Promote to production

After verifying the preview:

```
To deploy: /fling  or  wrangler versions deploy <VERSION_ID>@100%
```

## Restrictions

- **`.workers.dev` ONLY**  -  preview versions do NOT serve on custom domains
- **NO `wrangler tail`**  -  tail is not supported on preview versions
- **INCOMPATIBLE with Durable Objects**  -  Workers using DO bindings cannot use version preview
- **ES Modules ONLY**  -  Service Worker syntax is not supported for versioned uploads
