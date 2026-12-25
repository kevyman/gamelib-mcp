import asyncio
import contextlib
import logging
import os
import unittest
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, Mock, patch

import httpx
from conftest import DEADLOCK_TIMEOUT, ToolDBTestCase

from gamelib_mcp import lifecycle
from gamelib_mcp.data import db as db_module
from gamelib_mcp.lifecycle import (
    _drain_background_enrich_reruns,
    _ensure_periodic_refresh_loop,
    _ensure_startup_refresh,
    _run_periodic_refresh_loop,
    _run_startup_refresh,
    _schedule_background_enrich,
    lifespan,
)
from gamelib_mcp.tools import admin as admin_tools


async def _never_finishes() -> None:
    """Stand-in for a refresh task that is still running.

    The duplicate-task guards under test only care that the stored task is not
    done. A timed sleep would have to outlast everything the test does after
    creating it, which on a loaded machine it does not — so the task quietly
    completes and the guard sees no running refresh to skip. Never finishing is
    the property being asserted; the caller cancels it.
    """
    await asyncio.Event().wait()


@contextlib.contextmanager
def _stub_sync_side_effects():
    """Neutralize everything run_library_sync does besides the platform syncs.

    These tests are about worker behavior and run without a configured temp DB,
    so the sync's bookkeeping has to be stubbed. Stubbing only the meta writes
    left three real side effects running against the session-default database:
    the play-history snapshot, the wishlist fulfillment sweep, and — the one
    that bites — a genuine background-enrichment task, created on the test's own
    event loop and still running when that loop closes. Its aiosqlite worker
    then tries to hand a result back to a closed loop and dies with
    "Event loop is closed"; the sync swallows every one of those failures, so
    the test passes and only an unhandled-thread-exception warning shows it
    happened at all. That is the same leaked-worker shape that hung CI.
    """
    with (
        patch("gamelib_mcp.tools.admin._mark_sync_started", AsyncMock()),
        patch("gamelib_mcp.tools.admin.record_platform_sync_outcome", AsyncMock()),
        patch("gamelib_mcp.data.db.set_meta_many", AsyncMock()),
        # Returns 0 so results still carry the play_history_rows the real call
        # would have added for a platform with nothing new to snapshot.
        patch("gamelib_mcp.tools.admin.record_play_history_snapshots", AsyncMock(return_value=0)),
        patch("gamelib_mcp.tools.admin.clear_fulfilled_wishlist_entries", AsyncMock()),
        patch("gamelib_mcp.tools.admin._schedule_background_enrich", AsyncMock()),
    ):
        yield


