"""Render the evaluation-card MCP App with sample payloads for visual review.

Injects one of the sample ``record_assessment`` responses below as
``window.__PREVIEW_DATA__`` into the widget HTML from gamelib_mcp.apps_eval
and writes a standalone page that renders without any MCP host — open it in a
browser to judge layout and style.

Unlike scripts/preview_game_cards.py this runs no tool code: the evaluation
package is assembled from live media fetches and model-authored presentation
fields, so hand-written samples (which follow the package contract exactly)
are what makes every branch — mp4 hero, YouTube hero, media-less card, the
compact note cards — reachable offline.

Usage:
    python scripts/preview_eval_card.py            # sample 0
    python scripts/preview_eval_card.py 1 -o eval.html
    python scripts/preview_eval_card.py --list
    python scripts/preview_eval_card.py 0 --theme dark [--touch]   # Claude's tokens
    python scripts/preview_eval_card.py 0 --fullscreen             # card + breakdown
    python scripts/preview_eval_card.py 0 --expanded               # disclosure open

--theme simulates a host: the page gets window.__PREVIEW_HOST_CONTEXT__ with
Claude's style variables (scripts/preview_host_context.py), as a real
ui/initialize would deliver them. Without it the widget's own fallbacks and
prefers-color-scheme decide.

--fullscreen simulates a host that has the card in fullscreen (displayMode
"fullscreen" plus availableDisplayModes); it implies a host, so without
--theme it uses the light one. --expanded clicks "Full breakdown" once the
page has loaded — the in-place disclosure when there is no host, the host's
refused fullscreen request falling back to it with --theme.
"""

import argparse
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from preview_host_context import host_context, inject

from gamelib_mcp.apps_eval import EVAL_CARD_HTML

_STEAM_SHOTS = "https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/1145350"

