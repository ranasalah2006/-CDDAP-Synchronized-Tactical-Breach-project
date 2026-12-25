import unittest
import time
import csv
import tempfile
from pathlib import Path
from unittest.mock import Mock

from client_executor import ClientExecutor

from protocol import (
    EXECUTE_AT,
    ACTION_CONFIRM,
    TEST_ACTION,
    NO_OP,
    pack_execute_at,
    unpack_message,
    unpack_action_confirm
)

class TestClientExecutor(unittest.TestCase):

    def setUp(self):

        self.sock = Mock()
        self.sync = Mock()
        self.sync.local_time_us.side_effect = (
        self.sync.estimated_server_time_us
        )

        self.sync.is_synchronized.return_value = True

        self.sync.estimated_server_time_us.side_effect = (
            lambda: time.time_ns() // 1000
        )

        self.executor = ClientExecutor(
            sock=self.sock,
            server_addr=("127.0.0.1", 5005),
            client_id=1,
            sync=self.sync
        )

    def tearDown(self):

        self.executor.stop()

    def make_command(self, command_id, target_time,
                     action=TEST_ACTION):

        return {
            "msg_type": EXECUTE_AT,
            "seq_num": command_id,
            "action_command": action,
            "payload": pack_execute_at(target_time)
        }

    def test_valid_command_execution(self):

        target_time = (
            self.sync.estimated_server_time_us() + 100_000
        )

        message = self.make_command(1, target_time)

        self.executor.start()

        accepted = self.executor.handle_execute_at(message)

        self.assertTrue(accepted)

        timeout = time.monotonic() + 2

        while not self.sock.sendto.called:
            if time.monotonic() >= timeout:
                self.fail("Command was not executed")

            time.sleep(0.001)

        self.assertEqual(self.executor.executed_count, 1)

        self.assertEqual(self.executor.deadline_miss_count, 0)

        self.sock.sendto.assert_called_once()

        packet, address = self.sock.sendto.call_args.args

        confirmation = unpack_message(packet)

        self.assertEqual(
            confirmation["msg_type"], ACTION_CONFIRM
        )

        self.assertEqual(confirmation["seq_num"], 1)

        client_id, actual_time = unpack_action_confirm(
            confirmation["payload"]
        )

        self.assertEqual(client_id, 1)

        self.assertGreaterEqual(actual_time, target_time)

        self.assertEqual(address, ("127.0.0.1", 5005))

    def test_late_command_rejection(self):

        target_time = (
            self.sync.estimated_server_time_us() - 100_000
        )

        message = self.make_command(2, target_time)

        accepted = self.executor.handle_execute_at(message)

        self.assertFalse(accepted)

        self.assertEqual(self.executor.deadline_miss_count, 1)

        self.assertEqual(self.executor.executed_count, 0)

        self.assertEqual(len(self.executor.pending_commands), 0)

        self.sock.sendto.assert_not_called()

    def test_duplicate_command_rejection(self):

        target_time = (
            self.sync.estimated_server_time_us() + 100_000
        )

        message = self.make_command(3, target_time)

        first = self.executor.handle_execute_at(message)

        second = self.executor.handle_execute_at(message)

        self.assertTrue(first)

        self.assertFalse(second)

        self.assertEqual(len(self.executor.pending_commands), 1)

        self.assertEqual(self.executor.deadline_miss_count, 0)

        self.executor.start()

        timeout = time.monotonic() + 2

        while not self.sock.sendto.called:
            if time.monotonic() >= timeout:
                self.fail("Command was not executed")

            time.sleep(0.001)

        self.executor.stop()

        self.assertEqual(self.executor.executed_count, 1)

        self.sock.sendto.assert_called_once()

    def test_invalid_action_rejection(self):

        target_time = (
            self.sync.estimated_server_time_us() + 100_000
        )

        message = self.make_command(
            4, target_time, action=NO_OP
        )

        accepted = self.executor.handle_execute_at(message)

        self.assertFalse(accepted)

        self.assertEqual(self.executor.executed_count, 0)

        self.assertEqual(self.executor.deadline_miss_count, 0)

        self.assertEqual(len(self.executor.pending_commands), 0)

        self.sock.sendto.assert_not_called()

    def test_unsynchronized_client_rejection(self):

        self.sync.is_synchronized.return_value = False

        target_time = (
            self.sync.estimated_server_time_us() + 100_000
        )

        message = self.make_command(5, target_time)

        accepted = self.executor.handle_execute_at(message)

        self.assertFalse(accepted)

        self.assertEqual(self.executor.executed_count, 0)

        self.assertEqual(self.executor.deadline_miss_count, 0)

        self.assertEqual(len(self.executor.pending_commands), 0)

        self.sock.sendto.assert_not_called()

    def test_multiple_commands_execution_order(self):

        now = self.sync.estimated_server_time_us()

        command_6 = self.make_command(6, now + 200_000)

        command_7 = self.make_command(7, now + 100_000)

        self.assertTrue(
            self.executor.handle_execute_at(command_6)
        )

        self.assertTrue(
            self.executor.handle_execute_at(command_7)
        )

        self.executor.start()

        timeout = time.monotonic() + 2

        while self.sock.sendto.call_count < 2:

            if time.monotonic() >= timeout:
                self.fail("Not all commands were executed")

            time.sleep(0.001)

        self.executor.stop()

        executed_ids = []

        for call in self.sock.sendto.call_args_list:

            packet = call.args[0]

            message = unpack_message(packet)

            self.assertEqual(
                message["msg_type"], ACTION_CONFIRM
            )

            executed_ids.append(message["seq_num"])

        self.assertEqual(executed_ids, [7, 6])

        self.assertEqual(self.executor.executed_count, 2)

        self.assertEqual(self.executor.deadline_miss_count, 0)

        self.assertEqual(len(self.executor.pending_commands), 0)

    def test_scheduling_accuracy(self):

        target_time = (
            self.sync.estimated_server_time_us() + 100_000
        )

        message = self.make_command(8, target_time)

        self.executor.start()

        self.assertTrue(
            self.executor.handle_execute_at(message)
        )

        timeout = time.monotonic() + 2

        while not self.sock.sendto.called:

            if time.monotonic() >= timeout:
                self.fail("Command was not executed")

            time.sleep(0.001)

        self.executor.stop()

        packet = self.sock.sendto.call_args.args[0]

        confirmation = unpack_message(packet)

        client_id, actual_time = unpack_action_confirm(
            confirmation["payload"]
        )

        delay_ms = (actual_time - target_time) / 1000

        print(f"Execution delay: {delay_ms:.3f} ms")

        self.assertGreaterEqual(delay_ms, 0)

        self.assertLessEqual(delay_ms, 5)

    def test_csv_logging(self):

        with tempfile.TemporaryDirectory() as folder:

            csv_path = Path(folder) / "execution.csv"

            executor = ClientExecutor(
                sock=self.sock,
                server_addr=("127.0.0.1", 5005),
                client_id=1,
                sync=self.sync,
                csv_path=csv_path
            )

            try:

                now = self.sync.estimated_server_time_us()

                late_command = self.make_command(
                    9, now - 100_000
                )

                valid_command = self.make_command(
                    10, now + 200_000
                )

                self.assertFalse(
                    executor.handle_execute_at(late_command)
                )

                self.assertTrue(
                    executor.handle_execute_at(valid_command)
                )

                executor.start()

                timeout = time.monotonic() + 2

                while not self.sock.sendto.called:

                    if time.monotonic() >= timeout:
                        self.fail("Command was not executed")

                    time.sleep(0.001)

            finally:
                executor.stop()

            with open(csv_path, newline="", encoding="utf-8") as file:

                rows = list(csv.DictReader(file))

            self.assertEqual(len(rows), 2)

            self.assertEqual(rows[0]["command_id"], "9")
            self.assertEqual(rows[0]["executed"], "0")
            self.assertEqual(rows[0]["deadline_miss"], "1")

            self.assertEqual(
                rows[0]["rejection_reason"], "late_command"
            )

            self.assertEqual(rows[1]["command_id"], "10")
            self.assertEqual(rows[1]["executed"], "1")
            self.assertEqual(rows[1]["deadline_miss"], "0")
            self.assertNotEqual(rows[1]["actual_time_us"], "")
            self.assertIn("local_time_us", rows[0])

            self.assertEqual(rows[0]["local_time_us"], "")

            self.assertNotEqual(rows[1]["local_time_us"], "")

            self.assertGreater(int(rows[1]["local_time_us"]), 0)

    def test_monotonic_scheduling(self):

        target_time = (
            self.sync.estimated_server_time_us() + 200_000
        )

        message = self.make_command(11, target_time)

        self.assertTrue(
            self.executor.handle_execute_at(message)
        )

        monotonic_deadline_ns = (
            self.executor.pending_commands[0][0]
        )

        execution_times = []

        self.sock.sendto.side_effect = (
            lambda *args: execution_times.append(
                time.perf_counter_ns()
            )
        )

        self.sync.estimated_server_time_us.side_effect = (
            lambda: time.time_ns() // 1000 + 500_000
        )

        self.executor.start()

        timeout = time.monotonic() + 2

        while not execution_times:

            if time.monotonic() >= timeout:
                self.fail("Command was not executed")

            time.sleep(0.001)

        self.executor.stop()

        execution_delay_ms = (
            execution_times[0] - monotonic_deadline_ns
        ) / 1_000_000

        print("Simulated clock change: +500 ms")

        print(
            f"Monotonic execution delay: "
            f"{execution_delay_ms:.3f} ms"
        )

        self.assertGreaterEqual(execution_delay_ms, 0)

        self.assertLessEqual(execution_delay_ms, 5)

        self.assertEqual(self.executor.executed_count, 1)

        self.assertEqual(self.executor.deadline_miss_count, 0)

        self.sock.sendto.assert_called_once()