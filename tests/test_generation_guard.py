import threading
import unittest

from backend.providers.generation_guard import (
    GenerationBusy,
    GenerationGate,
    GenerationShuttingDown,
)


class GenerationGateTests(unittest.TestCase):
    def test_only_one_conversation_can_reserve_the_model(self):
        gate = GenerationGate()
        first = gate.reserve(1)

        with self.assertRaises(GenerationBusy):
            gate.reserve(2)

        with gate.acquire(first):
            self.assertTrue(gate.is_busy())

        gate.release(first)
        self.assertFalse(gate.is_busy())

        second = gate.reserve(2)
        gate.release(second)
        self.assertFalse(gate.is_busy())

    def test_competing_thread_is_rejected_without_waiting(self):
        gate = GenerationGate()
        first = gate.reserve(1)
        outcomes = []

        def attempt_second():
            try:
                gate.reserve(2)
            except GenerationBusy:
                outcomes.append("rejected")

        worker = threading.Thread(target=attempt_second)
        worker.start()
        worker.join(timeout=1)

        self.assertFalse(worker.is_alive(), "A segunda solicitação não deve aguardar na fila.")
        self.assertEqual(outcomes, ["rejected"])
        gate.release(first)
        self.assertFalse(gate.is_busy())

    def test_shutdown_is_rejected_while_generation_is_reserved(self):
        gate = GenerationGate()
        lease = gate.reserve(1)

        self.assertFalse(gate.begin_shutdown())
        self.assertTrue(gate.is_busy())

        gate.release(lease)
        self.assertTrue(gate.begin_shutdown())
        self.assertTrue(gate.is_busy())
        gate.finish_shutdown()
        self.assertFalse(gate.is_busy())

    def test_new_generation_is_rejected_while_shutdown_is_reserved(self):
        gate = GenerationGate()
        self.assertTrue(gate.begin_shutdown())

        with self.assertRaises(GenerationShuttingDown):
            gate.reserve(1)

        gate.finish_shutdown()
        lease = gate.reserve(1)
        gate.release(lease)
        self.assertFalse(gate.is_busy())

    def test_releasing_an_old_lease_does_not_release_a_new_reservation(self):
        gate = GenerationGate()
        first = gate.reserve(1)
        gate.release(first)
        second = gate.reserve(2)

        gate.release(first)
        self.assertTrue(gate.is_busy())
        with self.assertRaises(GenerationBusy):
            gate.reserve(3)

        gate.release(second)
        self.assertFalse(gate.is_busy())


if __name__ == "__main__":
    unittest.main()
