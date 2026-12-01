"""Tests for the read-only RomM library provider."""

import os
from unittest.mock import patch

import httpx
from conftest import ToolDBTestCase

from gamelib_mcp.data.db import get_db
from gamelib_mcp.data.romm import sync_romm


class RommSyncTests(ToolDBTestCase):
    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        env = patch.dict(os.environ, {
            "ROMM_BASE_URL": "https://romm.example.test/",
            "ROMM_API_TOKEN": "fixture-token",
        })
        env.start()
        self.addCleanup(env.stop)

    def mock_server(self, handler) -> None:
        client = httpx.AsyncClient
        transport = httpx.MockTransport(handler)

        def make_client(**kwargs):
            return client(transport=transport, **kwargs)

        mock = patch("gamelib_mcp.data.romm.httpx.AsyncClient", side_effect=make_client)
        mock.start()
        self.addCleanup(mock.stop)

    async def test_paginated_sync_preserves_distinct_ids_and_is_idempotent(self):
        offsets = []

        def handler(request):
            self.assertEqual(request.method, "GET")
            self.assertEqual(request.url.path, "/api/roms")
            self.assertEqual(request.headers["Authorization"], "Bearer fixture-token")
            self.assertEqual(request.url.params["group_by_meta_id"], "false")
            offset = int(request.url.params["offset"])
            offsets.append(offset)
            return httpx.Response(200, json={
                "total": 2,
                "items": [{"id": offset + 1, "name": None, "fs_name_no_ext": "Same title"}],
            })

        self.mock_server(handler)
        self.assertEqual(await sync_romm(), {"added": 2, "matched": 0, "skipped": 0})
        self.assertEqual(await sync_romm(), {"added": 0, "matched": 2, "skipped": 0})
        self.assertEqual(offsets, [0, 1, 0, 1])
        async with get_db() as db:
            rows = await db.execute_fetchall(
                """SELECT g.name, gp.last_seen_in_source, gpi.identifier_value
                   FROM games g JOIN game_platforms gp ON gp.game_id = g.id
                   JOIN game_platform_identifiers gpi ON gpi.game_platform_id = gp.id
                   WHERE gp.platform = 'romm'
                   ORDER BY gpi.identifier_value"""
            )
        self.assertEqual([(row["name"], row["identifier_value"]) for row in rows], [
            ("Same title", "1"), ("Same title", "2"),
        ])
        self.assertTrue(all(row["last_seen_in_source"] for row in rows))

    async def test_second_page_auth_failure_does_not_import_partial_catalog(self):
        def handler(request):
            if request.url.params["offset"] == "0":
                return httpx.Response(200, json={
                    "total": 2, "items": [{"id": 1, "name": "First game"}],
                })
            return httpx.Response(403, text="fixture-token")

        self.mock_server(handler)
        result = await sync_romm()
        self.assertEqual(result["sync_status"], "failed")
        self.assertEqual(result["error_classification"], "auth_stale")
        self.assertNotIn("fixture-token", result["error_summary"])
        async with get_db() as db:
            row = await db.execute_fetchone("SELECT COUNT(*) AS n FROM games")
        self.assertEqual(row["n"], 0)

    async def test_missing_token_is_unconfigured_without_network(self):
        with (
            patch.dict(os.environ, {"ROMM_API_TOKEN": ""}),
            patch("gamelib_mcp.data.romm._fetch_library") as fetch,
        ):
            result = await sync_romm()
        self.assertEqual(result["sync_status"], "unconfigured")
        fetch.assert_not_called()
