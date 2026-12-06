"""Tests for client_sync.py (Member 4): synchronization accuracy.

Uses a small fake time server (no dependency on server.py), so it runs
before the real server's SYNC handler is finished.

The fake server can simulate network delay by sleeping before stamping T2
(forward delay) and after stamping T3 (return delay).

Run:  python -m unittest test_client_sync -v
"""

import csv
import os
import socket
import tempfile
import threading
import time
import unittest

from protocol import (
    SYNC_REQ,
    SYNC_RESP,
    NO_OP,
    current_timestamp_us,
    pack_message,
    pack_sync_response,
    unpack_message,
)
from client_sync import ClientSync, sync_blocking


class FakeSyncServer:
    """Replies to SYNC_REQ with SYNC_RESP(T1, T2, T3) using the real clock."""

    def __init__(self, forward_delay_ms=0, return_delay_ms=0):
        self.forward = forward_delay_ms / 1000
        self.ret = return_delay_ms / 1000
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind(("127.0.0.1", 0))
        self.sock.settimeout(0.2)
        self.address = self.sock.getsockname()
        self.running = True
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def _run(self):
        while self.running:
            try:
                data, addr = self.sock.recvfrom(1024)
            except socket.timeout:
                continue
            except OSError:
                break
            msg = unpack_message(data)
            if msg["msg_type"] != SYNC_REQ:
                continue
            time.sleep(self.forward)                 # simulated forward delay
            t2 = current_timestamp_us()
            t3 = current_timestamp_us()
            reply = pack_message(t3, msg["seq_num"], SYNC_RESP, NO_OP,
                                 pack_sync_response(msg["timestamp"], t2, t3))
            time.sleep(self.ret)                     # simulated return delay
            self.sock.sendto(reply, addr)

    def close(self):
        self.running = False
        self.thread.join(timeout=1)
        self.sock.close()


class ClientSyncTests(unittest.TestCase):

    def setUp(self):
        self.client_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.client_sock.close()
        self.tmp.cleanup()

    def run_sync(self, skew_ms, forward_ms=0, return_ms=0, samples=10):
        server = FakeSyncServer(forward_ms, return_ms)
        try:
            csv_path = os.path.join(self.tmp.name, "sync.csv")
            sync = ClientSync(self.client_sock, server.address, client_id=1,
                              skew_ms=skew_ms, interval_s=0.02, csv_path=csv_path)
            stats = sync_blocking(sync, self.client_sock, samples=samples)
            est_error_ms = (sync.estimated_server_time_us() - current_timestamp_us()) / 1000
            sync.stop()
            return sync, stats, est_error_ms, csv_path
        finally:
            server.close()

    def test_no_skew_offset_near_zero(self):
        _, stats, est_err, _ = self.run_sync(skew_ms=0)
        self.assertEqual(stats["samples"], 10)
        self.assertAlmostEqual(stats["rolling_offset_ms"], 0, delta=2)
        self.assertAlmostEqual(est_err, 0, delta=2)

    def test_offset_cancels_artificial_skew(self):
        # Client clock is +37 ms ahead -> offset (server - client) ~ -37 ms.
        for skew in (37, -25, 60):
            with self.subTest(skew_ms=skew):
                _, stats, est_err, _ = self.run_sync(skew_ms=skew)
                self.assertAlmostEqual(stats["rolling_offset_ms"], -skew, delta=2)
                # estimated_server_time must match the real (server) clock
                self.assertAlmostEqual(est_err, 0, delta=2)

    def test_symmetric_delay_rtt_and_offset(self):
        # 25 ms each way -> RTT ~ 50 ms, offset still correct.
        _, stats, est_err, _ = self.run_sync(skew_ms=37, forward_ms=25,
                                             return_ms=25, samples=6)
        self.assertAlmostEqual(stats["last_rtt_ms"], 50, delta=8)
        self.assertAlmostEqual(stats["rolling_offset_ms"], -37, delta=3)
        self.assertAlmostEqual(est_err, 0, delta=3)

    def test_asymmetric_delay_biases_offset(self):
        # 40 ms forward, 0 ms return -> offset biased by +(40-0)/2 = +20 ms.
        # This is the known limitation of the NTP-style formula.
        _, stats, _, _ = self.run_sync(skew_ms=0, forward_ms=40,
                                       return_ms=0, samples=5)
        self.assertAlmostEqual(stats["rolling_offset_ms"], 20, delta=4)

    def test_csv_written(self):
        _, _, _, csv_path = self.run_sync(skew_ms=37, samples=5)
        with open(csv_path, newline="", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(len(rows), 5)
        self.assertEqual(rows[0]["client_id"], "1")
        self.assertAlmostEqual(float(rows[-1]["rolling_offset_ms"]), -37, delta=2)
        for column in ("rtt_ms", "offset_ms", "rtt_variance_ms2", "skew_ms"):
            self.assertIn(column, rows[0])

    def test_unknown_or_duplicate_response_is_ignored(self):
        sync = ClientSync(self.client_sock, ("127.0.0.1", 9), client_id=1)
        now = current_timestamp_us()
        fake = {"msg_type": SYNC_RESP, "seq_num": 12345,
                "payload": pack_sync_response(now, now, now)}
        self.assertFalse(sync.handle_sync_response(fake, now))
        self.assertFalse(sync.is_synchronized())

    def test_lost_replies_do_not_break_sync(self):
        # Server address with nobody listening -> every reply is "lost".
        sync = ClientSync(self.client_sock, ("127.0.0.1", 9), client_id=1,
                          interval_s=0.01)
        stats = sync_blocking(sync, self.client_sock, samples=3, timeout_s=0.05)
        self.assertEqual(stats["samples"], 0)
        self.assertEqual(sync.rolling_offset_us(), 0.0)

    def test_background_thread_sends_periodically(self):
        server = FakeSyncServer()
        try:
            sync = ClientSync(self.client_sock, server.address, client_id=2,
                              skew_ms=15, interval_s=0.02)
            self.client_sock.settimeout(0.2)
            sync.start()
            deadline = time.time() + 1.0
            while time.time() < deadline and sync.stats()["samples"] < 5:
                try:
                    data, _ = self.client_sock.recvfrom(1024)
                except socket.timeout:
                    continue
                sync.handle_sync_response(unpack_message(data), sync.local_time_us())
            sync.stop()
            self.assertGreaterEqual(sync.stats()["samples"], 5)
            self.assertAlmostEqual(sync.stats()["rolling_offset_ms"], -15, delta=2)
        finally:
            server.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
