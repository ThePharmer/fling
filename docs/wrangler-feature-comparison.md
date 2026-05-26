# Wrangler Feature Comparison: Fling Plugin Coverage

> Last updated: 2026-05-26
> Compares: Cloudflare Wrangler CLI (full feature set) vs Fling MCP Plugin (current implementation)

---

## Executive Summary

| Metric | Count |
|--------|-------|
| Total Wrangler CLI commands | ~223 |
| Fling MCP tools (command wrappers) | 6 |
| CLI command coverage | **2.7%** |
| Total Wrangler config keys | ~60 |
| Fling config scaffolding keys | ~15 |
| Config coverage | **~25%** |
| Total binding types | 28 |
| Bindings detected (high confidence) | 4 (KV, D1, R2, AI) |
| Bindings detected (medium confidence) | 3 (KV subset, R2 subset, D1 subset) |
| Binding detection coverage | **14% (high) / 25% (with medium)** |
| Advanced features covered | 3-4 partial |
| Advanced features total | ~20+ |

**Bottom line:** Fling covers the critical deploy-test-rollback loop for simple Workers well. It has zero coverage of resource management commands (KV, D1, R2, Queues, Vectorize, etc.), no environment support, and no `--config` pass-through on any command. The skill layer adds meaningful value through binding detection, secret detection, and framework-aware scaffolding, but the MCP tool surface is narrow.

---

## 1. CLI Commands

### 1.1 General / Utility Commands (9 total)

| Command | Description | Fling Status | Notes |
|---------|-------------|:------------:|-------|
| `wrangler login` | OAuth browser login | Not Implemented | Auth assumed pre-configured |
| `wrangler logout` | Revoke auth token | Not Implemented | |
| `wrangler whoami` | Show authenticated user/account | Not Implemented | |
| `wrangler auth token` | Show or generate API token | Not Implemented | |
| `wrangler docs [search]` | Open Cloudflare docs | Not Implemented | |
| `wrangler telemetry status` | Show telemetry opt-in state | Not Implemented | |
| `wrangler telemetry enable` | Opt in to telemetry | Not Implemented | |
| `wrangler telemetry disable` | Opt out of telemetry | Not Implemented | |
| `wrangler complete` | Shell completions | Not Implemented | N/A for MCP context |

