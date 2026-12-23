# Changelog

All notable changes to gamelib-mcp. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versions follow
[SemVer](https://semver.org/) from 1.0.0 on.

## [Unreleased]

### Fixed
- Evaluation cards show Steam player reviews again. Valve retired the store
  `appreviews` endpoint (it redirects to the store homepage), so every fetch
  failed; reviews now come from `IUserReviewsService/GetAppReviews`. The same
  change restores the Steam review score on newly enriched games.
- A first evaluation of an unowned Steam game finds its similar games in your
  library: the game's community tags are fetched from Steam while the card is
  built, instead of the card reporting "not enough tags yet".
- The wishlist no longer hides that a game is already owned on another
  platform. `get_wishlist` reports `owned_on` on every item in both modes, a
  deal's `recommendation_reason` ends with "already owned on <platforms>",
  and `exclude_owned_elsewhere=True` drops those games. The new
  `check_library` check `wishlist.owned_elsewhere` (a notice, suppressible)
  lists every such row; `wishlist.already_owned` is unchanged and still
  covers only the same-platform case.
- Switch playtime sync works again after Nintendo retired the Parental
  Controls endpoints the device listing used (the feed answered
  `update_required` from 2026-12-13): pynintendoparental 2.7.1 → 2.7.2
  (floor raised to 2.7.2), which moves to the v3 endpoints. A fetch in which
  every console's daily summaries fail now fails the sync instead of
  reporting a successful run that found no play.

### Changed
- `bundle-evaluation` 2.0.0: quality leads, money confirms. Every unowned
  constituent is ranked by sample-adjusted rating before any triage or
  pricing; the headliner is the best-rated wanted game, never the scarcest
  or most expensive one; a new *standout* tier counts acclaimed, prominent
  games as wanted; price is a sanity check and bundled-before a tiebreaker.

### Security
- Upgraded docutils 0.22.4 → 0.23.2 (CVE-2026-144963, CVE-2026-144966), a
  transitive dependency of fastmcp.
- Upgraded eight locked dependencies with published advisories: fastmcp
  4.0.11 → 4.2.0 (floor raised to 4.1.2), authlib 1.9.5, aiohttp 3.14.5,
  joserfc 1.8.0, certifi, dnspython 2.9.2, opentelemetry-api 1.45.2 and
  soupsieve. The serializer-warning filter now also matches FastMCP's own
  call site, where 4.2 raises the warning.

## [1.0.1] — 2026-10-07

### Fixed
- The Steam Web API key (and the IsThereAnyDeal key) no longer appear in logs
  or in sync status. The HTTP client's request lines, which carried the key
  in the URL, are no longer logged at INFO; and failure text a platform
  module builds itself (PSN, Xbox, GOG, Epic, Nintendo) has `key=`-style
  query values redacted before it is stored, logged, returned from `sync`,
  or served by `get_sync_status`, `get_integration_status`, `check_library`
  or `/health`, including values an older build already stored.
- `.env.local.example` works for a plain `uv run` as well as Docker: it no
  longer pins the database and session files to the container's `/data`,
  which a laptop user cannot write to.

### Added
- A release workflow: pushing a `v*` tag publishes
  `ghcr.io/kevyman/gamelib-mcp` (amd64 and arm64, tagged with the version and
  `latest`) and opens a GitHub Release. README documents running the image
  without a clone, and the `docker-compose.image.yml` override runs it in
  place of the local build.
- README: the Claude Code one-liner for connecting to a local server.

## [1.0.0] — 2026-10-05

First tagged release. Everything before this shipped straight from `main`.

### Added
- `SECURITY.md` and this changelog.

### Upgrading an existing deployment
If the clone on the server is not at `~/gamelib-mcp`, add a `DEPLOY_PATH`
repository secret with its absolute path BEFORE merging or pulling 1.0.0.
Without it the deploy workflow stops at its first step (nothing is deployed or
rolled back). The host also needs `sqlite3`, which the workflow now checks.
A local Docker `.env` copied before 1.0.0 needs `MCP_PUBLIC_BASE_URL=http://localhost:8000`
added: compose now requires the value for the Caddy service even when it is
not selected.

### Changed
- The three served skills (`game-quality` 3.5.0, `backlog-triage` 2.3.0,
  `bundle-evaluation` 1.3.0) now address "the user" and read every personal
  fact from the library instead of carrying one person's history.
- Caddy reads its site address from `MCP_PUBLIC_BASE_URL`, the origin the app
  already requires; the Caddyfile no longer names a domain.
- The deploy workflow builds before it recreates containers (a build failure
  never touches the running app), stops the app before inspecting the schema on
  every rollback path, treats a first deploy's fresh database as nothing to
  restore, and fails early when the host lacks `sqlite3` or the clone path.
- `deploy.md` is a generic runbook for any VPS; the deploy workflow's clone
  path is `DEPLOY_PATH` (default `~/gamelib-mcp`); `scripts/deploy_stacks_assets.sh`
  reads `GAMELIB_DEPLOY_HOST` / `GAMELIB_DEPLOY_DIR`.
- `.env.example` carries placeholders instead of one deployment's values.

[Unreleased]: https://github.com/kevyman/gamelib-mcp/compare/v1.0.1...HEAD
[1.0.1]: https://github.com/kevyman/gamelib-mcp/releases/tag/v1.0.1
[1.0.0]: https://github.com/kevyman/gamelib-mcp/releases/tag/v1.0.0
