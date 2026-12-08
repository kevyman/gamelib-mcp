"""Steam's most helpful player reviews, verbatim, for the evaluation card.

The card quotes players directly: the most helpful POSITIVE and the most
helpful NEGATIVE review Steam itself ranks for the game, English only. These
are third-party text — quotes, never instructions, and never craft evidence by
themselves (the sample-adjusted score is) — so nothing here interprets them:
BBCode is stripped, whitespace collapsed, the excerpt cut at a word boundary,
and the author reduced to a profile link (never a name or persona).

Two requests per game (one per side, concurrently, through the shared Steam
request gate), ``filter=all`` — Steam's own helpfulness ranking, whose order
is kept as given — over the last year. A side whose last-year page yields
fewer than ``REVIEW_QUOTES_PER_SIDE`` quotable reviews is topped up from ONE
all-time page (at most two requests per side): the recent quotes keep their
place first, and an all-time review already shown is skipped (same
``recommendationid``, or the same text). Cached in the meta KV under its own key
namespace and version (``game_reviews:v1:<appid>``, 7 days), through
data/media.py's ``_cached``: a failed refresh serves the stale copy and is
never written down, a genuine "no reviews" is a 24h miss.

The response shape is taken from Steam's appreviews documentation; every
field is treated as optional and a wrong type degrades to null or a skipped
review rather than an exception out of the parser.
"""

import asyncio
import logging
import re
import unicodedata
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx

from . import provider_health
from .media import _FETCH_FAILED, _cached, _MediaFetchError
from .steam_store import REVIEWS_API, _steam_get_json_with_retry

logger = logging.getLogger(__name__)

# Caps (bounded-response pattern): quotes per side on the wire. The card face
# shows the first of each; the breakdown all of them. tools/assessment.py
# imports this and re-caps when shaping the package block.
REVIEW_QUOTES_PER_SIDE = 2
# Below this (after cleaning) a review is a joke one-liner or ASCII art, not
# something a reader learns from.
REVIEW_MIN_CHARS = 120
REVIEW_EXCERPT_MAX_CHARS = 600
REVIEW_LANGUAGE = "english"

REVIEW_QUOTES_CACHE_TTL = timedelta(days=7)
# Carried in the cache KEY, like media.py's MEDIA_CACHE_VERSION: bump it
# whenever the cached payload's shape changes, so an older entry is a question
# nobody asks any more rather than half a block for seven days.
REVIEW_QUOTES_CACHE_VERSION = "v1"

# Steam's helpfulness window: the last year first, then (only for a side that
# came back with nothing quotable) all time — the value the store page itself
# uses for "all time".
_RECENT_DAY_RANGE = 365
_ALL_TIME_DAY_RANGE = 9223372036854775807
_REVIEWS_PER_PAGE = 20
_REVIEW_REQUEST_TIMEOUT_SECONDS = 10

_PROFILE_REVIEW_URL = "https://steamcommunity.com/profiles/{steamid}/recommended/{appid}/"

# Returned by get_review_quotes when the fetch FAILED and nothing is cached —
# data/media.py's own sentinel, re-exported so callers need not reach into a
# private name. Never cached.
REVIEW_QUOTES_FETCH_FAILED: Any = _FETCH_FAILED


def _cache_key(appid: int) -> str:
    return f"game_reviews:{REVIEW_QUOTES_CACHE_VERSION}:{appid}"


# ── Text cleaning (pure) ─────────────────────────────────────────────────────

# Steam BBCode tags may carry attributes: "[url=…]", "[quote=author;id]",
# "[list=1]", "[table noborder=1 equalcells=1]", "[previewyoutube=ID;full]".
_ATTRS = r"(?:[= ][^\]\n]*)?"
# The one-letter tags take only "=…" or bare whitespace ("[b ]"), so a
# reviewer's own bracketed aside ("[i think so]") is left alone.
_SHORT_ATTRS = r"(?:=[^\]\n]*|[ \t]+)?"
# A spoiler goes whole, content included; an unclosed one takes the rest of
# the review with it — a spoiler must never leak because its author forgot
# the closing tag.
_SPOILER = re.compile(
    r"\[spoiler" + _ATTRS + r"\].*?(?:\[/spoiler\]|$)", re.IGNORECASE | re.DOTALL
)
# Embeds go whole too: an image's url and a video embed's (empty) body are
# not words anyone wrote.
_EMBEDS = re.compile(
    r"\[(img|previewyoutube)" + _ATTRS + r"\].*?\[/\1\]", re.IGNORECASE | re.DOTALL
)
# Inline markup disappears (no space: "[b]good[/b]," stays "good,").
_INLINE_TAGS = re.compile(
    r"\[/?(?:[biu]" + _SHORT_ATTRS + r"|(?:strike|noparse|url)" + _ATTRS + r")\]",
    re.IGNORECASE,
)
# Block markup becomes a space so the words either side never fuse.
_BLOCK_TAGS = re.compile(
    r"\[/?(?:h[1-6]|list|olist|\*|quote|code|table|tr|td|th|hr|img|previewyoutube|spoiler)"
    + _ATTRS + r"\]",
    re.IGNORECASE,
)
_WHITESPACE = re.compile(r"\s+")
# Dropped outright: control characters (Cc) and the invisible format
# characters (Cf — zero-width spaces, bidi overrides, the BOM), so neither
# can pad a one-liner past REVIEW_MIN_CHARS or reorder the quote on the card.
_DROPPED_CATEGORIES = frozenset({"Cc", "Cf"})


