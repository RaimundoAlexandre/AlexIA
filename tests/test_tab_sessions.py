import asyncio
import json
import unittest

from starlette.websockets import WebSocketDisconnect

from backend.core.tab_sessions import TabSessionManager
from backend.providers.generation_guard import GenerationGate


class FakeWebSocket:
    def __init__(self, tab_id=None):
        self.sent = []
        self._incoming = asyncio.Queue()
        self.accepted = False
        self.closed = False
        self._incoming.put_nowait(
            json.dumps({"type": "register", "tab_id": tab_id})
        )

    async def accept(self):
        self.accepted = True

    async def send_json(self, payload):
        if self.closed:
            raise RuntimeError("socket closed")
        self.sent.append(dict(payload))

    async def receive_text(self):
        value = await self._incoming.get()
        if value is None:
            raise WebSocketDisconnect(code=1000)
        return value

    async def close(self, code=1000, reason=None):
        self.closed = True
        await self._incoming.put(None)

    async def disconnect(self):
        if not self.closed:
            self.closed = True
            await self._incoming.put(None)

    async def pagehide(self):
        if not self.closed:
            await self._incoming.put(json.dumps({"type": "pagehide"}))
            self.closed = True
            await self._incoming.put(None)

    def messages(self, message_type):
        return [item for item in self.sent if item.get("type") == message_type]


async def wait_until(predicate, timeout=1.0):
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    while loop.time() < deadline:
        if predicate():
            return
        await asyncio.sleep(0.005)
    raise AssertionError("Condição não foi atingida dentro do limite de teste.")


async def cleanup_manager(manager):
    async with manager._lock:
        manager._cancel_pending_shutdown_locked()
        for session in manager._sessions.values():
            manager._cancel_expiry_locked(session)


