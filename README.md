# gamelib-mcp

A self-hosted [Model Context Protocol](https://modelcontextprotocol.io/) server that lets an AI assistant answer "what should I play next?" from the games you actually own across Steam, Epic, GOG, Nintendo Switch, PlayStation and Xbox.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/discover-cards-dark.webp">
  <img src="docs/assets/discover-cards-light.webp" width="760" alt="Eight game cards returned by discover_games, ranked by taste match from 73% to 47%, each showing estimated hours to beat, owning platform, Metacritic and OpenCritic scores, Steam review sentiment and the tags that matched.">
</picture>

<sup>The game-card widget for a `discover_games` taste-match query, rendered from a saved response with the repo's preview scripts (`scripts/preview_game_cards.py`). Cover art comes from IGDB and belongs to the respective publishers.</sup>

It syncs ownership and playtime from each platform into one SQLite database, enriches every game with completion times, critic scores, compatibility and community tags, learns your taste from your ratings, and exposes all of it as 33 MCP tools. Then you ask in plain language:

- *"What should I play next? I have about ten hours."*
- *"Find me something cozy I already own that runs on the Steam Deck."*
- *"How big is my backlog, honestly?"*
- *"Is this month's bundle worth it for the games I don't have?"*

## Status and scope

Version 1.0.1; changes are in [CHANGELOG.md](CHANGELOG.md). Before you invest time, the limits:

- **One deployment serves one person.** There are no accounts or per-user tables, by design ([ADR 0001](docs/adr/0001-single-user.md)).
- **You host it.** There is no hosted service. Local use needs Python or Docker; using it from claude.ai or ChatGPT needs a public HTTPS deployment with GitHub OAuth ([deploy.md](deploy.md)).
- **A Steam account is required.** `STEAM_API_KEY` and `STEAM_ID` are mandatory; every other platform is optional.
- **Several integrations are unofficial.** Nintendo, Epic, GOG and Humble rely on session cookies or third-party CLIs, and HowLongToBeat, Backloggd, Metacritic and OpenCritic are scraped. They can break when a site changes; `get_integration_status` reports what is working.
- **Enrichment is slow the first time.** The Steam library arrives in one call, but filling in a large library from rate-limited sources runs in the background for hours. Search, stats and Steam data work immediately.

## Quick start

Requires Python 3.11+, [uv](https://docs.astral.sh/uv/), a [Steam Web API key](https://steamcommunity.com/dev/apikey) and your 64-bit Steam ID.

```bash
git clone https://github.com/kevyman/gamelib-mcp.git
cd gamelib-mcp
uv sync
cp .env.local.example .env   # then set STEAM_API_KEY and STEAM_ID in .env
uv run python -m gamelib_mcp.main
```

The server listens on port 8000 (Streamable HTTP), creates `data/gamelib.db`, and starts syncing. Check it from another terminal:

```bash
curl http://localhost:8000/health
```

```json
{"status":"ok"}
```

`.env.local.example` sets `MCP_AUTH_MODE=disabled`, which is for localhost only. Never expose that mode to the internet.

Prefer Docker? Skip to [Docker](#docker) for a no-clone `docker run`.

## Connect a client

The MCP endpoint is `http://localhost:8000/mcp`.

**Claude Code**

```bash
claude mcp add --transport http gamelib http://localhost:8000/mcp
```

**claude.ai and ChatGPT** connect to a public URL, not localhost. Deploy with OAuth first ([deploy.md](deploy.md)), then add `https://<your-domain>/mcp` as a custom connector. On hosts that support MCP Apps, results render as the interactive game cards shown above.

**Any other client** that speaks Streamable HTTP can use the same endpoint. Browser-based clients must be listed in `MCP_ALLOWED_ORIGINS`; native and CLI clients that send no `Origin` header are unaffected.

Once connected, ask *"sync my library and tell me what's in my backlog"*.

## What it does

- **One library across platforms.** Each game is a single canonical row with per-platform ownership and playtime, so a game owned on both Steam and Switch is counted once.
- **Enrichment.** Completion times (HowLongToBeat), Linux and Steam Deck compatibility (ProtonDB), critic scores (OpenCritic, Metacritic), metadata and identity (IGDB), community sentiment and tags (Steam reviews, SteamSpy).
- **Discovery that learns your taste.** Ratings from Backloggd and Steam, or given in chat with `rate_game`, become per-tag affinity scores. `discover_games` ranks unplayed games by mood ("cozy", "souls"), taste match with the tags that explain each pick, critic score, or value.
- **Backlog and spending reports.** Backlog size, platform overlap, play history, spend by year and source, and series you started but do not fully own.
- **Wishlist and deal alerts.** Current prices through IsThereAnyDeal and DekuDeals, with optional Discord or Slack alerts when a wishlisted game hits your target price or an all-time low.
- **Buy-or-skip assessments.** Three assistant skills (`game-quality`, `backlog-triage`, `bundle-evaluation`) are served from this repo through `get_skill`. Verdicts are recorded and later compared against what you actually bought, played and rated with `get_stats(report="calibration")`.
- **Operator view.** `get_integration_status`, `/admin/integrations` (JSON) and `/admin/integrations/ui` (HTML) show per-platform readiness, missing credentials and how to fix them.

### Platforms

| Platform | What syncs | What it needs |
|---|---|---|
| Steam | Ownership, playtime, wishlist, ratings | `STEAM_API_KEY`, `STEAM_ID` (required) |
| Epic | Ownership | A [Legendary](https://github.com/derrod/legendary) config directory |
| GOG | Ownership | An [lgogdownloader](https://github.com/Sude-/lgogdownloader) config directory |
| Nintendo Switch | Digital ownership; playtime through Parental Controls | A Nintendo Account session; a Parental Controls sign-in for playtime |
| PlayStation | Ownership, playtime | An NPSSO token |
| Xbox | Ownership; playtime where available | An [OpenXBL](https://xbl.io) API key |

Sessions and tokens are never pasted into the chat. `create_session_ingest_link` mints a single-use browser link with a paste form, and the secret goes straight to the server.

## MCP tools

33 tools. Any tool that acts on one game also takes `items=[...]` to do the same
thing in bulk in a single call — see [ADR 0004](docs/adr/0004-consolidated-tool-surface.md).

| Tool | Description |
|---|---|
| `search_games` | Punctuation-insensitive, relevance-ranked title search with fuzzy fallback; `queries=[...]` resolves several names at once |
| `get_game_detail` | Full detail for a game; triggers lazy enrichment on demand (`items` skips it) |
| `get_library_stats` | Library-wide aggregates with tag/genre/score/playtime filters |
| `discover_games` | Unified discovery: vibe filters, taste-match ranking (with matched-tag explanations), critic-score ranking, and backlog value picks |
| `get_stats` | One rollup per call: `backlog`, `platforms`, `taste`, `spending`, `series`, `assessments`, or `calibration` |
| `get_ratings` / `rate_game` | Read synced ratings; rate a game 0–10 directly, feeding the taste profile immediately |
| `get_wishlist` | Wishlist contents, or with `with_prices=True` current deals (Steam/GOG/Epic via IsThereAnyDeal, Switch via DekuDeals) |
| `get_play_history` | What you actually played in a time window, per game |
| `discover_series_gaps` | Unowned entries in series you own and rate highly (IGDB collections/franchises) |
| `sync` | Re-sync `library`, `wishlist`, and/or `ratings`; `platforms` scopes the first two |
| `get_sync_status` | Poll a running library sync |
| `check_library` | One registry of data-integrity checks (identity, nesting, ownership, spend, completion…) with machine-readable repair pointers |
| `query_library` | Read-only SQL escape hatch; call with no arguments for the live schema |
| `set_hardware_preference` | Priority order for suggested platforms |
| `add_game_to_platform` / `update_game` / `set_playtime` / `set_acquisition` | Manual ownership, metadata, playtime pins, and purchase records |
| `merge_games` / `split_game` / `delete_game` | Identity repair |
| `import_purchases` / `split_bundle_acquisition` | Storefront purchase history and bundle price splits |
| `create_session_ingest_link` | Mint a single-use browser link for connecting a store/account session outside the chat — cookie pastes (Nintendo/Epic/Humble/Steam), single-value tokens (PSN/Xbox), and the Nintendo Parental Controls sign-in that enables Switch playtime |
| `get_integration_status` | Per-platform integration health |
| `get_scrape_config` / `manage_scrape_config` | Inspect or heal the declarative scrape config |
| `get_assessment_context` / `record_assessment` / `void_assessment` | Game-quality evaluation: the library-grounded context for a verdict, recording the verdict's components (rendered as an evaluation card), and hard-deleting a misfiled one |
| `get_skill` | Load the gaming-skills methodology this server is the canonical home of (`game-quality`, `backlog-triage`, `bundle-evaluation`) |
| `set_switch2_playtime_baseline` | Record pre-tracking Switch hours as a baseline that future Parental Controls syncs add to |

## Configuration

All configuration is environment variables. Localhost use starts from [.env.local.example](.env.local.example); production starts from [.env.example](.env.example), which documents every variable including the less common ones.

| Variable | Required | Purpose |
|---|---|---|
| `STEAM_API_KEY` | yes | From [steamcommunity.com/dev/apikey](https://steamcommunity.com/dev/apikey) |
| `STEAM_ID` | yes | Your 64-bit Steam ID |
| `MCP_AUTH_MODE` | yes | `oauth` in production; `disabled` only for localhost. The server refuses to start without an explicit value |
| `MCP_ADMIN_AUTH_TOKEN` | yes | Independent header-only bearer token for `/admin/*` |
| `MCP_PUBLIC_BASE_URL` | OAuth | Public HTTPS origin used for OAuth discovery, callbacks and token audience |
| `GITHUB_OAUTH_CLIENT_ID` / `GITHUB_OAUTH_CLIENT_SECRET` | OAuth | Credentials for the GitHub OAuth App |
| `MCP_OAUTH_JWT_SIGNING_KEY` | OAuth | Independent secret used to sign access tokens |
| `MCP_OAUTH_GITHUB_USER_IDS` | OAuth | Comma-separated numeric GitHub user ID(s) allowed to use the tools (`https://api.github.com/users/<login>` shows the `id`) |
| `FASTMCP_HOME` | OAuth | Persistent encrypted OAuth state directory; `/data/fastmcp` in Docker |
| `MCP_ALLOWED_ORIGINS` | recommended | Comma-separated browser origins allowed to call the server |
| `DATABASE_URL` | no | SQLite path; defaults to `data/gamelib.db` |
| `PORT` | no | Server port (default `8000`) |
| `LOG_LEVEL` | no | `DEBUG`, `INFO` (default), `WARNING`, `ERROR`; `DEBUG` surfaces per-item enrichment failures |
| `LIBRARY_REFRESH_INTERVAL_HOURS` | no | Hours between background library refreshes (default `24`); `0` or negative disables the periodic loop, which also stops deal alerts |
| `TWITCH_CLIENT_ID` / `TWITCH_CLIENT_SECRET` | optional | IGDB enrichment ([dev.twitch.tv/console](https://dev.twitch.tv/console)) |
| `BACKLOGGD_USER` | optional | Backloggd username for rating sync |
| `ITAD_API_KEY` / `ITAD_COUNTRY` | optional | IsThereAnyDeal prices for Steam, GOG and Epic wishlist entries |
| `DEKUDEALS_WISHLIST_URL` | optional | Public DekuDeals wishlist, the Switch wishlist source |
| `DEAL_ALERT_WEBHOOK_URL` | optional | Discord or Slack incoming webhook for wishlist deal alerts, sent after each library refresh; empty disables them |
| `HARDWARE_PREFERENCE` | optional | Platform priority for recommendations, e.g. `switch2,steam_deck,ps5` |
| `EPIC_LEGENDARY_HOST_PATH` | optional | Legendary config directory for Epic sync |
| `LGOGDOWNLOADER_HOST_PATH` | optional | lgogdownloader config directory for GOG sync |
| `PSN_NPSSO_FILE` | optional | PSN NPSSO token file, populated by `create_session_ingest_link(provider="psn")` |
| `OPENXBL_API_KEY_FILE` | optional | OpenXBL key file from [xbl.io/console](https://xbl.io/console), populated by `create_session_ingest_link(provider="xbox")` |
| `OPENXBL_XUID` | optional | Xbox account to inspect; defaults to the API key owner's account |
| `NINTENDO_COOKIES_FILE` | optional | Nintendo Account session for Switch ownership, populated by `create_session_ingest_link(provider="nintendo")` |
| `NINTENDO_PCTL_SESSION_FILE` | optional | Parental Controls session for Switch playtime, populated by `create_session_ingest_link(provider="nintendo_pctl")` |

The session files default to paths under `data/`, so you normally leave those variables unset and just run the ingest link.

## Docker

Run the published image without cloning. It needs only Docker and the two Steam values:

```bash
mkdir gamelib && cd gamelib
curl -fsSLO https://raw.githubusercontent.com/kevyman/gamelib-mcp/main/.env.local.example && mv .env.local.example .env
# edit .env: STEAM_API_KEY and STEAM_ID
mkdir -p data && sudo chown 10001:10001 data   # the image runs as uid 10001; skip the chown on Docker Desktop
docker run -d --name gamelib -p 127.0.0.1:8000:8000 --env-file .env -v "$PWD/data:/data" ghcr.io/kevyman/gamelib-mcp:latest
curl http://localhost:8000/health
```

Images are published for every `v*` tag (`ghcr.io/kevyman/gamelib-mcp:<version>`, plus `latest`) for amd64 and arm64. The database and session files live in the mounted `data/` directory.

To build and run from a checkout instead:

```bash
docker compose -f docker-compose.yml -f docker-compose.local.yml up -d --build app
```

[LOCAL_DOCKER.md](LOCAL_DOCKER.md) has the full local walkthrough.

Production adds a Caddy reverse proxy for HTTPS:

```bash
docker compose --profile prod build && docker compose --profile prod up -d   # from this checkout

# or the published image (pin GAMELIB_IMAGE_TAG in .env; `latest` is simply the most recently published tag)
docker compose -f docker-compose.yml -f docker-compose.image.yml --profile prod pull app
docker compose -f docker-compose.yml -f docker-compose.image.yml --profile prod up -d --no-build
```

[deploy.md](deploy.md) is the deployment runbook: OAuth app setup, per-platform credentials, backups, rollback, and the integration status page to check first after any deploy.

## How it works

```
gamelib_mcp/
├── main.py            # FastMCP app and tool registration (the entry point)
├── auth.py            # Fail-closed security config and GitHub OAuth
├── lifecycle.py       # Startup refresh, periodic refresh, background enrichment
├── http_admin.py      # /health, /admin/integrations*, single-use ingest links
├── tools/             # MCP tool handlers
├── data/              # Platform syncs and enrichment providers
│   └── db/            # SQLite access: schema, migrations, queries, tag affinity
└── integrations/      # Read-only per-platform status probes
```

- **Layers.** `tools/` shapes responses for the assistant, `data/` fetches and caches, and `data/db/` owns all SQLite access.
- **Lazy enrichment.** Bulk calls stay fast by skipping unenriched fields; `get_game_detail` fetches provider data on demand, and background workers fill in the rest.
- **Bounded responses.** Any list that grows with library size carries a cap, the true total and a truncation flag, so a large library never floods the assistant's context.
- **Manual edits win.** A column you set by hand with `update_game` or `set_playtime` is recorded as an override, and later syncs leave it alone.
- **Safe migrations.** The database migrates itself on startup after taking a snapshot, and refuses to start against a database newer than the build.

Design decisions are recorded in [docs/adr/](docs/adr/), and [docs/README.md](docs/README.md) maps the rest of the documentation.

## Development

```bash
uv sync
.venv/bin/python -m pytest                        # full suite, parallel across all cores
.venv/bin/python -m pytest tests/test_igdb.py -q  # one file
.venv/bin/python -m pytest -n0                    # serial, readable output for debugging
.venv/bin/ruff check gamelib_mcp tests scripts    # lint
.venv/bin/mypy gamelib_mcp                        # types
```

Tests use temporary SQLite files and need no checked-in database. Lint, types and tests gate CI on every pull request.

Coding agents should read [AGENTS.md](AGENTS.md) and [CLAUDE.md](CLAUDE.md), which hold the conventions and architectural rules that this README leaves out. The widget previews are rendered with `scripts/render_all_previews.sh`.

## Security

Report vulnerabilities privately as described in [SECURITY.md](SECURITY.md).

## License

MIT — see [LICENSE](LICENSE).
