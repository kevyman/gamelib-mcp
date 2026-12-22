"""data/steam_review_quotes.py — Steam's most helpful player reviews, quoted.

No real HTTP: the fetch tests patch ``_steam_get_json_with_retry`` (the one
request seam, bypassing the shared gate) with a fake keyed on the request's
query, and others drive the real gate through an httpx.MockTransport
under a virtual clock to pin the URL and query. The meta-KV cache is real —
the caching tests are about it — so those run on the shared temp-DB harness.
"""

import json
import unittest
from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import AsyncMock, patch

import httpx
from conftest import ToolDBTestCase, virtual_clock

from gamelib_mcp.data import provider_health, steam_store
from gamelib_mcp.data import steam_review_quotes as quotes
from gamelib_mcp.data.db import get_meta, set_meta

_APPID = 1145350
_ALL_TIME = 0  # GetAppReviews: no limit
_SIDES = {1: "positive", 2: "negative"}
_URL = "https://api.steampowered.com/IUserReviewsService/GetAppReviews/v1/"
_LONG = (
    "A tight, generous action game whose every run teaches you something new; "
    "the writing is sharp and the music carries the late game beautifully."
)


def _review(text: str = _LONG, *, voted_up: bool = True, **extra: Any) -> dict:
    entry: dict[str, Any] = {
        "recommendationid": "1",
        "author": {"steamid": "76561198000000001", "playtime_at_review": 2520},
        "language": "english",
        "review": text,
        "timestamp_created": 1710374400,  # 2024-03-14
        "voted_up": voted_up,
        "votes_up": 1234,
        "weighted_vote_score": 0.9,
        "steam_purchase": True,
        "received_for_free": False,
        "written_during_early_access": False,
    }
    entry.update(extra)
    return entry


class CleanReviewTextTests(unittest.TestCase):
    def test_inline_bbcode_goes_without_fusing_or_spacing_words(self) -> None:
        self.assertEqual(
            quotes.clean_review_text("[b]Great[/b], [i]really[/i] [u]great[/u] [strike]bad[/strike]."),
            "Great, really great bad.",
        )

    def test_block_bbcode_becomes_a_space(self) -> None:
        raw = "[h1]Verdict[/h1]Buy it.[list][*]Fast[*]Fun[/list][hr][/hr][quote=Bob]Agreed[/quote]"
        self.assertEqual(quotes.clean_review_text(raw), "Verdict Buy it. Fast Fun Agreed")
        raw = "[table][tr][th]A[/th][td]B[/td][/tr][/table][code]x = 1[/code][noparse][b][/noparse]"
        self.assertEqual(quotes.clean_review_text(raw), "A B x = 1")

    def test_a_url_keeps_its_text(self) -> None:
        self.assertEqual(
            quotes.clean_review_text("See [url=https://example.test/guide]my guide[/url] first."),
            "See my guide first.",
        )

    def test_a_spoiler_goes_whole_even_unclosed(self) -> None:
        self.assertEqual(
            quotes.clean_review_text("Good ending. [spoiler]Everyone dies.[/spoiler] Play it."),
            "Good ending. Play it.",
        )
        self.assertEqual(
            quotes.clean_review_text("Before. [SPOILER]the twist\nis that"), "Before."
        )

    def test_control_characters_drop_and_whitespace_collapses(self) -> None:
        self.assertEqual(
            quotes.clean_review_text("Line one\n\n\tline\x00 two\x07  \r\n end"),
            "Line one line two end",
        )

    def test_tags_with_attributes_and_the_rest_of_steams_set_go(self) -> None:
        cases = {
            "[table noborder=1 equalcells=1][tr][td]Fast[/td][/tr][/table]": "Fast",
            "[list=1][*]One[*]Two[/list]": "One Two",
            "[h4]Four[/h4][h5]Five[/h5][h6]Six[/h6]": "Four Five Six",
            "[b ]bold[/b] and [i=x]it[/i]": "bold and it",
            "[quote=Bob;123456]Agreed[/quote]": "Agreed",
            "[spoiler=hidden]secret[/spoiler] shown": "shown",
            "Watch [previewyoutube=dQw4w9WgXcQ;full][/previewyoutube] this": "Watch this",
            "Pic: [img]https://example.test/a.png[/img] done": "Pic: done",
            "[IMG width=20]https://example.test/b.png[/img]ok": "ok",
        }
        for raw, clean in cases.items():
            with self.subTest(raw=raw):
                self.assertEqual(quotes.clean_review_text(raw), clean)

    def test_format_characters_drop_before_the_length_check(self) -> None:
        self.assertEqual(quotes.clean_review_text("a\u202eb\u200bc\ufeffd\u2066e"), "abcde")
        padded = "lol" + "\u200b" * 150
        self.assertEqual(quotes.clean_review_text(padded), "lol")
        self.assertIsNone(quotes.parse_review(_review(padded), appid=_APPID, recommended=True))

    def test_brackets_that_are_not_bbcode_stay(self) -> None:
        self.assertEqual(quotes.clean_review_text("[10/10] would play [again]"),
                         "[10/10] would play [again]")
        self.assertEqual(quotes.clean_review_text("[i think so] [b-side]"), "[i think so] [b-side]")

    def test_a_non_string_is_empty(self) -> None:
        for raw in (None, 12, ["text"], {"review": "x"}):
            with self.subTest(raw=raw):
                self.assertEqual(quotes.clean_review_text(raw), "")


