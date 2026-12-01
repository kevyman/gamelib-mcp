"""Read-only comparison of a user-supplied PC game bundle."""

import asyncio
import math
import os
import re
from dataclasses import asdict
from decimal import Decimal
from typing import Annotated, Literal

import httpx
from fastmcp.exceptions import ToolError
from pydantic import BaseModel, Field

from ..data.db import get_db
from ..data.itad import fetch_bundle_prices, is_itad_configured
from ..data.title_normalization import normalize_search_text

_MAX_GAMES = 20
_PC_STORES = frozenset({"steam", "gog", "epic", "ea", "ubisoft", "itchio"})


class BundleGame(BaseModel):
    title: Annotated[str, Field(min_length=1, max_length=200)]
    activation: Literal["steam", "gog", "epic", "ea", "ubisoft"] | None = None
    wanted: bool = True


def _title_key(title: str) -> str:
    return " ".join(title.casefold().split())


async def _library_matches(titles: list[str]) -> dict[str, dict[int, set[str]]]:
    matches: dict[str, dict[int, set[str]]] = {title: {} for title in titles}
    # Exact title matching preserves edition suffixes and never turns a fuzzy
    # hit, a wishlist entry, or a similarly named ROM into store ownership.
    normalized = sorted({normalize_search_text(title) for title in titles})
    placeholders = ", ".join("?" for _ in normalized)
    async with get_db() as db:
        rows = await db.execute_fetchall(
            f"""SELECT g.id, g.name, gp.platform
               FROM games g JOIN game_platforms gp ON gp.game_id = g.id
               WHERE gp.owned = 1 AND g.name_normalized IN ({placeholders})""",
            tuple(normalized),
        )
    for row in rows:
        key = _title_key(row["name"])
        if key in matches:
            matches[key].setdefault(row["id"], set()).add(row["platform"])
    return matches


async def check_bundle(
    games: list[BundleGame],
    bundle_price: float,
    currency: str,
    country: str | None,
) -> dict:
    country = (country or os.getenv("ITAD_COUNTRY") or "US").strip().upper()
    currency = currency.strip().upper()
    if not re.fullmatch(r"[A-Z]{2}", country) or not re.fullmatch(
        r"[A-Z]{3}", currency
    ):
        raise ToolError(
            "Supply a two-letter country and a three-letter currency, such as FR and EUR."
        )
    if not math.isfinite(bundle_price) or not 0 <= bundle_price <= 1_000_000:
        raise ToolError("Supply a finite bundle price between 0 and 1,000,000.")
    if not 1 <= len(games) <= _MAX_GAMES:
        raise ToolError(
            "Supply 1 to 20 games from the bundle tier or selection you want to compare."
        )
    keys = [_title_key(game.title) for game in games]
    if "" in keys or len(set(keys)) != len(keys):
        raise ToolError(
            "Use a nonempty, distinct title for each game, including its edition if known."
        )

    matches = await _library_matches(keys)
    items: list[dict] = []
    lookups = {}
    pending = set()
    uncertain = False
    for key, game in zip(keys, games, strict=True):
        candidates = matches[key].values()
        platforms = set().union(*candidates)
        storefronts = platforms & _PC_STORES
        storefront_matches = sum(bool(group & _PC_STORES) for group in candidates)
        has_requested_copy = (
            game.activation in storefronts if game.activation else bool(storefronts)
        )
        if storefront_matches > 1:
            ownership = "ambiguous"
            uncertain |= game.wanted
        elif has_requested_copy:
            ownership = "owned"
        elif storefronts:
            ownership = "owned_on_other_store"
        else:
            ownership = "not_verified"
        if game.wanted and ownership in {"not_verified", "owned_on_other_store"}:
            pending.add(key)
        lookups[key] = (game.title.strip(), game.activation)
        items.append(
            {
                "title": game.title.strip(),
                "activation": game.activation,
                "wanted": game.wanted,
                "ownership": ownership,
                "pc_storefronts": sorted(storefronts),
                "playstation_played": "ps5" in platforms,
                "romm_available": "romm" in platforms,
            }
        )

    prices = {}
    if not is_itad_configured():
        pricing = "unconfigured"
    else:
        try:
            async with asyncio.timeout(35):
                prices = await fetch_bundle_prices(lookups, country, currency)
        except (httpx.HTTPError, TimeoutError, ValueError):
            # httpx errors can include the request URL or headers. Return an
            # actionable state without repeating the exception or credential.
            pricing = "unavailable"
        else:
            pricing = "checked"

    standalone = Decimal(0)
    missing_prices = 0
    for key, item in zip(keys, items, strict=True):
        status, price = prices.get(key, (pricing, None))
        item["price_status"] = status
        if price is not None:
            item["standalone_offer"] = asdict(price)
        if key in pending:
            if price is None:
                missing_prices += 1
            else:
                standalone += Decimal(str(price.price))
    complete = not uncertain and not missing_prices
    return {
        "items": items,
        "total": len(items),
        "truncated": False,
        "country": country,
        "currency": currency,
        "bundle_price": bundle_price,
        "pricing": pricing,
        "wanted_titles_to_price": len(pending),
        "unpriced_wanted_titles": missing_prices,
        "ambiguous_wanted_ownership": uncertain,
        "standalone_total": float(standalone) if complete else None,
        "bundle_savings": float(standalone - Decimal(str(bundle_price)))
        if complete
        else None,
    }
