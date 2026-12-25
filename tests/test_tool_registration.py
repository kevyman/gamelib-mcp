"""Freezes the MCP tool surface: names + parameter schemas.

This is the compatibility tripwire for the restructuring work — any later step
that changes a tool name, drops a parameter, or alters required-ness will fail
here. Description assertions stay limited to known regressions.
"""

import asyncio
import contextlib
import json
import unittest
from unittest.mock import patch

from conftest import DEADLOCK_TIMEOUT, make_client

from gamelib_mcp import main
from gamelib_mcp.data.purchases import PURCHASE_SOURCES

EXPECTED_TOOLS = {
    # --- reads ---------------------------------------------------------------
    "search_games": {
        "params": {
            "query", "queries", "limit", "offset", "platform", "series",
            "response_format", "limit_per_query",
        },
        "required": set(),
    },
    "get_library_stats": {
        "params": {
            "filter", "max_hltb_hours", "min_metacritic", "min_opencritic",
            "protondb_tier", "sort_by", "limit", "offset", "platform",
            "response_format", "tags", "genres", "series", "content",
        },
        "required": set(),
    },
    "get_game_detail": {
        "params": {"name", "appid", "game_id", "items", "enrich", "media"},
        "required": set(),
    },
    "discover_games": {
        "params": {
            "vibes", "sort_by", "max_hltb_hours", "min_score", "unplayed_only",
            "protondb_min_tier", "limit", "offset", "response_format",
        },
        "required": set(),
    },
    "get_ratings": {
        "params": {"source", "min_score", "sort_by", "limit", "offset", "response_format"},
        "required": set(),
    },
    "get_stats": {
        "params": {
            "report", "platform", "year", "purchase_source", "counting_mode",
            "kind", "min_games", "include_games", "verdict", "limit", "offset",
        },
        "required": {"report"},
    },
    "get_play_history": {
        "params": {"days", "start_date", "end_date", "platform", "limit"},
        "required": set(),
    },
    "get_assessment_context": {
        "params": {
            "name", "appid", "game_id", "tags", "steam_positive_pct",
            "steam_total_reviews", "steam_recent_positive_pct",
            "steam_recent_total_reviews", "early_access",
        },
        "required": set(),
    },
    "get_skill": {
        "params": {"skill", "path"},
        "required": set(),
    },
    "get_wishlist": {
        "params": {
            "platform", "with_prices", "max_price", "min_cut_pct", "refresh",
            "preference_override_ratio", "limit", "offset", "exclude_owned_elsewhere",
        },
        "required": set(),
    },
    "discover_series_gaps": {
        "params": {
            "kind", "min_owned", "limit", "include_unreleased", "refresh_cache",
            "include_unavailable",
        },
        "required": set(),
    },
    "query_library": {"params": {"sql", "row_limit"}, "required": set()},
    "get_sync_status": {"params": set(), "required": set()},
    "get_integration_status": {
        "params": {"platforms", "verbose", "force_refresh"},
        "required": set(),
    },
    # --- writes: single + bulk (items=) --------------------------------------
    "rate_game": {
        "params": {"name", "game_id", "score", "review_text", "items", "dry_run"},
        "required": set(),
    },
    "add_game_to_platform": {
        "params": {
            "name", "platform", "game_id", "identifier_type", "identifier_value",
            "playtime_minutes", "owned", "acquired_at", "price_paid",
            "price_currency", "purchase_source", "bundle_name", "delisted",
            "unowned_at", "push_to_store", "wishlist_source", "items", "dry_run",
        },
        "required": set(),
    },
    "update_game": {
        "params": {
            "name", "game_id", "new_name", "sort_name", "release_date", "genres",
            "tags", "features", "short_description", "hltb_main", "hltb_extra",
            "hltb_complete", "is_farmed", "completion_status", "content_type",
            "parent_game_id", "parent_name", "cover_image_id", "igdb_id",
            "igdb_platforms", "clear_overrides", "items", "dry_run",
        },
        "required": set(),
    },
    "set_playtime": {
        "params": {
            "name", "game_id", "platform", "playtime_minutes", "last_played",
            "clear", "create_platform_row", "items", "dry_run",
        },
        "required": set(),
    },
    "set_acquisition": {
        "params": {
            "name", "game_id", "platform", "acquired_at", "price_paid",
            "price_currency", "purchase_source", "bundle_name", "clear",
            "create_platform_row", "items", "overwrite", "create_missing", "dry_run",
        },
        "required": set(),
    },
    "record_assessment": {
        "params": {
            "name", "appid", "game_id", "verdict", "assessed_at", "summary",
            "craft_adjusted", "craft_positive_pct", "review_count",
            "recent_trajectory", "opencritic_score", "fit_call",
            "anchors_cited", "flags", "price_seen", "price_currency",
            "price_platform", "target_price", "instead_game_id", "steam_appid",
            "context", "skill", "skill_version", "model",
            "elevator_pitch", "for_you_if", "not_for_you_if", "comparisons",
            "why_care", "craft_note", "story", "items",
        },
        "required": set(),
    },
    "void_assessment": {
        "params": {"assessment_id"},
        "required": {"assessment_id"},
    },
    "merge_games": {
        "params": {"source_game_id", "target_game_id", "items", "dry_run"},
        "required": set(),
    },
    "delete_game": {"params": {"name", "game_id", "confirm", "items"}, "required": set()},
    # --- writes: single-purpose ----------------------------------------------
    "sync": {"params": {"targets", "platforms"}, "required": set()},
    "check_library": {
        "params": {
            "checks", "include_network", "limit_per_check", "apply", "options",
            "list_checks", "suppress", "unsuppress",
        },
        "required": set(),
    },
    "split_game": {
        "params": {"source_game_id", "platform", "identifier_values", "new_name", "dry_run"},
        "required": {"source_game_id", "platform", "identifier_values"},
    },
    "set_hardware_preference": {"params": {"platforms"}, "required": {"platforms"}},
    "set_switch2_playtime_baseline": {
        "params": {"name", "game_id", "total_hours", "application_id", "dry_run"},
        "required": set(),
    },
    "split_bundle_acquisition": {
        "params": {
            "bundle_name", "platform", "games", "total_price", "price_currency",
            "acquired_at", "purchase_source", "create_missing", "overwrite", "dry_run",
        },
        "required": {"bundle_name", "platform", "games"},
    },
    "import_purchases": {
        "params": {
            "sources", "dry_run", "overwrite", "create_platform_rows", "create_missing",
        },
        "required": set(),
    },
    "list_romm_collections": {"params": {"collection_id", "limit", "offset"}, "required": set()},
    "create_romm_collection": {"params": {"name", "rom_ids"}, "required": {"name", "rom_ids"}},
    "edit_romm_collection": {
        "params": {"collection_id", "action", "rom_ids"},
        "required": {"collection_id", "action", "rom_ids"},
    },
    "create_session_ingest_link": {"params": {"provider"}, "required": {"provider"}},
    # --- scrape-config admin --------------------------------------------------
    "get_scrape_config": {"params": {"provider", "diagnose"}, "required": {"provider"}},
    "manage_scrape_config": {
        "params": {"provider", "action", "config", "note", "version"},
        "required": {"provider", "action"},
    },
}

