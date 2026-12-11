"""CDDAP Phase 2 - Client-side clock synchronization (Member 4).

The client periodically sends SYNC_REQ to the server and uses the reply to
estimate how far its own clock is from the server's (the time authority).

    T1 = client local time when SYNC_REQ is sent      (in the SYNC_REQ header)
    T2 = server time when SYNC_REQ is received        (SYNC_RESP payload)
    T3 = server time when SYNC_RESP is sent           (SYNC_RESP payload)
    T4 = client local time when SYNC_RESP is received

    RTT    = (T4 - T1) - (T3 - T2)            -> sync.calculate_rtt
    offset = ((T2 - T1) + (T3 - T4)) / 2      -> sync.calculate_offset
    (offset = server clock - client clock)

A rolling average of the last few offsets smooths out network jitter.
estimated_server_time_us() = local time + rolling offset, and is what the
executor (Member 5) uses to decide when a command's deadline is reached.

--skew-ms adds an artificial, constant error to this client's clock so the
offset is visibly non-zero even when every process runs on the same machine.

Socket ownership: ClientSync does NOT read from the socket. client.py has one
receive loop that passes every SYNC_RESP to handle_sync_response(), and every
EXECUTE_AT to the executor. This lets both parts share one UDP socket.
"""

import csv
import itertools
import threading
import time

from protocol import (
    NO_OP,
    SYNC_REQ,
    SYNC_RESP,
    current_timestamp_us,
    pack_message,
    unpack_sync_response,
)
from sync import RollingAverage, RTTVariance, calculate_offset, calculate_rtt

DEFAULT_INTERVAL_S = 0.2       # send a SYNC_REQ every 200 ms
DEFAULT_WINDOW = 30             # rolling-average / RTT-variance window
PENDING_TIMEOUT_US = 2_000_000 # forget a SYNC_REQ with no reply after 2 s (lost)

CSV_COLUMNS = [
    "local_time_us", "client_id", "seq_num",
    "t1_us", "t2_us", "t3_us", "t4_us",
    "rtt_ms", "offset_ms", "rolling_offset_ms", "rtt_variance_ms2",
    "skew_ms",
]


