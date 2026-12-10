# gamelib-mcp

A self-hosted [Model Context Protocol](https://modelcontextprotocol.io/) server that tracks what you own, play and spend on games across six platforms, so an AI assistant can tell you whether to buy a game, whether a bundle is worth it, and what to play tonight.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/evaluation-card-dark.webp">
  <img src="docs/assets/evaluation-card-light.webp" width="760" alt="An evaluation card for Marvel's Wolverine with the verdict Wishlist for a sale, wait for about 40 euros. It shows an OpenCritic score of 79, the player's recent pace of 2.6 hours a week, the 69.99 euro price seen on PS5, a 12 hour main story and a probable taste fit. Listed weaknesses are repetitive combat, the lowest-rated PlayStation Studios PS5 game, and an unplayed substitute already owned: Guardians of the Galaxy.">
</picture>

<sup>The evaluation card for a buy-or-skip question, rendered from one of the repo's sample assessments (`scripts/preview_eval_card.py`). Cover art comes from IGDB and belongs to its publisher.</sup>

The verdict above is not a review score. It weighs the game's reception against *your* library: a similar game you already own and have not played, the game you are in the middle of, how many hours a week you actually play, and what the game costs today against what it is likely to drop to. gamelib-mcp collects that data; three assistant skills that ship in this repo turn it into advice.

## The advice

| You ask | Skill | What it weighs | You get |
|---|---|---|---|
| *"Should I get Hades II?"* | [`game-quality`](skills/game-quality/SKILL.md) | **Craft** (critic and player reception, adjusted for sample size), **fit** (your taste profile, anchored on games you rated and played), **context** (price, length, your pace, what you already own) | One verdict: buy now, wishlist for a sale, try the demo, skip, or play what you own instead |
| *"Is this month's Humble Choice worth it?"* | [`bundle-evaluation`](skills/bundle-evaluation/SKILL.md) | Only the good games in it that you do not own and would want. Owned games and filler count for nothing, and the publisher's "$466 value" never enters the math | Buy, buy at a lower tier, buy only if you want X and Y, or skip |
| *"What should I play? I have two hours."* | [`backlog-triage`](skills/backlog-triage/SKILL.md) | The session you actually have, the game you already have momentum in, taste fit, contrast with what you just played, and your own pattern of abandoning games | Two or three picks from games you own, each with a one-line reason |

### Bundles

A bundle is nearly always a deal on paper, so "is it cheap?" decides nothing. `bundle-evaluation` asks what is actually in it *for you*:

1. **Ownership screen.** Every game in the bundle is checked against your library in one call, across all platforms, with what you paid for the ones you already own.
2. **Quality rank.** Every game you do not own is ranked by sample-adjusted rating, so you can see where the advertised headliner really sits among its bundle-mates.
3. **Wanted shortlist.** Taste fit, a series you collect or a standout game makes something wanted; the rest is filler and counts for nothing.
4. **Price check, last.** The wanted games' realistic prices (current deals and all-time lows, not list price) must beat the bundle price. For tiers, each step up is judged on the extra games it adds.

The answer comes back as a table of every game with a single verdict underneath. An illustrative example with invented titles:

```text
Spring Indie Bundle — €14 (7 games: 3 owned, 2 wanted, 2 filler)

| # | Game           | Quality                    | Owned?           | Want      | Why                              | Realistic price |
|---|----------------|----------------------------|------------------|-----------|----------------------------------|-----------------|
| 1 | Lanternfall    | 0.91 excellent (94% of 38k)| no               | must-have | strong fit, anchors: two 9s      | €12             |
| 2 | Tidewright     | 0.86 very good (OC 84)     | no               | nice      | short, fits your weeknight pace  | €8              |
| 3 | Vault Runners  | 0.84 very good             | no               | filler    | live-service, you drop these     | —               |
| 4 | Dustline       | 0.71 divisive              | no               | filler    | never bundled, but mid-ranked    | —               |
| — | Three others   | —                          | Steam, €9 total  | —         | already owned                    | —               |

Wanted subset: Lanternfall + Tidewright ≈ €20 vs. bundle €14
Verdict: Buy
```

Two things make this more than a price comparison. For a subscription such as Humble Choice, the skill first computes from your own purchase and play history how many of your recent claimed months you actually played anything from, and recommends pausing when the answer is none. And if you do buy, the same game list becomes the purchase record: `import_purchases` or `split_bundle_acquisition` splits the price across the games, so your spending reports stay accurate.

### Did the advice hold up?

Every buy-or-skip verdict is recorded with its components. `get_stats(report="calibration")` later compares those verdicts with what you went on to buy, play and rate, so you can see whether the advice held up.

The skills are plain Markdown, versioned in [`skills/`](skills/) and served by the server itself through `get_skill`, so the methodology an assistant follows always matches the tools it calls.

## What the advice is built on

The server keeps one SQLite database that it fills in and keeps current:

- **What you own.** Steam, Epic, GOG, Nintendo Switch, PlayStation and Xbox, merged so a game owned on two platforms is one game.
- **What you play.** Playtime per platform and a daily history, which gives your real weekly pace and what you played in any window.
- **What you paid.** Purchase history imported from the storefronts and Humble, bundle prices split across their games, and spend by year and source.
- **What you like.** Ratings from Backloggd and Steam, or given in chat with `rate_game`, turned into per-tag affinity scores.
- **What you want.** Wishlists with current and all-time-low prices from IsThereAnyDeal and DekuDeals.
- **What everyone else thinks.** Critic scores (OpenCritic, Metacritic), Steam review sentiment, completion times (HowLongToBeat), Steam Deck compatibility (ProtonDB) and metadata (IGDB).

## Status and scope

Version 1.0.1; changes are in [CHANGELOG.md](CHANGELOG.md). Before you invest time, the limits:

- **One deployment serves one person.** There are no accounts or per-user tables, by design ([ADR 0001](docs/adr/0001-single-user.md)).
- **You host it.** There is no hosted service. Local use needs Python or Docker; using it from claude.ai or ChatGPT needs a public HTTPS deployment with GitHub OAuth ([deploy.md](deploy.md)).
- **A Steam account is required.** `STEAM_API_KEY` and `STEAM_ID` are mandatory; every other platform is optional.
- **The advice is as good as your data.** Fit comes from your ratings and playtime, so a library with few ratings or little history gets weaker, more hedged verdicts.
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

### Install the skills

An assistant can load a skill on request with `get_skill`, but installing the skills makes them trigger on their own when you ask a buy, bundle or what-to-play question. Build the installable stubs from a checkout:

```bash
python scripts/package_skills.py   # writes dist/skill-stubs/
```

- **Claude Code:** `cp -r dist/skill-stubs/game-quality ~/.claude/skills/` (repeat for `bundle-evaluation` and `backlog-triage`).
- **claude.ai:** upload each `dist/skill-stubs/<name>.zip` under Settings → Capabilities.

A stub only tells the assistant to fetch the current methodology from the server, so skill updates need no reinstall. [skills/README.md](skills/README.md) covers full-text installs.

Then ask *"is Hades II worth it for me?"* or *"what should I play tonight?"*.

## What else it does

Beyond the three skills, the same data is available directly:

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/discover-cards-dark.webp">
  <img src="docs/assets/discover-cards-light.webp" width="760" alt="Eight game cards returned by discover_games, ranked by taste match from 73% to 47%, each showing estimated hours to beat, owning platform, Metacritic and OpenCritic scores, Steam review sentiment and the tags that matched.">
</picture>

<sup>`discover_games` ranking unplayed games by taste match, rendered from a saved response.</sup>

- **Discovery.** `discover_games` ranks unplayed games by mood ("cozy", "souls"), taste match with the tags that explain each pick, critic score, or value.
- **Reports.** Backlog size and years to clear it, platform overlap, play history, spending, and series you started but do not fully own.
- **Deal alerts.** Optional Discord or Slack messages when a wishlisted game hits your target price or an all-time low.
- **Library repair.** `check_library` finds duplicates, mis-nested DLC and price anomalies, and `merge_games`, `split_game` and `update_game` fix them. Manual edits survive later syncs.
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