EXPECTED_ANNOTATIONS = {
    "search_games": {"read_only_hint": True, "idempotent_hint": True},
    "get_library_stats": {"read_only_hint": True, "idempotent_hint": True},
    "get_game_detail": {"read_only_hint": True, "idempotent_hint": True},
    "discover_games": {"read_only_hint": True, "idempotent_hint": True},
    "get_ratings": {"read_only_hint": True, "idempotent_hint": True},
    "get_stats": {"read_only_hint": True, "idempotent_hint": True},
    "get_play_history": {"read_only_hint": True, "idempotent_hint": True},
    # Pure DB read — craft/fit inputs the caller can't compute locally come in
    # as parameters (web-searched review counts), never fetched here.
    "get_assessment_context": {"read_only_hint": True, "idempotent_hint": True},
    # Serves the skills/ text from disk — the tool twin of the skill://
    # resources for hosts whose model can't call resources/read (claude.ai).
    "get_skill": {"read_only_hint": True, "idempotent_hint": True},
    # Absorbing get_wishlist_deals made this open-world: with_prices=True
    # live-fetches ITAD/DekuDeals. Still read-only.
    "get_wishlist": {"read_only_hint": True, "idempotent_hint": True, "open_world_hint": True},
    "discover_series_gaps": {
        "read_only_hint": True,
        "idempotent_hint": True,
        "open_world_hint": True,
    },
    "query_library": {"read_only_hint": True, "idempotent_hint": True},
    "get_sync_status": {"read_only_hint": True, "idempotent_hint": True},
    "get_integration_status": {"read_only_hint": True, "idempotent_hint": True},
    "rate_game": {"read_only_hint": False, "idempotent_hint": True},
    "add_game_to_platform": {"read_only_hint": False, "idempotent_hint": True},
    "update_game": {"read_only_hint": False, "idempotent_hint": True},
    "set_playtime": {"read_only_hint": False, "idempotent_hint": True},
    "set_acquisition": {"read_only_hint": False, "idempotent_hint": True},
    # A same-day re-record replaces that day's row, so repeating the call is a
    # no-op rather than a second verdict — idempotent, and it destroys nothing.
    "record_assessment": {"read_only_hint": False, "idempotent_hint": True},
    # The void HARD-deletes one row, so a repeat call errors ("not found")
    # rather than being a no-op — the reason it is not a record_assessment mode.
    "void_assessment": {
        "read_only_hint": False,
        "idempotent_hint": False,
        "destructive_hint": True,
    },
    "merge_games": {"read_only_hint": False, "idempotent_hint": False, "destructive_hint": True},
    "delete_game": {"read_only_hint": False, "idempotent_hint": False, "destructive_hint": True},
    "sync": {"read_only_hint": False, "idempotent_hint": True, "open_world_hint": True},
    "check_library": {
        "read_only_hint": False,
        "idempotent_hint": True,
        "open_world_hint": True,
    },
    "split_game": {"read_only_hint": False, "idempotent_hint": False, "destructive_hint": True},
    "set_hardware_preference": {"read_only_hint": False, "idempotent_hint": True},
    "set_switch2_playtime_baseline": {"read_only_hint": False, "idempotent_hint": True},
    "split_bundle_acquisition": {"read_only_hint": False, "idempotent_hint": True},
    "import_purchases": {
        "read_only_hint": False,
        "idempotent_hint": True,
        "open_world_hint": True,
    },
    # Non-idempotent (every call mints a fresh nonce) but destroys nothing:
    # outstanding links die by TTL, never by a later mint.
    "list_romm_collections": {
        "read_only_hint": True, "idempotent_hint": True, "open_world_hint": True,
    },
    "create_romm_collection": {
        "read_only_hint": False, "idempotent_hint": False, "destructive_hint": False,
        "open_world_hint": True,
    },
    "edit_romm_collection": {
        "read_only_hint": False, "idempotent_hint": True, "destructive_hint": True,
        "open_world_hint": True,
    },
    "create_session_ingest_link": {
        "read_only_hint": False,
        "idempotent_hint": False,
        "destructive_hint": False,
    },
    # diagnose=True live-fetches the provider page, so the merged read tool is
    # open-world; it stays read-only because neither mode writes.
    "get_scrape_config": {"read_only_hint": True, "idempotent_hint": True, "open_world_hint": True},
    # Takes the strictest of the three actions it absorbs: each rollback walks
    # back one more version, so a retry is not a no-op.
    "manage_scrape_config": {
        "read_only_hint": False,
        "idempotent_hint": False,
        "destructive_hint": True,
    },
}