# 0 — the common case: Steam candidate, mp4 trailer, a full eight screenshots
# (so the carousel has something to page through), every section populated,
# buy_now.
SAMPLE_FULL_STEAM: dict[str, Any] = {
    "recorded": True,
    "game_id": 4821,
    "name": "Hades II",
    "assessment_id": 212,
    "assessed_at": "2026-10-03T09:12:00Z",
    "verdict": "buy_now",
    "package": {
        "game": {
            "game_id": 4821,
            "name": "Hades II",
            "release_year": 2025,
            "cover_url": "https://images.igdb.com/igdb/image/upload/t_cover_big/co7fzt.jpg",
            "steam_appid": 1145350,
        },
        "verdict": "buy_now",
        "summary": "The rare sequel that is denser than the original without losing its pace.",
        "presentation": {
            "elevator_pitch": (
                "Supergiant took the tightest action roguelike ever made, doubled the "
                "systems, and kept every run readable — this is the one you clear a "
                "weekend for."
            ),
            "craft_note": (
                "Critics agree (OC 91 across 84 reviews); the only recurring knock is "
                "that the second act repeats its arenas."
            ),
            "for_you_if": [
                "You put 132h into Hades and rated it 9/10",
                "Run-based games are the only thing you finish on a weeknight",
                "You rate hand-drawn art direction above technical fidelity",
            ],
            "not_for_you_if": [
                "You bounced off Dead Cells twice at under 3h",
                "You want a story you can finish in one sitting",
            ],
            # No "studio" chip: the story below already says this is the
            # studio's first sequel, with a citation, and the skill forbids
            # a why_care line that repeats a sourced story sentence.
            "why_care": [
                {
                    "kind": "people",
                    "text": "Darren Korb and Ashley Barrett are back on the "
                            "soundtrack, credited on every Supergiant game",
                },
                {
                    "kind": "anticipation",
                    "text": "Two years in early access before the 1.0 this "
                            "verdict is about",
                },
            ],
            # THE STORY, verbatim from the verified probe (every sentence
            # checked against the fetched page it cites). The second sentence
            # is 221 chars, which is why the sentence cap is 240, not 220.
            "story": {
                "sentences": [
                    {
                        "text": "Hades II is the first sequel Supergiant Games has ever "
                                "made, from the studio's San Francisco team behind Hades.",
                        "sources": [1, 2],
                    },
                    {
                        "text": "Writer/creative director Greg Kasavin and composer Darren "
                                "Korb, who also voiced Zagreus in the first game, have been "
                                "at Supergiant since Bastion, and Kasavin says all seven "
                                "people from the Bastion days are still together.",
                        "sources": [2],
                    },
                    {
                        "text": "It follows Melinoe, the sister of Hades' Zagreus, as its "
                                "new protagonist.",
                        "sources": [1],
                    },
                    {
                        "text": "Supergiant was formed in 2009 by Amir Rao and Gavin Simon, "
                                "both previously at EA Los Angeles on the Command & Conquer "
                                "series.",
                        "sources": [3],
                    },
                ],
                "sources": [
                    {
                        "url": "https://gameinformer.com/cover-reveal/2024/05/06/"
                               "cover-reveal-the-making-of-hades-ii",
                        "kind": "press",
                    },
                    {
                        "url": "https://www.rpgsite.net/interview/20348-supergiant-games-"
                               "interview-2026-greg-kasavin-darren-korb-hades-2-ending-"
                               "music-future-coffee",
                        "kind": "press",
                    },
                    {
                        "url": "https://en.wikipedia.org/wiki/Supergiant_Games",
                        "kind": "wiki",
                    },
                ],
            },
        },
        "comparisons": [
            {
                "name": "Hades",
                "relation": "ancestor",
                "note": "Same core loop, half the systems.",
                "game_id": 512,
                "owned": True,
                "my_rating": 9,
                "playtime_hours": 132.4,
            },
            {
                "name": "Rogue Legacy 2",
                "relation": "similar",
                "note": "Lighter, more forgiving meta-progression.",
                "game_id": 990,
                "owned": True,
                "my_rating": 7,
                "playtime_hours": 14.0,
            },
        ],
        "craft": {
            "adjusted": 0.93,
            "positive_pct": 96,
            "review_count": 114203,
            "trajectory": "improving",
            "opencritic_score": 91,
            "metacritic_score": 92,
        },
        "fit_call": "strong fit",
        "flags": ["Early Access history — 1.0 shipped 2025-09"],
        "anchors": [
            {
                "game_id": 512,
                "name": "Hades",
                "rating": 9,
                "playtime_hours": 132.4,
                "completion_status": "completed",
                "cover_url": "https://images.igdb.com/igdb/image/upload/t_cover_big/co39vc.jpg",
            },
            {
                "game_id": 771,
                "name": "Slay the Spire",
                "rating": 10,
                "playtime_hours": 244.0,
                "completion_status": "evergreen",
                "cover_url": None,
            },
            {
                "game_id": 812,
                "name": "Dead Cells",
                "rating": 6,
                "playtime_hours": 2.8,
                "completion_status": "abandoned",
                "cover_url": None,
            },
        ],
        "ownership": {
            "owned": False,
            "wishlisted": True,
            "platforms": [],
            "completion_status": None,
            "my_rating": None,
            "playtime_hours": None,
            "price_paid": None,
            "price_currency": None,
            "purchase_source": None,
            "bundle_name": None,
        },
        "time": {
            "hltb_main_hours": 26.0,
            "hltb_extra_hours": 41.5,
            "recent_weekly_minutes": 245,
        },
        "price": {"seen": 29.99, "currency": "EUR", "platform": "steam", "target": 19.99},
        "media": {
            "source": "steam",
            "trailer": {
                "kind": "mp4",
                "url": "https://cdn.cloudflare.steamstatic.com/steam/apps/257061003/movie480.mp4",
                "hq_url": (
                    "https://cdn.cloudflare.steamstatic.com/steam/apps/257061003/movie_max.mp4"
                ),
                "poster": (
                    "https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/"
                    "1145350/movie_thumbnail.jpg"
                ),
                "name": "Hades II — 1.0 Launch Trailer",
            },
            "screenshots": [
                {
                    "thumb": f"{_STEAM_SHOTS}/ss_{i}_600x338.jpg",
                    "full": f"{_STEAM_SHOTS}/ss_{i}.jpg",
                }
                for i in range(1, 9)
            ],
            # Still set, and still deliberately unrendered: the extra images
            # are not in the payload, so the widget advertises nothing.
            "screenshot_count": 14,
            "screenshots_truncated": True,
            "short_description": (
                "Battle beyond the Underworld using dark sorcery to take on the Titan of Time."
            ),
        },
        # Exactly as tools/game_media.py's similar_in_library serves the row:
        # every item is owned (the pool IS the library), ranked by tag cosine,
        # each carrying the shared tags that put it there.
        "similar": {
            "items": [
                {
                    "game_id": 4101,
                    "igdb_id": 113112,
                    "name": "Hades",
                    "release_year": 2020,
                    "cover_url": (
                        "https://images.igdb.com/igdb/image/upload/t_cover_big/co39vc.jpg"
                    ),
                    "owned": True,
                    "unplayed": False,
                    "my_rating": 9,
                    "playtime_hours": 132.4,
                    "similarity": 0.71,
                    "shared_tags": ["roguelike", "action roguelike", "hack and slash"],
                },
                {
                    "game_id": 4102,
                    "igdb_id": 25311,
                    "name": "Dead Cells",
                    "release_year": 2018,
                    "cover_url": None,
                    "owned": True,
                    "unplayed": False,
                    "my_rating": 6,
                    "playtime_hours": 2.8,
                    "similarity": 0.64,
                    "shared_tags": ["roguelike", "action roguelike", "pixel graphics"],
                },
                {
                    "game_id": 4103,
                    "igdb_id": 9630,
                    "name": "Slay the Spire",
                    "release_year": 2019,
                    "cover_url": None,
                    "owned": True,
                    "unplayed": False,
                    "my_rating": 10,
                    "playtime_hours": 244.0,
                    "similarity": 0.6,
                    "shared_tags": ["roguelike", "deckbuilding", "replay value"],
                },
                # An owned-but-never-launched neighbour, so the "N unplayed"
                # half of the footer note is visible in the preview.
                {
                    "game_id": 4104,
                    "igdb_id": 26192,
                    "name": "Wizard of Legend",
                    "release_year": 2018,
                    "cover_url": None,
                    "owned": True,
                    "unplayed": True,
                    "my_rating": None,
                    "playtime_hours": 0.0,
                    "similarity": 0.58,
                    "shared_tags": ["roguelike", "hack and slash", "co-op"],
                },
                {
                    "game_id": 4105,
                    "igdb_id": 119171,
                    "name": "Returnal",
                    "release_year": 2021,
                    "cover_url": None,
                    "owned": True,
                    "unplayed": False,
                    "my_rating": None,
                    "playtime_hours": 11.5,
                    "similarity": 0.41,
                    "shared_tags": ["roguelike", "bullet hell", "third person"],
                },
            ],
            "count": 12,
            "truncated": True,
        },
        # The "From the studio" strip with releases before this game only.
        # The mini rule is visible in one row: his rating beats the critic
        # score, an owned-but-unrated game shows its hours or "unplayed".
        "pedigree": {
            "developer": {
                "name": "Supergiant Games",
                "igdb_company_id": 1152,
                "founded_year": 2009,
                "country": 840,
            },
            "developer_names": ["Supergiant Games"],
            "publisher_name": "Supergiant Games",
            "timeline": {
                "before": [
                    {
                        "igdb_id": 113112,
                        "name": "Hades",
                        "release_year": 2020,
                        "critic_score": 93,
                        "cover_url": (
                            "https://images.igdb.com/igdb/image/upload/t_cover_big/co39vc.jpg"
                        ),
                        "owned": True,
                        "my_rating": 9,
                        "playtime_hours": 132.4,
                    },
                    {
                        "igdb_id": 19560,
                        "name": "Pyre",
                        "release_year": 2017,
                        "critic_score": 84,
                        "cover_url": None,
                        "owned": True,
                        "my_rating": None,
                        "playtime_hours": 0.0,
                    },
                    {
                        "igdb_id": 3277,
                        "name": "Transistor",
                        "release_year": 2014,
                        "critic_score": 83,
                        "cover_url": None,
                        "owned": True,
                        "my_rating": 8,
                        "playtime_hours": 11.2,
                    },
                    {
                        "igdb_id": 1465,
                        "name": "Bastion",
                        "release_year": 2011,
                        "critic_score": 86,
                        "cover_url": None,
                        "owned": False,
                        "my_rating": None,
                        "playtime_hours": None,
                    },
                ],
                "after": [],
                "before_count": 4,
                "after_count": 0,
                "after_gap": False,
            },
            "catalog_size": 5,
            "catalog_truncated": False,
            "big_catalog": False,
            "hypes": 41,
        },
        # Invented sample quotes (data/steam_review_quotes.py's item shape):
        # two per side, one written during early access, one with no link.
        "player_reviews": {
            "source": "steam",
            "language": "english",
            "positive": [
                {
                    "recommended": True,
                    "text": (
                        "I came in expecting more Hades and got a game that asks more of "
                        "you on every run. The new weapons each change how you move, the "
                        "boons stack in ways the first game never allowed, and the night "
                        "cycle structure makes every return to the Crossroads feel like "
                        "progress even when the run goes badly. The music is somehow "
                        "better. Easily the best thing I have played this year, and I am "
                        "eighty hours in with no sign of stopping."
                    ),
                    "truncated": False,
                    "helpful_votes": 4812,
                    "hours_at_review": 81.4,
                    "created": "2025-09-27",
                    "early_access": False,
                    "free_copy": False,
                    "url": (
                        "https://steamcommunity.com/profiles/76561198000000001/"
                        "recommended/1145350/"
                    ),
                },
                {
                    "recommended": True,
                    "text": (
                        "Even in early access this was more polished than most finished "
                        "games. The surface routes are a genuinely different game from "
                        "the underworld, and the incantation system gives the hub a reason "
                        "to exist beyond spending currency."
                    ),
                    "truncated": False,
                    "helpful_votes": 1203,
                    "hours_at_review": 46.0,
                    "created": "2024-06-02",
                    "early_access": True,
                    "free_copy": False,
                    "url": None,
                },
            ],
            "negative": [
                {
                    "recommended": False,
                    "text": (
                        "Beautiful and mechanically excellent, but the grind for upgrade "
                        "materials wore me down. After forty hours I was replaying routes "
                        "for a single resource rather than because I wanted to, and the "
                        "story beats that used to reward a run now arrive in dribs and "
                        "drabs. If you bounced off the meta-progression in the first game "
                        "this will not change your mind…"
                    ),
                    "truncated": True,
                    "helpful_votes": 912,
                    "hours_at_review": 43.2,
                    "created": "2025-10-11",
                    "early_access": False,
                    "free_copy": False,
                    "url": (
                        "https://steamcommunity.com/profiles/76561198000000002/"
                        "recommended/1145350/"
                    ),
                },
                {
                    "recommended": False,
                    "text": (
                        "Performance on my older laptop was rough in the later biomes and "
                        "the text is small on the Steam Deck. The game itself is great, "
                        "but I cannot recommend it on low-end hardware yet."
                    ),
                    "truncated": False,
                    "helpful_votes": 233,
                    "hours_at_review": 12.5,
                    "created": "2025-10-30",
                    "early_access": False,
                    "free_copy": True,
                    "url": None,
                },
            ],
        },
        "past": {
            "items": [
                {
                    "assessed_at": "2026-05-12T18:04:11Z",
                    "verdict": "wishlist_for_sale",
                    "summary": "Great, but full price at launch week.",
                    "price_seen": 39.99,
                    "price_currency": "EUR",
                },
                {
                    "assessed_at": "2025-11-02T09:41:00Z",
                    "verdict": "try_demo",
                    "summary": "Early access — wait for 1.0.",
                    "price_seen": 29.99,
                    "price_currency": "EUR",
                },
            ],
            "count": 4,
            "truncated": True,
        },
        "errors": [],
    },
}

