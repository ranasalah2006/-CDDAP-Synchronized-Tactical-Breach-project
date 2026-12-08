import unittest
import time
from unittest.mock import Mock

from client_sync import ClientSync
from client_executor import ClientExecutor

from protocol import (
    EXECUTE_AT,
    ACTION_CONFIRM,
    SYNC_RESP,
    TEST_ACTION,
    current_timestamp_us,
    pack_execute_at,
    pack_sync_response,
    unpack_message,
    unpack_action_confirm
)


class TestExecutorSync(unittest.TestCase):

    def setUp(self):

        self.sock = Mock()

        self.server_addr = ("127.0.0.1", 5005)

        self.sync = ClientSync(
            sock=self.sock,
            server_addr=self.server_addr,
            client_id=1,
            skew_ms=50.0
        )

        self.executor = ClientExecutor(
            sock=self.sock,
            server_addr=self.server_addr,
            client_id=1,
            sync=self.sync
        )

    def tearDown(self):

        self.executor.stop()
        self.sync.stop()

    def test_execution_with_clock_skew(self):

        self.sync.send_sync_request()

        packet = self.sock.sendto.call_args.args[0]

        request = unpack_message(packet)

        t1 = request["timestamp"]

        t2 = t1 - 50_000 + 1_000
        t3 = t2
        t4 = t1 + 2_000

        response = {
            "msg_type": SYNC_RESP,
            "seq_num": request["seq_num"],
            "payload": pack_sync_response(t1, t2, t3)
        }

        self.sync.handle_sync_response(response, t4=t4)

        self.assertTrue(self.sync.is_synchronized())

        offset = self.sync.rolling_offset_us()

        self.assertAlmostEqual(offset, -50_000, delta=1000)

        self.sock.reset_mock()

        target_time = current_timestamp_us() + 100_000

        message = {
            "msg_type": EXECUTE_AT,
            "seq_num": 100,
            "action_command": TEST_ACTION,
            "payload": pack_execute_at(target_time)
        }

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

        self.assertEqual(
            confirmation["msg_type"], ACTION_CONFIRM
        )

        client_id, actual_time = unpack_action_confirm(
            confirmation["payload"]
        )

        delay_ms = (actual_time - target_time) / 1000

        print(f"Clock skew: 50 ms")
        print(f"Calculated offset: {offset / 1000} ms")
        print(f"Execution delay: {delay_ms:.3f} ms")

        self.assertEqual(client_id, 1)
        self.assertGreaterEqual(delay_ms, 0)
        self.assertLessEqual(delay_ms, 5)

    def test_late_command_after_clock_correction(self):

        self.sync.stop()

        self.sync = ClientSync(
            sock=self.sock,
            server_addr=self.server_addr,
            client_id=1,
            skew_ms=-50.0
        )

        self.executor.sync = self.sync

        self.sync.send_sync_request()

        packet = self.sock.sendto.call_args.args[0]

        request = unpack_message(packet)

        t1 = request["timestamp"]

        t2 = t1 + 50_000 + 1_000
        t3 = t2
        t4 = t1 + 2_000

        response = {
            "msg_type": SYNC_RESP,
            "seq_num": request["seq_num"],
            "payload": pack_sync_response(t1, t2, t3)
        }

        self.sync.handle_sync_response(response, t4=t4)

        self.assertTrue(self.sync.is_synchronized())

        offset = self.sync.rolling_offset_us()

        self.assertAlmostEqual(offset, 50_000, delta=1000)

        self.sock.reset_mock()

        target_time = current_timestamp_us() - 20_000

        message = {
            "msg_type": EXECUTE_AT,
            "seq_num": 101,
            "action_command": TEST_ACTION,
            "payload": pack_execute_at(target_time)
        }

        self.assertFalse(
            self.executor.handle_execute_at(message)
        )

        self.assertEqual(self.executor.deadline_miss_count, 1)

        self.assertEqual(self.executor.executed_count, 0)

        self.assertEqual(len(self.executor.pending_commands), 0)

        self.sock.sendto.assert_not_called()