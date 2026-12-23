"""data/steam_tags.py — Steam community tags by appid, for rows nobody owns."""

import asyncio
import json
import sqlite3
from typing import Any
from unittest.mock import AsyncMock, patch

import httpx
from conftest import ToolDBTestCase, seed_game

from gamelib_mcp.data import db as db_module
from gamelib_mcp.data import provider_health, steam_tags

_NAMES = [
    {"tagid": 1, "name": "Visual Novel"},
    {"tagid": 2, "name": "Mystery"},
    {"tagid": 3, "name": "Souls-like"},
]


class _Steam:
    def __init__(self, tags: Any, *, fail: str | None = None) -> None:
        self.tags, self.fail = tags, fail
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.fail and self.fail in request.url.path:
            # How this API fails: HTTP 200, empty, the outcome in a header.
            return httpx.Response(200, headers={"x-eresult": "10"}, json={"response": {}})
        if "GetTagList" in request.url.path:
            return httpx.Response(200, json={"response": {"tags": _NAMES}})
        item = {"appid": 7, "success": 1, **({"tags": self.tags} if self.tags else {})}
        return httpx.Response(200, json={"response": {"store_items": [item]}})

    def client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=httpx.MockTransport(self))

    def count(self, method: str) -> int:
        return sum(method in r.url.path for r in self.requests)


class FetchSteamTagsTests(ToolDBTestCase):
    async def test_names_come_back_by_weight_and_unknown_ids_are_dropped(self) -> None:
        steam = _Steam([{"tagid": 2, "weight": 5}, {"tagid": 99, "weight": 9},
                        {"tagid": 1, "weight": 8}])
        async with steam.client() as client:
            self.assertEqual(
                await steam_tags.fetch_steam_tags(7, client), ["Visual Novel", "Mystery"]
            )
            await steam_tags.fetch_steam_tags(7, client)
        query = json.loads(steam.requests[0].url.params["input_json"])
        self.assertEqual(query["ids"], [{"appid": 7}])
        # The id -> name list is one cached answer for every game.
        self.assertEqual(steam.count("GetTagList"), 1)

    async def test_no_tags_is_an_answer(self) -> None:
        async with _Steam([]).client() as client:
            self.assertEqual(await steam_tags.fetch_steam_tags(7, client), [])

    async def test_an_outage_is_none_and_counted(self) -> None:
        provider_health.reset()
        # The tag list first: once it has been fetched, its cache covers for it.
        for method in ("GetTagList", "GetItems"):
            with self.subTest(method=method):
                steam = _Steam([{"tagid": 1, "weight": 1}], fail=method)
                async with steam.client() as client:
                    self.assertIsNone(await steam_tags.fetch_steam_tags(7, client))
        self.assertEqual(provider_health.failures("store"), 2)


    async def test_a_failed_item_lookup_leaves_nothing_running(self) -> None:
        # The name-list fetch beside it must finish inside the call: left
        # running, it outlives the caller (and, in tests, the event loop).
        steam = _Steam([{"tagid": 1, "weight": 1}], fail="GetItems")

        async def handler(request: httpx.Request) -> httpx.Response:
            if "GetTagList" in request.url.path:
                for _ in range(20):  # still in flight when GetItems has failed
                    await asyncio.sleep(0)
            return steam(request)

        before = asyncio.all_tasks()
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            self.assertIsNone(await steam_tags.fetch_steam_tags(7, client))
            leftover = asyncio.all_tasks() - before
            await asyncio.gather(*leftover, return_exceptions=True)
        self.assertEqual(leftover, set())
        self.assertIsNotNone(await db_module.get_meta(steam_tags._TAG_NAMES_CACHE_KEY))


class SeedSteamTagsTests(ToolDBTestCase):
    async def _tags(self, game_id: int) -> Any:
        async with db_module.get_db() as db:
            row = await db.execute_fetchone("SELECT tags FROM games WHERE id = ?", (game_id,))
        return json.loads(row["tags"]) if row["tags"] else None

    def _fetched(self, tags: list[str] | None):
        return patch.object(steam_tags, "fetch_steam_tags", AsyncMock(return_value=tags))

    async def test_steam_tags_lead_and_are_canonical(self) -> None:
        game_id = await seed_game("Candidate", tags=["time loop"])
        with self._fetched(["Visual Novel", "Soulslike"]):
            merged = await steam_tags.seed_steam_tags(game_id, 7)
        self.assertEqual(merged, ["visual novel", "souls-like", "time loop"])
        self.assertEqual(await self._tags(game_id), merged)

    async def test_a_manual_override_is_never_overwritten(self) -> None:
        game_id = await seed_game("Pinned")
        await db_module.apply_manual_game_fields(game_id, {"tags": json.dumps(["mine"])})
        with self._fetched(["Visual Novel"]):
            self.assertIsNone(await steam_tags.seed_steam_tags(game_id, 7))
        self.assertEqual(await self._tags(game_id), ["mine"])

    async def test_an_edit_racing_the_seed_is_never_lost(self) -> None:
        # update_game committing between the override check and the write.
        game_id = await seed_game("Raced")
        pinned = json.dumps(["mine"])
        committed: list[bool] = []

        async def edit() -> None:
            async with db_module.get_db() as db:
                await db.execute("PRAGMA busy_timeout = 0")
                await db.execute(
                    "UPDATE games SET tags = ?, manual_overrides = ? WHERE id = ?",
                    (pinned, json.dumps(["tags"]), game_id),
                )
                await db.commit()

        async def check_then_race(db, gid):
            overrides = await db_module.get_manual_overrides(db, gid)
            try:
                await edit()
                committed.append(True)
            except sqlite3.OperationalError:  # the seed holds the write lock
                committed.append(False)
            return overrides

        with (
            self._fetched(["Visual Novel"]),
            patch.object(steam_tags, "get_manual_overrides", check_then_race),
        ):
            await steam_tags.seed_steam_tags(game_id, 7)
        if not committed[0]:
            await edit()  # it waited its turn, as busy_timeout makes it do
        self.assertEqual(await self._tags(game_id), ["mine"])

    async def test_nothing_fetched_writes_nothing(self) -> None:
        game_id = await seed_game("Untagged")
        for answer in (None, []):
            with self._fetched(answer):
                self.assertIsNone(await steam_tags.seed_steam_tags(game_id, 7))
        self.assertIsNone(await self._tags(game_id))