> Docs: [Wrangler Commands](https://developers.cloudflare.com/workers/wrangler/commands/)

### 1.2 Workers Core Commands (24 total)

| Command | Description | Fling Status | Notes |
|---------|-------------|:------------:|-------|
| `wrangler init` | Scaffold new Worker project | Not Implemented | Skill layer does its own scaffolding but does not call `wrangler init` |
| `wrangler dev` | Local/remote dev server | **Partial** | `dev_worker` tool wraps `wrangler dev --port [--remote]`. Missing: `--local`, `--ip`, `--inspector-port`, `--test-scheduled`, `--log-level`, `--persist-to`, `--live-reload`, `--config`, `--env` |
| `wrangler deploy` | Deploy Worker to production | **Partial** | `deploy_worker` tool wraps `wrangler deploy <script> [--name] [--x-autoconfig]`. Missing: `--config`, `--env`, `--compatibility-date`, `--compatibility-flags`, `--minify`, `--no-bundle`, `--dry-run`, `--outdir`, `--keep-vars`, `--assets`, `--routes`, `--domain`, `--secrets-file`, `--dispatch-namespace`, `--tag`, `--message` |
| `wrangler delete` | Delete a Worker | **Partial** | `delete_worker` tool wraps `wrangler delete <name> --yes`. Dry-run uses `deployments list` instead of wrangler's `--dry-run`. Missing: `--env`, `--config` |
| `wrangler setup` | Guided project setup | Not Implemented | |
| `wrangler tail` | Live log stream | **Partial** | `tail_worker` tool wraps `wrangler tail <name> --format json [--status] [--method] [--search]`. Streams 10s then kills. Missing: `--ip`, `--header`, `--sampling-rate`, `--env`, `--once`, `--version-id` |
| `wrangler types` | Generate TypeScript types from config | Not Implemented | |
| `wrangler check startup` | Validate Worker startup | Not Implemented | |
| `wrangler secret put` | Set a secret value | Not Implemented | By design -- security concern with MCP secret handling |
| `wrangler secret delete` | Remove a secret | Not Implemented | By design |
| `wrangler secret list` | List secret names | Not Implemented | By design |
| `wrangler secret bulk` | Bulk import secrets from JSON | Not Implemented | By design |
| `wrangler versions upload` | Upload a new version without deploying | **Partial** | `preview_worker` tool wraps `wrangler versions upload [--tag]`. Missing: `--name`, `--env`, `--config`, `--preview-alias`, `--message`, `--secrets-file` |
| `wrangler versions deploy` | Deploy specific version(s) with traffic splitting | Not Implemented | Critical for gradual rollouts |
| `wrangler versions list` | List uploaded versions | Not Implemented | |
| `wrangler versions view` | View version details | Not Implemented | |
| `wrangler versions secret put` | Set secret on a version | Not Implemented | By design |
| `wrangler versions secret delete` | Remove secret from a version | Not Implemented | By design |
| `wrangler versions secret list` | List secrets on a version | Not Implemented | By design |
| `wrangler versions secret bulk` | Bulk set secrets on a version | Not Implemented | By design |
| `wrangler triggers deploy` | Deploy cron triggers | Not Implemented | Skill detects `scheduled()` handlers and scaffolds cron config, but no deploy command |
| `wrangler deployments list` | List deployment history | Not Implemented | Used internally by `delete_worker` dry-run only |
| `wrangler deployments status` | Current deployment status | Not Implemented | |
| `wrangler rollback` | Rollback to previous deployment | **Partial** | `rollback_worker` tool wraps `wrangler rollback [--version-id] --yes`. Two-phase confirmation flow. Missing: `--name`, `--message` |

> Docs: [Wrangler Commands](https://developers.cloudflare.com/workers/wrangler/commands/)

### 1.3 KV Namespace Commands (11 total)

| Command | Description | Fling Status | Notes |
|---------|-------------|:------------:|-------|
| `wrangler kv namespace create` | Create KV namespace | Not Implemented | |
| `wrangler kv namespace list` | List KV namespaces | Not Implemented | |
| `wrangler kv namespace delete` | Delete KV namespace | Not Implemented | |
| `wrangler kv namespace rename` | Rename KV namespace | Not Implemented | |
| `wrangler kv key put` | Write a key-value pair | Not Implemented | |
| `wrangler kv key get` | Read a value by key | Not Implemented | |
| `wrangler kv key list` | List keys in namespace | Not Implemented | |
| `wrangler kv key delete` | Delete a key | Not Implemented | |
| `wrangler kv bulk put` | Bulk write key-value pairs | Not Implemented | |
| `wrangler kv bulk get` | Bulk read keys | Not Implemented | |
| `wrangler kv bulk delete` | Bulk delete keys | Not Implemented | |

> Docs: [KV Commands](https://developers.cloudflare.com/workers/wrangler/commands/#kv)

### 1.4 R2 Object Storage Commands (35 total)

| Command | Description | Fling Status | Notes |
|---------|-------------|:------------:|-------|
| `wrangler r2 bucket create` | Create R2 bucket | Not Implemented | |
| `wrangler r2 bucket list` | List R2 buckets | Not Implemented | |
| `wrangler r2 bucket delete` | Delete R2 bucket | Not Implemented | |
| `wrangler r2 bucket info` | Bucket details | Not Implemented | |
| `wrangler r2 bucket notification create` | Create event notification | Not Implemented | |
| `wrangler r2 bucket notification list` | List notifications | Not Implemented | |
| `wrangler r2 bucket notification delete` | Delete notification | Not Implemented | |
| `wrangler r2 bucket catalog enable` | Enable data catalog | Not Implemented | |
| `wrangler r2 bucket catalog disable` | Disable data catalog | Not Implemented | |
| `wrangler r2 bucket catalog get` | Get catalog status | Not Implemented | |
| `wrangler r2 bucket cors put` | Set CORS policy | Not Implemented | |
| `wrangler r2 bucket cors get` | Get CORS policy | Not Implemented | |
| `wrangler r2 bucket cors delete` | Remove CORS policy | Not Implemented | |
| `wrangler r2 bucket dev-url enable` | Enable dev URL | Not Implemented | |
| `wrangler r2 bucket dev-url disable` | Disable dev URL | Not Implemented | |
| `wrangler r2 bucket dev-url get` | Get dev URL status | Not Implemented | |
| `wrangler r2 bucket domain add` | Add custom domain | Not Implemented | |
| `wrangler r2 bucket domain remove` | Remove custom domain | Not Implemented | |
| `wrangler r2 bucket domain list` | List custom domains | Not Implemented | |
| `wrangler r2 bucket domain get` | Get domain status | Not Implemented | |
| `wrangler r2 bucket lifecycle add` | Add lifecycle rule | Not Implemented | |
| `wrangler r2 bucket lifecycle remove` | Remove lifecycle rule | Not Implemented | |
| `wrangler r2 bucket lifecycle list` | List lifecycle rules | Not Implemented | |
| `wrangler r2 bucket lock add` | Add object lock | Not Implemented | |
| `wrangler r2 bucket lock remove` | Remove object lock | Not Implemented | |
| `wrangler r2 bucket lock list` | List object locks | Not Implemented | |
| `wrangler r2 bucket sippy enable` | Enable Sippy migration | Not Implemented | |
| `wrangler r2 bucket sippy disable` | Disable Sippy | Not Implemented | |
| `wrangler r2 bucket sippy get` | Get Sippy status | Not Implemented | |
| `wrangler r2 object get` | Download object | Not Implemented | |
| `wrangler r2 object put` | Upload object | Not Implemented | |
| `wrangler r2 object delete` | Delete object | Not Implemented | |
| `wrangler r2 sql query` | Query R2 SQL interface | Not Implemented | |
| `wrangler r2 sql describe` | Describe table schema | Not Implemented | |
| `wrangler r2 sql tables` | List SQL tables | Not Implemented | |

> Docs: [R2 Commands](https://developers.cloudflare.com/workers/wrangler/commands/#r2)

### 1.5 D1 Database Commands (12 total)

| Command | Description | Fling Status | Notes |
|---------|-------------|:------------:|-------|
| `wrangler d1 create` | Create D1 database | Not Implemented | |
| `wrangler d1 info` | Database details | Not Implemented | |
| `wrangler d1 list` | List databases | Not Implemented | |
| `wrangler d1 delete` | Delete database | Not Implemented | |
| `wrangler d1 execute` | Run SQL query | Not Implemented | |
| `wrangler d1 export` | Export database | Not Implemented | |
| `wrangler d1 time-travel restore` | Point-in-time restore | Not Implemented | |
| `wrangler d1 time-travel info` | Time travel bookmark info | Not Implemented | |
| `wrangler d1 migrations create` | Create migration file | Not Implemented | |
| `wrangler d1 migrations apply` | Apply pending migrations | Not Implemented | |
| `wrangler d1 migrations list` | List migrations | Not Implemented | |
| `wrangler d1 insights` | Query performance insights | Not Implemented | |

> Docs: [D1 Commands](https://developers.cloudflare.com/workers/wrangler/commands/#d1)

### 1.6 Queues Commands (18 total)

| Command | Description | Fling Status | Notes |
|---------|-------------|:------------:|-------|
| `wrangler queues create` | Create queue | Not Implemented | |
| `wrangler queues list` | List queues | Not Implemented | |
| `wrangler queues delete` | Delete queue | Not Implemented | |
| `wrangler queues info` | Queue details | Not Implemented | |
| `wrangler queues update` | Update queue settings | Not Implemented | |
| `wrangler queues pause` | Pause queue processing | Not Implemented | |
| `wrangler queues resume` | Resume processing | Not Implemented | |
| `wrangler queues purge` | Purge all messages | Not Implemented | |
| `wrangler queues consumer add` | Add Worker consumer | Not Implemented | |
| `wrangler queues consumer remove` | Remove consumer | Not Implemented | |
| `wrangler queues consumer update` | Update consumer settings | Not Implemented | |
| `wrangler queues consumer http add` | Add HTTP consumer | Not Implemented | |
| `wrangler queues consumer http remove` | Remove HTTP consumer | Not Implemented | |
| `wrangler queues consumer http update` | Update HTTP consumer | Not Implemented | |
| `wrangler queues subscription add` | Add subscription | Not Implemented | |
| `wrangler queues subscription remove` | Remove subscription | Not Implemented | |
| `wrangler queues subscription list` | List subscriptions | Not Implemented | |
| `wrangler queues subscription update` | Update subscription | Not Implemented | |
| `wrangler queues subscription info` | Subscription details | Not Implemented | |

> Docs: [Queues Commands](https://developers.cloudflare.com/workers/wrangler/commands/#queues)

### 1.7 Pages Commands (14 total)

| Command | Description | Fling Status | Notes |
|---------|-------------|:------------:|-------|
| `wrangler pages dev` | Local Pages dev server | Not Implemented | |
| `wrangler pages functions build` | Build Pages Functions | Not Implemented | |
| `wrangler pages project create` | Create Pages project | Not Implemented | |
| `wrangler pages project list` | List Pages projects | Not Implemented | |
| `wrangler pages project delete` | Delete Pages project | Not Implemented | |
| `wrangler pages deploy` | Deploy to Pages | Not Implemented | |
| `wrangler pages deployment list` | List deployments | Not Implemented | |
| `wrangler pages deployment tail` | Tail deployment logs | Not Implemented | |
| `wrangler pages deployment delete` | Delete a deployment | Not Implemented | |
| `wrangler pages secret put` | Set a Pages secret | Not Implemented | |
| `wrangler pages secret delete` | Delete a Pages secret | Not Implemented | |
| `wrangler pages secret list` | List Pages secrets | Not Implemented | |
| `wrangler pages secret bulk` | Bulk set Pages secrets | Not Implemented | |
| `wrangler pages download config` | Download Pages config | Not Implemented | |

> Docs: [Pages Commands](https://developers.cloudflare.com/pages/)

### 1.8 Vectorize Commands (14 total)

| Command | Description | Fling Status | Notes |
|---------|-------------|:------------:|-------|
| `wrangler vectorize create` | Create index | Not Implemented | |
| `wrangler vectorize delete` | Delete index | Not Implemented | |
| `wrangler vectorize get` | Get index details | Not Implemented | |
| `wrangler vectorize list` | List indexes | Not Implemented | |
| `wrangler vectorize info` | Index metadata | Not Implemented | |
| `wrangler vectorize list-vectors` | List vectors | Not Implemented | |
| `wrangler vectorize query` | Query vectors | Not Implemented | |
| `wrangler vectorize insert` | Insert vectors | Not Implemented | |
| `wrangler vectorize upsert` | Upsert vectors | Not Implemented | |
| `wrangler vectorize get-vectors` | Get specific vectors | Not Implemented | |
| `wrangler vectorize delete-vectors` | Delete specific vectors | Not Implemented | |
| `wrangler vectorize metadata-index create` | Create metadata index | Not Implemented | |
| `wrangler vectorize metadata-index list` | List metadata indexes | Not Implemented | |
| `wrangler vectorize metadata-index delete` | Delete metadata index | Not Implemented | |

> Docs: [Vectorize Commands](https://developers.cloudflare.com/workers/wrangler/commands/#vectorize)

### 1.9 Hyperdrive Commands (5 total)

| Command | Description | Fling Status | Notes |
|---------|-------------|:------------:|-------|
| `wrangler hyperdrive create` | Create Hyperdrive config | Not Implemented | |
| `wrangler hyperdrive delete` | Delete config | Not Implemented | |
| `wrangler hyperdrive get` | Get config details | Not Implemented | |
| `wrangler hyperdrive list` | List configs | Not Implemented | |
| `wrangler hyperdrive update` | Update config | Not Implemented | |

> Docs: [Hyperdrive Commands](https://developers.cloudflare.com/workers/wrangler/commands/#hyperdrive)

### 1.10 Workflows Commands (11 total)

| Command | Description | Fling Status | Notes |
|---------|-------------|:------------:|-------|
| `wrangler workflows list` | List workflows | Not Implemented | |
| `wrangler workflows describe` | Describe workflow | Not Implemented | |
| `wrangler workflows delete` | Delete workflow | Not Implemented | |
| `wrangler workflows trigger` | Trigger workflow run | Not Implemented | |
| `wrangler workflows instances list` | List instances | Not Implemented | |
| `wrangler workflows instances describe` | Describe instance | Not Implemented | |
| `wrangler workflows instances terminate` | Terminate instance | Not Implemented | |
| `wrangler workflows instances pause` | Pause instance | Not Implemented | |
| `wrangler workflows instances resume` | Resume instance | Not Implemented | |
| `wrangler workflows instances status` | Instance status | Not Implemented | |
| `wrangler workflows instances errored` | List errored instances | Not Implemented | |

> Docs: [Workflows](https://developers.cloudflare.com/workflows/)

### 1.11 Pipelines Commands (14 total)

| Command | Description | Fling Status | Notes |
|---------|-------------|:------------:|-------|
| `wrangler pipelines setup` | Guided pipeline setup | Not Implemented | |
| `wrangler pipelines create` | Create pipeline | Not Implemented | |
| `wrangler pipelines list` | List pipelines | Not Implemented | |
| `wrangler pipelines show` | Pipeline details | Not Implemented | |
| `wrangler pipelines update` | Update pipeline | Not Implemented | |
| `wrangler pipelines delete` | Delete pipeline | Not Implemented | |
| `wrangler pipelines stream create` | Create stream source | Not Implemented | |
| `wrangler pipelines stream list` | List streams | Not Implemented | |
| `wrangler pipelines stream update` | Update stream | Not Implemented | |
| `wrangler pipelines stream delete` | Delete stream | Not Implemented | |
| `wrangler pipelines sink create` | Create sink destination | Not Implemented | |
| `wrangler pipelines sink list` | List sinks | Not Implemented | |
| `wrangler pipelines sink update` | Update sink | Not Implemented | |
| `wrangler pipelines sink delete` | Delete sink | Not Implemented | |

> Docs: [Pipelines Commands](https://developers.cloudflare.com/workers/wrangler/commands/#pipelines)

### 1.12 Containers Commands (13 total)

| Command | Description | Fling Status | Notes |
|---------|-------------|:------------:|-------|
| `wrangler containers build` | Build container image | Not Implemented | |
| `wrangler containers push` | Push image to registry | Not Implemented | |
| `wrangler containers list` | List containers | Not Implemented | |
| `wrangler containers delete` | Delete container | Not Implemented | |
| `wrangler containers info` | Container details | Not Implemented | |
| `wrangler containers instances` | List running instances | Not Implemented | |
| `wrangler containers ssh` | SSH into container | Not Implemented | |
| `wrangler containers images list` | List images | Not Implemented | |
| `wrangler containers images delete` | Delete image | Not Implemented | |
| `wrangler containers registries add` | Add registry | Not Implemented | |
| `wrangler containers registries remove` | Remove registry | Not Implemented | |
| `wrangler containers registries list` | List registries | Not Implemented | |
| `wrangler containers registries get` | Get registry details | Not Implemented | |

> Docs: [Containers](https://developers.cloudflare.com/workers/containers/)

### 1.13 mTLS Certificates Commands (7 total)

| Command | Description | Fling Status | Notes |
|---------|-------------|:------------:|-------|
| `wrangler mtls-certificate upload` | Upload certificate | Not Implemented | |
| `wrangler mtls-certificate list` | List certificates | Not Implemented | |
| `wrangler mtls-certificate delete` | Delete certificate | Not Implemented | |
| `wrangler mtls-certificate get` | Get certificate details | Not Implemented | |
| `wrangler mtls-certificate generate` | Generate self-signed cert | Not Implemented | |
| `wrangler mtls-certificate associate` | Associate with Worker | Not Implemented | |
| `wrangler mtls-certificate disassociate` | Remove association | Not Implemented | |

> Docs: [mTLS Commands](https://developers.cloudflare.com/workers/wrangler/commands/#mtls-certificate)

### 1.14 Secrets Store Commands (9 total)

| Command | Description | Fling Status | Notes |
|---------|-------------|:------------:|-------|
| `wrangler secrets-store store create` | Create store | Not Implemented | |
| `wrangler secrets-store store list` | List stores | Not Implemented | |
| `wrangler secrets-store store delete` | Delete store | Not Implemented | |
| `wrangler secrets-store store info` | Store details | Not Implemented | |
| `wrangler secrets-store secret create` | Create secret in store | Not Implemented | |
| `wrangler secrets-store secret list` | List secrets | Not Implemented | |
| `wrangler secrets-store secret get` | Get secret metadata | Not Implemented | |
| `wrangler secrets-store secret delete` | Delete secret | Not Implemented | |
| `wrangler secrets-store secret update` | Update secret value | Not Implemented | |

> Docs: [Secrets Store Commands](https://developers.cloudflare.com/workers/wrangler/commands/#secrets-store)

### 1.15 Tunnel Commands (6 total)

| Command | Description | Fling Status | Notes |
|---------|-------------|:------------:|-------|
| `wrangler tunnel create` | Create tunnel | Not Implemented | |
| `wrangler tunnel list` | List tunnels | Not Implemented | |
| `wrangler tunnel delete` | Delete tunnel | Not Implemented | |
| `wrangler tunnel info` | Tunnel details | Not Implemented | |
| `wrangler tunnel run` | Start tunnel | Not Implemented | |
| `wrangler tunnel route` | Configure tunnel routes | Not Implemented | |

> Docs: [Tunnel Commands](https://developers.cloudflare.com/workers/wrangler/commands/#tunnel)

### 1.16 VPC Commands (5 total)

| Command | Description | Fling Status | Notes |
|---------|-------------|:------------:|-------|
| `wrangler vpc create` | Create VPC | Not Implemented | |
| `wrangler vpc list` | List VPCs | Not Implemented | |
| `wrangler vpc delete` | Delete VPC | Not Implemented | |
| `wrangler vpc get` | VPC details | Not Implemented | |
| `wrangler vpc update` | Update VPC settings | Not Implemented | |

> Docs: [VPC Commands](https://developers.cloudflare.com/workers/wrangler/commands/#vpc)

### 1.17 Dispatch Namespace Commands (5 total)

| Command | Description | Fling Status | Notes |
|---------|-------------|:------------:|-------|
| `wrangler dispatch-namespace create` | Create dispatch namespace | Not Implemented | |
| `wrangler dispatch-namespace list` | List namespaces | Not Implemented | |
| `wrangler dispatch-namespace delete` | Delete namespace | Not Implemented | |
| `wrangler dispatch-namespace get` | Namespace details | Not Implemented | |
| `wrangler dispatch-namespace rename` | Rename namespace | Not Implemented | |

> Docs: [Dispatch Namespace Commands](https://developers.cloudflare.com/workers/wrangler/commands/#dispatch-namespace)

### 1.18 Browser Rendering Commands (4 total)

| Command | Description | Fling Status | Notes |
|---------|-------------|:------------:|-------|
| `wrangler browser create` | Create browser session | Not Implemented | |
| `wrangler browser list` | List sessions | Not Implemented | |
| `wrangler browser delete` | Delete session | Not Implemented | |
| `wrangler browser get` | Session details | Not Implemented | |

> Docs: [Browser Rendering Commands](https://developers.cloudflare.com/workers/wrangler/commands/#browser)

### 1.19 Artifacts Commands (7 total)

| Command | Description | Fling Status | Notes |
|---------|-------------|:------------:|-------|
| `wrangler artifacts list` | List build artifacts | Not Implemented | |
| `wrangler artifacts get` | Download artifact | Not Implemented | |
| `wrangler artifacts delete` | Delete artifact | Not Implemented | |
| `wrangler artifacts upload` | Upload artifact | Not Implemented | |
| `wrangler artifacts info` | Artifact details | Not Implemented | |
| `wrangler artifacts create` | Create artifact entry | Not Implemented | |
| `wrangler artifacts purge` | Purge artifacts | Not Implemented | |

> Docs: [Artifacts Commands](https://developers.cloudflare.com/workers/wrangler/commands/#artifacts)

### CLI Commands Summary

| Category | Total Commands | Implemented | Partial | Not Implemented |
|----------|:-------------:|:-----------:|:-------:|:---------------:|
| General/Utility | 9 | 0 | 0 | 9 |
| Workers Core | 24 | 0 | 6 | 18 |
| KV | 11 | 0 | 0 | 11 |
| R2 | 35 | 0 | 0 | 35 |
| D1 | 12 | 0 | 0 | 12 |
| Queues | 18 | 0 | 0 | 18 |
| Pages | 14 | 0 | 0 | 14 |
| Vectorize | 14 | 0 | 0 | 14 |
| Hyperdrive | 5 | 0 | 0 | 5 |
| Workflows | 11 | 0 | 0 | 11 |
| Pipelines | 14 | 0 | 0 | 14 |
| Containers | 13 | 0 | 0 | 13 |
| mTLS Certificates | 7 | 0 | 0 | 7 |
| Secrets Store | 9 | 0 | 0 | 9 |
| Tunnel | 6 | 0 | 0 | 6 |
| VPC | 5 | 0 | 0 | 5 |
| Dispatch Namespaces | 5 | 0 | 0 | 5 |
| Browser | 4 | 0 | 0 | 4 |
| Artifacts | 7 | 0 | 0 | 7 |
| **Total** | **~223** | **0** | **6** | **~217** |

---

## 2. Configuration Options

### 2.1 Required Keys

| Config Key | Description | Fling Status | Notes |
|------------|-------------|:------------:|-------|
| `name` | Worker name | **Implemented** | Scaffolded in wrangler.jsonc templates |
| `compatibility_date` | Runtime compat date | **Implemented** | Scaffolded in templates |
| `main` | Entry point script path | **Implemented** | Scaffolded in templates; auto-detected from project structure |

> Docs: [Configuration](https://developers.cloudflare.com/workers/wrangler/configuration/)

### 2.2 Top-Level Only Keys

| Config Key | Description | Fling Status | Notes |
|------------|-------------|:------------:|-------|
| `keep_vars` | Preserve env vars across deploys | Not Implemented | Also not passed via `--keep-vars` flag |
| `migrations` | Durable Object migration definitions | Not Implemented | |
| `send_metrics` | Telemetry opt-in | Not Implemented | |
| `site` | Workers Sites config (deprecated) | Not Implemented | Deprecated upstream |

### 2.3 Inheritable Keys

| Config Key | Description | Fling Status | Notes |
|------------|-------------|:------------:|-------|
| `account_id` | Cloudflare account ID | Not Implemented | Auth assumed pre-configured |
| `compatibility_flags` | Runtime compat flags | **Detected Only** | Not scaffolded or passed to deploy |
| `workers_dev` | Enable workers.dev subdomain | Not Implemented | |
| `preview_urls` | Enable preview URLs | Not Implemented | |
| `route` | Single route pattern | Not Implemented | No route/domain management |
| `routes` | Array of route patterns | Not Implemented | No route/domain management |
| `tsconfig` | Custom tsconfig path | Not Implemented | |
| `triggers` | Cron trigger definitions | **Implemented** | Skill detects `scheduled()` handler, prompts for expression, scaffolds `triggers.crons` in config |
| `rules` | Module resolution rules | Not Implemented | |
| `build` | Build command configuration | **Implemented** | Scaffolded with framework-specific build steps (next, astro, vite, etc.) |
| `no_bundle` | Disable bundling | Not Implemented | |
| `find_additional_modules` | Auto-discover modules | Not Implemented | |
| `base_dir` | Base directory for module resolution | Not Implemented | |
| `preserve_file_names` | Keep original filenames | Not Implemented | |
| `minify` | Minify Worker code | Not Implemented | Not passed via `--minify` flag either |
| `keep_names` | Preserve function/class names | Not Implemented | |
| `logpush` | Enable logpush to R2/etc. | Not Implemented | |
| `limits` | CPU/memory limits | Not Implemented | Skill warns about CPU limits for cron but doesn't configure |
| `observability` | Observability settings | Not Implemented | |
| `assets` | Static asset configuration | **Implemented** | Scaffolded for static site and SPA templates; `not_found_handling`, `run_worker_first` supported |
| `placement` | Smart Placement config | Not Implemented | |
| `upload_source_maps` | Upload source maps for debugging | Not Implemented | |
| `alias` | Module aliases | Not Implemented | |

### 2.4 Dev Server Keys

| Config Key | Description | Fling Status | Notes |
|------------|-------------|:------------:|-------|
| `dev.ip` | Dev server bind address | Not Implemented | `dev_worker` does not pass `--ip` |
| `dev.port` | Dev server port | **Implemented** | `dev_worker` passes `--port` |
| `dev.local_protocol` | HTTP or HTTPS for local | Not Implemented | |
| `dev.upstream_protocol` | Protocol for upstream | Not Implemented | |
| `dev.host` | Custom host header | Not Implemented | |
| `dev.enable_containers` | Enable container support | Not Implemented | |
| `dev.container_engine` | Docker or podman | Not Implemented | |
| `dev.generate_types` | Auto-generate types on dev start | Not Implemented | |

### 2.5 Vars, Secrets, and Define

| Config Key | Description | Fling Status | Notes |
|------------|-------------|:------------:|-------|
| `[vars]` | Environment variables | **Detected Only** | Skill detects env var usage but doesn't scaffold `[vars]` |
| `[secrets]` | Secret references | **Detected Only** | Skill detects patterns (KEY/SECRET/TOKEN/PASSWORD/CREDENTIAL/AUTH) and warns, but doesn't manage secrets |
| `[define]` | Build-time constants | Not Implemented | |

### Configuration Summary

| Category | Total Keys | Implemented | Partial/Detected | Not Implemented |
|----------|:---------:|:-----------:|:----------------:|:---------------:|
| Required | 3 | 3 | 0 | 0 |
| Top-level only | 4 | 0 | 0 | 4 |
| Inheritable | 22 | 3 | 1 | 18 |
| Dev server | 7 | 1 | 0 | 6 |
| Vars/Secrets/Define | 3 | 0 | 2 | 1 |
| **Total** | **~39** | **7** | **3** | **~29** |

> Note: The full ~60 key count includes sub-keys within binding definitions (covered in section 3) and environment overrides (covered in section 4).

---

## 3. Binding Types

| Binding Type | Config Key | Fling Status | Detection Method | Notes |
|-------------|------------|:------------:|------------------|-------|
| **KV Namespaces** | `[[kv_namespaces]]` | **Detected Only** | HIGH: `env.X.getWithMetadata()` pattern; MEDIUM: `get`/`put`/`list` alone | Scaffolds binding template in config; does not create namespace via CLI |
| **D1 Databases** | `[[d1_databases]]` | **Detected Only** | HIGH: `env.X.prepare()` chain; MEDIUM: `exec` alone | Scaffolds binding template; does not create database via CLI |
| **R2 Buckets** | `[[r2_buckets]]` | **Detected Only** | HIGH: `env.X.createMultipartUpload()` / `resumeMultipartUpload()`; MEDIUM: `get`/`put`/`head` alone | Scaffolds binding template; does not create bucket via CLI |
| **Workers AI** | `[ai]` | **Detected Only** | HIGH: `env.X.run("@cf/...")` pattern | Scaffolds binding; warns about neuron billing |
| **Durable Objects** | `[[durable_objects.bindings]]` | Not Implemented | -- | No detection, no scaffolding, no migration support |
| **Service Bindings** | `[[services]]` | Not Implemented | -- | No detection of `env.X.fetch()` or RPC patterns |
| **Queues (Producer)** | `[[queues.producers]]` | Not Implemented | -- | |
| **Queues (Consumer)** | `[[queues.consumers]]` | Not Implemented | -- | |
| **Vectorize** | `[[vectorize]]` | Not Implemented | -- | |
| **Hyperdrive** | `[[hyperdrive]]` | Not Implemented | -- | |
| **Analytics Engine** | `[[analytics_engine_datasets]]` | Not Implemented | -- | |
| **Browser Rendering** | `[browser]` | Not Implemented | -- | |
| **mTLS Certificates** | `[[mtls_certificates]]` | Not Implemented | -- | |
| **Email** | `[[send_email]]` | Not Implemented | -- | |
| **Dispatch Namespaces** | `[[dispatch_namespaces]]` | Not Implemented | -- | |
| **Rate Limiting** | `[[unsafe.bindings]]` (type: ratelimit) | Not Implemented | -- | |
| **Version Metadata** | `[version_metadata]` | Not Implemented | -- | |
| **Tail Consumers** | `[[tail_consumers]]` | Not Implemented | -- | |
| **Workflows** | `[[workflows]]` | Not Implemented | -- | |
| **Secrets Store** | `[[secrets_store_bindings]]` | Not Implemented | -- | |
| **AI Search Namespaces** | `[[ai_search]]` | Not Implemented | -- | |
| **AI Search Instances** | `[[ai_search_instances]]` | Not Implemented | -- | |
| **Images** | `[images]` | Not Implemented | -- | |
| **Containers** | `[[containers]]` | Not Implemented | -- | |
| **Assets** | `[assets]` | **Implemented** | Static file detection (dist/, build/, index.html, single .html) | Full scaffolding including SPA `not_found_handling` |
| **Environment Variables** | `[vars]` | **Detected Only** | General `env.X` pattern analysis | Does not auto-scaffold vars section |
| **Secrets** | Via `wrangler secret` | **Detected Only** | Patterns: KEY, SECRET, TOKEN, PASSWORD, CREDENTIAL, AUTH in env names | Warns user; intentionally does not manage secret values |
| **Define** | `[define]` | Not Implemented | -- | Build-time string replacement |
| **TypeScript Env Interface** | N/A (detection aid) | **Implemented** | Parses TypeScript `Env` interface type declarations to identify bindings | Used as a high-confidence signal across all binding types |

### Binding Summary

| Status | Count | Bindings |
|--------|:-----:|----------|
| Implemented | 2 | Assets, TypeScript Env detection |
| Detected Only | 5 | KV, D1, R2, AI, Secrets/Vars |
| Not Implemented | 21 | Durable Objects, Service Bindings, Queues (2), Vectorize, Hyperdrive, Analytics Engine, Browser Rendering, mTLS, Email, Dispatch Namespaces, Rate Limiting, Version Metadata, Tail Consumers, Workflows, Secrets Store, AI Search (2), Images, Containers, Define |

> Docs: [Bindings Configuration](https://developers.cloudflare.com/workers/wrangler/configuration/)

---

## 4. Advanced Features

| Feature | Description | Fling Status | Notes |
|---------|-------------|:------------:|-------|
| **Named Environments** | `[env.staging]`, `[env.production]` overrides | Not Implemented | No `--env` flag on any tool. This is a cross-cutting gap that affects all 6 MCP tools. |
| **Custom Domains** | Route Worker to custom domain | Not Implemented | No `--domain` flag, no route configuration |
| **Routes** | Pattern-based routing (`example.com/*`) | Not Implemented | No `--routes` flag, no `route`/`routes` config |
| **Gradual Rollouts** | `versions upload` + `versions deploy` with traffic % | **Partial** | `preview_worker` wraps `versions upload`. But `versions deploy` (the traffic-splitting step) is not implemented. |
| **Cron Triggers** | Scheduled Worker execution | **Partial** | Skill detects `scheduled()` handler and scaffolds `triggers.crons` in config. But `wrangler triggers deploy` is not wrapped as a tool. |
| **Durable Object Migrations** | Schema migration definitions | Not Implemented | No `migrations` config support |
| **Durable Object Alarms** | Scheduled alarms within DO | Not Implemented | |
| **Service Bindings RPC** | `WorkerEntrypoint` cross-Worker calls | Not Implemented | |
| **Workers Workflows** | Multi-step durable execution | Not Implemented | |
| **WebSocket Support** | WebSocket upgrade handling | Not Implemented | No detection or config |
| **Email Routing** | `email()` handler for inbound email | Not Implemented | |
| **TCP Sockets** | `connect()` for outbound TCP | Not Implemented | |
| **Node.js Compatibility** | `nodejs_compat` flag | Not Implemented | Flag not scaffolded or detected |
| **WebAssembly Modules** | `.wasm` imports | Not Implemented | |
| **Python Workers** | Python runtime for Workers | Not Implemented | |
| **CI/CD Automation** | GitHub Actions, `--secrets-file` | Not Implemented | `--secrets-file` not passed on any command |
| **Observability** | Logs, traces, logpush, tail workers | **Partial** | `tail_worker` provides basic log streaming (10s window). No logpush, no trace support, no tail worker bindings. |
| **Usage Models** | Standard / Bundled / Unbound pricing | Not Implemented | |
| **Smart Placement** | `placement.mode = "smart"` | Not Implemented | No `placement` config support |
| **Targeted Placement** | Place Worker in specific region | Not Implemented | |
| **Source Maps** | `upload_source_maps` for debugging | Not Implemented | |
| **Build/Framework Integration** | Framework-aware builds | **Implemented** | Detects next, astro, svelte, nuxt, vite, angular, react-router, solid-start, tanstack. Scaffolds appropriate `build` config. |
| **SPA Handling** | `not_found_handling: "single-page-application"` | **Implemented** | Detected and scaffolded for single-page apps |
| **Static Asset Serving** | `assets` config for static files | **Implemented** | Full detection of dist/, build/, index.html patterns |
| **Secret Detection** | Identify secrets in code | **Implemented** | Pattern matching for KEY/SECRET/TOKEN/PASSWORD/CREDENTIAL/AUTH |
| **Billing Warnings** | Cost awareness for AI, cron, D1 | **Implemented** | Warns about neuron costs, CPU limits, D1 provisioning, orphaned resources |
| **`--config` Path** | Use alternate config file | Not Implemented | Cross-cutting gap: none of the 6 tools accept `--config` |
| **`--dry-run`** | Preview deploy without executing | Not Implemented | `deploy_worker` does not support wrangler's native `--dry-run` |
| **Compatibility Flags** | 100+ runtime behavior flags | Not Implemented | See section 5 |

### Advanced Features Summary

| Status | Count |
|--------|:-----:|
| Implemented | 5 (framework integration, SPA handling, static assets, secret detection, billing warnings) |
| Partial | 3 (gradual rollouts, cron triggers, observability) |
| Not Implemented | 19 |

---

## 5. Compatibility Flags

Cloudflare maintains **100+ compatibility flags** that control runtime behavior across Workers versions. Examples include:

- `nodejs_compat` / `nodejs_compat_v2` -- Node.js API compatibility
- `transformstream_enable_standard_constructor` -- Standard TransformStream
- `streams_enable_constructors` -- Constructible ReadableStream/WritableStream
- `html_rewriter_treats_eof_as_final_chunk` -- HTMLRewriter behavior
- `global_navigator` -- Enable `navigator` global
- `url_standard` -- Standard URL parsing
- `fetch_refuses_unknown_protocols` -- Strict fetch protocol handling
- `formdata_parser_supports_files` -- FormData file support

**Fling Status: Not Implemented**

Fling does not scaffold, validate, or pass compatibility flags. The `compatibility_date` is scaffolded in templates, but `compatibility_flags` are neither detected from code usage nor included in deploy commands.

> Docs: [Compatibility Flags](https://developers.cloudflare.com/workers/configuration/compatibility-flags/)

---

## 6. Cross-Cutting Gaps

These gaps affect multiple commands and represent systemic limitations:

| Gap | Impact | Affected Tools |
|-----|--------|----------------|
| No `--env` support | Cannot target staging/production environments | All 6 tools |
| No `--config` support | Cannot use alternate config files or monorepo setups | All 6 tools |
| No `--dry-run` on deploy | Cannot preview what will change before deploying | `deploy_worker` |
| No `--secrets-file` | Cannot bulk-load secrets during deploy | `deploy_worker`, `preview_worker` |
| No custom domain/route flags | Cannot configure routing at deploy time | `deploy_worker` |
| Secret commands omitted by design | Correct security choice, but means users must drop to raw wrangler | N/A |
| No `wrangler types` generation | TypeScript users must run separately | N/A |
| 10-second tail window | May miss events; no `--once` mode for single-event capture | `tail_worker` |

---

## 7. Recommended Priorities

Ranked by estimated user impact and implementation effort:

### Tier 1: High Impact, Low-Medium Effort

| Priority | Feature | Rationale |
|:--------:|---------|-----------|
| 1 | **`--env` flag on all tools** | Virtually all production users have staging + production environments. This is the single biggest gap. |
| 2 | **`--config` flag on all tools** | Required for monorepos and non-standard project structures. |
| 3 | **`--dry-run` on deploy** | Safety net for production deploys. Low effort -- single flag addition. |
| 4 | **`wrangler versions deploy`** (traffic splitting) | Completes the gradual rollout story. `preview_worker` already does `versions upload`; the deploy step is the missing half. |
| 5 | **`wrangler d1 create/list/execute`** | D1 is the most common binding after KV. Users currently detect D1 but can't provision it. |

### Tier 2: High Impact, Medium Effort

| Priority | Feature | Rationale |
|:--------:|---------|-----------|
| 6 | **`wrangler kv namespace create/list`** | Second most common binding. Resource provisioning completes the detection story. |
| 7 | **`wrangler r2 bucket create/list`** | Same rationale as KV. |
| 8 | **Durable Objects detection** | Common binding type with zero detection today. At minimum, detect `DurableObject` class extends. |
| 9 | **`wrangler types`** | TypeScript is the dominant Workers language. Auto-generating types after config changes is high-value. |
| 10 | **Routes and custom domains** | Complete the deploy story with routing configuration. |

### Tier 3: Medium Impact, Higher Effort

| Priority | Feature | Rationale |
|:--------:|---------|-----------|
| 11 | **Service Bindings detection** | Multi-Worker architectures are growing. Detect `env.X.fetch()` patterns. |
| 12 | **Pages deploy** | Pages is a major Cloudflare product with its own deployment model. |
| 13 | **Queues create/list** | Growing adoption for async processing. |
| 14 | **`wrangler deployments list/status`** | Visibility into deployment history beyond what rollback provides. |
| 15 | **Observability expansion** | Longer tail windows, `--once` mode, logpush config. |

### Tier 4: Niche / Future

| Priority | Feature | Rationale |
|:--------:|---------|-----------|
| 16+ | Vectorize, Hyperdrive, Workflows, Pipelines, Containers, Browser Rendering, mTLS, Secrets Store, VPC, Tunnel, Artifacts | Important features but lower adoption. Add as user demand materializes. |

---

## Appendix: Fling MCP Tool Reference

| Tool | Wrangler Command | Key Flags Supported | Key Flags Missing |
|------|-----------------|--------------------:|:------------------|
| `deploy_worker` | `wrangler deploy` | `--name`, `--x-autoconfig` | `--config`, `--env`, `--compatibility-date`, `--compatibility-flags`, `--minify`, `--no-bundle`, `--dry-run`, `--outdir`, `--keep-vars`, `--assets`, `--routes`, `--domain`, `--secrets-file`, `--dispatch-namespace`, `--tag`, `--message` |
| `tail_worker` | `wrangler tail` | `--format json`, `--status`, `--method`, `--search` | `--ip`, `--header`, `--sampling-rate`, `--env`, `--once`, `--version-id` |
| `rollback_worker` | `wrangler rollback` | `--version-id`, `--yes` | `--name`, `--message` |
| `delete_worker` | `wrangler delete` | `--yes` | `--env`, `--config`, `--dry-run` |
| `preview_worker` | `wrangler versions upload` | `--tag` | `--name`, `--env`, `--config`, `--preview-alias`, `--message`, `--secrets-file` |
| `dev_worker` | `wrangler dev` | `--port`, `--remote` | `--local`, `--ip`, `--inspector-port`, `--test-scheduled`, `--log-level`, `--persist-to`, `--live-reload`, `--config`, `--env` |