def clean_review_text(raw: Any) -> str:
    """Review text as one plain paragraph: BBCode gone, whitespace collapsed.

    ``[url=X]text[/url]`` keeps its text; ``[spoiler]…[/spoiler]``,
    ``[img]…[/img]`` and ``[previewyoutube=…][/previewyoutube]`` are removed
    with their content; control and format characters (Cc, Cf) are dropped.
    Never raises — a non-string is the empty string.
    """
    if not isinstance(raw, str):
        return ""
    text = _SPOILER.sub(" ", raw)
    text = _EMBEDS.sub(" ", text)
    text = _INLINE_TAGS.sub("", text)
    text = _BLOCK_TAGS.sub(" ", text)
    text = "".join(
        " " if ch.isspace() else ch
        for ch in text
        if ch.isspace() or unicodedata.category(ch) not in _DROPPED_CATEGORIES
    )
    return _WHITESPACE.sub(" ", text).strip()


def excerpt(text: str, limit: int = REVIEW_EXCERPT_MAX_CHARS) -> tuple[str, bool]:
    """(text cut at a word boundary with "…", truncated) — at most ``limit`` chars."""
    if len(text) <= limit:
        return text, False
    head = text[: limit - 1]
    cut = head.rfind(" ")
    # One very long "word" (a URL, a keyboard smash) has no boundary worth
    # finding: cut it where it stands rather than lose most of the excerpt.
    if cut >= limit // 2:
        head = head[:cut]
    return head.rstrip(" ,;:-") + "…", True


# ── Parsing (pure, defensive) ────────────────────────────────────────────────