class StartupSyncTests(unittest.IsolatedAsyncioTestCase):
    async def asyncTearDown(self) -> None:
        import gamelib_mcp.lifecycle as main_module

        task = main_module._LIBRARY_REFRESH_TASK
        if task is not None and not task.done():
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
        main_module._LIBRARY_REFRESH_TASK = None

        periodic_task = getattr(main_module, "_PERIODIC_REFRESH_TASK", None)
        if periodic_task is not None and not periodic_task.done():
            periodic_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await periodic_task
        main_module._PERIODIC_REFRESH_TASK = None
        enrich_task = getattr(main_module, "_ENRICHMENT_TASK", None)
        if enrich_task is not None and not enrich_task.done():
            enrich_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await enrich_task
        main_module._ENRICHMENT_TASK = None
        main_module._ENRICHMENT_RERUN_REQUESTED = False

    async def test_stale_startup_schedules_background_refresh(self) -> None:
        stale_at = (datetime.now(UTC) - timedelta(hours=12)).isoformat()

        with (
            patch("gamelib_mcp.data.db.init_db", AsyncMock()),
            patch("gamelib_mcp.data.db.clear_all_enrichment_claims", AsyncMock()),
            patch("gamelib_mcp.data.db.get_meta", AsyncMock(return_value=stale_at)),
            patch("gamelib_mcp.data.db.set_meta", AsyncMock()),
            patch("gamelib_mcp.lifecycle._ensure_startup_refresh", AsyncMock()) as mock_ensure_refresh,
            patch("gamelib_mcp.lifecycle._run_background_enrich", AsyncMock()),
        ):
            async with lifespan(object()):
                pass

        mock_ensure_refresh.assert_awaited_once()

    async def test_lock_creation_is_deferred_to_the_running_loop(self) -> None:
        # An asyncio.Lock built at import time binds to whatever loop happens to
        # be current, which is why these live in per-loop registries instead:
        # nothing is bound until a coroutine on this loop asks, and the lock it
        # gets is then reused for that loop.
        loop = asyncio.get_running_loop()
        for registry, accessor in (
            (lifecycle._LIBRARY_REFRESH_LOCKS, lifecycle._get_library_refresh_lock),
            (lifecycle._PERIODIC_REFRESH_LOCKS, lifecycle._get_periodic_refresh_lock),
            (lifecycle._ENRICHMENT_LOCKS, lifecycle._get_enrichment_lock),
        ):
            self.assertIsNone(registry.get(loop))
            lock = accessor()
            self.assertIsInstance(lock, asyncio.Lock)
            self.assertIs(registry.get(loop), lock)
            self.assertIs(accessor(), lock)

    async def test_run_startup_refresh_records_success_state(self) -> None:
        refresh_result = {"steam": {"games_upserted": 3, "synced_at": "2026-04-07T00:00:00+00:00"}}

        with (
            patch("gamelib_mcp.data.db.set_meta_many", AsyncMock()) as mock_set_meta_many,
            patch("gamelib_mcp.lifecycle._admin_refresh_library", AsyncMock(return_value=refresh_result)),
            patch("gamelib_mcp.lifecycle._drain_background_enrich_reruns", AsyncMock()) as mock_drain,
        ):
            await _run_startup_refresh()

        self.assertEqual(len(mock_set_meta_many.await_args_list), 2)
        started = mock_set_meta_many.await_args_list[0].args[0]
        finished = mock_set_meta_many.await_args_list[1].args[0]
        self.assertEqual(started["library_sync_status"], "in_progress")
        self.assertIsNone(started["library_sync_error"])
        self.assertEqual(finished["library_sync_status"], "idle")
        self.assertIsNone(finished["library_sync_error"])
        self.assertIn("library_sync_finished_at", finished)
        mock_drain.assert_awaited_once()

    async def test_run_startup_refresh_runs_deal_alerts_when_configured(self) -> None:
        refresh_result = {"steam": {"games_upserted": 1, "synced_at": "2026-09-02T00:00:00+00:00"}}
        alerts = AsyncMock(return_value={"configured": True, "sent": 2})

        with (
            patch("gamelib_mcp.data.db.set_meta_many", AsyncMock()),
            patch("gamelib_mcp.lifecycle._admin_refresh_library", AsyncMock(return_value=refresh_result)),
            patch("gamelib_mcp.lifecycle._drain_background_enrich_reruns", AsyncMock()),
            patch("gamelib_mcp.deal_alerts.is_deal_alerts_configured", return_value=True),
            patch("gamelib_mcp.deal_alerts.run_deal_alerts", alerts),
        ):
            result = await _run_startup_refresh()

        alerts.assert_awaited_once()
        self.assertEqual(result, refresh_result)

    async def test_run_startup_refresh_skips_deal_alerts_when_unconfigured(self) -> None:
        alerts = AsyncMock()

        with (
            patch("gamelib_mcp.data.db.set_meta_many", AsyncMock()),
            patch("gamelib_mcp.lifecycle._admin_refresh_library", AsyncMock(return_value={})),
            patch("gamelib_mcp.lifecycle._drain_background_enrich_reruns", AsyncMock()),
            patch("gamelib_mcp.deal_alerts.is_deal_alerts_configured", return_value=False),
            patch("gamelib_mcp.deal_alerts.run_deal_alerts", alerts),
        ):
            await _run_startup_refresh()

        alerts.assert_not_awaited()

    async def test_deal_alerts_run_before_the_enrichment_drain(self) -> None:
        # The regression this whole ordering exists for: the drain holds the
        # refresh coroutine open for as long as enrichment has work (forever,
        # with a provider that never resolves its rows), so alerts scheduled
        # after it never spoke. Never-set event rather than a timed sleep —
        # "the drain has not finished" is the property under test.
        refresh_result = {"steam": {"games_upserted": 1, "synced_at": "2026-09-02T00:00:00+00:00"}}
        order: list[str] = []
        drain_entered = asyncio.Event()

        async def alerts() -> dict:
            order.append("alerts")
            return {"configured": True, "checked": 3, "triggered": 1, "sent": 1, "failed": 0}

        async def never_ending_drain() -> None:
            order.append("drain")
            drain_entered.set()
            await asyncio.Event().wait()

        with (
            patch("gamelib_mcp.data.db.set_meta_many", AsyncMock()),
            patch("gamelib_mcp.lifecycle._admin_refresh_library", AsyncMock(return_value=refresh_result)),
            patch(
                "gamelib_mcp.lifecycle._drain_background_enrich_reruns",
                AsyncMock(side_effect=never_ending_drain),
            ),
            patch("gamelib_mcp.deal_alerts.is_deal_alerts_configured", return_value=True),
            patch("gamelib_mcp.deal_alerts.run_deal_alerts", AsyncMock(side_effect=alerts)) as mock_alerts,
        ):
            task = asyncio.create_task(_run_startup_refresh())
            # The drain never returns, so waiting on it is the only way to know
            # the refresh reached it — and the recorded order says the alerts
            # had already spoken by then.
            await asyncio.wait_for(drain_entered.wait(), timeout=DEADLOCK_TIMEOUT)
            self.assertEqual(order, ["alerts", "drain"])
            self.assertFalse(task.done())
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task

        mock_alerts.assert_awaited_once()

    async def test_deal_alert_result_is_logged(self) -> None:
        refresh_result = {"steam": {"games_upserted": 1, "synced_at": "2026-09-02T00:00:00+00:00"}}
        alerts = AsyncMock(
            return_value={"configured": True, "checked": 7, "triggered": 2, "sent": 2, "failed": 0}
        )

        with (
            patch("gamelib_mcp.data.db.set_meta_many", AsyncMock()),
            patch("gamelib_mcp.lifecycle._admin_refresh_library", AsyncMock(return_value=refresh_result)),
            patch("gamelib_mcp.lifecycle._drain_background_enrich_reruns", AsyncMock()),
            patch("gamelib_mcp.deal_alerts.is_deal_alerts_configured", return_value=True),
            patch("gamelib_mcp.deal_alerts.run_deal_alerts", alerts),
            self.assertLogs("gamelib_mcp.lifecycle", level="INFO") as logs,
        ):
            await _run_startup_refresh()

        self.assertTrue(
            any(
                "Deal alert run: checked=7 triggered=2 sent=2 failed=0" in line
                for line in logs.output
            ),
            logs.output,
        )

    async def test_failed_refresh_error_meta_never_carries_the_request_url_query(self) -> None:
        request = httpx.Request("GET", "https://api.steampowered.com/x/?key=SECRETKEY123&steamid=1")
        error = httpx.HTTPStatusError(
            "Client error '401 Unauthorized' for url "
            "'https://api.steampowered.com/x/?key=SECRETKEY123&steamid=1'",
            request=request,
            response=httpx.Response(401, request=request),
        )

        with (
            patch("gamelib_mcp.data.db.set_meta_many", AsyncMock()) as mock_set_meta_many,
            patch("gamelib_mcp.lifecycle._admin_refresh_library", AsyncMock(side_effect=error)),
            patch("gamelib_mcp.lifecycle._drain_background_enrich_reruns", AsyncMock()),
            self.assertLogs("gamelib_mcp.lifecycle", level="ERROR") as logs,
        ):
            await _run_startup_refresh()

        finished = mock_set_meta_many.await_args_list[-1].args[0]
        self.assertNotIn("SECRETKEY123", finished["library_sync_error"])
        self.assertIn("401", finished["library_sync_error"])
        # The failure log keeps the stack frames but never the raw exception
        # line (logger.exception would print the keyed URL as its last line).
        rendered = "\n".join(logging.Formatter().format(record) for record in logs.records)
        self.assertNotIn("SECRETKEY123", rendered)
        self.assertIn("Startup library refresh failed", rendered)

    async def test_deal_alerts_still_run_when_the_sync_itself_raised(self) -> None:
        # A failed sync is exactly when a price may still have moved; the drain
        # is skipped in that case, the alerts are not.
        alerts = AsyncMock(return_value={"configured": True, "checked": 0, "triggered": 0,
                                         "sent": 0, "failed": 0})

        with (
            patch("gamelib_mcp.data.db.set_meta_many", AsyncMock()),
            patch("gamelib_mcp.lifecycle._admin_refresh_library", AsyncMock(side_effect=RuntimeError("boom"))),
            patch("gamelib_mcp.lifecycle._drain_background_enrich_reruns", AsyncMock()) as mock_drain,
            patch("gamelib_mcp.deal_alerts.is_deal_alerts_configured", return_value=True),
            patch("gamelib_mcp.deal_alerts.run_deal_alerts", alerts),
        ):
            await _run_startup_refresh()

        alerts.assert_awaited_once()
        mock_drain.assert_not_awaited()

    async def test_cancelled_refresh_never_runs_deal_alerts(self) -> None:
        started = asyncio.Event()
        alerts = AsyncMock()

        async def blocked_refresh(*_args, **_kwargs) -> dict:
            started.set()
            await asyncio.Event().wait()
            return {}

        with (
            patch("gamelib_mcp.data.db.set_meta_many", AsyncMock()),
            patch("gamelib_mcp.lifecycle._admin_refresh_library", AsyncMock(side_effect=blocked_refresh)),
            patch("gamelib_mcp.lifecycle._drain_background_enrich_reruns", AsyncMock()),
            patch("gamelib_mcp.deal_alerts.is_deal_alerts_configured", return_value=True),
            patch("gamelib_mcp.deal_alerts.run_deal_alerts", alerts),
        ):
            task = asyncio.create_task(_run_startup_refresh())
            await asyncio.wait_for(started.wait(), timeout=DEADLOCK_TIMEOUT)
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task

        alerts.assert_not_awaited()

    async def test_deal_alert_failure_never_fails_the_refresh(self) -> None:
        # run_deal_alerts swallows its own failures; this pins the second belt
        # in lifecycle, so even a broken alert module leaves the sync green.
        refresh_result = {"steam": {"games_upserted": 1, "synced_at": "2026-09-02T00:00:00+00:00"}}

        with (
            patch("gamelib_mcp.data.db.set_meta_many", AsyncMock()) as mock_set_meta_many,
            patch("gamelib_mcp.lifecycle._admin_refresh_library", AsyncMock(return_value=refresh_result)),
            patch("gamelib_mcp.lifecycle._drain_background_enrich_reruns", AsyncMock()),
            patch("gamelib_mcp.deal_alerts.is_deal_alerts_configured", return_value=True),
            patch(
                "gamelib_mcp.deal_alerts.run_deal_alerts",
                AsyncMock(side_effect=RuntimeError("webhook exploded")),
            ),
        ):
            result = await _run_startup_refresh()

        self.assertEqual(result, refresh_result)
        finished = mock_set_meta_many.await_args_list[1].args[0]
        self.assertEqual(finished["library_sync_status"], "idle")
        self.assertIsNone(finished["library_sync_error"])

    async def test_run_startup_refresh_records_partial_failure_summary(self) -> None:
        refresh_result = {
            "steam": {"games_upserted": 3, "synced_at": "2026-04-07T00:00:00+00:00"},
            "epic": {"error": "legendary unavailable"},
            "ps5": {"error": "network timeout"},
        }

        with (
            patch("gamelib_mcp.data.db.set_meta_many", AsyncMock()) as mock_set_meta_many,
            patch("gamelib_mcp.lifecycle._admin_refresh_library", AsyncMock(return_value=refresh_result)),
            patch("gamelib_mcp.lifecycle._drain_background_enrich_reruns", AsyncMock()),
        ):
            await _run_startup_refresh()

        finished = mock_set_meta_many.await_args_list[1].args[0]
        self.assertEqual(finished["library_sync_status"], "idle")
        self.assertEqual(
            finished["library_sync_error"],
            "epic: legendary unavailable; ps5: network timeout",
        )

    async def test_run_startup_refresh_records_platform_error_classifications(self) -> None:
        refresh_result = {
            "epic": {"error": "Legendary refresh token rejected; rerun legendary auth"},
            "gog": {"error": "lgogdownloader not in PATH"},
        }

        with (
            patch("gamelib_mcp.data.db.set_meta_many", AsyncMock()) as mock_set_meta_many,
            patch("gamelib_mcp.lifecycle._admin_refresh_library", AsyncMock(return_value=refresh_result)),
            patch("gamelib_mcp.lifecycle._drain_background_enrich_reruns", AsyncMock()),
        ):
            await _run_startup_refresh()

        finished = mock_set_meta_many.await_args_list[1].args[0]
        self.assertEqual(
            finished["integration_sync_epic_last_error_classification"],
            "auth_stale",
        )
        self.assertEqual(
            finished["integration_sync_gog_last_error_classification"],
            "missing_runtime_dependency",
        )

    async def test_run_startup_refresh_records_platform_error_summary_and_attempt_time(self) -> None:
        refresh_result = {
            "epic": {"error": "Legendary refresh token rejected; rerun legendary auth"},
        }

        with (
            patch("gamelib_mcp.data.db.set_meta_many", AsyncMock()) as mock_set_meta_many,
            patch("gamelib_mcp.lifecycle._admin_refresh_library", AsyncMock(return_value=refresh_result)),
            patch("gamelib_mcp.lifecycle._drain_background_enrich_reruns", AsyncMock()),
        ):
            await _run_startup_refresh()

        finished = mock_set_meta_many.await_args_list[1].args[0]
        self.assertEqual(
            finished["integration_sync_epic_last_error_summary"],
            "Legendary refresh token rejected; rerun legendary auth",
        )
        self.assertIn("integration_sync_epic_last_attempt_at", finished)
        self.assertNotIn("integration_sync_epic_last_success_at", finished)

    def test_platform_metadata_treats_sync_status_payloads_as_failures(self) -> None:
        finished_at = "2026-04-13T12:00:00+00:00"
        refresh_result = {
            "gog": {
                "added": 0,
                "matched": 0,
                "skipped": 0,
                "sync_status": "stale",
                "error_summary": "lgogdownloader auth expired; run lgogdownloader --login",
            },
            "ps5": {
                "added": 0,
                "matched": 0,
                "skipped": 0,
                "sync_status": "unconfigured",
                "summary": "PSN_NPSSO is not set",
            },
        }

        metadata = lifecycle.build_platform_sync_metadata(refresh_result, finished_at)

        self.assertEqual(
            metadata["integration_sync_gog_last_error_summary"],
            "lgogdownloader auth expired; run lgogdownloader --login",
        )
        self.assertEqual(
            metadata["integration_sync_gog_last_error_classification"],
            "auth_stale",
        )
        self.assertNotIn("integration_sync_gog_last_success_at", metadata)
        self.assertEqual(
            metadata["integration_sync_ps5_last_error_summary"],
            "PSN_NPSSO is not set",
        )
        self.assertEqual(
            metadata["integration_sync_ps5_last_error_classification"],
            "missing_configuration",
        )
        self.assertNotIn("integration_sync_ps5_last_success_at", metadata)

    def test_platform_metadata_records_switch2_sync_result(self) -> None:
        # The library sync keys this platform as "switch2" (see SYNCABLE_PLATFORMS
        # and run_library_sync.platform_syncs), and get_sync_status reads
        # integration_sync_switch2_*. Metadata must be recorded under that key, not
        # "nintendo", or get_sync_status silently drops the per-platform error.
        finished_at = "2026-06-14T12:00:00+00:00"

        failed = lifecycle.build_platform_sync_metadata(
            {"switch2": {"error": "database is locked"}}, finished_at
        )
        self.assertEqual(
            failed["integration_sync_switch2_last_error_summary"],
            "database is locked",
        )
        self.assertNotIn("integration_sync_switch2_last_success_at", failed)

        succeeded = lifecycle.build_platform_sync_metadata(
            {"switch2": {"added": 2, "synced": True}}, finished_at
        )
        self.assertIsNone(succeeded["integration_sync_switch2_last_error_summary"])
        self.assertEqual(
            succeeded["integration_sync_switch2_last_success_at"], finished_at
        )

    async def test_run_startup_refresh_records_exception_failure(self) -> None:
        with (
            patch("gamelib_mcp.data.db.set_meta_many", AsyncMock()) as mock_set_meta_many,
            patch("gamelib_mcp.lifecycle._admin_refresh_library", AsyncMock(side_effect=RuntimeError("boom"))),
            patch("gamelib_mcp.lifecycle._drain_background_enrich_reruns", AsyncMock()) as mock_drain,
        ):
            await _run_startup_refresh()

        finished = mock_set_meta_many.await_args_list[1].args[0]
        self.assertEqual(finished["library_sync_status"], "idle")
        self.assertEqual(finished["library_sync_error"], "boom")
        mock_drain.assert_not_awaited()

    async def test_run_startup_refresh_records_cancellation_cleanup(self) -> None:
        started = asyncio.Event()

        async def blocked_refresh(*_args, **_kwargs) -> dict:
            started.set()
            await asyncio.Future()
            return {"steam": {"games_upserted": 0}}

        with (
            patch("gamelib_mcp.data.db.set_meta_many", AsyncMock()) as mock_set_meta_many,
            patch("gamelib_mcp.lifecycle._admin_refresh_library", AsyncMock(side_effect=blocked_refresh)),
            patch("gamelib_mcp.lifecycle._drain_background_enrich_reruns", AsyncMock()) as mock_drain,
        ):
            task = asyncio.create_task(_run_startup_refresh())
            await asyncio.wait_for(started.wait(), timeout=DEADLOCK_TIMEOUT)
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task

        finished = mock_set_meta_many.await_args_list[1].args[0]
        self.assertEqual(finished["library_sync_status"], "idle")
        self.assertEqual(finished["library_sync_error"], "cancelled")
        mock_drain.assert_not_awaited()

    async def test_ensure_startup_refresh_skips_duplicate_running_task(self) -> None:
        import gamelib_mcp.lifecycle as main_module

        running_task = asyncio.create_task(_never_finishes())
        main_module._LIBRARY_REFRESH_TASK = running_task

        with patch("gamelib_mcp.lifecycle.asyncio.create_task", AsyncMock()) as mock_create_task:
            task = await _ensure_startup_refresh()

        self.assertIs(task, running_task)
        mock_create_task.assert_not_called()
        running_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await running_task

    async def test_run_periodic_refresh_loop_waits_then_requests_refresh(self) -> None:
        started = asyncio.Event()
        release = asyncio.Event()

        async def fake_refresh() -> tuple[asyncio.Task, bool]:
            started.set()
            await release.wait()
            return asyncio.current_task(), True

        with patch("gamelib_mcp.lifecycle._start_or_get_refresh", AsyncMock(side_effect=fake_refresh)) as mock_refresh:
            task = asyncio.create_task(_run_periodic_refresh_loop(0.01))
            await asyncio.wait_for(started.wait(), timeout=DEADLOCK_TIMEOUT)
            self.assertEqual(mock_refresh.await_count, 1)

            release.set()
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task

    async def test_periodic_loop_warns_when_the_previous_refresh_is_still_running(self) -> None:
        # _start_or_get_refresh hands back the live task silently, so a refresh
        # wedged in its enrichment drain made every subsequent interval a
        # no-op with nothing in the log to say so.
        import gamelib_mcp.lifecycle as main_module

        running_task = asyncio.create_task(_never_finishes())
        main_module._LIBRARY_REFRESH_TASK = running_task
        skipped = asyncio.Event()

        original = main_module._start_or_get_refresh

        async def ensure(*args, **kwargs) -> tuple[asyncio.Task, bool]:
            result = await original(*args, **kwargs)
            skipped.set()
            return result

        with (
            patch("gamelib_mcp.lifecycle._start_or_get_refresh", AsyncMock(side_effect=ensure)),
            # The running refresh's own start time, read back from meta rather
            # than tracked separately.
            patch(
                "gamelib_mcp.data.db.get_meta",
                AsyncMock(return_value="2026-09-07T03:00:00+00:00"),
            ),
            self.assertLogs("gamelib_mcp.lifecycle", level="WARNING") as logs,
        ):
            loop_task = asyncio.create_task(_run_periodic_refresh_loop(0.01))
            # skipped is set inside the wrapper, before it returns to the loop
            # — and the loop reaches the warning without awaiting again, so it
            # is already logged by the time this resumes.
            await asyncio.wait_for(skipped.wait(), timeout=DEADLOCK_TIMEOUT)
            loop_task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await loop_task

        self.assertTrue(
            any(
                "Periodic library refresh skipped: previous refresh still running "
                "(started 2026-09-07T03:00:00+00:00)" in line
                for line in logs.output
            ),
            logs.output,
        )
        running_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await running_task

    async def test_periodic_loop_stays_quiet_when_it_starts_a_new_refresh(self) -> None:
        # A FINISHED previous task, not the absence of one: the quiet path has
        # to be "the stored task was done, so this interval really did start a
        # refresh". Reading a task handle before and after the call could not
        # tell those apart, which is why the flag is decided under the lock and
        # asserted here.
        import gamelib_mcp.lifecycle as main_module

        async def _already_done() -> None:
            return None

        finished_task = asyncio.create_task(_already_done())
        await finished_task
        main_module._LIBRARY_REFRESH_TASK = finished_task

        original = main_module._start_or_get_refresh
        created_flags: list[bool] = []
        answered = asyncio.Event()

        async def start(*args, **kwargs) -> tuple[asyncio.Task, bool]:
            result = await original(*args, **kwargs)
            created_flags.append(result[1])
            answered.set()
            return result

        with (
            patch("gamelib_mcp.lifecycle._start_or_get_refresh", AsyncMock(side_effect=start)),
            patch("gamelib_mcp.lifecycle._run_startup_refresh", AsyncMock(return_value={})),
            self.assertNoLogs("gamelib_mcp.lifecycle", level="WARNING"),
        ):
            task = asyncio.create_task(_run_periodic_refresh_loop(0.01))
            await asyncio.wait_for(answered.wait(), timeout=DEADLOCK_TIMEOUT)
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task

        self.assertEqual(created_flags, [True])

    async def test_ensure_periodic_refresh_loop_skips_duplicate_running_task(self) -> None:
        import gamelib_mcp.lifecycle as main_module

        running_task = asyncio.create_task(_never_finishes())
        main_module._PERIODIC_REFRESH_TASK = running_task

        with patch("gamelib_mcp.lifecycle.asyncio.create_task", AsyncMock()) as mock_create_task:
            task = await _ensure_periodic_refresh_loop(3600)

        self.assertIs(task, running_task)
        mock_create_task.assert_not_called()
        running_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await running_task

    async def test_startup_is_non_blocking_while_refresh_runs(self) -> None:
        stale_at = (datetime.now(UTC) - timedelta(hours=12)).isoformat()
        started = asyncio.Event()
        release = asyncio.Event()

        async def slow_refresh(platforms=None) -> None:
            started.set()
            await release.wait()

        with (
            patch("gamelib_mcp.data.db.init_db", AsyncMock()),
            patch("gamelib_mcp.data.db.clear_all_enrichment_claims", AsyncMock()),
            patch("gamelib_mcp.data.db.get_meta", AsyncMock(return_value=stale_at)),
            patch("gamelib_mcp.data.db.set_meta", AsyncMock()),
            patch("gamelib_mcp.lifecycle._run_startup_refresh", side_effect=slow_refresh),
            patch("gamelib_mcp.lifecycle._run_background_enrich", AsyncMock()),
        ):
            cm = lifespan(object())
            await asyncio.wait_for(cm.__aenter__(), timeout=DEADLOCK_TIMEOUT)

            await asyncio.wait_for(started.wait(), timeout=DEADLOCK_TIMEOUT)
            self.assertFalse(release.is_set())

            release.set()
            await cm.__aexit__(None, None, None)

    async def test_stale_startup_starts_enrichment_without_waiting_for_refresh(self) -> None:
        stale_at = (datetime.now(UTC) - timedelta(hours=12)).isoformat()
        refresh_started = asyncio.Event()
        refresh_release = asyncio.Event()
        enrich_started = asyncio.Event()

        async def slow_refresh(*_args, **_kwargs) -> dict:
            refresh_started.set()
            await refresh_release.wait()
            return {"steam": {"games_upserted": 1}}

        async def fake_enrich() -> None:
            enrich_started.set()

        with (
            patch("gamelib_mcp.data.db.init_db", AsyncMock()),
            patch("gamelib_mcp.data.db.clear_all_enrichment_claims", AsyncMock()),
            patch("gamelib_mcp.data.db.get_meta", AsyncMock(return_value=stale_at)),
            patch("gamelib_mcp.data.db.set_meta", AsyncMock()),
            patch("gamelib_mcp.data.db.set_meta_many", AsyncMock()),
            patch("gamelib_mcp.lifecycle._admin_refresh_library", AsyncMock(side_effect=slow_refresh)),
            patch("gamelib_mcp.lifecycle._run_background_enrich", AsyncMock(side_effect=fake_enrich)),
        ):
            cm = lifespan(object())
            await asyncio.wait_for(cm.__aenter__(), timeout=DEADLOCK_TIMEOUT)
            await asyncio.wait_for(refresh_started.wait(), timeout=DEADLOCK_TIMEOUT)
            await asyncio.wait_for(enrich_started.wait(), timeout=DEADLOCK_TIMEOUT)
            self.assertFalse(refresh_release.is_set())
            refresh_release.set()
            await asyncio.wait_for(cm.__aexit__(None, None, None), timeout=DEADLOCK_TIMEOUT)

    async def test_stale_startup_requeues_enrichment_after_refresh_finishes(self) -> None:
        stale_at = (datetime.now(UTC) - timedelta(hours=12)).isoformat()
        refresh_started = asyncio.Event()
        refresh_release = asyncio.Event()
        first_enrich_started = asyncio.Event()
        second_enrich_started = asyncio.Event()
        enrich_calls = 0

        async def slow_refresh(*_args, **_kwargs) -> dict:
            refresh_started.set()
            await refresh_release.wait()
            return {"steam": {"games_upserted": 1}}

        async def fake_enrich() -> None:
            nonlocal enrich_calls
            enrich_calls += 1
            if enrich_calls == 1:
                first_enrich_started.set()
                return
            second_enrich_started.set()

        with (
            patch("gamelib_mcp.data.db.init_db", AsyncMock()),
            patch("gamelib_mcp.data.db.clear_all_enrichment_claims", AsyncMock()),
            patch("gamelib_mcp.data.db.get_meta", AsyncMock(return_value=stale_at)),
            patch("gamelib_mcp.data.db.set_meta", AsyncMock()),
            patch("gamelib_mcp.data.db.set_meta_many", AsyncMock()),
            patch("gamelib_mcp.lifecycle._admin_refresh_library", AsyncMock(side_effect=slow_refresh)),
            patch("gamelib_mcp.lifecycle._run_background_enrich", AsyncMock(side_effect=fake_enrich)),
        ):
            cm = lifespan(object())
            await asyncio.wait_for(cm.__aenter__(), timeout=DEADLOCK_TIMEOUT)
            await asyncio.wait_for(refresh_started.wait(), timeout=DEADLOCK_TIMEOUT)
            await asyncio.wait_for(first_enrich_started.wait(), timeout=DEADLOCK_TIMEOUT)

            refresh_release.set()
            await asyncio.wait_for(second_enrich_started.wait(), timeout=DEADLOCK_TIMEOUT)
            await asyncio.wait_for(cm.__aexit__(None, None, None), timeout=DEADLOCK_TIMEOUT)

        self.assertEqual(enrich_calls, 2)

    async def test_drain_background_enrich_reruns_requeues_after_active_run(self) -> None:
        started = asyncio.Event()
        release = asyncio.Event()
        enrich_calls = 0

        async def fake_enrich() -> None:
            nonlocal enrich_calls
            enrich_calls += 1
            if enrich_calls == 1:
                started.set()
                await release.wait()

        with patch("gamelib_mcp.lifecycle._run_background_enrich", AsyncMock(side_effect=fake_enrich)):
            first_task = await _schedule_background_enrich()
            await asyncio.wait_for(started.wait(), timeout=DEADLOCK_TIMEOUT)
            second_task = await _schedule_background_enrich()

            self.assertIs(first_task, second_task)

            drain_task = asyncio.create_task(_drain_background_enrich_reruns())
            release.set()
            await asyncio.wait_for(drain_task, timeout=DEADLOCK_TIMEOUT)

        self.assertEqual(enrich_calls, 2)

    async def test_lifespan_starts_periodic_refresh_loop(self) -> None:
        fresh_at = datetime.now(UTC).isoformat()

        with (
            patch("gamelib_mcp.data.db.init_db", AsyncMock()),
            patch("gamelib_mcp.data.db.clear_all_enrichment_claims", AsyncMock()),
            patch("gamelib_mcp.data.db.get_meta", AsyncMock(return_value=fresh_at)),
            patch("gamelib_mcp.lifecycle._ensure_periodic_refresh_loop", AsyncMock()) as mock_periodic,
            patch("gamelib_mcp.lifecycle._run_background_enrich", AsyncMock()),
        ):
            async with lifespan(object()):
                pass

        mock_periodic.assert_awaited_once()

    async def test_lifespan_cancels_periodic_refresh_loop_on_shutdown(self) -> None:
        fresh_at = datetime.now(UTC).isoformat()
        started = asyncio.Event()

        async def idle_forever() -> None:
            started.set()
            await asyncio.Future()

        with (
            patch("gamelib_mcp.data.db.init_db", AsyncMock()),
            patch("gamelib_mcp.data.db.clear_all_enrichment_claims", AsyncMock()),
            patch("gamelib_mcp.data.db.get_meta", AsyncMock(return_value=fresh_at)),
            patch("gamelib_mcp.lifecycle._run_background_enrich", AsyncMock()),
            patch.dict(os.environ, {"LIBRARY_REFRESH_INTERVAL_HOURS": "24"}, clear=False),
        ):
            cm = lifespan(object())
            await asyncio.wait_for(cm.__aenter__(), timeout=DEADLOCK_TIMEOUT)

            import gamelib_mcp.lifecycle as main_module

            if main_module._PERIODIC_REFRESH_TASK is not None:
                main_module._PERIODIC_REFRESH_TASK.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await main_module._PERIODIC_REFRESH_TASK
            main_module._PERIODIC_REFRESH_TASK = asyncio.create_task(idle_forever())
            await asyncio.wait_for(started.wait(), timeout=DEADLOCK_TIMEOUT)

            await asyncio.wait_for(cm.__aexit__(None, None, None), timeout=DEADLOCK_TIMEOUT)
            self.assertTrue(main_module._PERIODIC_REFRESH_TASK.done())

    async def test_startup_clears_abandoned_hltb_claims_before_background_enrich(self) -> None:
        fresh_at = datetime.now(UTC).isoformat()
        enrich_started = asyncio.Event()
        call_order: list[str] = []

        async def fake_clear_claims() -> None:
            call_order.append("clear_claims")

        async def fake_enrich() -> None:
            call_order.append("background_enrich")
            enrich_started.set()

        with (
            patch("gamelib_mcp.data.db.init_db", AsyncMock()),
            patch("gamelib_mcp.data.db.clear_all_enrichment_claims", AsyncMock(side_effect=fake_clear_claims)),
            patch("gamelib_mcp.data.db.get_meta", AsyncMock(return_value=fresh_at)),
            patch("gamelib_mcp.lifecycle._ensure_periodic_refresh_loop", AsyncMock(return_value=None)),
            patch("gamelib_mcp.lifecycle._run_background_enrich", AsyncMock(side_effect=fake_enrich)),
        ):
            async with lifespan(object()):
                await asyncio.wait_for(enrich_started.wait(), timeout=DEADLOCK_TIMEOUT)

        self.assertEqual(call_order[:2], ["clear_claims", "background_enrich"])

    async def test_refresh_library_parallelizes_platform_syncs_and_isolates_failures(self) -> None:
        started = {
            "steam": asyncio.Event(),
            "epic": asyncio.Event(),
            "gog": asyncio.Event(),
            "switch2": asyncio.Event(),
            "ps5": asyncio.Event(),
            "xbox": asyncio.Event(),
            "romm": asyncio.Event(),
        }
        release = asyncio.Event()

        async def make_sync(name: str, result: dict | None = None, error: Exception | None = None) -> dict:
            started[name].set()
            await release.wait()
            if error is not None:
                raise error
            return result or {"platform": name, "synced": True}

        async def steam_sync() -> dict:
            return await make_sync("steam", {"platform": "steam", "synced": True})

        async def epic_sync() -> dict:
            return await make_sync("epic", error=RuntimeError("epic boom"))

        async def gog_sync() -> dict:
            return await make_sync("gog", {"platform": "gog", "synced": True})

        async def nintendo_sync() -> dict:
            return await make_sync("switch2", {"platform": "switch2", "synced": True})

        async def psn_sync() -> dict:
            return await make_sync("ps5", {"platform": "ps5", "synced": True})

        async def xbox_sync() -> dict:
            return await make_sync("xbox", {"platform": "xbox", "synced": True})

        async def romm_sync() -> dict:
            return await make_sync("romm", {"platform": "romm", "synced": True})

        with (
            _stub_sync_side_effects(),
            patch("gamelib_mcp.tools.admin.fetch_library", AsyncMock(side_effect=steam_sync)),
            patch("gamelib_mcp.tools.admin.sync_epic", AsyncMock(side_effect=epic_sync)),
            patch("gamelib_mcp.tools.admin.sync_gog", AsyncMock(side_effect=gog_sync)),
            patch("gamelib_mcp.tools.admin.sync_nintendo", AsyncMock(side_effect=nintendo_sync)),
            patch("gamelib_mcp.tools.admin.sync_psn", AsyncMock(side_effect=psn_sync)),
            patch("gamelib_mcp.tools.admin.sync_xbox", AsyncMock(side_effect=xbox_sync)),
            patch("gamelib_mcp.tools.admin.sync_romm", AsyncMock(side_effect=romm_sync)),
            patch("gamelib_mcp.tools.admin.detect_farmed_games", AsyncMock(return_value={"candidates": 0})) as mock_detect,
        ):
            refresh_task = asyncio.create_task(admin_tools.run_library_sync())
            await asyncio.wait_for(
                asyncio.gather(*(event.wait() for event in started.values())),
                timeout=DEADLOCK_TIMEOUT,
            )

            release.set()
            result = await asyncio.wait_for(refresh_task, timeout=DEADLOCK_TIMEOUT)

        self.assertEqual(
            result,
            {
                "steam": {"platform": "steam", "synced": True, "play_history_rows": 0},
                "epic": {"error": "epic boom"},
                "gog": {"platform": "gog", "synced": True, "play_history_rows": 0},
                "switch2": {"platform": "switch2", "synced": True, "play_history_rows": 0},
                "ps5": {"platform": "ps5", "synced": True, "play_history_rows": 0},
                "xbox": {"platform": "xbox", "synced": True, "play_history_rows": 0},
                "romm": {"platform": "romm", "synced": True, "play_history_rows": 0},
            },
        )
        mock_detect.assert_awaited_once_with(dry_run=False)

    async def test_refresh_library_normalizes_baseexception_results(self) -> None:
        class PlatformAborted(BaseException):
            pass

        async def steam_sync() -> dict:
            return {"platform": "steam", "synced": True}

        async def epic_sync() -> dict:
            raise PlatformAborted("epic cancelled")

        with (
            _stub_sync_side_effects(),
            patch("gamelib_mcp.tools.admin.fetch_library", AsyncMock(side_effect=steam_sync)),
            patch("gamelib_mcp.tools.admin.sync_epic", AsyncMock(side_effect=epic_sync)),
            patch("gamelib_mcp.tools.admin.detect_farmed_games", AsyncMock(return_value={"candidates": 0})) as mock_detect,
        ):
            result = await admin_tools.run_library_sync(["steam", "epic"])

        self.assertEqual(
            result,
            {
                "steam": {"platform": "steam", "synced": True, "play_history_rows": 0},
                "epic": {"error": "epic cancelled"},
            },
        )
        mock_detect.assert_awaited_once_with(dry_run=False)

    async def test_refresh_library_runs_farm_detection_after_successful_steam_sync(self) -> None:
        refresh_result = {"platform": "steam", "synced": True}

        with (
            _stub_sync_side_effects(),
            patch("gamelib_mcp.tools.admin.fetch_library", AsyncMock(return_value=refresh_result)),
            patch("gamelib_mcp.tools.admin.detect_farmed_games", AsyncMock(return_value={"candidates": 3})) as mock_detect,
        ):
            result = await admin_tools.run_library_sync(["steam"])

        self.assertEqual(result, {"steam": refresh_result})
        mock_detect.assert_awaited_once_with(dry_run=False)

    async def test_refresh_library_pauses_enrichment_during_platform_sync(self) -> None:
        pause_enrichment = Mock()
        resume_enrichment = Mock()

        async def steam_sync() -> dict:
            pause_enrichment.assert_called_once_with()
            resume_enrichment.assert_not_called()
            return {"platform": "steam", "synced": True}

        with (
            _stub_sync_side_effects(),
            patch("gamelib_mcp.tools.admin.pause_background_enrichment", pause_enrichment),
            patch("gamelib_mcp.tools.admin.resume_background_enrichment", resume_enrichment),
            patch("gamelib_mcp.tools.admin.fetch_library", AsyncMock(side_effect=steam_sync)),
            patch("gamelib_mcp.tools.admin.detect_farmed_games", AsyncMock(return_value={"candidates": 0})),
            patch("gamelib_mcp.tools.admin._schedule_background_enrich", AsyncMock()) as schedule_enrich,
        ):
            result = await admin_tools.run_library_sync(["steam"])

        self.assertEqual(
            result, {"steam": {"platform": "steam", "synced": True, "play_history_rows": 0}}
        )
        pause_enrichment.assert_called_once_with()
        resume_enrichment.assert_called_once_with()
        schedule_enrich.assert_awaited_once()

    async def test_refresh_library_skips_farm_detection_without_steam(self) -> None:
        with (
            _stub_sync_side_effects(),
            patch("gamelib_mcp.tools.admin.sync_epic", AsyncMock(return_value={"platform": "epic", "synced": True})),
            patch("gamelib_mcp.tools.admin.detect_farmed_games", AsyncMock()) as mock_detect,
        ):
            result = await admin_tools.run_library_sync(["epic"])

        self.assertEqual(
            result, {"epic": {"platform": "epic", "synced": True, "play_history_rows": 0}}
        )
        mock_detect.assert_not_awaited()

    async def test_refresh_library_supports_switch2_alias(self) -> None:
        switch_result = {"platform": "switch2", "synced": True}

        with (
            _stub_sync_side_effects(),
            patch("gamelib_mcp.tools.admin.sync_nintendo", AsyncMock(return_value=switch_result)) as mock_sync,
            patch("gamelib_mcp.tools.admin.detect_farmed_games", AsyncMock()) as mock_detect,
        ):
            result = await admin_tools.run_library_sync(["switch2"])

        self.assertEqual(result, {"switch2": switch_result})
        mock_sync.assert_awaited_once()
        mock_detect.assert_not_awaited()

    async def test_refresh_library_ignores_farm_detection_failures(self) -> None:
        refresh_result = {"platform": "steam", "synced": True}

        with (
            _stub_sync_side_effects(),
            patch("gamelib_mcp.tools.admin.fetch_library", AsyncMock(return_value=refresh_result)),
            patch("gamelib_mcp.tools.admin.detect_farmed_games", AsyncMock(side_effect=RuntimeError("detector boom"))) as mock_detect,
        ):
            result = await admin_tools.run_library_sync(["steam"])

        self.assertEqual(result, {"steam": refresh_result})
        mock_detect.assert_awaited_once_with(dry_run=False)

    async def test_db_path_reads_database_url_at_call_time(self) -> None:
        with patch.dict(os.environ, {"DATABASE_URL": "file:./first.db"}, clear=False):
            self.assertEqual(db_module._db_path(), "./first.db")

        with patch.dict(os.environ, {"DATABASE_URL": "file:./second.db"}, clear=False):
            self.assertEqual(db_module._db_path(), "./second.db")

    def test_db_path_prefers_database_url(self):
        with patch.dict(os.environ, {"DATABASE_URL": "file:./data/gamelib.db"}, clear=False):
            self.assertEqual(db_module._db_path(), "./data/gamelib.db")

    def test_db_path_defaults_to_project_data_db(self):
        db_module._ENV_LOADED = False
        with (
            patch.dict(os.environ, {}, clear=True),
            patch("gamelib_mcp.data.db.load_project_dotenv", return_value=False),
        ):
            self.assertEqual(db_module._db_path(), "data/gamelib.db")

    def test_db_path_defaults_to_mounted_data_when_absolute_path_required(self):
        db_module._ENV_LOADED = False
        with (
            patch.dict(os.environ, {"GAMELIB_REQUIRE_ABSOLUTE_DB_PATH": "1"}, clear=True),
            patch("gamelib_mcp.data.db.load_project_dotenv", return_value=False),
        ):
            self.assertEqual(db_module._db_path(), "/data/gamelib.db")

    def test_db_path_rejects_relative_database_url_when_absolute_path_required(self):
        db_module._ENV_LOADED = False
        with (
            patch.dict(
                os.environ,
                {
                    "DATABASE_URL": "file:./data/gamelib.db",
                    "GAMELIB_REQUIRE_ABSOLUTE_DB_PATH": "1",
                },
                clear=True,
            ),
            patch("gamelib_mcp.data.db.load_project_dotenv", return_value=False),
            self.assertRaisesRegex(RuntimeError, "absolute"),
        ):
            db_module._db_path()

    def test_db_path_loads_database_url_from_dotenv(self) -> None:
        db_module._ENV_LOADED = False
        with (
            patch.dict(os.environ, {}, clear=True),
            patch("gamelib_mcp.data.db.load_project_dotenv") as load_project_dotenv,
        ):
            def fake_load_project_dotenv(path: str | None = None, *args, **kwargs) -> bool:
                os.environ["DATABASE_URL"] = "file:./from-dotenv.db"
                return True

            load_project_dotenv.side_effect = fake_load_project_dotenv
            self.assertEqual(db_module._db_path(), "./from-dotenv.db")

    def test_db_path_ignores_legacy_root_db_files(self) -> None:
        db_module._ENV_LOADED = False
        with (
            patch.dict(os.environ, {}, clear=True),
            patch("gamelib_mcp.data.db.load_project_dotenv", return_value=False),
            # os.path.exists is NOT called — the function ignores legacy root-level files unconditionally
        ):
            self.assertEqual(db_module._db_path(), "data/gamelib.db")

    async def test_ensure_startup_refresh_passes_platforms_to_worker(self) -> None:
        seen = {}

        async def fake_worker(platforms=None):
            seen["platforms"] = platforms
            return {}

        with (
            patch("gamelib_mcp.lifecycle._admin_refresh_library", AsyncMock(side_effect=fake_worker)),
            patch("gamelib_mcp.lifecycle._drain_background_enrich_reruns", AsyncMock()),
        ):
            task = await _ensure_startup_refresh(["gog"])
            await task

        self.assertEqual(seen["platforms"], ["gog"])

    async def test_refresh_library_reports_already_running_when_startup_in_flight(self) -> None:
        import gamelib_mcp.lifecycle as main_module

        release = asyncio.Event()

        async def running_refresh() -> dict:
            await release.wait()
            return {"steam": {"games_upserted": 3}}

        startup_task = asyncio.create_task(running_refresh())
        main_module._LIBRARY_REFRESH_TASK = startup_task

        try:
            with patch("gamelib_mcp.tools.admin._mark_sync_started", AsyncMock()):
                ack = await admin_tools.refresh_library()
            self.assertEqual(ack["status"], "already_running")
            self.assertTrue(ack["already_running"])
            self.assertFalse(startup_task.done())
        finally:
            release.set()
            await startup_task
            main_module._LIBRARY_REFRESH_TASK = None


