"""RomM collection tools against a fixture matching the 5.4.1 API."""

import json
import os
import unittest
from unittest.mock import patch

import httpx
from fastmcp.exceptions import ToolError

from gamelib_mcp.data import romm_collections as collections


class RommCollectionsTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        env = patch.dict(
            os.environ,
            {
                "ROMM_BASE_URL": "https://romm.example.test",
                "ROMM_API_TOKEN": "fixture-catalog-token",
                "ROMM_COLLECTION_API_TOKEN": "fixture-collection-token",
            },
        )
        env.start()
        self.addCleanup(env.stop)

    def serve(self, handler):
        client = httpx.AsyncClient
        transport = httpx.MockTransport(handler)

        def make_client(**kwargs):
            return client(transport=transport, **kwargs)

        client_patch = patch.object(
            collections.httpx, "AsyncClient", side_effect=make_client
        )
        client_patch.start()
        self.addCleanup(client_patch.stop)
        return client_patch

    @staticmethod
    def collection(members, collection_id=7):
        return {
            "id": collection_id,
            "name": "Fixture",
            "rom_ids": members,
            "is_public": False,
        }

    async def test_list_and_inspect_are_capped_with_true_counts(self):
        def handler(request):
            self.assertEqual(request.method, "GET")
            if request.url.path.endswith("/7"):
                return httpx.Response(200, json=self.collection([1, 2, 3]))
            self.assertEqual(request.url.path, "/api/collections/")
            return httpx.Response(
                200, json=[self.collection([1, 2, 3]), self.collection([], 8)]
            )

        self.serve(handler)
        result = await collections.list_romm_collections(None, 1, 0)
        self.assertEqual(result["total"], 2)
        self.assertTrue(result["truncated"])
        self.assertEqual(
            result["items"],
            [
                {"id": 7, "name": "Fixture", "rom_count": 3, "is_public": False},
            ],
        )
        result = await collections.list_romm_collections(7, 1, 1)
        self.assertEqual(result["rom_ids"], [2])
        self.assertEqual(result["total"], 3)
        self.assertTrue(result["truncated"])

    async def test_create_private_and_edit_use_membership_deltas(self):
        members = {99}

        def handler(request):
            self.assertEqual(
                request.headers["Authorization"], "Bearer fixture-collection-token"
            )
            if request.url.path == "/api/collections/":
                self.assertEqual(request.method, "POST")
                self.assertEqual(request.url.params["is_public"], "false")
                self.assertIn(b'name="name"', request.content)
                self.assertIn(b"Fixture", request.content)
                return httpx.Response(201, json=self.collection([]))

            self.assertEqual(request.url.path, "/api/collections/7/roms")
            ids = json.loads(request.content)["rom_ids"]
            if request.method == "POST":
                self.assertEqual(ids, [1, 2])
                members.update(ids)
            else:
                self.assertEqual(request.method, "DELETE")
                self.assertEqual(ids, [1])
                members.difference_update(ids)
            return httpx.Response(200, json=self.collection(sorted(members)))

        self.serve(handler)
        created = await collections.create_romm_collection(" Fixture ", [1, 2, 1])
        self.assertEqual(created["collection"]["id"], 7)
        self.assertEqual(created["rom_ids"], [1, 2])
        self.assertEqual(members, {1, 2, 99})
        await collections.edit_romm_collection(7, "remove", [1])
        await collections.edit_romm_collection(7, "remove", [1])
        self.assertEqual(members, {2, 99})

    async def test_create_reports_id_if_membership_fails_and_does_not_retry(self):
        paths = []

        def handler(request):
            paths.append(request.url.path)
            if len(paths) == 1:
                return httpx.Response(201, json=self.collection([]))
            return httpx.Response(403, text="fixture-collection-token")

        self.serve(handler)
        with self.assertRaisesRegex(ToolError, "created collection 7") as error:
            await collections.create_romm_collection("Fixture", [1])
        self.assertNotIn("fixture-collection-token", str(error.exception))
        self.assertEqual(paths, ["/api/collections/", "/api/collections/7/roms"])

    async def test_writes_never_fall_back_to_catalog_token(self):
        with (
            patch.dict(os.environ, {"ROMM_COLLECTION_API_TOKEN": ""}),
            patch.object(collections.httpx, "AsyncClient") as client,
            self.assertRaisesRegex(ToolError, "ROMM_COLLECTION_API_TOKEN"),
        ):
            await collections.edit_romm_collection(7, "add", [1])
        client.assert_not_called()

    async def test_invalid_input_is_rejected_before_creating_collection(self):
        with (
            patch.object(collections.httpx, "AsyncClient") as client,
            self.assertRaisesRegex(ToolError, "exact RomM ROM IDs"),
        ):
            await collections.create_romm_collection("Fixture", [0])
        client.assert_not_called()