# 1 — non-Steam candidate: IGDB media (YouTube trailer), switch2, a lineage
# with ancestors, descendants and a better-version call-out.
SAMPLE_IGDB_YOUTUBE: dict[str, Any] = {
    "recorded": True,
    "game_id": 6610,
    "name": "Metroid Prime 4: Beyond",
    "verdict": "wishlist_for_sale",
    "package": {
        "game": {
            "game_id": 6610,
            "name": "Metroid Prime 4: Beyond",
            "release_year": 2026,
            "cover_url": "https://images.igdb.com/igdb/image/upload/t_cover_big/co8v2p.jpg",
        },
        "verdict": "wishlist_for_sale",
        "summary": "Everything you liked about Prime, at a price that never drops on Nintendo.",
        "presentation": {
            "elevator_pitch": (
                "Eighteen years later the scan-and-explore loop is intact — but Nintendo "
                "prices never move, so this is a patience purchase, not a launch one."
            ),
            "for_you_if": [
                "Metroid Prime Remastered is the only Switch game you finished twice",
                "You want a single-player campaign with no live service attached",
            ],
            "not_for_you_if": [
                "You abandoned both first-person games you started last year",
            ],
            "why_care": [
                {
                    "kind": "anticipation",
                    "text": "Announced in 2017, rebooted in 2019, and finally "
                            "dated — eighteen years after Prime 3",
                },
                {
                    "kind": "moment",
                    "text": "Retro Studios' first release since the 2023 "
                            "Remastered port",
                },
            ],
        },
        "comparisons": [
            {
                "name": "Metroid Prime",
                "relation": "ancestor",
                "note": "The 2002 original this is still iterating on.",
                "game_id": 233,
                "owned": True,
                "my_rating": 9,
                "playtime_hours": 21.5,
            },
            {
                "name": "Metroid Prime Remastered",
                "relation": "better_version",
                "note": "You already own the definitive version of the original.",
                "game_id": 5120,
                "owned": True,
                "my_rating": 9,
                "playtime_hours": 12.0,
            },
            {
                "name": "Metroid Dread",
                "relation": "descendant",
                "note": "The 2D line that grew out of Prime's revival.",
                "game_id": 4402,
                "owned": False,
                "my_rating": None,
                "playtime_hours": None,
            },
            {
                "name": "Control",
                "relation": "similar",
                "note": "Same scan-the-world curiosity, different genre.",
                "game_id": 3311,
                "owned": True,
                "my_rating": 8,
                "playtime_hours": 19.0,
            },
        ],
        "craft": {
            "adjusted": 0.81,
            "positive_pct": 84,
            "review_count": 1840,
            "trajectory": "stable",
            "opencritic_score": 86,
            "metacritic_score": 84,
        },
        "fit_call": "probable fit",
        "flags": ["Switch 2 exclusive — no discount history"],
        "anchors": [
            {
                "game_id": 5120,
                "name": "Metroid Prime Remastered",
                "rating": 9,
                "playtime_hours": 12.0,
                "completion_status": "completed",
                "cover_url": None,
            },
            {
                "game_id": 3311,
                "name": "Control",
                "rating": 8,
                "playtime_hours": 19.0,
                "completion_status": None,
                "cover_url": None,
            },
        ],
        "ownership": {
            "owned": False,
            "wishlisted": True,
            "platforms": [],
            "completion_status": None,
            "my_rating": None,
            "playtime_hours": None,
            "price_paid": None,
            "price_currency": None,
            "purchase_source": None,
            "bundle_name": None,
        },
        "time": {
            "hltb_main_hours": 18.0,
            "hltb_extra_hours": None,
            "recent_weekly_minutes": None,
        },
        "price": {"seen": 69.99, "currency": "EUR", "platform": "switch2", "target": 49.99},
        "media": {
            "source": "igdb",
            "trailer": {
                "kind": "youtube",
                "video_id": "dQw4w9WgXcQ",
                "poster": "https://i.ytimg.com/vi/dQw4w9WgXcQ/hqdefault.jpg",
                "name": "Metroid Prime 4: Beyond — Overview Trailer",
            },
            "screenshots": [
                {
                    "thumb": (
                        "https://images.igdb.com/igdb/image/upload/t_screenshot_med/sc9a1x.jpg"
                    ),
                    "full": (
                        "https://images.igdb.com/igdb/image/upload/t_screenshot_huge/sc9a1x.jpg"
                    ),
                },
                {
                    "thumb": (
                        "https://images.igdb.com/igdb/image/upload/t_screenshot_med/sc9a1y.jpg"
                    ),
                    "full": (
                        "https://images.igdb.com/igdb/image/upload/t_screenshot_huge/sc9a1y.jpg"
                    ),
                },
            ],
            "screenshot_count": 2,
            "screenshots_truncated": False,
            "short_description": None,
        },
        "similar": None,
        # A big studio with nothing resolved around this game: the header
        # line alone (lead developer, est., publisher, the catalogue size)
        # and the co-developer line under it.
        "pedigree": {
            "developer": {
                "name": "Retro Studios",
                "igdb_company_id": 203,
                "founded_year": 1998,
                "country": 840,
            },
            "developer_names": ["Retro Studios", "Nintendo EPD"],
            "publisher_name": "Nintendo",
            "timeline": {
                "before": [],
                "after": [],
                "before_count": 0,
                "after_count": 0,
                "after_gap": False,
            },
            "catalog_size": 30,
            "catalog_truncated": True,
            "big_catalog": True,
            "hypes": 208,
        },
        "past": None,
        # Consistent with the payload: similar IS absent here. (An error about
        # data the card shows anyway — the old "hltb" entry beside 18h — is
        # suppressed by the widget and would never render.)
        "errors": ["similar: lookup failed"],
    },
}