class ReconcileStaleSyncStatusTests(ToolDBTestCase):
    """Split out of StartupSyncTests: these two need a real database.

    They used to migrate one per test onto whatever DATABASE_URL was current —
    which was the session default, so both wrote their meta rows into the same
    shared file. ToolDBTestCase gives each its own copy of the session template.
    """

    async def test_reconcile_resets_stale_in_progress(self) -> None:
        from gamelib_mcp.data.db import get_meta, set_meta_many
        from gamelib_mcp.lifecycle import reconcile_stale_sync_status

        await set_meta_many(
            {
                "library_sync_status": "in_progress",
                "sync_platform_state_steam": "running",
                "sync_platform_state_gog": "done",
            }
        )

        await reconcile_stale_sync_status()

        self.assertEqual(await get_meta("library_sync_status"), "idle")
        self.assertEqual(await get_meta("sync_platform_state_steam"), "error")
        self.assertEqual(await get_meta("sync_platform_state_gog"), "done")
        self.assertIsNotNone(await get_meta("library_sync_error"))

    async def test_reconcile_noop_when_idle(self) -> None:
        from gamelib_mcp.data.db import get_meta, set_meta
        from gamelib_mcp.lifecycle import reconcile_stale_sync_status

        await set_meta("library_sync_status", "idle")
        await reconcile_stale_sync_status()
        self.assertEqual(await get_meta("library_sync_status"), "idle")


if __name__ == "__main__":
    unittest.main()
