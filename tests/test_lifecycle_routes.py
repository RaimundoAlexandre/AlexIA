import asyncio
import unittest
from unittest.mock import AsyncMock, patch

from fastapi import HTTPException
from starlette.requests import Request

from backend.api import lifecycle
from backend.providers.generation_guard import local_generation_gate


def make_request(token="token-active"):
    scope = {
        "type": "http",
        "method": "POST",
        "path": "/api/shutdown",
        "headers": [(b"x-alexia-session", token.encode("utf-8"))],
    }
    return Request(scope)


class ApplicationLifecycleRouteTests(unittest.TestCase):
    def setUp(self):
        self._previous_shutdown_callback = lifecycle.tab_sessions._shutdown_callback
        lifecycle.tab_sessions.configure_shutdown_callback(lambda: None)

    def tearDown(self):
        lifecycle.tab_sessions._shutdown_callback = self._previous_shutdown_callback

    def run_async(self, coroutine):
        return asyncio.run(coroutine)

    def test_shutdown_rejects_a_non_active_tab(self):
        async def scenario():
            with patch.object(lifecycle.tab_sessions, "is_active_token", return_value=False):
                with self.assertRaises(HTTPException) as caught:
                    await lifecycle.shutdown_application(make_request("standby-token"))
            self.assertEqual(caught.exception.status_code, 423)

        self.run_async(scenario())

    def test_shutdown_returns_conflict_while_generation_is_active(self):
        async def scenario():
            with patch.object(lifecycle.tab_sessions, "is_active_token", return_value=True), \
                 patch.object(local_generation_gate, "begin_shutdown", return_value=False), \
                 patch.object(lifecycle, "stop_local_server") as stop_server:
                with self.assertRaises(HTTPException) as caught:
                    await lifecycle.shutdown_application(make_request())
            self.assertEqual(caught.exception.status_code, 409)
            stop_server.assert_not_called()

        self.run_async(scenario())

    def test_shutdown_failure_restores_session_without_notifying_closing(self):
        async def scenario():
            with patch.object(lifecycle.tab_sessions, "is_active_token", return_value=True), \
                 patch.object(local_generation_gate, "begin_shutdown", return_value=True), \
                 patch.object(local_generation_gate, "finish_shutdown") as finish, \
                 patch.object(lifecycle.tab_sessions, "begin_manual_shutdown", new=AsyncMock(return_value=True)), \
                 patch.object(lifecycle.tab_sessions, "cancel_manual_shutdown", new=AsyncMock()) as cancel, \
                 patch.object(lifecycle.tab_sessions, "notify_shutdown", new=AsyncMock()) as notify, \
                 patch.object(lifecycle.tab_sessions, "request_server_exit"), \
                 patch.object(lifecycle, "stop_local_server", side_effect=RuntimeError("processo não identificado")):
                with self.assertRaises(HTTPException) as caught:
                    await lifecycle.shutdown_application(make_request())
            self.assertEqual(caught.exception.status_code, 503)
            cancel.assert_awaited_once()
            finish.assert_called_once()
            notify.assert_not_awaited()

        self.run_async(scenario())

    def test_shutdown_success_stops_model_notifies_tabs_and_schedules_server_exit(self):
        async def scenario():
            with patch.object(lifecycle.tab_sessions, "is_active_token", return_value=True), \
                 patch.object(local_generation_gate, "begin_shutdown", return_value=True), \
                 patch.object(lifecycle.tab_sessions, "begin_manual_shutdown", new=AsyncMock(return_value=True)), \
                 patch.object(lifecycle.tab_sessions, "notify_shutdown", new=AsyncMock()) as notify, \
                 patch.object(lifecycle.tab_sessions, "request_server_exit") as request_exit, \
                 patch.object(lifecycle, "stop_local_server") as stop_server:
                result = await lifecycle.shutdown_application(make_request())

            self.assertEqual(result, {"shutdown_scheduled": True})
            stop_server.assert_called_once()
            notify.assert_awaited_once()
            request_exit.assert_called_once_with(delay=0.5)

        self.run_async(scenario())


if __name__ == "__main__":
    unittest.main()
