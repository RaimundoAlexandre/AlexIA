import threading
import time
import unittest

from backend.providers.generation_queue import (
    GenerationQueue,
    GenerationQueueFull,
)


class GenerationQueueTests(unittest.TestCase):
    def test_requests_are_served_in_fifo_order_even_when_threads_start_out_of_order(self):
        queue = GenerationQueue(max_waiting=5)
        first = queue.enqueue(1)

        first_started = threading.Event()
        release_first = threading.Event()
        served = []
        errors = []

        def run(ticket):
            try:
                with queue.acquire(ticket):
                    served.append(ticket.conversation_id)
                    if ticket is first:
                        first_started.set()
                        if not release_first.wait(timeout=3):
                            raise RuntimeError("A primeira geração não foi liberada.")
            except Exception as exc:
                errors.append(exc)

        first_thread = threading.Thread(target=run, args=(first,))
        first_thread.start()
        self.assertTrue(first_started.wait(timeout=2))

        second = queue.enqueue(2)
        third = queue.enqueue(3)
        third_thread = threading.Thread(target=run, args=(third,))
        second_thread = threading.Thread(target=run, args=(second,))

        # Start later tickets first: queue order must still win over thread scheduling.
        third_thread.start()
        second_thread.start()

        deadline = time.monotonic() + 2
        while time.monotonic() < deadline:
            second_status = queue.status_for(2)
            third_status = queue.status_for(3)
            if second_status["state"] == "queued" and third_status["state"] == "queued":
                break
            time.sleep(0.01)

        self.assertEqual(queue.status_for(2)["position"], 1)
        self.assertEqual(queue.status_for(3)["position"], 2)
        self.assertEqual(served, [1])

        release_first.set()
        for worker in (first_thread, second_thread, third_thread):
            worker.join(timeout=3)

        self.assertTrue(all(not worker.is_alive() for worker in (
            first_thread, second_thread, third_thread
        )))
        self.assertEqual(errors, [])
        self.assertEqual(served, [1, 2, 3])
        self.assertEqual(queue.status_for(3)["state"], "idle")

    def test_queue_status_reports_running_and_waiting_positions(self):
        queue = GenerationQueue(max_waiting=3)
        first = queue.enqueue(10)
        second = queue.enqueue(20)

        started = threading.Event()
        release = threading.Event()

        def run_first():
            with queue.acquire(first):
                started.set()
                release.wait(timeout=3)

        worker = threading.Thread(target=run_first)
        worker.start()
        self.assertTrue(started.wait(timeout=2))

        self.assertEqual(queue.status_for(10)["state"], "running")
        self.assertEqual(queue.status_for(20)["state"], "queued")
        self.assertEqual(queue.status_for(20)["position"], 1)
        self.assertTrue(queue.is_busy())

        release.set()
        worker.join(timeout=3)
        queue.cancel(second)
        self.assertFalse(queue.is_busy())

    def test_cancelled_ticket_is_removed_without_blocking_following_requests(self):
        queue = GenerationQueue(max_waiting=3)
        first = queue.enqueue(1)
        cancelled = queue.enqueue(2)
        following = queue.enqueue(3)

        queue.cancel(cancelled)
        self.assertEqual(queue.status_for(2)["state"], "idle")
        self.assertEqual(queue.status_for(3)["position"], 1)

        with queue.acquire(first):
            pass
        with queue.acquire(following):
            self.assertEqual(queue.status_for(3)["state"], "running")

        self.assertFalse(queue.is_busy())

    def test_full_queue_rejects_additional_waiting_requests(self):
        queue = GenerationQueue(max_waiting=2)
        first = queue.enqueue(1)
        second = queue.enqueue(2)

        with self.assertRaises(GenerationQueueFull):
            queue.enqueue(3)

        queue.cancel(first)
        queue.cancel(second)
        self.assertFalse(queue.is_busy())

    def test_shutdown_guard_rejects_new_requests_until_shutdown_finishes(self):
        queue = GenerationQueue(max_waiting=2)
        self.assertTrue(queue.begin_shutdown())
        self.assertTrue(queue.is_busy())

        with self.assertRaises(Exception) as caught:
            queue.enqueue(1)
        self.assertEqual(type(caught.exception).__name__, "GenerationQueueShuttingDown")

        queue.finish_shutdown()
        self.assertFalse(queue.is_busy())
        ticket = queue.enqueue(1)
        queue.cancel(ticket)

    def test_shutdown_cannot_begin_while_requests_are_waiting(self):
        queue = GenerationQueue(max_waiting=2)
        first = queue.enqueue(1)
        self.assertFalse(queue.begin_shutdown())
        queue.cancel(first)
        self.assertTrue(queue.begin_shutdown())
        queue.finish_shutdown()

    def test_queue_slot_is_released_when_generation_raises(self):
        queue = GenerationQueue(max_waiting=2)
        first = queue.enqueue(1)
        second = queue.enqueue(2)

        with self.assertRaisesRegex(RuntimeError, "falha simulada"):
            with queue.acquire(first):
                raise RuntimeError("falha simulada")

        with queue.acquire(second):
            self.assertEqual(queue.status_for(2)["state"], "running")

        self.assertFalse(queue.is_busy())


if ( __name__ == "__main__" ):
    unittest.main()