# search_games keeps the paginated envelope in `query` mode (its `queries` mode
# answers under results_by_query); get_stats carries it for report="series".
PAGINATED_OUTPUTS = {
    "search_games",
    "get_library_stats",
    "discover_games",
    "get_ratings",
    "get_stats",
}


class ToolRegistrationTests(unittest.IsolatedAsyncioTestCase):
    async def _tools(self):
        tools = await main.mcp.list_tools()
        return {t.name: t for t in tools}

    async def test_exact_tool_names(self):
        tools = await self._tools()
        self.assertEqual(set(tools), set(EXPECTED_TOOLS))

    async def test_tool_count_is_36(self):
        tools = await self._tools()
        self.assertEqual(len(tools), 36)

    async def test_parameter_names_and_required(self):
        tools = await self._tools()
        for name, expected in EXPECTED_TOOLS.items():
            with self.subTest(tool=name):
                schema = tools[name].parameters
                props = set(schema.get("properties", {}))
                required = set(schema.get("required", []))
                self.assertEqual(props, expected["params"])
                self.assertEqual(required, expected["required"])

    async def test_all_tools_have_expected_annotations(self):
        tools = await self._tools()
        for name, expected in EXPECTED_ANNOTATIONS.items():
            with self.subTest(tool=name):
                annotations = tools[name].annotations
                self.assertIsNotNone(annotations)
                for field, value in expected.items():
                    self.assertEqual(getattr(annotations, field), value)

    async def test_server_identity_metadata(self):
        # Implementation metadata (spec 2025-11-25): hosts label the connector
        # from version/website_url/icons in the initialize result. The icon
        # must stay a self-contained data: URI — the same no-external-fetch
        # rule as the apps.py widget.
        self.assertTrue(main.mcp.version)
        self.assertEqual(str(main.mcp.website_url), "https://github.com/kevyman/gamelib-mcp")
        icons = main.mcp.icons
        self.assertEqual(len(icons), 1)
        self.assertTrue(icons[0].src.startswith("data:image/svg+xml;base64,"))
        self.assertEqual(icons[0].mime_type, "image/svg+xml")

    async def test_all_tools_have_output_schema(self):
        tools = await self._tools()
        for name, tool in tools.items():
            with self.subTest(tool=name):
                self.assertIsNotNone(tool.output_schema)
                self.assertNotEqual(tool.output_schema, {})

    async def test_paginated_tools_have_named_output_properties(self):
        tools = await self._tools()
        for name in PAGINATED_OUTPUTS:
            with self.subTest(tool=name):
                props = set(tools[name].output_schema.get("properties", {}))
                self.assertIn("results", props)
                self.assertIn("total_matches", props)
                self.assertIn("has_more", props)

    async def test_check_library_description_lists_every_check_id(self):
        from gamelib_mcp.tools.checks import CHECKS

        tools = await self._tools()
        description = tools["check_library"].description
        for check_id in CHECKS:
            with self.subTest(check_id=check_id):
                self.assertIn(check_id, description)

    async def test_set_acquisition_lists_the_whole_purchase_source_vocabulary(self):
        # The description is the only place a caller learns the closed
        # vocabulary; a value missing there (key_reseller was) is a value no
        # caller sends, and vendor names must be said to normalize onto it.
        description = (await self._tools())["set_acquisition"].description
        for source in sorted(PURCHASE_SOURCES):
            with self.subTest(source=source):
                self.assertRegex(description, rf"\b{source}\b")
        self.assertIn("vendor names normalize onto it", description)

    def test_server_instructions_include_discovery_workflow(self):
        instructions = main.mcp.instructions
        self.assertIn('sync(targets=["ratings"])', instructions)
        self.assertIn("rate_game", instructions)
        self.assertIn("discover_games", instructions)
        self.assertIn("concise", instructions)
        self.assertIn("offset", instructions)

    def test_server_instructions_advertise_the_bulk_items_convention(self):
        # The merged tools are only a win if a client knows to reach for
        # items=[...] instead of looping single calls (ADR 0004).
        self.assertIn("items=[...]", main.mcp.instructions)