class ExcerptTests(unittest.TestCase):
    def test_short_text_is_untouched(self) -> None:
        self.assertEqual(quotes.excerpt("short"), ("short", False))

    def test_long_text_is_cut_at_a_word_boundary(self) -> None:
        text = ("word " * 200).strip()
        cut, truncated = quotes.excerpt(text)
        self.assertTrue(truncated)
        self.assertLessEqual(len(cut), quotes.REVIEW_EXCERPT_MAX_CHARS)
        self.assertTrue(cut.endswith("word…"))

    def test_trailing_punctuation_is_dropped_before_the_ellipsis(self) -> None:
        text = "abc, " * 200
        cut, _ = quotes.excerpt(text)
        self.assertTrue(cut.endswith("abc…"))

    def test_one_unbroken_run_is_cut_where_it_stands(self) -> None:
        cut, truncated = quotes.excerpt("x" * 1000)
        self.assertTrue(truncated)
        self.assertEqual(len(cut), quotes.REVIEW_EXCERPT_MAX_CHARS)


class ParseReviewTests(unittest.TestCase):
    def test_the_item_shape(self) -> None:
        item = quotes.parse_review(
            _review(written_during_early_access=True, received_for_free=True),
            appid=_APPID, recommended=True,
        )
        self.assertEqual(item, {
            "recommended": True,
            "text": _LONG,
            "truncated": False,
            "helpful_votes": 1234,
            "hours_at_review": 42.0,
            "created": "2024-03-14",
            "early_access": True,
            "free_copy": True,
            "url": f"https://steamcommunity.com/profiles/76561198000000001/recommended/{_APPID}/",
        })
        self.assertNotIn("author", item)

    def test_a_short_review_does_not_qualify(self) -> None:
        self.assertIsNone(quotes.parse_review(_review("10/10"), appid=_APPID, recommended=True))
        # the length is measured AFTER cleaning: markup does not count
        padded = "[b]" + "ok " * 10 + "[/b]" + "[h1][/h1]" * 30
        self.assertIsNone(quotes.parse_review(_review(padded), appid=_APPID, recommended=True))
        exact = "y" * quotes.REVIEW_MIN_CHARS
        self.assertIsNotNone(quotes.parse_review(_review(exact), appid=_APPID, recommended=True))

    def test_a_review_from_the_other_side_is_dropped(self) -> None:
        self.assertIsNone(quotes.parse_review(_review(voted_up=False), appid=_APPID, recommended=True))
        self.assertIsNone(quotes.parse_review(_review(voted_up=True), appid=_APPID, recommended=False))
        for odd in (None, 1, "true"):
            with self.subTest(voted_up=odd):
                self.assertIsNone(
                    quotes.parse_review(_review(voted_up=odd), appid=_APPID, recommended=True)
                )

    def test_malformed_fields_degrade_to_null(self) -> None:
        item = quotes.parse_review(
            _review(
                author="not a dict",
                votes_up="lots",
                timestamp_created="yesterday",
                received_for_free="yes",
                written_during_early_access=1,
            ),
            appid=_APPID, recommended=True,
        )
        assert item is not None
        self.assertIsNone(item["helpful_votes"])
        self.assertIsNone(item["hours_at_review"])
        self.assertIsNone(item["created"])
        self.assertIsNone(item["url"])
        self.assertFalse(item["free_copy"])
        self.assertFalse(item["early_access"])
        item = quotes.parse_review(
            _review(author={"playtime_at_review": True}, votes_up=-3, timestamp_created=0),
            appid=_APPID, recommended=True,
        )
        assert item is not None
        self.assertIsNone(item["hours_at_review"])
        self.assertIsNone(item["helpful_votes"])
        self.assertIsNone(item["created"])
        for junk in (None, "review", 3, []):
            with self.subTest(entry=junk):
                self.assertIsNone(quotes.parse_review(junk, appid=_APPID, recommended=True))
        self.assertIsNone(
            quotes.parse_review(_review(review=None), appid=_APPID, recommended=True)
        )

    def test_the_profile_url_needs_an_all_digit_steamid(self) -> None:
        def url(steamid: Any) -> str | None:
            item = quotes.parse_review(
                _review(author={"steamid": steamid}), appid=_APPID, recommended=True
            )
            assert item is not None
            return item["url"]

        self.assertEqual(
            url(76561198000000001),
            f"https://steamcommunity.com/profiles/76561198000000001/recommended/{_APPID}/",
        )
        for bad in ("7656/../evil", "", "abc", "７６５", None, True, "1 2"):
            with self.subTest(steamid=bad):
                self.assertIsNone(url(bad))

    def test_qualifying_quotes_keep_steams_order_and_the_cap(self) -> None:
        reviews = [
            _review("short", recommendationid="a"),
            _review(_LONG + " one", recommendationid="b"),
            _review(_LONG + " wrong side", voted_up=False),
            _review(_LONG + " two"),
            _review(_LONG + " three"),
        ]
        items = quotes.qualifying_quotes(reviews, appid=_APPID, recommended=True)
        self.assertEqual(len(items), quotes.REVIEW_QUOTES_PER_SIDE)
        self.assertEqual([i["text"][-4:] for i in items], [" one", " two"])
        self.assertEqual(quotes.qualifying_quotes("nope", appid=_APPID, recommended=True), [])

    def test_a_top_up_keeps_earlier_picks_first_and_skips_duplicates(self) -> None:
        seen: set[str] = set()
        first = quotes.qualifying_quotes(
            [_review(_LONG + " recent", recommendationid="r1")],
            appid=_APPID, recommended=True, seen_ids=seen,
        )
        self.assertEqual(seen, {"r1"})
        topped = quotes.qualifying_quotes(
            [
                _review(_LONG + " recent again", recommendationid="r1"),   # same id
                _review(_LONG + " recent", recommendationid=None),         # same text, no id
                _review(_LONG + " old", recommendationid="r2"),
                _review(_LONG + " older", recommendationid="r3"),
            ],
            appid=_APPID, recommended=True, already=first, seen_ids=seen,
        )
        self.assertEqual([q["text"] for q in topped], [_LONG + " recent", _LONG + " old"])