# 2 — the degraded case: no media, no similar games, no presentation fields,
# and a partial-data error. Every optional block must simply be absent — but
# the Steam player reviews, which only need the appid: here a lone negative.
SAMPLE_MINIMAL: dict[str, Any] = {
    "recorded": True,
    "game_id": 9042,
    "name": "Grim Harvest",
    "verdict": "skip",
    "package": {
        "game": {
            "game_id": 9042,
            "name": "Grim Harvest",
            "release_year": None,
            "cover_url": None,
            "steam_appid": 2290170,
        },
        "verdict": "skip",
        "summary": "Thin survival crafter with no hook you haven't already abandoned twice.",
        "presentation": None,
        "comparisons": [],
        "craft": None,
        "fit_call": "probable miss",
        "flags": ["No review sample — 41 reviews", "Solo dev, last patch 2024"],
        "anchors": [
            {
                "game_id": 4110,
                "name": "Valheim",
                "rating": 5,
                "playtime_hours": 4.2,
                "completion_status": "abandoned",
                "cover_url": None,
            }
        ],
        "ownership": {
            "owned": False,
            "wishlisted": False,
            "platforms": [],
            "completion_status": None,
            "my_rating": None,
            "playtime_hours": None,
            "price_paid": None,
            "price_currency": None,
            "purchase_source": None,
            "bundle_name": None,
        },
        "time": None,
        "price": {"seen": 14.99, "currency": "EUR", "platform": "steam", "target": None},
        "media": None,
        "similar": None,
        "pedigree": None,
        "player_reviews": {
            "source": "steam",
            "language": "english",
            "positive": [],
            "negative": [
                {
                    "recommended": False,
                    "text": (
                        "The first hour promises a tense survival loop, then the crafting "
                        "tree runs out and there is nothing left to build toward. Saves "
                        "corrupted twice on me and the solo developer has not posted an "
                        "update since last spring. Wait and see if it gets finished."
                    ),
                    "truncated": False,
                    "helpful_votes": 57,
                    "hours_at_review": 6.3,
                    "created": "2025-04-19",
                    "early_access": True,
                    "free_copy": False,
                    "url": (
                        "https://steamcommunity.com/profiles/76561198000000003/"
                        "recommended/2290170/"
                    ),
                },
            ],
        },
        "past": None,
        "errors": ["igdb: no match for 'Grim Harvest'"],
    },
}

