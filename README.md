# gamelib-mcp

A [Model Context Protocol](https://modelcontextprotocol.io/) server that gives AI assistants tools to manage a cross-platform game library. It pulls your owned games and playtimes from Steam, Epic, GOG, Nintendo, PSN, and Xbox, enriches them with external data sources (HowLongToBeat, ProtonDB, IGDB, OpenCritic, Metacritic, Backloggd, Steam reviews), and provides personalized game discovery through tag-based affinity scoring.

Ask your assistant things like *"what should I play next?"*, *"find me a cozy game under 10 hours"*, or *"how big is my backlog, honestly?"* — and it can answer from your actual library.

gamelib-mcp is single-user by design: one deployment serves one person's library (see [docs/adr/0001-single-user.md](docs/adr/0001-single-user.md)).

## Features

- **Cross-platform library** — Steam, Epic (via [Legendary](https://github.com/derrod/legendary)), GOG (via [lgogdownloader](https://github.com/Sude-/lgogdownloader)), Nintendo Switch (digital ownership via your Nintendo Account, playtime via the Switch Parental Controls API), PSN, and Xbox (via [OpenXBL](https://xbl.io)), unified into one canonical game list with per-platform ownership and playtime.
- **Rich enrichment** — completion times (HowLongToBeat), Linux/Steam Deck compatibility (ProtonDB), critic scores (OpenCritic, Metacritic), metadata and identity resolution (IGDB), community sentiment (Steam reviews, SteamSpy).
- **Personalized discovery** — syncs your ratings from Backloggd and Steam (or rate games directly in chat with `rate_game`), computes weighted per-tag affinity scores, and ranks unplayed games by predicted fit. One `discover_games` tool covers vibe-based moods ("cozy", "souls"), taste-profile matches (with "why this rec" tag explanations), critic-score ranking, and backlog value picks.
- **Backlog intelligence** — backlog stats, platform breakdowns, hardware-preference-aware recommendations (e.g. prefer Switch 2 over Steam Deck over PS5), and farmed-achievement detection.
- **Game-quality assessments** — the `game-quality`, `backlog-triage`, and `bundle-evaluation` skills are served from this repo (`get_skill`, `skill://` resources); verdicts are recorded with their components and rendered as an evaluation card, then compared against what was actually bought, played, and rated (`get_stats(report="calibration")`).
- **Operator control plane** — `get_integration_status` plus `/admin/integrations` (JSON) and `/admin/integrations/ui` (HTML) show per-platform readiness, missing credentials/mounts, and remediation steps.

## MCP Tools

36 tools. Any tool that acts on one game also takes `items=[...]` to do the same
thing in bulk in a single call — see [ADR 0004](docs/adr/0004-consolidated-tool-surface.md).

| Tool | Description |
|---|---|
| `search_games` | Punctuation-insensitive, relevance-ranked title search with fuzzy fallback; `queries=[...]` resolves several names at once |
| `get_game_detail` | Full detail for a game; triggers lazy enrichment on demand (`items` skips it) |
| `get_library_stats` | Library-wide aggregates with tag/genre/score/playtime filters |
| `discover_games` | Unified discovery: vibe filters, taste-match ranking (with matched-tag explanations), critic-score ranking, and backlog value picks |
| `get_stats` | One rollup per call: `backlog`, `platforms`, `taste`, `spending`, or `series` |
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
| `list_romm_collections` | List regular RomM collections or inspect member ROM IDs |
| `create_romm_collection` | Create a private RomM collection and add exact ROM IDs |
| `edit_romm_collection` | Add or remove exact ROM IDs from an existing collection |
| `create_session_ingest_link` | Mint a single-use browser link for connecting a store/account session outside the chat — cookie pastes (Nintendo/Epic/Humble/Steam), single-value tokens (PSN/Xbox), and the Nintendo Parental Controls sign-in that enables Switch playtime |
| `get_integration_status` | Per-platform integration health |
| `get_scrape_config` / `manage_scrape_config` | Inspect or heal the declarative scrape config |
| `get_assessment_context` / `record_assessment` / `void_assessment` | Game-quality evaluation: the library-grounded context for a verdict, recording the verdict's components (rendered as an evaluation card), and hard-deleting a misfiled one |
| `get_skill` | Load the gaming-skills methodology this server is the canonical home of (`game-quality`, `backlog-triage`, `bundle-evaluation`) |
| `set_switch2_playtime_baseline` | Record pre-tracking Switch hours as a baseline that future Parental Controls syncs add to |

## Quick Start

Requires Python 3.11+ and [uv](https://docs.astral.sh/uv/).

```bash
git clone https://github.com/kevyman/gamelib-mcp.git
cd gamelib-mcp
uv sync

cp .env.local.example .env   # localhost-only auth mode, no Docker paths; fill in STEAM_API_KEY and STEAM_ID

# Run the server (Streamable HTTP on port 8000)
uv run python -m gamelib_mcp.main
```

Verify it's up:

```bash
curl http://localhost:8000/health
```

On startup the server initializes the SQLite database (default: `./data/gamelib.db`), refreshes the library if stale, and kicks off background enrichment. The Steam fetch is one call; enriching a large library from the rate-limited external sources takes hours in the background, while search, stats and the Steam data work right away.

With [Claude Code](https://docs.claude.com/en/docs/claude-code) as the client:

```bash
claude mcp add --transport http gamelib http://localhost:8000/mcp
```

### Connecting an MCP client

Point any Streamable-HTTP-capable MCP client at `http://localhost:8000/mcp`. The production configuration uses FastMCP's GitHub OAuth provider; local-only development can explicitly set `MCP_AUTH_MODE=disabled`. `/admin/*` always requires `Authorization: Bearer <MCP_ADMIN_AUTH_TOKEN>`. Browser-based clients must be allowlisted via `MCP_ALLOWED_ORIGINS`; native/CLI clients that send no `Origin` header are unaffected.

## Configuration

All configuration is via environment variables. Production starts from [.env.example](.env.example); localhost Docker development starts from [.env.local.example](.env.local.example).

| Variable | Required | Purpose |
|---|---|---|
| `STEAM_API_KEY` | yes | From [steamcommunity.com/dev/apikey](https://steamcommunity.com/dev/apikey) |
| `STEAM_ID` | yes | Your 64-bit Steam ID |
| `MCP_AUTH_MODE` | yes | `oauth` in production; `disabled` only for localhost development |
| `MCP_PUBLIC_BASE_URL` | OAuth | Public HTTPS origin used for OAuth discovery, callbacks, and token audience; the Docker Caddy service serves it as its site address |
| `GITHUB_OAUTH_CLIENT_ID` / `GITHUB_OAUTH_CLIENT_SECRET` | OAuth | Credentials for the GitHub OAuth App |
| `MCP_OAUTH_JWT_SIGNING_KEY` | OAuth | Independent secret used to sign FastMCP access tokens |
| `MCP_OAUTH_GITHUB_USER_IDS` | OAuth | Comma-separated GitHub numeric user ID(s) allowed to use tools (`https://api.github.com/users/<login>` shows the `id`) |
| `MCP_ADMIN_AUTH_TOKEN` | yes | Independent header-only token for `/admin/*` |
| `FASTMCP_HOME` | OAuth | Persistent encrypted OAuth state directory; `/data/fastmcp` in Docker |
| `MCP_ALLOWED_ORIGINS` | recommended | Comma-separated browser origins allowed to call MCP |
| `DATABASE_URL` | no | SQLite path; defaults to `data/gamelib.db` |
| `PORT` | no | Server port (default `8000`) |
| `LOG_LEVEL` | no | Root log level: `DEBUG`, `INFO` (default), `WARNING`, `ERROR`; `DEBUG` surfaces per-item enrichment failures |
| `LIBRARY_REFRESH_INTERVAL_HOURS` | no | Hours between background library refreshes (default `24`); `0` or negative disables the periodic loop, which also stops deal alerts |
| `TWITCH_CLIENT_ID` / `TWITCH_CLIENT_SECRET` | optional | IGDB enrichment ([dev.twitch.tv/console](https://dev.twitch.tv/console)) |
| `BACKLOGGD_USER` | optional | Backloggd username for rating sync |
| `PSN_NPSSO_FILE` | optional | PSN NPSSO token for PlayStation sync (populate via `create_session_ingest_link(provider="psn")`); bare `PSN_NPSSO` in the env still works as a legacy fallback |
| `OPENXBL_API_KEY_FILE` | optional | Personal key from [xbl.io/console](https://xbl.io/console) for Xbox sync, ownership via title history and playtime best-effort (populate via `create_session_ingest_link(provider="xbox")`); bare `OPENXBL_API_KEY` in the env still works as a legacy fallback |
| `OPENXBL_XUID` | optional | Xbox account to inspect; defaults to the API key owner's own account |
| `ROMM_BASE_URL` | optional | Base URL of your RomM instance, reachable from the MCP server (e.g. `https://romm.example.com`) |
| `ROMM_API_TOKEN` | optional | RomM Client API Token with the `roms.read` scope |
| `NINTENDO_COOKIES_FILE` | optional | Switch digital ownership (populate via `create_session_ingest_link(provider="nintendo")`) |
| `NINTENDO_PCTL_SESSION_FILE` | optional | Switch playtime via Parental Controls (populate via `create_session_ingest_link(provider="nintendo_pctl")`) |
| `EPIC_LEGENDARY_HOST_PATH` | optional | Legendary config dir for Epic sync |
| `LGOGDOWNLOADER_HOST_PATH` | optional | lgogdownloader config dir for GOG sync |
| `HARDWARE_PREFERENCE` | optional | Platform priority for recommendations, e.g. `switch2,steam_deck,ps5` |
| `DEAL_ALERT_WEBHOOK_URL` | optional | Discord/Slack incoming webhook for wishlist deal alerts (target price reached, or an all-time low on discount), pushed at the end of each library refresh — see `LIBRARY_REFRESH_INTERVAL_HOURS`; empty disables them |

### Connect RomM

Create a [RomM Client API Token](https://github.com/rommapp/docs/blob/main/docs/developers/api-authentication.md) with `roms.read`, set both RomM variables in `.env`, and restart the server. If running in Docker, use a RomM URL reachable from inside the container. Run `sync(targets=["library"], platforms=["romm"])` to import immediately, or wait for the next library refresh. Check `get_sync_status` for the outcome.

The import lists the ROMs visible to that token and records them under `romm`. It tracks each ROM by ID and keeps same-title entries separate. Use one RomM instance per library database, since ROM IDs are local to the instance. The sync imports catalog entries only.

To manage regular collections, set `ROMM_COLLECTION_API_TOKEN` to a separate RomM Client API Token with `collections.read` and `collections.write`. These tools require HTTPS. The catalog continues to use `ROMM_API_TOKEN`. Collection tools can use the catalog token for reads if it has `collections.read`.

Use `get_game_detail` to find each game's `romm_rom_id`. Membership edits use RomM's add/remove endpoints, available in RomM 5.4.1. Creation takes two API calls. If the second call fails, the tool reports the created collection ID so you can inspect it and add missing members.

## Docker

Run the published image without cloning (needs only Docker and the two Steam values):

```bash
mkdir gamelib && cd gamelib
curl -fsSLO https://raw.githubusercontent.com/kevyman/gamelib-mcp/main/.env.local.example && mv .env.local.example .env
# edit .env: STEAM_API_KEY and STEAM_ID
mkdir -p data && sudo chown 10001:10001 data   # the image runs as uid 10001; skip the chown on Docker Desktop
docker run -d --name gamelib -p 127.0.0.1:8000:8000 --env-file .env -v "$PWD/data:/data" ghcr.io/kevyman/gamelib-mcp:latest
curl http://localhost:8000/health
```

Images are published by the release workflow for every `v*` tag (`ghcr.io/kevyman/gamelib-mcp:<version>`, plus `latest`), for amd64 and arm64. The database and session files live in the mounted `data/` directory.

Local testing from a checkout (publishes the app port on localhost, production-only services disabled):

```bash
docker compose -f docker-compose.yml -f docker-compose.local.yml up -d --build app
```

See [LOCAL_DOCKER.md](LOCAL_DOCKER.md) for the full local walkthrough.

Production (with Caddy reverse proxy), from source or from the published image:

```bash
docker compose --profile prod build && docker compose --profile prod up -d   # from this checkout

# or the published image (pin GAMELIB_IMAGE_TAG in .env; `latest` is simply the most recently published tag)
docker compose -f docker-compose.yml -f docker-compose.image.yml --profile prod pull app
docker compose -f docker-compose.yml -f docker-compose.image.yml --profile prod up -d --no-build
docker compose --profile prod logs -f app
```

See [deploy.md](deploy.md) for the deployment runbook, including the integration control plane you should check first after any deploy or auth change.

## Architecture

```
gamelib_mcp/
├── main.py            # FastMCP app + tool registration (Streamable HTTP entry point)
├── lifecycle.py       # Lifespan, startup refresh, background enrichment orchestration
├── http_admin.py      # Bearer-auth middleware, /health, /admin/integrations*
├── tools/             # MCP tool handlers (business logic, AI-shaped responses)
├── data/              # Async data layer: platform syncs, enrichment providers
│   └── db/            # SQLite (aiosqlite): schema, migrations, queries, upserts,
│                      #   enrichment claims, tag-affinity recompute, fuzzy matching
└── integrations/      # Read-only per-platform status inspectors
```

Key design points:

- **Layer separation** — `tools/` handles MCP-facing logic and formatting; `data/` handles fetching and caching; `data/db/` owns all SQLite access.
- **Lazy enrichment** — bulk library calls stay fast by skipping unenriched fields; `get_game_detail` fetches and caches provider data on demand, while background workers enrich the rest over time.
- **Tag affinity** — after `sync(targets=["ratings"])` or `rate_game`, weighted tag scores are recomputed across all rated games (Backloggd/manual weight 1.0, Steam 0.5) and drive `discover_games`; Steam storefront feature flags are quarantined into a separate `features` column so they never skew taste.
- **Caching & rate limiting** — provider responses are cached (Steam Store 7 days, HLTB/ProtonDB 30 days) and HLTB pre-warming is throttled with an asyncio semaphore.
- **Fuzzy matching** — rapidfuzz-based title matching where providers lack stable identifiers.

The database is SQLite (WAL mode, foreign keys on), auto-migrated on startup. Core tables: `games`, `game_platforms`, `game_platform_identifiers`, `steam_platform_data`, `game_platform_enrichment`, `nintendo_play_summary` (Parental Controls per-game playtime history), `ratings`, `tag_affinity`, and a `meta` key-value store.

## Development

```bash
# Run the test suite (parallel across all cores by default)
.venv/bin/python -m pytest

# Run a focused test file
.venv/bin/python -m pytest tests/test_igdb.py -q

# Run serially, for readable output while debugging
.venv/bin/python -m pytest -n0
```

DB-backed tests use temporary SQLite files and do not require a checked-in database. See [CLAUDE.md](CLAUDE.md) for additional contributor notes, including sandbox caveats for `aiosqlite` tests.

## Security and changes

Report vulnerabilities privately as described in [SECURITY.md](SECURITY.md). Release notes live in [CHANGELOG.md](CHANGELOG.md).

## License

MIT — see [LICENSE](LICENSE).