class _FakeSteam:
    """Answers each GetAppReviews request by (side, day_range)."""

    def __init__(self, answers: dict[tuple[str, int], Any]) -> None:
        self.answers = answers
        self.calls: list[tuple[str, dict]] = []

    async def __call__(self, client, url, *, params, timeout):
        self.assert_only_input_json(params)
        query = json.loads(params["input_json"])
        self.calls.append((url, query))
        answer = self.answers.get((_SIDES[query["review_type"]], query["day_range"]))
        if isinstance(answer, Exception):
            raise answer
        if answer is None:
            # What Steam sends when nothing matches: no "reviews" key at all.
            return {"response": {"query_summary": {"num_reviews": 0}, "cursor": "*"}}
        return answer

    @staticmethod
    def assert_only_input_json(params: dict) -> None:
        assert set(params) == {"input_json"}, params

    def sides(self) -> list[tuple[str, int]]:
        return sorted((_SIDES[q["review_type"]], q["day_range"]) for _, q in self.calls)


def _ok(*reviews: dict) -> dict:
    return {
        "response": {
            "query_summary": {"num_reviews": len(reviews)}, "reviews": list(reviews),
        }
    }


class GetReviewQuotesTests(ToolDBTestCase):
    def _steam(self, fake: _FakeSteam):
        return patch.object(steam_store, "_steam_get_json_with_retry", new=fake)

    async def test_both_sides_come_back_as_the_payload(self) -> None:
        fake = _FakeSteam({
            ("positive", 365): _ok(_review(_LONG + " up", recommendationid="1"),
                                   _review(_LONG + " up 2", recommendationid="2")),
            ("negative", 365): _ok(_review(_LONG + " down", voted_up=False, recommendationid="3"),
                                   _review(_LONG + " down 2", voted_up=False, recommendationid="4")),
        })
        with self._steam(fake):
            payload = await quotes.get_review_quotes(_APPID)
        self.assertEqual(payload["source"], "steam")
        self.assertEqual(payload["language"], "english")
        self.assertEqual([q["recommended"] for q in payload["positive"]], [True, True])
        self.assertEqual([q["recommended"] for q in payload["negative"]], [False, False])
        # a full side needs exactly one request, with the documented query
        self.assertEqual(fake.sides(), [("negative", 365), ("positive", 365)])
        url, params = fake.calls[0]
        self.assertEqual(url, _URL)
        self.assertEqual(
            {k: v for k, v in params.items() if k not in ("review_type",)},
            {"appid": _APPID, "filter": 0, "languages": ["english"], "purchase_type": 1,
             "day_range": 365, "num_per_page": 20},
        )

    async def test_the_all_time_top_up_fires_only_for_a_short_side(self) -> None:
        fake = _FakeSteam({
            # a full side: two quotable reviews, no second request
            ("positive", 365): _ok(_review(_LONG + " a", recommendationid="p1"),
                                   _review(_LONG + " b", recommendationid="p2")),
            # a short side: one quotable review (and a joke one-liner) — the
            # all-time page tops it up, skipping the review already picked
            ("negative", 365): _ok(_review("bad", voted_up=False),
                                   _review(_LONG + " recent", voted_up=False, recommendationid="n1")),
            ("negative", _ALL_TIME): _ok(
                _review(_LONG + " recent", voted_up=False, recommendationid="n1"),
                _review(_LONG + " old", voted_up=False, recommendationid="n2"),
                _review(_LONG + " older", voted_up=False, recommendationid="n3"),
            ),
        })
        with self._steam(fake):
            payload = await quotes.get_review_quotes(_APPID)
        self.assertEqual(fake.sides(), [
            ("negative", _ALL_TIME), ("negative", 365), ("positive", 365),
        ])
        self.assertEqual([q["text"] for q in payload["negative"]],
                         [_LONG + " recent", _LONG + " old"])
        self.assertEqual(len(payload["positive"]), 2)

    async def test_an_empty_side_is_filled_from_all_time(self) -> None:
        fake = _FakeSteam({
            ("positive", 365): _ok(_review(_LONG + " x", recommendationid="p1"),
                                   _review(_LONG + " y", recommendationid="p2")),
            ("negative", _ALL_TIME): _ok(_review(_LONG + " old", voted_up=False)),
        })
        with self._steam(fake):
            payload = await quotes.get_review_quotes(_APPID)
        self.assertEqual([q["text"] for q in payload["negative"]], [_LONG + " old"])
        self.assertEqual(len(fake.calls), 3)

    async def test_nothing_quotable_is_a_cached_miss(self) -> None:
        fake = _FakeSteam({})
        with self._steam(fake):
            self.assertIsNone(await quotes.get_review_quotes(_APPID))
            calls = len(fake.calls)
            # remembered: the second ask is served from the cache
            self.assertIsNone(await quotes.get_review_quotes(_APPID))
        self.assertEqual(calls, 4)
        self.assertEqual(len(fake.calls), 4)
        cached = json.loads(await get_meta(f"game_reviews:v1:{_APPID}"))
        self.assertIsNone(cached["payload"])

    async def test_a_failure_is_never_cached_and_says_so(self) -> None:
        before = provider_health.failures("store")
        fake = _FakeSteam({
            ("positive", 365): httpx.ConnectError("down"),
            ("negative", 365): _ok(_review(voted_up=False)),
        })
        with self._steam(fake):
            payload = await quotes.get_review_quotes(_APPID)
        self.assertIs(payload, quotes.REVIEW_QUOTES_FETCH_FAILED)
        self.assertIsNone(await get_meta(f"game_reviews:v1:{_APPID}"))
        self.assertGreater(provider_health.failures("store"), before)

    async def test_an_app_steam_has_no_review_data_for_is_a_miss(self) -> None:
        # Some delisted apps answer 200 with a bare {"response": {}}.
        empty: dict = {"response": {}}
        with self._steam(_FakeSteam({
            (side, days): empty for side in ("positive", "negative") for days in (365, _ALL_TIME)
        })):
            self.assertIsNone(await quotes.get_review_quotes(_APPID))

    async def test_an_unexpected_shape_is_a_failure_not_a_miss(self) -> None:
        for answer in ({"success": 2}, {"response": {"reviews": "nope"}}, ["not", "a", "dict"]):
            with self.subTest(answer=answer):
                fake = _FakeSteam({("positive", 365): answer})
                with self._steam(fake):
                    payload = await quotes.get_review_quotes(_APPID)
                self.assertIs(payload, quotes.REVIEW_QUOTES_FETCH_FAILED)
                self.assertIsNone(await get_meta(f"game_reviews:v1:{_APPID}"))

    async def test_a_stale_copy_is_served_when_the_refresh_fails(self) -> None:
        stale = {"source": "steam", "language": "english",
                 "positive": [{"recommended": True, "text": "old"}], "negative": []}
        fetched_at = (datetime.now(UTC) - timedelta(days=30)).isoformat()
        key = f"game_reviews:v1:{_APPID}"
        await set_meta(key, json.dumps({"fetched_at": fetched_at, "payload": stale}))
        fake = _FakeSteam({("positive", 365): httpx.ReadTimeout("slow"),
                           ("negative", 365): httpx.ReadTimeout("slow")})
        with self._steam(fake):
            payload = await quotes.get_review_quotes(_APPID)
        self.assertEqual(payload, stale)
        # the stale entry is left as it was: nothing new was written down
        self.assertEqual(json.loads(await get_meta(key))["fetched_at"], fetched_at)

    async def test_a_fresh_cache_answers_without_a_request(self) -> None:
        fresh = {"source": "steam", "language": "english", "positive": [],
                 "negative": [{"recommended": False, "text": "cached"}]}
        await set_meta(
            f"game_reviews:v1:{_APPID}",
            json.dumps({"fetched_at": datetime.now(UTC).isoformat(), "payload": fresh}),
        )
        fake = _FakeSteam({})
        with self._steam(fake):
            self.assertEqual(await quotes.get_review_quotes(_APPID), fresh)
        self.assertEqual(fake.calls, [])

    async def test_its_own_cache_namespace_beside_the_media_cache(self) -> None:
        from gamelib_mcp.data import media

        self.assertEqual(quotes._cache_key(_APPID), f"game_reviews:v1:{_APPID}")
        self.assertEqual(quotes.REVIEW_QUOTES_CACHE_VERSION, "v1")
        self.assertNotIn("game_media", quotes._cache_key(_APPID))
        self.assertEqual(media.MEDIA_CACHE_VERSION, "v5")