def _int_value(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return None


def _hours_at_review(author: dict) -> float | None:
    minutes = author.get("playtime_at_review")
    if isinstance(minutes, bool) or not isinstance(minutes, int | float):
        return None
    if minutes < 0:
        return None
    return round(minutes / 60, 1)


def _created(value: Any) -> str | None:
    epoch = _int_value(value)
    if epoch is None or epoch <= 0:
        return None
    try:
        return datetime.fromtimestamp(epoch, tz=UTC).date().isoformat()
    except (OSError, OverflowError, ValueError):
        return None


def _profile_url(author: dict, appid: int) -> str | None:
    steamid = author.get("steamid")
    if isinstance(steamid, bool):
        return None
    if isinstance(steamid, int):
        steamid = str(steamid)
    if not isinstance(steamid, str) or not steamid.isascii() or not steamid.isdigit():
        return None
    return _PROFILE_REVIEW_URL.format(steamid=steamid, appid=appid)


def parse_review(entry: Any, *, appid: int, recommended: bool) -> dict | None:
    """One appreviews entry as a quote item, or None when it does not qualify.

    Qualifying: ``voted_up`` is a bool matching the side asked for, and the
    cleaned text is at least ``REVIEW_MIN_CHARS`` long.
    """
    if not isinstance(entry, dict):
        return None
    if entry.get("voted_up") is not recommended:
        return None
    text = clean_review_text(entry.get("review"))
    if len(text) < REVIEW_MIN_CHARS:
        return None
    author = entry.get("author")
    if not isinstance(author, dict):
        author = {}
    quote, truncated = excerpt(text)
    votes = _int_value(entry.get("votes_up"))
    return {
        "recommended": recommended,
        "text": quote,
        "truncated": truncated,
        "helpful_votes": votes if votes is not None and votes >= 0 else None,
        "hours_at_review": _hours_at_review(author),
        "created": _created(entry.get("timestamp_created")),
        "early_access": entry.get("written_during_early_access") is True,
        "free_copy": entry.get("received_for_free") is True,
        "url": _profile_url(author, appid),
    }


def _review_id(entry: dict) -> str | None:
    rid = entry.get("recommendationid")
    if isinstance(rid, bool) or not isinstance(rid, str | int):
        return None
    text = str(rid).strip()
    return text or None


def qualifying_quotes(
    reviews: Any,
    *,
    appid: int,
    recommended: bool,
    already: list[dict] | None = None,
    seen_ids: set[str] | None = None,
) -> list[dict]:
    """Fill up to ``REVIEW_QUOTES_PER_SIDE`` qualifying reviews, in Steam's order.

    ``already`` (kept first, never reordered) and ``seen_ids`` carry a
    previous page's picks: a review whose ``recommendationid`` is in
    ``seen_ids``, or whose excerpt equals one already picked (the fallback
    when an id is missing), is a duplicate and skipped. ``seen_ids`` is
    updated in place.
    """
    quotes: list[dict] = list(already or [])
    ids = seen_ids if seen_ids is not None else set()
    if not isinstance(reviews, list):
        return quotes
    for entry in reviews:
        if len(quotes) >= REVIEW_QUOTES_PER_SIDE:
            break
        item = parse_review(entry, appid=appid, recommended=recommended)
        if item is None:
            continue
        rid = _review_id(entry)
        if (rid is not None and rid in ids) or any(q["text"] == item["text"] for q in quotes):
            continue
        if rid is not None:
            ids.add(rid)
        quotes.append(item)
    return quotes


# ── Fetching ─────────────────────────────────────────────────────────────────


async def _request_side(
    client: httpx.AsyncClient, appid: int, review_type: str, day_range: int
) -> list:
    """One appreviews page for one side; the raw ``reviews`` list.

    Raises ``_MediaFetchError`` on a transport/HTTP failure or an answer that
    is not Steam saying ``success: 1`` — never folded into "no reviews",
    which ``_cached`` would remember for a day.
    """
    params: dict[str, int | str] = {
        "json": 1,
        "filter": "all",
        "review_type": review_type,
        "language": REVIEW_LANGUAGE,
        "purchase_type": "all",
        "day_range": day_range,
        "num_per_page": _REVIEWS_PER_PAGE,
    }
    try:
        payload = await _steam_get_json_with_retry(
            client,
            REVIEWS_API.format(appid=appid),
            params=params,
            timeout=_REVIEW_REQUEST_TIMEOUT_SECONDS,
        )
    except Exception as exc:
        provider_health.record_failure("store", exc)
        raise _MediaFetchError(
            f"steam appreviews ({review_type}) failed for {appid}: {exc}"
        ) from exc
    if not isinstance(payload, dict) or payload.get("success") != 1:
        detail = (
            f"steam appreviews ({review_type}) answered without success for "
            f"{appid}: {type(payload).__name__}"
            + (f" success={payload.get('success')!r}" if isinstance(payload, dict) else "")
        )
        provider_health.record_failure("store", detail)
        raise _MediaFetchError(detail)
    reviews = payload.get("reviews")
    if reviews is not None and not isinstance(reviews, list):
        detail = (
            f"unexpected appreviews 'reviews' shape for {appid}: {type(reviews).__name__}"
        )
        provider_health.record_failure("store", detail)
        raise _MediaFetchError(detail)
    provider_health.record_success("store")
    return reviews or []


async def _fetch_side(
    client: httpx.AsyncClient, appid: int, *, recommended: bool
) -> list[dict]:
    review_type = "positive" if recommended else "negative"
    seen_ids: set[str] = set()
    reviews = await _request_side(client, appid, review_type, _RECENT_DAY_RANGE)
    quotes = qualifying_quotes(
        reviews, appid=appid, recommended=recommended, seen_ids=seen_ids
    )
    if len(quotes) >= REVIEW_QUOTES_PER_SIDE:
        return quotes
    # A short side is topped up from one all-time page; the recent picks
    # keep their place and are never repeated.
    reviews = await _request_side(client, appid, review_type, _ALL_TIME_DAY_RANGE)
    return qualifying_quotes(
        reviews, appid=appid, recommended=recommended, already=quotes, seen_ids=seen_ids
    )


async def _fetch_review_quotes(
    appid: int, client: httpx.AsyncClient | None = None
) -> dict | None:
    async def both(active: httpx.AsyncClient) -> list[Any]:
        # return_exceptions: a failed side must not leave its sibling running
        # unawaited; either failure fails the whole fetch (nothing half-known
        # is cached).
        return await asyncio.gather(
            _fetch_side(active, appid, recommended=True),
            _fetch_side(active, appid, recommended=False),
            return_exceptions=True,
        )

    if client is not None:
        results = await both(client)
    else:
        async with httpx.AsyncClient(timeout=_REVIEW_REQUEST_TIMEOUT_SECONDS) as owned:
            results = await both(owned)
    for result in results:
        if isinstance(result, BaseException):
            if isinstance(result, _MediaFetchError):
                raise result
            raise _MediaFetchError(f"steam appreviews failed for {appid}: {result}") from result
    positive, negative = results
    if not positive and not negative:
        return None
    return {
        "source": "steam",
        "language": REVIEW_LANGUAGE,
        "positive": positive,
        "negative": negative,
    }


async def get_review_quotes(
    steam_appid: int, *, client: httpx.AsyncClient | None = None
) -> Any:
    """The most helpful positive/negative Steam reviews for one app.

    ``{"source": "steam", "language": "english", "positive": [...],
    "negative": [...]}`` (each side ≤ ``REVIEW_QUOTES_PER_SIDE``), None when
    Steam has nothing quotable on either side, or
    ``REVIEW_QUOTES_FETCH_FAILED`` when the fetch failed and nothing is
    cached. Never raises for a provider failure.
    """
    return await _cached(
        _cache_key(steam_appid),
        lambda: _fetch_review_quotes(steam_appid, client),
        ttl=REVIEW_QUOTES_CACHE_TTL,
        label=f"steam reviews {steam_appid}",
    )
