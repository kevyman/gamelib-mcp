"""Bundle comparison regressions for ownership, product identity, and pricing."""

import json
import os
from unittest.mock import patch

import httpx
from conftest import ToolDBTestCase
from fastmcp.exceptions import ToolError

from gamelib_mcp.data.db import upsert_game, upsert_game_platform
from gamelib_mcp.tools.bundles import BundleGame, check_bundle


class BundleCheckTests(ToolDBTestCase):
    def use_prices(self, handler):
        env = patch.dict(os.environ, {"ITAD_API_KEY": "fixture-key"})
        env.start()
        self.addCleanup(env.stop)
        client = httpx.AsyncClient
        transport = httpx.MockTransport(handler)

        def make_client(**kwargs):
            return client(transport=transport, **kwargs)

        http = patch("gamelib_mcp.data.itad.httpx.AsyncClient", side_effect=make_client)
        http.start()
        self.addCleanup(http.stop)

    async def game_on(self, name, platform):
        game_id = await upsert_game(None, name, match_existing_by_name=False)
        await upsert_game_platform(game_id, platform)

    async def test_only_wanted_missing_comparable_copies_count(self):
        await self.game_on("Already Owned", "steam")
        await self.game_on("Played Only", "ps5")
        await self.game_on("Catalog Only", "romm")

        def handler(request):
            self.assertEqual(request.headers["ITAD-API-Key"], "fixture-key")
            if request.method == "GET":
                title = request.url.params["title"]
                return httpx.Response(200, json=[{"id": title, "title": title}])
            self.assertEqual(request.url.params["country"], "FR")
            return httpx.Response(
                200,
                json=[
                    {
                        "id": title,
                        "deals": [
                            {
                                "shop": {"name": "GOG"},
                                "price": {"amount": 1, "currency": "EUR"},
                            },
                            {
                                "shop": {"name": "Steam"},
                                "price": {"amount": 2, "currency": "USD"},
                            },
                            {
                                "shop": {"name": "Steam"},
                                "price": {"amount": 6, "currency": "EUR"},
                            },
                        ],
                    }
                    for title in json.loads(request.content)
                ],
            )

        self.use_prices(handler)
        result = await check_bundle(
            [
                BundleGame(title="Already Owned", activation="steam"),
                BundleGame(title="Played Only", activation="steam"),
                BundleGame(title="Catalog Only", wanted=False),
            ],
            4,
            "EUR",
            "FR",
        )
        owned, played, catalog = result["items"]
        self.assertEqual(owned["ownership"], "owned")
        self.assertEqual(played["ownership"], "not_verified")
        self.assertTrue(played["playstation_played"])
        self.assertEqual(played["standalone_offer"]["activation"], ("steam",))
        self.assertTrue(catalog["romm_available"])
        self.assertEqual(result["standalone_total"], 6)
        self.assertEqual(result["bundle_savings"], 2)

    async def test_different_edition_and_ambiguous_prices_dont_produce_savings(self):
        await self.game_on("Example", "steam")

        def handler(request):
            self.assertEqual(request.method, "GET")
            return httpx.Response(
                200,
                json=[
                    {"id": "base", "title": "Example"},
                    {"id": "a", "title": "Example Deluxe Edition"},
                    {"id": "b", "title": "Example Deluxe Edition"},
                ],
            )

        self.use_prices(handler)
        result = await check_bundle(
            [BundleGame(title="Example Deluxe Edition")], 5, "EUR", "FR"
        )
        self.assertEqual(result["items"][0]["ownership"], "not_verified")
        self.assertEqual(result["items"][0]["price_status"], "ambiguous_title")
        self.assertIsNone(result["standalone_total"])
        self.assertIsNone(result["bundle_savings"])

    async def test_duplicate_titles_rejected_before_price_lookup(self):
        with self.assertRaisesRegex(ToolError, "distinct title"):
            await check_bundle(
                [BundleGame(title="Foo"), BundleGame(title="foo ")], 5, "EUR", "FR"
            )