# 3 — a recorded verdict with no package (the plain bookkeeping response).
SAMPLE_COMPACT: dict[str, Any] = {
    "recorded": True,
    "game_id": 771,
    "name": "Slay the Spire II",
    "assessment_id": 301,
    "assessed_at": "2026-10-03T08:40:00Z",
    "verdict": "play_what_you_own",
    "created": False,
}

# 4 — the void mode: one misfiled verdict hard-deleted (void_assessment's
# response shape: the deleted verdict and the day it was recorded).
SAMPLE_VOID: dict[str, Any] = {
    "voided": True,
    "assessment_id": 318,
    "game_id": 512,
    "name": "Alan Wake",
    "verdict": "skip",
    "assessed_at": "2026-09-14T20:02:00Z",
    "suggested_action": None,
}

_IGDB = "https://images.igdb.com/igdb/image/upload"

# 5 — the Binder mock-up's card (artboards B / C): an unowned PS5 candidate
# with IGDB media, a target price, a three-flag weakness list, two why-care
# lines, lineage, anchors, one library neighbour and a big-studio pedigree.
SAMPLE_WOLVERINE: dict[str, Any] = {
    "recorded": True,
    "game_id": 4235,
    "name": "Marvel's Wolverine",
    "assessment_id": 46,
    "assessed_at": "2026-10-03T13:04:42Z",
    "verdict": "wishlist_for_sale",
    "package": {
        "game": {
            "game_id": 4235,
            "name": "Marvel's Wolverine",
            "release_year": 2026,
            "cover_url": f"{_IGDB}/t_cover_big/cob5mk.jpg",
            "steam_appid": None,
        },
        "verdict": "wishlist_for_sale",
        "summary": (
            "Right studio and genre for you, but a 79-OpenCritic, repetitive-combat game "
            "isn't worth €70 with Slay the Spire 2 active and Guardians unplayed — wait "
            "for ~€40."
        ),
        "presentation": {
            "elevator_pitch": (
                "Insomniac trades Spider-Man's open city for a linear, gory 12–15 hour Logan "
                "story across Canada, Japan and Madripoor. The performances and set pieces "
                "land; the claw combat runs out of new ideas before the credits."
            ),
            "craft_note": (
                "OpenCritic 79, ~75% recommend; wide spread (IGN/GameSpot 6, GameStar 87). "
                "Players rate it far higher than critics."
            ),
            "for_you_if": [
                "You rated Marvel's Spider-Man 9/10 and finished it (50h)",
                (
                    "Ghost of Tsushima: 82h, completed, 8/10 — you finish Sony's open-world "
                    "action games"
                ),
                "Assassin's Creed II is a 10/10 for you — stealth-action with a story lands",
            ],
            "not_for_you_if": [
                (
                    "Your last 30 days are 7.8h of Slay the Spire 2 — a 12–15h linear story "
                    "has to displace that"
                ),
                "Guardians of the Galaxy, a same-shelf Marvel action game, is still unplayed",
            ],
            "why_care": [
                {
                    "kind": "studio",
                    "text": "Insomniac's first Marvel game outside Spider-Man, and a "
                            "deliberate break from its open-world formula",
                },
                {
                    "kind": "moment",
                    "text": "Critics and players split hard: lowest PS5-era PlayStation "
                            "Studios Metascore, yet 4.85/5 on the PS Store",
                },
            ],
        },
        "comparisons": [
            {
                "name": "Marvel's Spider-Man 2",
                "relation": "ancestor",
                "note": "Same studio, same engine, open world instead of linear",
                "game_id": 2242,
                "owned": True,
                "my_rating": None,
                "playtime_hours": 25.3,
                "cover_url": f"{_IGDB}/t_cover_big/co798a.jpg",
                "release_year": 2023,
            },
            {
                "name": "Marvel's Spider-Man",
                "relation": "ancestor",
                "note": "Where Insomniac's Marvel run started",
                "game_id": 2354,
                "owned": True,
                "my_rating": 9,
                "playtime_hours": 50.0,
                "cover_url": f"{_IGDB}/t_cover_big/co1r77.jpg",
                "release_year": 2018,
            },
            {
                "name": "Marvel's Guardians of the Galaxy",
                "relation": "similar",
                "note": "The substitute already on your shelf",
                "game_id": 1622,
                "owned": True,
                "my_rating": None,
                "playtime_hours": 0.0,
            },
        ],
        "craft": {
            "adjusted": None,
            "positive_pct": None,
            "review_count": None,
            "trajectory": "stable",
            "opencritic_score": 79,
            "metacritic_score": None,
        },
        "fit_call": "probable fit",
        "flags": [
            "repetitive combat per critics",
            "lowest-rated PS Studios PS5 game",
            "unplayed substitute owned: Guardians of the Galaxy",
        ],
        "anchors": [
            {"game_id": 2354, "name": "Marvel's Spider-Man", "rating": 9, "playtime_hours": 50.0,
             "completion_status": "completed", "cover_url": f"{_IGDB}/t_cover_big/co1r77.jpg"},
            {"game_id": 1180, "name": "Ghost of Tsushima", "rating": 8, "playtime_hours": 82.2,
             "completion_status": "completed", "cover_url": f"{_IGDB}/t_cover_big/co2crj.jpg"},
            {"game_id": 640, "name": "Assassin's Creed II", "rating": 10, "playtime_hours": 55.5,
             "completion_status": "completed", "cover_url": f"{_IGDB}/t_cover_big/co1rcf.jpg"},
            {"game_id": 2242, "name": "Marvel's Spider-Man 2", "rating": None,
             "playtime_hours": 25.3, "completion_status": None,
             "cover_url": f"{_IGDB}/t_cover_big/co798a.jpg"},
            {"game_id": 905, "name": "Wolfenstein: The New Order", "rating": 8.5,
             "playtime_hours": 15.2, "completion_status": None,
             "cover_url": f"{_IGDB}/t_cover_big/co21c0.jpg"},
            {"game_id": 1311, "name": "Horizon Zero Dawn Complete Edition", "rating": None,
             "playtime_hours": 11.3, "completion_status": None,
             "cover_url": f"{_IGDB}/t_cover_big/co2una.jpg"},
            {"game_id": 777, "name": "SOMA", "rating": None, "playtime_hours": 6.9,
             "completion_status": None, "cover_url": f"{_IGDB}/t_cover_big/co2a20.jpg"},
        ],
        "ownership": {
            "owned": False,
            "wishlisted": False,
            "platforms": [],
            "completion_status": None,
            "my_rating": None,
            "playtime_hours": None,
            "price_paid": None,
            "price_currency": None,
            "purchase_source": None,
            "bundle_name": None,
        },
        "time": {
            "hltb_main_hours": 12.0,
            "hltb_extra_hours": 15.0,
            "recent_weekly_minutes": 156,
        },
        "price": {"seen": 69.99, "currency": "EUR", "platform": "ps5", "target": 40},
        "media": {
            "source": "igdb",
            "trailer": {
                "kind": "youtube",
                "video_id": "rJrqHyojaa4",
                "poster": "https://i.ytimg.com/vi/rJrqHyojaa4/hqdefault.jpg",
                "name": "Ain't No Hero",
            },
            "screenshots": [
                {
                    "thumb": f"{_IGDB}/t_screenshot_med/{shot}.jpg",
                    "full": f"{_IGDB}/t_screenshot_big/{shot}.jpg",
                }
                for shot in ("sc104gl", "sc104gn", "sc104go", "scfehk")
            ],
            "screenshot_count": 4,
            "screenshots_truncated": False,
            "short_description": None,
        },
        "similar": {
            "items": [
                {
                    "game_id": 1991,
                    "igdb_id": None,
                    "name": "METAL GEAR SOLID 3: Snake Eater – Master Collection",
                    "release_year": 2023,
                    "cover_url": f"{_IGDB}/t_cover_big/cobl5l.jpg",
                    "owned": True,
                    "unplayed": True,
                    "my_rating": None,
                    "playtime_hours": 0.0,
                    "similarity": 0.48,
                    "shared_tags": ["stealth", "drama", "science fiction"],
                },
            ],
            "count": 1,
            "truncated": False,
        },
        "pedigree": {
            "developer": {
                "name": "Insomniac Games",
                "igdb_company_id": 1153,
                "founded_year": 1994,
                "country": 840,
            },
            "developer_names": ["Insomniac Games"],
            "publisher_name": "Sony Interactive Entertainment",
            # The studio's releases around this one (data/media.py's
            # timeline, annotated): nearest first on each side.
            "timeline": {
                "before": [
                    {
                        "igdb_id": None,
                        "name": "Marvel's Spider-Man 2",
                        "release_year": 2023,
                        "release_date": "2023-10-20",
                        "critic_score": None,
                        "cover_url": f"{_IGDB}/t_cover_big/co798a.jpg",
                        "owned": True,
                        "played": True,
                        "my_rating": None,
                        "playtime_hours": 25.3,
                    },
                    {
                        "igdb_id": None,
                        "name": "Ratchet & Clank: Rift Apart",
                        "release_year": 2021,
                        "release_date": "2021-06-11",
                        "critic_score": 88,
                        "cover_url": None,
                        "owned": False,
                        "played": False,
                        "my_rating": None,
                        "playtime_hours": None,
                    },
                    {
                        "igdb_id": None,
                        "name": "Marvel's Spider-Man",
                        "release_year": 2018,
                        "release_date": "2018-09-07",
                        "critic_score": None,
                        "cover_url": f"{_IGDB}/t_cover_big/co1r77.jpg",
                        "owned": True,
                        "played": True,
                        "my_rating": 9,
                        "playtime_hours": 50.0,
                    },
                ],
                "after": [],
                "before_count": 3,
                "after_count": 0,
            },
            "catalog_size": None,
            "catalog_truncated": False,
            "big_catalog": True,
            "hypes": None,
        },
        "past": None,
        "errors": [],
    },
}