class SchemaBudgetTests(unittest.IsolatedAsyncioTestCase):
    """The schema-side twin of ResponseSizeGuardTests (test_tool_dispatch.py).

    ADR 0004 capped every RESPONSE field that scales with library size, but
    left the schema side unbudgeted, and it grew: measured 2026-09-01 at
    171,823 payload bytes / 77,731 description chars across 33 tools. Schema
    is nominally paid once per connect — but for a hosted connector the tool
    definitions ride in the model's context on EVERY turn of every
    conversation, so an unbudgeted description is a per-turn tax.

    The 2026-09-01 amendment trimmed descriptions to 53,258 chars / 146,434
    payload bytes and moved record_assessment's field-level authoring rules
    into skills/game-quality/recording.md (ADR 0006: methodology lives with
    the skill, not on the wire). The 2026-10-03 widget-UX pass (spec §2.3)
    rewrote the eight largest descriptions as when-to-call / what-comes-back /
    call-time rules only, moving rationale to skills/ and docs/patterns/:
    47,420 chars / 141,562 payload bytes. These caps sit ~5% above that, so
    ordinary editing is free and a new tool or a docstring that grows back into
    prose fails here instead of silently costing every turn.

    Output schemas are inside the payload cap but have no cap of their own:
    whether hosts forward outputSchema to the model is unmeasured (see the
    amendment's open question). Measure before optimizing that slice.

    2026-10-07 FastMCP 4 / SDK v2 re-baseline: 47,516 chars / 141,804 bytes.
    """

    # Whole serialized tools/list payload, json.dumps(separators=(",", ":")).
    MAX_TOTAL_PAYLOAD_BYTES = 148_900  # achieved 141,804 (2026-10-07)
    # Sum of every tool description (chars, as the model reads them).
    MAX_TOTAL_DESCRIPTION_CHARS = 49_900  # achieved 47,516 (2026-10-07)
    # No single tool may hold a disproportionate share of that budget.
    MAX_TOOL_DESCRIPTION_CHARS = 2_890  # largest: get_stats, 2,755 (2026-10-07)
    MAX_TOOL_PAYLOAD_BYTES = 9_970  # largest: get_stats, 9,497 (2026-10-07)

    async def _serialized(self) -> dict[str, tuple[int, int]]:
        """Per tool: (serialized payload bytes, description chars)."""
        tools = await main.mcp.list_tools()
        sizes = {}
        for tool in tools:
            # by_alias: SDK v2 models dump snake_case field names otherwise;
            # the wire (and so the model's context) carries inputSchema/_meta.
            dumped = tool.to_mcp_tool().model_dump(mode="json", exclude_none=True, by_alias=True)
            payload = json.dumps(dumped, separators=(",", ":"))
            sizes[dumped["name"]] = (len(payload), len(dumped.get("description") or ""))
        return sizes

    async def test_total_payload_within_budget(self):
        sizes = await self._serialized()
        total = sum(payload for payload, _ in sizes.values())
        self.assertLessEqual(
            total,
            self.MAX_TOTAL_PAYLOAD_BYTES,
            f"tools/list payload is {total} bytes, over the "
            f"{self.MAX_TOTAL_PAYLOAD_BYTES} budget",
        )

    async def test_total_description_chars_within_budget(self):
        sizes = await self._serialized()
        total = sum(description for _, description in sizes.values())
        self.assertLessEqual(
            total,
            self.MAX_TOTAL_DESCRIPTION_CHARS,
            f"tool descriptions total {total} chars, over the "
            f"{self.MAX_TOTAL_DESCRIPTION_CHARS} budget",
        )

    async def test_no_tool_description_over_cap(self):
        for name, (_, description) in (await self._serialized()).items():
            with self.subTest(tool=name):
                self.assertLessEqual(
                    description,
                    self.MAX_TOOL_DESCRIPTION_CHARS,
                    f"{name}'s description is {description} chars, over the "
                    f"{self.MAX_TOOL_DESCRIPTION_CHARS} per-tool cap — move "
                    f"methodology to a skill file (get_skill) or cut prose "
                    f"that restates the schema",
                )

    async def test_no_tool_payload_over_cap(self):
        for name, (payload, _) in (await self._serialized()).items():
            with self.subTest(tool=name):
                self.assertLessEqual(
                    payload,
                    self.MAX_TOOL_PAYLOAD_BYTES,
                    f"{name} serializes to {payload} bytes, over the "
                    f"{self.MAX_TOOL_PAYLOAD_BYTES} per-tool cap",
                )


