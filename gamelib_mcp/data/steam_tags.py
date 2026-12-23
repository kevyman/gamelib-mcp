"""Steam's community tags for one appid, straight from the store API.

SteamSpy enrichment (``steamspy.py``) hangs its cache off a Steam platform
row, so a game that was only ever evaluated — no ``game_platforms`` row — never
got tags from it, and SteamSpy knows no tags at all for most recent releases.
This path needs only the appid: ``IStoreBrowseService/GetItems`` returns the
vote-weighted tag ids, ``IStoreService/GetTagList`` their names (one list for
all games, cached in the meta KV for 30 days). Both are keyless, and both live
on api.steampowered.com, outside the store quota steam_store's gate protects.
"""

import asyncio
import json
import logging
from datetime import timedelta
from typing import Any, cast

import httpx

from . import provider_health
from .db import get_db, get_manual_overrides
from .media import _FETCH_FAILED, _cached, _MediaFetchError
from .steam_store import raise_for_eresult
from .steamspy import TOP_N, _merge_tags

logger = logging.getLogger(__name__)

STORE_ITEMS_API = "https://api.steampowered.com/IStoreBrowseService/GetItems/v1/"
TAG_LIST_API = "https://api.steampowered.com/IStoreService/GetTagList/v1/"

_TAG_NAMES_CACHE_KEY = "steam_tag_names:v1"
_TAG_NAMES_CACHE_TTL = timedelta(days=30)
_REQUEST_TIMEOUT_SECONDS = 6


async def _get_response(client: httpx.AsyncClient, url: str, params: dict[str, str]) -> dict:
    resp = await client.get(url, params=params, timeout=_REQUEST_TIMEOUT_SECONDS)
    resp.raise_for_status()
    raise_for_eresult(resp)
    response = resp.json()["response"]
    if not isinstance(response, dict):
        raise ValueError(f"unexpected 'response' shape: {type(response).__name__}")
    return response


async def _tag_names(client: httpx.AsyncClient) -> dict[str, str]:
    """``{tagid: name}``, tagid as a string (it round-trips through JSON)."""

    async def fetch() -> dict[str, str]:
        try:
            response = await _get_response(client, TAG_LIST_API, {"language": "english"})
            names = {str(t["tagid"]): t["name"] for t in response["tags"]}
        except Exception as exc:
            raise _MediaFetchError(f"steam tag list failed: {exc!r}") from exc
        if not names:
            raise _MediaFetchError("steam tag list came back empty")
        return names

    names: Any = await _cached(
        _TAG_NAMES_CACHE_KEY, fetch, ttl=_TAG_NAMES_CACHE_TTL, label="steam tag names"
    )
    if names is _FETCH_FAILED:
        raise _MediaFetchError("steam tag names unavailable")
    return names


async def fetch_steam_tags(appid: int, client: httpx.AsyncClient | None = None) -> list[str] | None:
    """The app's top tags by vote weight; [] when it has none, None on failure."""
    if client is None:
        async with httpx.AsyncClient(timeout=_REQUEST_TIMEOUT_SECONDS) as owned_client:
            return await fetch_steam_tags(appid, owned_client)

    query = {
        "ids": [{"appid": appid}],
        "context": {"language": "english", "country_code": "US"},
        "data_request": {"include_tag_count": TOP_N},
    }
    try:
        # Together, not in turn: a cold name list must reach its cache even
        # when the caller's budget runs out on a slow connection.
        # return_exceptions: a failed half must not leave the other running
        # unawaited.
        results = await asyncio.gather(
            _get_response(client, STORE_ITEMS_API, {"input_json": json.dumps(query)}),
            _tag_names(client),
            return_exceptions=True,
        )
        for result in results:
            if isinstance(result, BaseException):
                raise result
        response, names = cast("tuple[dict, dict[str, str]]", tuple(results))
        items = response.get("store_items") or []
        weighted = (items[0].get("tags") or []) if items else []
        if not weighted:
            provider_health.record_success("store")
            return []
        ranked = sorted(weighted, key=lambda t: -t.get("weight", 0))
        tags = [names[str(t["tagid"])] for t in ranked if str(t["tagid"]) in names]
    except Exception as exc:
        provider_health.record_failure("store", exc)
        logger.warning("Steam tag fetch failed for appid %s: %r", appid, exc)
        return None
    provider_health.record_success("store")
    return tags[:TOP_N]


async def seed_steam_tags(game_id: int, appid: int) -> list[str] | None:
    """Merge the app's Steam tags into ``games.tags``; the stored list, or None.

    None means nothing was written: the fetch failed, Steam has no tags, or the
    column is a manual override. Steam's vote-ranked tags go first, as in the
    SteamSpy merge, so prominence stays meaningful.
    """
    steam_tags = await fetch_steam_tags(appid)
    if not steam_tags:
        return None
    async with get_db() as db:
        # The write lock BEFORE the reads: an update_game committing between the
        # override check and the write below would otherwise be overwritten.
        await db.execute("BEGIN IMMEDIATE")
        if "tags" in await get_manual_overrides(db, game_id):
            return None
        row = await db.execute_fetchone("SELECT tags FROM games WHERE id = ?", (game_id,))
        if row is None:
            return None
        merged = _merge_tags(steam_tags, json.loads(row["tags"]) if row["tags"] else [])
        await db.execute(
            "UPDATE games SET tags = ? WHERE id = ?", (json.dumps(merged), game_id)
        )
        await db.commit()
    return merged
