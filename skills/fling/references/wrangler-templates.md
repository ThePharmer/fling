# Wrangler Templates for Fling

## Static Site Deploy

Use when deploying HTML/CSS/JS files or a built frontend app.

jsonc:
```jsonc
{
  "name": "{{PROJECT_NAME}}",
  "compatibility_date": "{{TODAY_YYYY-MM-DD}}",
  "assets": {
    "directory": "{{ASSET_DIR}}"
  }
}
```

Equivalent toml (for reference only — generate jsonc for new projects):
```toml
name = "{{PROJECT_NAME}}"
compatibility_date = "{{TODAY_YYYY-MM-DD}}"

[assets]
directory = "{{ASSET_DIR}}"
```

## Worker Script Deploy

Use when deploying a JS/TS file with a fetch handler.

jsonc:
```jsonc
{
  "name": "{{PROJECT_NAME}}",
  "main": "{{ENTRY_POINT}}",
  "compatibility_date": "{{TODAY_YYYY-MM-DD}}"
}
```

## Template variables

- {{PROJECT_NAME}}: Sanitized project name (lowercase, alphanumeric + hyphens only, max 63 chars, no leading/trailing hyphens)
- {{TODAY_YYYY-MM-DD}}: Today's date in YYYY-MM-DD format
- {{ASSET_DIR}}: Path to the static assets directory (relative to wrangler.jsonc)
- {{ENTRY_POINT}}: Path to the Worker script entry point

## Why jsonc over toml

Cloudflare recommends wrangler.jsonc for new projects as of Wrangler v3.91.0+.
Some newer Wrangler features are only available to projects using JSON config.
