"""Read-only library sync from a self-hosted RomM instance."""

import logging
import os
from datetime import UTC, datetime

import httpx
from pydantic import BaseModel, Field, ValidationError

from .db import get_db
from .title_normalization import normalize_search_text

logger = logging.getLogger(__name__)

_PAGE_SIZE = 200
_ROM_ID = "romm_rom_id"


class _Rom(BaseModel):
    id: int = Field(gt=0)
    name: str | None = None
    fs_name_no_ext: str | None = None


class _Page(BaseModel):
    items: list[_Rom]
    total: int = Field(ge=0)


class _InvalidListing(Exception):
    """RomM returned an incomplete or inconsistent catalog."""


async def _fetch_library(url: httpx.URL, token: str) -> dict[int, _Rom]:
    roms: dict[int, _Rom] = {}
    offset = 0
    expected_total = None
    async with httpx.AsyncClient(
        timeout=30, follow_redirects=False, headers={"Authorization": f"Bearer {token}"}
    ) as client:
        while True:
            response = await client.get(
                url,
                params={
                    "limit": _PAGE_SIZE,
                    "offset": offset,
                    "order_by": "id",
                    "order_dir": "asc",
                    "group_by_meta_id": "false",
                    "with_total": "true",
                    "with_char_index": "false",
                    "with_filter_values": "false",
                },
            )
            response.raise_for_status()
            page = _Page.model_validate_json(response.content)
            if expected_total is None:
                expected_total = page.total
            if page.total != expected_total:
                raise _InvalidListing
            for rom in page.items:
                if rom.id in roms:
                    raise _InvalidListing
                roms[rom.id] = rom
            offset += len(page.items)
            if offset == expected_total:
                return roms
            if not page.items or offset > expected_total:
                raise _InvalidListing


async def _import_library(roms: dict[int, _Rom]) -> dict[str, int]:
    added = matched = skipped = 0
    now = datetime.now(UTC).isoformat()
    # Resolve IDs and write all related rows under one writer transaction.
    # A RomM ID identifies a ROM on this instance; titles alone cannot
    # distinguish regional variants, different systems or remakes.
    async with get_db() as db:
        await db.execute("BEGIN IMMEDIATE")
        for rom in roms.values():
            identifier = str(rom.id)
            platform = await db.execute_fetchone(
                """SELECT game_platform_id FROM game_platform_identifiers
                   WHERE identifier_type = ? AND identifier_value = ?""",
                (_ROM_ID, identifier),
            )
            if platform is not None:
                await db.execute(
                    """UPDATE game_platforms SET last_synced = ?, last_seen_in_source = ?
                       WHERE id = ?""",
                    (now, now, platform["game_platform_id"]),
                )
                await db.execute(
                    """UPDATE game_platform_identifiers SET last_seen_at = ?
                       WHERE identifier_type = ? AND identifier_value = ?""",
                    (now, _ROM_ID, identifier),
                )
                matched += 1
                continue

            name = (rom.name or "").strip() or (rom.fs_name_no_ext or "").strip()
            if not name:
                skipped += 1
                continue
            game = await db.execute(
                "INSERT INTO games (name, name_normalized) VALUES (?, ?)",
                (name, normalize_search_text(name)),
            )
            entry = await db.execute(
                """INSERT INTO game_platforms
                   (game_id, platform, owned, last_synced, last_seen_in_source)
                   VALUES (?, 'romm', 1, ?, ?)""",
                (game.lastrowid, now, now),
            )
            await db.execute(
                """INSERT INTO game_platform_identifiers
                   (game_platform_id, identifier_type, identifier_value, is_primary, last_seen_at)
                   VALUES (?, ?, ?, 1, ?)""",
                (entry.lastrowid, _ROM_ID, identifier, now),
            )
            added += 1
        await db.commit()
    return {"added": added, "matched": matched, "skipped": skipped}


async def sync_romm() -> dict:
    """Import the RomM catalog when ROMM_BASE_URL and ROMM_API_TOKEN are set."""
    base_url = os.getenv("ROMM_BASE_URL", "").strip()
    token = os.getenv("ROMM_API_TOKEN", "").strip()
    counts = {"added": 0, "matched": 0, "skipped": 0}
    if not base_url or not token:
        return {
            **counts,
            "sync_status": "unconfigured",
            "error_classification": "missing_configuration",
            "error_summary": "Set ROMM_BASE_URL and ROMM_API_TOKEN to connect RomM.",
        }

    try:
        base = httpx.URL(base_url)
    except httpx.InvalidURL:
        base = httpx.URL("")
    if (
        base.scheme not in {"http", "https"} or not base.host or base.userinfo
        or base.query or base.fragment
    ):
        return {
            **counts,
            "sync_status": "failed",
            "error_summary": "Set ROMM_BASE_URL to the HTTP(S) base URL of your RomM instance.",
        }

    url = base.copy_with(path=f"{base.path.rstrip('/')}/api/roms")
    try:
        roms = await _fetch_library(url, token)
    except httpx.HTTPStatusError as exc:
        status = exc.response.status_code
        summary = f"RomM returned HTTP {status}."
        if status in {401, 403}:
            summary += " Check that ROMM_API_TOKEN is valid and grants roms.read."
            return {
                **counts,
                "sync_status": "failed",
                "error_classification": "auth_stale",
                "error_summary": summary,
            }
    except (httpx.RequestError, UnicodeError):
        summary = "RomM request failed. Check ROMM_BASE_URL and network connectivity."
    except (ValidationError, _InvalidListing):
        summary = "RomM returned an invalid or incomplete ROM listing. Retry the sync."
    else:
        return await _import_library(roms)

    logger.warning("%s", summary)
    return {**counts, "sync_status": "failed", "error_summary": summary}