class TabSessionManagerTests(unittest.TestCase):
    def run_async(self, coroutine):
        return asyncio.run(coroutine)

    def test_only_one_tab_is_active_and_additional_tabs_wait(self):
        async def scenario():
            manager = TabSessionManager(disconnect_grace=0.05, shutdown_delay=60)
            first = FakeWebSocket()
            second = FakeWebSocket()
            first_task = asyncio.create_task(manager.serve(first))
            await wait_until(lambda: bool(first.messages("active")))
            second_task = asyncio.create_task(manager.serve(second))
            await wait_until(lambda: bool(second.messages("standby")))

            first_token = first.messages("active")[-1]["session_token"]
            self.assertTrue(manager.is_active_token(first_token))
            self.assertFalse(manager.is_active_token(None))
            self.assertFalse(manager.is_active_token("token-de-outra-aba"))

            await first.disconnect()
            await first_task
            await second.disconnect()
            await second_task
            await cleanup_manager(manager)

        self.run_async(scenario())

    def test_active_tab_is_promoted_only_after_disconnect_grace(self):
        async def scenario():
            manager = TabSessionManager(
                disconnect_grace=0.08,
                shutdown_delay=60,
            )
            first = FakeWebSocket()
            second = FakeWebSocket()
            first_task = asyncio.create_task(manager.serve(first))
            await wait_until(lambda: bool(first.messages("active")))
            second_task = asyncio.create_task(manager.serve(second))
            await wait_until(lambda: bool(second.messages("standby")))

            await first.disconnect()
            await first_task
            await asyncio.sleep(0.02)
            self.assertFalse(second.messages("active"))

            await wait_until(lambda: bool(second.messages("active")), timeout=0.5)
            await second.disconnect()
            await second_task
            await cleanup_manager(manager)

        self.run_async(scenario())

    def test_reloading_active_tab_reclaims_its_session_and_keeps_standby_waiting(self):
        async def scenario():
            manager = TabSessionManager(
                disconnect_grace=0.15,
                shutdown_delay=60,
                duplicate_wait=0.02,
            )
            first = FakeWebSocket()
            waiting = FakeWebSocket()
            first_task = asyncio.create_task(manager.serve(first))
            await wait_until(lambda: bool(first.messages("active")))
            waiting_task = asyncio.create_task(manager.serve(waiting))
            await wait_until(lambda: bool(waiting.messages("standby")))

            tab_id = first.messages("active")[-1]["tab_id"]
            old_token = first.messages("active")[-1]["session_token"]
            await first.pagehide()
            await first_task

            reloaded = FakeWebSocket(tab_id=tab_id)
            reload_task = asyncio.create_task(manager.serve(reloaded))
            await wait_until(lambda: bool(reloaded.messages("active")))

            new_token = reloaded.messages("active")[-1]["session_token"]
            self.assertNotEqual(old_token, new_token)
            self.assertTrue(manager.is_active_token(new_token))
            self.assertFalse(waiting.messages("active"))

            await reloaded.disconnect()
            await reload_task
            await waiting.disconnect()
            await waiting_task
            await cleanup_manager(manager)

        self.run_async(scenario())

    def test_active_tab_reconnects_after_unexpected_disconnect_within_grace(self):
        async def scenario():
            manager = TabSessionManager(
                disconnect_grace=0.15,
                shutdown_delay=60,
                duplicate_wait=0.01,
            )
            first = FakeWebSocket()
            waiting = FakeWebSocket()
            first_task = asyncio.create_task(manager.serve(first))
            await wait_until(lambda: bool(first.messages("active")))
            waiting_task = asyncio.create_task(manager.serve(waiting))
            await wait_until(lambda: bool(waiting.messages("standby")))

            original_active = first.messages("active")[-1]
            original_tab_id = original_active["tab_id"]
            original_token = original_active["session_token"]

            # Simula queda abrupta do transporte, sem pagehide ou encerramento
            # voluntário da página. A identidade da aba permanece no cliente.
            await first.disconnect()
            await first_task

            reconnected = FakeWebSocket(tab_id=original_tab_id)
            reconnect_task = asyncio.create_task(manager.serve(reconnected))
            await wait_until(lambda: bool(reconnected.messages("active")))

            recovered = reconnected.messages("active")[-1]
            self.assertEqual(recovered["tab_id"], original_tab_id)
            self.assertNotEqual(recovered["session_token"], original_token)
            self.assertFalse(manager.is_active_token(original_token))
            self.assertTrue(manager.is_active_token(recovered["session_token"]))
            self.assertFalse(waiting.messages("active"))

            await reconnected.disconnect()
            await reconnect_task
            await waiting.disconnect()
            await waiting_task
            await cleanup_manager(manager)

        self.run_async(scenario())

    def test_tab_reconnecting_after_grace_joins_standby_behind_promoted_tab(self):
        async def scenario():
            manager = TabSessionManager(
                disconnect_grace=0.05,
                shutdown_delay=60,
                duplicate_wait=0.01,
            )
            first = FakeWebSocket()
            waiting = FakeWebSocket()
            first_task = asyncio.create_task(manager.serve(first))
            await wait_until(lambda: bool(first.messages("active")))
            waiting_task = asyncio.create_task(manager.serve(waiting))
            await wait_until(lambda: bool(waiting.messages("standby")))

            original_tab_id = first.messages("active")[-1]["tab_id"]
            await first.disconnect()
            await first_task

            await wait_until(lambda: bool(waiting.messages("active")), timeout=0.5)
            promoted_token = waiting.messages("active")[-1]["session_token"]
            self.assertTrue(manager.is_active_token(promoted_token))

            late_reconnect = FakeWebSocket(tab_id=original_tab_id)
            late_task = asyncio.create_task(manager.serve(late_reconnect))
            await wait_until(lambda: bool(late_reconnect.messages("standby")))

            late_session = late_reconnect.messages("standby")[-1]
            self.assertNotEqual(late_session["tab_id"], original_tab_id)
            self.assertFalse(late_reconnect.messages("active"))
            self.assertTrue(manager.is_active_token(promoted_token))

            await late_reconnect.disconnect()
            await late_task
            await waiting.disconnect()
            await waiting_task
            await cleanup_manager(manager)

        self.run_async(scenario())

    def test_duplicate_tab_ticket_creates_a_separate_standby_session(self):
        async def scenario():
            manager = TabSessionManager(
                disconnect_grace=0.05,
                shutdown_delay=60,
                duplicate_wait=0.01,
            )
            first = FakeWebSocket()
            first_task = asyncio.create_task(manager.serve(first))
            await wait_until(lambda: bool(first.messages("active")))
            original_tab_id = first.messages("active")[-1]["tab_id"]

            duplicate = FakeWebSocket(tab_id=original_tab_id)
            duplicate_task = asyncio.create_task(manager.serve(duplicate))
            await wait_until(lambda: bool(duplicate.messages("standby")))
            duplicate_tab_id = duplicate.messages("standby")[-1]["tab_id"]

            self.assertNotEqual(original_tab_id, duplicate_tab_id)
            self.assertTrue(manager.is_active_token(first.messages("active")[-1]["session_token"]))

            await first.disconnect()
            await first_task
            await duplicate.disconnect()
            await duplicate_task
            await cleanup_manager(manager)

        self.run_async(scenario())

    def test_last_tab_shutdown_waits_for_all_tabs_and_disconnect_grace(self):
        async def scenario():
            stopped = asyncio.Event()
            exited = asyncio.Event()

            def stop_server():
                stopped.set()
                return {"stopped": True}

            manager = TabSessionManager(
                disconnect_grace=0.04,
                shutdown_delay=0.03,
                retry_delay=0.01,
                stop_server=stop_server,
                generation_gate=GenerationGate(),
            )
            manager.configure_shutdown_callback(exited.set)

            first = FakeWebSocket()
            second = FakeWebSocket()
            first_task = asyncio.create_task(manager.serve(first))
            await wait_until(lambda: bool(first.messages("active")))
            second_task = asyncio.create_task(manager.serve(second))
            await wait_until(lambda: bool(second.messages("standby")))

            await first.disconnect()
            await first_task
            await asyncio.sleep(0.09)
            self.assertFalse(stopped.is_set())

            await second.disconnect()
            await second_task
            await asyncio.wait_for(stopped.wait(), timeout=1)
            await asyncio.wait_for(exited.wait(), timeout=1)

        self.run_async(scenario())

    def test_auto_shutdown_retries_until_generation_gate_becomes_available(self):
        class BusyGate:
            def __init__(self):
                self.attempts = 0
                self.finished = False

            def begin_shutdown(self):
                self.attempts += 1
                return self.attempts >= 3

            def finish_shutdown(self):
                self.finished = True

        async def scenario():
            stopped = asyncio.Event()
            exited = asyncio.Event()
            gate = BusyGate()
            manager = TabSessionManager(
                disconnect_grace=0.02,
                shutdown_delay=0.01,
                retry_delay=0.01,
                stop_server=lambda: stopped.set() or {"stopped": True},
                generation_gate=gate,
            )
            manager.configure_shutdown_callback(exited.set)

            tab = FakeWebSocket()
            task = asyncio.create_task(manager.serve(tab))
            await wait_until(lambda: bool(tab.messages("active")))
            await tab.disconnect()
            await task
            await asyncio.wait_for(stopped.wait(), timeout=1)
            await asyncio.wait_for(exited.wait(), timeout=1)
            self.assertGreaterEqual(gate.attempts, 3)
            self.assertFalse(gate.finished)

        self.run_async(scenario())


if __name__ == "__main__":
    unittest.main()