class ClientSync:
    """Client-side clock synchronization against the CDDAP server."""

    def __init__(self, sock, server_addr, client_id, skew_ms=0.0,
                 interval_s=DEFAULT_INTERVAL_S, window=DEFAULT_WINDOW,
                 csv_path=None, seq_counter=None):
        self.sock = sock
        self.server_addr = server_addr
        self.client_id = client_id
        self.skew_ms = skew_ms
        self.skew_us = int(round(skew_ms * 1000))
        self.interval_s = interval_s

        # Sequence numbers can be shared with the rest of the client
        # (pass the same itertools.count) so every packet has a unique Seq_Num.
        self.seq_counter = seq_counter or itertools.count(1000)

        self.offsets = RollingAverage(window)
        self.rtts = RTTVariance(window)
        self.pending = {}           # seq_num -> T1 of SYNC_REQs still waiting
        self.sample_count = 0
        self.last_rtt_us = None
        self.last_offset_us = None

        self.lock = threading.Lock()
        self.stop_event = threading.Event()
        self.thread = None

        self.csv_file = None
        self.csv_writer = None
        if csv_path:
            self.csv_file = open(csv_path, "w", newline="", encoding="utf-8")
            self.csv_writer = csv.DictWriter(self.csv_file, fieldnames=CSV_COLUMNS)
            self.csv_writer.writeheader()

    # ----- clocks -------------------------------------------------------

    def local_time_us(self):
        """This client's clock in microseconds, including the artificial skew."""
        return current_timestamp_us() + self.skew_us

    def rolling_offset_us(self):
        """Smoothed offset (server - client) in microseconds."""
        with self.lock:
            return self.offsets.average()

    def estimated_server_time_us(self):
        """Best estimate of the server's current time, in microseconds."""
        return int(self.local_time_us() + self.rolling_offset_us())

    def is_synchronized(self):
        """True once at least one valid sync sample has been received."""
        with self.lock:
            return self.sample_count > 0

    # ----- sending ------------------------------------------------------

    def send_sync_request(self):
        """Send one SYNC_REQ. Its header timestamp is T1."""
        seq = next(self.seq_counter) & 0xFFFFFFFF
        t1 = self.local_time_us()
        with self.lock:
            self.pending[seq] = t1
            # Drop requests that never got a reply (lost packets).
            for old_seq in [s for s, t in self.pending.items()
                            if t1 - t > PENDING_TIMEOUT_US]:
                del self.pending[old_seq]
        packet = pack_message(t1, seq, SYNC_REQ, NO_OP)
        self.sock.sendto(packet, self.server_addr)
        return seq

    # ----- receiving ----------------------------------------------------

    def handle_sync_response(self, message, t4=None):
        """Process a decoded SYNC_RESP. Returns True if it was a valid sample.

        Call this from the client's receive loop as soon as the packet arrives
        (or pass t4 = self.local_time_us() taken right after recvfrom).
        """
        if t4 is None:
            t4 = self.local_time_us()
        if message["msg_type"] != SYNC_RESP:
            return False

        seq = message["seq_num"]
        with self.lock:
            sent_t1 = self.pending.pop(seq, None)
        if sent_t1 is None:
            return False            # duplicate, too old, or not ours

        t1, t2, t3 = unpack_sync_response(message["payload"])
        if t1 != sent_t1:
            return False            # server did not echo our T1

        try:
            rtt = calculate_rtt(t1, t2, t3, t4)
        except ValueError:
            return False            # negative RTT -> bad sample, ignore
        offset = calculate_offset(t1, t2, t3, t4)

        with self.lock:
            self.offsets.add(offset)
            self.rtts.add(rtt)
            self.sample_count += 1
            self.last_rtt_us = rtt
            self.last_offset_us = offset
            rolling = self.offsets.average()
            variance = self.rtts.variance()

        if self.csv_writer:
            self.csv_writer.writerow({
                "local_time_us": t4,
                "client_id": self.client_id,
                "seq_num": seq,
                "t1_us": t1, "t2_us": t2, "t3_us": t3, "t4_us": t4,
                "rtt_ms": round(rtt / 1000, 3),
                "offset_ms": round(offset / 1000, 3),
                "rolling_offset_ms": round(rolling / 1000, 3),
                "rtt_variance_ms2": round(variance / 1_000_000, 6),
                "skew_ms": self.skew_ms,
            })
            self.csv_file.flush()
        return True

    # ----- periodic sync loop ------------------------------------------

    def start(self):
        """Start sending SYNC_REQ every interval_s in a background thread."""
        if self.thread and self.thread.is_alive():
            return
        self.stop_event.clear()
        self.thread = threading.Thread(target=self._loop, daemon=True)
        self.thread.start()

    def _loop(self):
        while not self.stop_event.is_set():
            try:
                self.send_sync_request()
            except OSError:
                pass                # socket closed or network error; keep trying
            self.stop_event.wait(self.interval_s)

    def stop(self):
        self.stop_event.set()
        if self.thread:
            self.thread.join(timeout=2)
        if self.csv_file:
            self.csv_file.close()
            self.csv_file = None
            self.csv_writer = None

    # ----- stats --------------------------------------------------------

    def stats(self):
        """Current sync state in milliseconds (handy for logs and tests)."""
        with self.lock:
            return {
                "samples": self.sample_count,
                "last_rtt_ms": None if self.last_rtt_us is None else self.last_rtt_us / 1000,
                "last_offset_ms": None if self.last_offset_us is None else self.last_offset_us / 1000,
                "rolling_offset_ms": self.offsets.average() / 1000,
                "rtt_variance_ms2": self.rtts.variance() / 1_000_000,
            }


def sync_blocking(sync, sock, samples=10, timeout_s=1.0):
    """Simple helper for tests or a standalone client: send `samples` SYNC_REQs
    one at a time, reading each reply from `sock`. Do not use while another
    thread is reading the same socket."""
    from protocol import unpack_message
    sock.settimeout(timeout_s)
    for _ in range(samples):
        sync.send_sync_request()
        try:
            data, _ = sock.recvfrom(1024)
        except OSError:
            continue                # lost reply -> next sample
        t4 = sync.local_time_us()
        try:
            message = unpack_message(data)
        except (ValueError, TypeError):
            continue
        sync.handle_sync_response(message, t4)
        time.sleep(sync.interval_s)
    return sync.stats()
