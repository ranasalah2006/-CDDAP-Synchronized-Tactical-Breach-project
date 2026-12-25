import csv
import heapq
import threading
import time

from protocol import (
    EXECUTE_AT,
    ACTION_CONFIRM,
    TEST_ACTION,
    current_timestamp_us,
    pack_message,
    unpack_execute_at,
    pack_action_confirm,
)


CSV_COLUMNS = [
    "client_id",
    "command_id",
    "received_at_us",
    "target_time_us",
    "actual_time_us",
    "local_time_us",
    "executed",
    "deadline_miss",
    "rejection_reason",
]


class ClientExecutor:

    def __init__(self, sock, server_addr, client_id,
                 sync, csv_path=None):

        self.sock = sock
        self.server_addr = server_addr
        self.client_id = client_id
        self.sync = sync

        self.pending_commands = []
        self.seen_commands = set()

        self.deadline_miss_count = 0
        self.executed_count = 0

        self.condition = threading.Condition()
        self.stop_event = threading.Event()
        self.thread = None

        self.csv_file = None
        self.csv_writer = None

        if csv_path:
            self.csv_file = open(
                csv_path, "w", newline="", encoding="utf-8"
            )

            self.csv_writer = csv.DictWriter(
                self.csv_file,
                fieldnames=CSV_COLUMNS
            )

            self.csv_writer.writeheader()

    def handle_execute_at(self, message, received_at=None):

        if message["msg_type"] != EXECUTE_AT:
            return False

        command_id = message["seq_num"]
        if received_at is None:
            received_at = self.sync.estimated_server_time_us()

        try:
            target_time = unpack_execute_at(message["payload"])
        except (ValueError, TypeError):
            return False

        with self.condition:

            if message["action_command"] != TEST_ACTION:
                self._record(
                    command_id, received_at, target_time,
                    None, False, False, "invalid_action"
                )
                return False

            if command_id in self.seen_commands:
                self._record(
                    command_id, received_at, target_time,
                    None, False, False, "duplicate_command"
                )
                return False

            if not self.sync.is_synchronized():
                self._record(
                    command_id, received_at, target_time,
                    None, False, False, "not_synchronized"
                )
                return False

            self.seen_commands.add(command_id)

            if received_at >= target_time:
                self.deadline_miss_count += 1

                self._record(
                    command_id, received_at, target_time,
                    None, False, True, "late_command"
                )
                return False

            remaining_us = max(
                0,
                target_time - self.sync.estimated_server_time_us()
            )

            monotonic_deadline_ns = (
                time.perf_counter_ns() + remaining_us * 1000
            )

            heapq.heappush(
                self.pending_commands,
                (
                    monotonic_deadline_ns,
                    target_time,
                    command_id,
                    received_at
                )
            )

            self.condition.notify()

        return True   

    def _execution_loop(self):

        while True:

            with self.condition:

                while not self.pending_commands:
                    if self.stop_event.is_set():
                        return

                    self.condition.wait()

                if self.stop_event.is_set():
                    return

                (
                    monotonic_deadline_ns,
                    target_time,
                    command_id,
                    received_at
                ) = self.pending_commands[0]

                remaining_ns = (
                    monotonic_deadline_ns -
                    time.perf_counter_ns()
                )

                if remaining_ns > 20_000_000:

                    self.condition.wait(
                        timeout=min(
                            (remaining_ns - 20_000_000)
                            / 1_000_000_000,
                            0.01
                        )
                    )

                    continue

                if remaining_ns > 0:
                    continue

                heapq.heappop(self.pending_commands)

            self._execute_command(
                command_id, target_time, received_at
            )

    def _execute_command(self, command_id,
                         target_time, received_at):

        actual_time = self.sync.estimated_server_time_us()
        local_time = self.sync.local_time_us()

        payload = pack_action_confirm(
            self.client_id,
            actual_time
        )

        packet = pack_message(
            current_timestamp_us(),
            command_id,
            ACTION_CONFIRM,
            TEST_ACTION,
            payload
        )

        self._record(
            command_id, received_at, target_time,
            actual_time, True, False, "executed",
            local_time=local_time
        )

        try:
            self.sock.sendto(packet, self.server_addr)

        except OSError as error:
            print(
                f"Failed to send confirmation "
                f"for command {command_id}: {error}"
            )

        print(
            f"Command {command_id} executed | "
            f"Target: {target_time} | "
            f"Actual: {actual_time}"
        )

    def start(self):

        if self.thread and self.thread.is_alive():
            return

        self.stop_event.clear()

        self.thread = threading.Thread(
            target=self._execution_loop,
            daemon=True
        )

        self.thread.start()

    def _record(self, command_id, received_at,
                target_time, actual_time,
                executed, deadline_miss, reason,
                local_time=None):

        with self.condition:

            if executed:
                self.executed_count += 1

            if self.csv_writer:
                self.csv_writer.writerow({
                    "client_id": self.client_id,
                    "command_id": command_id,
                    "received_at_us": received_at,
                    "target_time_us": target_time,
                    "actual_time_us": actual_time,
                    "local_time_us": local_time,
                    "executed": int(executed),
                    "deadline_miss": int(deadline_miss),
                    "rejection_reason": "" if executed else reason
                })

                self.csv_file.flush()

    def stop(self):

        self.stop_event.set()

        with self.condition:
            self.condition.notify_all()

        if self.thread:
            self.thread.join()

        with self.condition:
            if self.csv_file:
                self.csv_file.close()
                self.csv_file = None
                self.csv_writer = None

    def stats(self):

        with self.condition:
            return {
                "executed_count": self.executed_count,
                "deadline_miss_count": self.deadline_miss_count,
                "pending_commands": len(self.pending_commands)
            }