class RealGateRequestTests(ToolDBTestCase):
    async def test_the_request_goes_through_the_steam_gate_to_get_app_reviews(self) -> None:
        seen: list[httpx.Request] = []

        def handler(request: httpx.Request) -> httpx.Response:
            seen.append(request)
            up = json.loads(request.url.params["input_json"])["review_type"] == 1
            body = _ok(_review(_LONG + " one", voted_up=up, recommendationid="1"),
                       _review(_LONG + " two", voted_up=up, recommendationid="2"))
            return httpx.Response(200, json=body)

        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        try:
            with virtual_clock("gamelib_mcp.data.steam_store"):
                payload = await quotes.get_review_quotes(_APPID, client=client)
        finally:
            await client.aclose()
        self.assertEqual(len(payload["positive"]), 2)
        self.assertEqual(len(payload["negative"]), 2)
        self.assertEqual(len(seen), 2)
        for request in seen:
            self.assertEqual(str(request.url.copy_with(query=None)), _URL)
            query = json.loads(request.url.params["input_json"])
            self.assertEqual(query["appid"], _APPID)
            self.assertEqual(query["languages"], ["english"])

    async def test_a_redirect_is_a_failure_never_an_empty_answer(self) -> None:
        # How the retired store endpoint died: a 302 to the store homepage.
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(302, headers={"Location": "https://store.steampowered.com/"})

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            with virtual_clock("gamelib_mcp.data.steam_store"):
                payload = await quotes.get_review_quotes(_APPID, client=client)
        self.assertIs(payload, quotes.REVIEW_QUOTES_FETCH_FAILED)


    async def test_a_steam_error_code_is_retried_then_a_failure(self) -> None:
        # api.steampowered.com says "busy" with HTTP 200 and an empty response:
        # reading that as "no reviews" would cache a miss for a day.
        for code, attempts in (("10", 4), ("8", 1), ("42", None)):
            with self.subTest(eresult=code):
                seen: list[httpx.Request] = []

                def handler(request, seen=seen, code=code):
                    seen.append(request)
                    return httpx.Response(200, headers={"x-eresult": code}, json={"response": {}})

                async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                    with virtual_clock("gamelib_mcp.data.steam_store"):
                        payload = await quotes.get_review_quotes(_APPID, client=client)
                if attempts is None:  # no data for this app: an answer
                    self.assertIsNone(payload)
                else:
                    self.assertIs(payload, quotes.REVIEW_QUOTES_FETCH_FAILED)
                    self.assertEqual(len(seen), 2 * attempts)


class ReviewSummaryTests(unittest.IsolatedAsyncioTestCase):
    async def test_the_enrichment_summary_comes_from_the_same_endpoint(self) -> None:
        async def fake(client, url, *, params, timeout):
            if url != _URL:
                return {str(_APPID): {"success": True, "data": {"name": "Game"}}}
            self.assertEqual(
                json.loads(params["input_json"]),
                {"appid": _APPID, "languages": ["all"], "purchase_type": 1, "num_per_page": 1},
            )
            return {"response": {"query_summary": {
                "num_reviews": 1, "review_score": 9,
                "review_score_desc": "Overwhelmingly Positive",
            }}}

        with patch.object(steam_store, "_steam_get_json_with_retry", new=fake):
            _, summary = await steam_store._fetch_all(_APPID, client=AsyncMock())
        self.assertEqual(summary["review_score"], 9)
        self.assertEqual(summary["review_score_desc"], "Overwhelmingly Positive")


if __name__ == "__main__":
    unittest.main()
