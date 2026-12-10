
import csv
import tempfile
import threading
import time
import unittest
from pathlib import Path

from protocol import (
    ACTION_CONFIRM,
    TEST_ACTION,
    current_timestamp_us,
    pack_action_confirm,
    pack_message,
    unpack_execute_at,
    unpack_message,
)

from server_commands import ServerCommandCoordinator


class FakeSocket:
    """A simple socket replacement for testing UDP sends."""

    def __init__(self):
        self.sent_packets = []

    def sendto(self, packet, address):
        self.sent_packets.append((packet, address))


class ServerCommandTests(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()

        self.csv_path = Path(self.temp_dir.name) / "results.csv"

        self.coordinator = ServerCommandCoordinator(
            csv_path=self.csv_path
        )

        self.server_socket = FakeSocket()

        self.clients = {
            "1": ("127.0.0.1", 5001),
            "2": ("127.0.0.1", 5002),
            "3": ("127.0.0.1", 5003),
            "4": ("127.0.0.1", 5004),
        }

        self.clients_lock = threading.Lock()

    def tearDown(self):
        self.temp_dir.cleanup()

    def send_confirmation(self, client_id, seq_num, actual_time):
        """Build and submit a confirmation from a client."""

        packet = pack_message(
            timestamp=current_timestamp_us(),
            seq_num=seq_num,
            msg_type=ACTION_CONFIRM,
            action_command=TEST_ACTION,
            payload=pack_action_confirm(
                int(client_id),
                actual_time,
            ),
        )

        address = self.clients[client_id]

        return self.coordinator.handle_action_confirm(
            packet,
            address,
            self.clients,
            self.clients_lock,
        )

    def test_command_sent_to_all_four_clients(self):

        seq_num = self.coordinator.send_execute_at(
            self.server_socket,
            self.clients,
            self.clients_lock,
            delay_ms=500,
        )

        self.assertEqual(len(self.server_socket.sent_packets), 4)

        packets = [
            packet
            for packet, address in self.server_socket.sent_packets
        ]

        # All clients receive exactly the same packet.
        self.assertTrue(all(packet == packets[0] for packet in packets))

        decoded = unpack_message(packets[0])

        self.assertEqual(decoded["msg_type"], 7)
        self.assertEqual(decoded["seq_num"], seq_num)

        execute_time = unpack_execute_at(decoded["payload"])

        self.assertGreater(execute_time, decoded["timestamp"])

    def test_confirmation_is_accepted(self):

        seq_num = self.coordinator.send_execute_at(
            self.server_socket,
            self.clients,
            self.clients_lock,
        )

        result = self.send_confirmation(
            "1",
            seq_num,
            1_000_000,
        )

        self.assertEqual(result, "accepted")

        self.assertIn(
            "1",
            self.coordinator.pending_commands[seq_num]["confirmations"],
        )

    def test_duplicate_confirmation_is_rejected(self):

        seq_num = self.coordinator.send_execute_at(
            self.server_socket,
            self.clients,
            self.clients_lock,
        )

        first_result = self.send_confirmation(
            "1",
            seq_num,
            1_000_000,
        )

        second_result = self.send_confirmation(
            "1",
            seq_num,
            1_001_000,
        )

        self.assertEqual(first_result, "accepted")
        self.assertEqual(second_result, "duplicate")

    def test_execution_divergence_and_csv(self):

        seq_num = self.coordinator.send_execute_at(
            self.server_socket,
            self.clients,
            self.clients_lock,
        )

        execution_times = {
            "1": 1_000_000,
            "2": 1_001_000,
            "3": 1_002_000,
            "4": 1_003_000,
        }

        for client_id, actual_time in execution_times.items():

            result = self.send_confirmation(
                client_id,
                seq_num,
                actual_time,
            )

            self.assertEqual(result, "accepted")

        # The command should be completed and removed.
        self.assertNotIn(
            seq_num,
            self.coordinator.pending_commands,
        )

        self.assertTrue(self.csv_path.exists())

        with self.csv_path.open(
            newline="",
            encoding="utf-8",
        ) as csv_file:

            rows = list(csv.DictReader(csv_file))

        self.assertEqual(len(rows), 4)

        for row in rows:
            self.assertEqual(row["status"], "confirmed")
            self.assertAlmostEqual(
                float(row["execution_divergence_ms"]),
                3.0,
            )

    def test_missing_confirmation_is_recorded(self):

        seq_num = self.coordinator.send_execute_at(
            self.server_socket,
            self.clients,
            self.clients_lock,
        )

        self.send_confirmation(
            "1",
            seq_num,
            1_000_000,
        )

        # Simulate an expired command without waiting.
        self.coordinator.pending_commands[seq_num]["created_at"] = (
            time.monotonic() - 10
        )

        expired_count = self.coordinator.finalize_expired_commands(
            timeout_seconds=3
        )

        self.assertEqual(expired_count, 1)

        with self.csv_path.open(
            newline="",
            encoding="utf-8",
        ) as csv_file:

            rows = list(csv.DictReader(csv_file))

        self.assertEqual(len(rows), 4)

        statuses = {
            row["client_id"]: row["status"]
            for row in rows
        }

        self.assertEqual(statuses["1"], "confirmed")
        self.assertEqual(statuses["2"], "missing")
        self.assertEqual(statuses["3"], "missing")
        self.assertEqual(statuses["4"], "missing")


if __name__ == "__main__":
    unittest.main()