SAMPLES: list[tuple[str, dict[str, Any]]] = [
    ("full Steam package (mp4 trailer, 8 screenshots, story, player reviews, buy_now)", SAMPLE_FULL_STEAM),
    ("IGDB package (YouTube trailer, switch2, lineage, big-studio pedigree)", SAMPLE_IGDB_YOUTUBE),
    ("minimal package (no media/similar/pedigree/presentation, one negative review, skip)", SAMPLE_MINIMAL),
    ("compact recorded verdict (no package)", SAMPLE_COMPACT),
    ("voided assessment", SAMPLE_VOID),
    ("Binder mock-up: Marvel's Wolverine (IGDB media, PS5, wishlist_for_sale)", SAMPLE_WOLVERINE),
]


# Runs after the widget's own script has rendered the preview payload.
_EXPAND_JS = (
    ' document.addEventListener("DOMContentLoaded", function () {'
    ' var b = document.querySelector(".act-breakdown"); if (b) b.click(); });'
)


def build_html(
    data: dict[str, Any],
    theme: str | None = None,
    touch: bool = False,
    *,
    fullscreen: bool = False,
    expanded: bool = False,
) -> str:
    """Inject a payload (and, with a theme, a simulated hostContext)."""
    if fullscreen and not theme:
        theme = "light"
    context = host_context(theme, touch=touch) if theme else None
    if context is not None and fullscreen:
        context["displayMode"] = "fullscreen"
        context["availableDisplayModes"] = ["inline", "fullscreen"]
    return inject(EVAL_CARD_HTML, data, context, _EXPAND_JS if expanded else "")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "sample", nargs="?", type=int, default=0, choices=range(len(SAMPLES)),
        help="sample payload index (default: 0)",
    )
    parser.add_argument("--list", action="store_true", help="list the sample payloads and exit")
    parser.add_argument(
        "--theme", choices=["light", "dark"], default=None,
        help="simulate a host: inject Claude's style variables as __PREVIEW_HOST_CONTEXT__",
    )
    parser.add_argument("--touch", action="store_true", help="with --theme: a touch device")
    parser.add_argument(
        "--fullscreen", action="store_true",
        help="simulate a host showing the card fullscreen (inline card + full breakdown)",
    )
    parser.add_argument(
        "--expanded", action="store_true", help="open the Full breakdown once the page loads",
    )
    parser.add_argument("-o", "--out", type=Path, help="output path (default: stdout)")
    args = parser.parse_args()
    if args.touch and not (args.theme or args.fullscreen):
        parser.error("--touch is part of the simulated host; pass --theme")

    if args.list:
        for i, (label, _) in enumerate(SAMPLES):
            print(f"{i}  {label}")
        return

    label, data = SAMPLES[args.sample]
    html = build_html(
        data, args.theme, args.touch, fullscreen=args.fullscreen, expanded=args.expanded
    )
    if args.out:
        args.out.write_text(html)
        print(f"wrote {args.out} ({label})", file=sys.stderr)
    else:
        print(html)


if __name__ == "__main__":
    main()
