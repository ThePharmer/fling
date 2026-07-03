# Deploy Templates (wrangler.jsonc)

## 1. Static Site
```jsonc
{
  "$schema": "./node_modules/wrangler/config-schema.json",
  "name": "{{PROJECT_NAME}}",
  "compatibility_date": "{{TODAY}}",
  "assets": { "directory": "{{ASSET_DIR}}" }
}
```

## 2. Worker Script
```jsonc
{
  "$schema": "./node_modules/wrangler/config-schema.json",
  "name": "{{PROJECT_NAME}}",
  "main": "{{ENTRY_POINT}}",
  "compatibility_date": "{{TODAY}}"
}
```

## 3. SPA Mode
Add to `assets` block  -  serves index.html for all unmatched routes:
```jsonc
"assets": { "directory": "{{ASSET_DIR}}", "not_found_handling": "single-page-application" }
```

## 4. Full-Stack Mode
Worker handles API routes; assets serve everything else:
```jsonc
"assets": {
  "directory": "{{ASSET_DIR}}",
  "not_found_handling": "single-page-application",
  // Array form requires wrangler >= 4.20.0; use `"run_worker_first": true` for older
  "run_worker_first": ["/api/*"]  // bypasses asset serving, routes directly to Worker
}
```

## 5. Binding Templates
Add at top level alongside `name`/`main`:
```jsonc
// KV Namespace
"kv_namespaces": [{ "binding": "{{BINDING_NAME}}" }],
// D1 Database
"d1_databases": [{ "binding": "{{BINDING_NAME}}", "database_name": "{{PROJECT_NAME}}-db" }],
// R2 Bucket — NO bucket_name: emitting one puts a nonexistent bucket outside
// wrangler's auto-provisioning path. Binding-only auto-provisions on deploy.
"r2_buckets": [{ "binding": "{{BINDING_NAME}}" }],
// AI  -  **ONE per Worker max**
"ai": { "binding": "{{BINDING_NAME}}" }
```

### 5a. Durable Objects
A DO binding **requires** a paired `migrations` entry, or the deploy fails. SQLite-backed
classes use `new_sqlite_classes`; legacy KV-backed classes use `new_classes`.
```jsonc
"durable_objects": {
  "bindings": [{ "name": "{{BINDING_NAME}}", "class_name": "{{CLASS_NAME}}" }]
},
"migrations": [{ "tag": "v1", "new_sqlite_classes": ["{{CLASS_NAME}}"] }]
```
- External DO (class lives in another Worker) → add `"script_name": "{{OTHER_WORKER}}"` to the binding and **omit** the migration here.
- Never renumber an existing `tag`; append a new migration entry instead.

### 5b. Queues
```jsonc
"queues": {
  "producers": [{ "binding": "{{BINDING_NAME}}", "queue": "{{PROJECT_NAME}}-queue" }],
  "consumers": [{ "queue": "{{PROJECT_NAME}}-queue", "max_batch_size": 10 }]
}
```
- Producer-only (Worker enqueues) needs just `producers`. A consumer requires a `queue()` handler export.

### 5c. Vectorize
```jsonc
"vectorize": [{ "binding": "{{BINDING_NAME}}", "index_name": "{{PROJECT_NAME}}-index" }]
```

### 5d. Workflows
```jsonc
"workflows": [{ "binding": "{{BINDING_NAME}}", "name": "{{PROJECT_NAME}}-wf", "class_name": "{{CLASS_NAME}}" }]
```

## 6. Cron Triggers
```jsonc
"triggers": { "crons": ["{{CRON_EXPRESSION}}"] }
```
- Weekday numbering: **1=Sun, 7=Sat**
- **Free tier: max 5 cron triggers per account**
- Requires `scheduled()` handler export

## 7. Build Step
```jsonc
"build": {
  "command": "npm run build",  // runs before deploy
  "cwd": ".",                  // working directory for build command
  "watch_dir": "src"           // triggers rebuild on change during `wrangler dev`
}
```

## 7a. Required Secrets
When secret-like env access is detected, declare the names so a deploy with unset
secrets fails clearly at deploy time instead of running with `undefined` in production.
Values are still set only via `wrangler secret put` — never through the LLM (HC-1).
```jsonc
"secrets": { "required": ["{{SECRET_NAME}}"] }
```

## 8. Observability
Add for any **Worker** deploy (not asset-only sites). Required for `/fling tail` to return
logs — without it, tail attaches but production emits nothing.
```jsonc
"observability": { "enabled": true, "head_sampling_rate": 1 }
```
- `head_sampling_rate`: `1` = log every request (default). Lower it (e.g. `0.1`) for high-traffic Workers to cap log volume.
- Skip for static-asset-only sites (no Worker = no invocation logs).

## 9. Node.js Compatibility
Add when the Worker imports Node built-ins or a binding needs them (e.g. Hyperdrive + `pg`),
or it fails at runtime with "X is not supported":
```jsonc
"compatibility_flags": ["nodejs_compat"]
```

## 10. Smart Placement
**Only** add when the Worker accesses **D1 or Durable Objects** — placement optimizes for
data locality. It does nothing for KV, R2, or external-API latency, so do not add it otherwise.
```jsonc
"placement": { "mode": "smart" }
```

## Template Variables

| Variable | Description |
|---|---|
| `{{PROJECT_NAME}}` | Sanitized name matching `^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$` |
| `{{TODAY}}` | Date in YYYY-MM-DD format |
| `{{ASSET_DIR}}` | Relative path to static assets directory |
| `{{ENTRY_POINT}}` | Worker script path |
| `{{BINDING_NAME}}` | Detected env property name (must be valid JS identifier) |
| `{{CLASS_NAME}}` | Exported class name for a Durable Object or Workflow |
| `{{CRON_EXPRESSION}}` | User-provided cron expression |