@contextlib.asynccontextmanager
async def _noop_lifespan(server):
    """Stand-in for lifecycle.lifespan: no refresh, no enrichment, no loop."""
    yield {}


class CacheHintTests(unittest.IsolatedAsyncioTestCase):
    """tools/list carries the cache hint on 2026-07-28 only (both eras served)."""

    async def _raw_tools_list(self, mode: str):
        with patch.object(main.mcp, "_lifespan", _noop_lifespan):
            async with make_client(main.mcp, mode) as client:
                return await asyncio.wait_for(
                    client.list_tools_mcp(cache_mode="bypass"), timeout=DEADLOCK_TIMEOUT
                )

    async def test_modern_era_tools_list_carries_public_one_hour_hint(self):
        result = await self._raw_tools_list("auto")
        self.assertEqual(main.TOOLS_LIST_CACHE_TTL_SECONDS, 3600)
        self.assertEqual(result.ttl_ms, 3_600_000)
        self.assertEqual(result.cache_scope, "public")
        self.assertLessEqual({"ttl_ms", "cache_scope"}, result.model_fields_set)

    async def test_legacy_era_tools_list_carries_no_hint(self):
        # The SDK model fills defaults (0 / "private") for absent fields, so
        # "not on the wire" is "not in model_fields_set".
        result = await self._raw_tools_list("legacy")
        self.assertTrue(result.tools)
        self.assertNotIn("ttl_ms", result.model_fields_set)
        self.assertNotIn("cache_scope", result.model_fields_set)


if __name__ == "__main__":
    unittest.main()
