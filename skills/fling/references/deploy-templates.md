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
// R2 Bucket
"r2_buckets": [{ "binding": "{{BINDING_NAME}}", "bucket_name": "{{PROJECT_NAME}}-bucket" }],
// AI  -  **ONE per Worker max**
"ai": { "binding": "{{BINDING_NAME}}" }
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

## Template Variables

| Variable | Description |
|---|---|
| `{{PROJECT_NAME}}` | Sanitized name matching `^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$` |
| `{{TODAY}}` | Date in YYYY-MM-DD format |
| `{{ASSET_DIR}}` | Relative path to static assets directory |
| `{{ENTRY_POINT}}` | Worker script path |
| `{{BINDING_NAME}}` | Detected env property name (must be valid JS identifier) |
| `{{CRON_EXPRESSION}}` | User-provided cron expression |
