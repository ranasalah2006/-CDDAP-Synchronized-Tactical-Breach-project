
"""
CDDAP Phase 2 - Server Commands.

Responsible for sending EXECUTE_AT commands,
receiving ACTION_CONFIRM messages, and recording metrics.
"""

import csv
import logging
import threading
import time
from pathlib import Path

from protocol import (
    EXECUTE_AT,
    ACTION_CONFIRM,
    TEST_ACTION,
    current_timestamp_us,
    pack_message,
    unpack_message,
    pack_execute_at,
    unpack_action_confirm,
)


MAX_CLIENTS = 4
MIN_DELAY_MS = 300
MAX_DELAY_MS = 1000


class ServerCommandCoordinator:

    def __init__(self, csv_path=None, logger=None):

        self.csv_path = (
            Path(csv_path)
            if csv_path
            else Path(__file__).with_name("server_commands.csv")
        )

        self.logger = logger or logging.getLogger("CDDAP_Server")

        self.next_seq_num = 1

        self.pending_commands = {}

        self.lock = threading.Lock()

    def send_execute_at(
        self,
        server_socket,
        clients,
        clients_lock,
        delay_ms=500,
        action_command=TEST_ACTION,
    ):
        """Send the same execution command to all registered clients."""

        if not MIN_DELAY_MS <= delay_ms <= MAX_DELAY_MS:
            raise ValueError("Delay must be between 300 and 1000 ms")

        # Take a safe snapshot of registered clients.
        with clients_lock:
            registered_clients = dict(clients)

        if len(registered_clients) != MAX_CLIENTS:
            raise RuntimeError(
                f"Expected {MAX_CLIENTS} registered clients, "
                f"but found {len(registered_clients)}"
            )

        with self.lock:

            if self.next_seq_num > 0xFFFFFFFF:
                raise OverflowError("Sequence number limit reached")

            seq_num = self.next_seq_num
            self.next_seq_num += 1

            server_time = current_timestamp_us()
            execute_time = server_time + delay_ms * 1000

            payload = pack_execute_at(execute_time)

            packet = pack_message(
                timestamp=server_time,
                seq_num=seq_num,
                msg_type=EXECUTE_AT,
                action_command=action_command,
                payload=payload,
            )

            # Register the command before sending to avoid losing
            # fast confirmations from clients.
            self.pending_commands[seq_num] = {
                "execute_time": execute_time,
                "expected_clients": registered_clients,
                "confirmations": {},
                "created_at": time.monotonic(),
            }

        sent_clients = []
        failed_clients = []

        # Send exactly the same packet to every client.
        for client_id, address in registered_clients.items():

            try:
                server_socket.sendto(packet, address)
                sent_clients.append(client_id)

                self.logger.info(
                    "EXECUTE_AT sent | Client: %s | Seq: %d | Deadline: %d",
                    client_id,
                    seq_num,
                    execute_time,
                )

            except OSError:
                failed_clients.append(client_id)

                self.logger.exception(
                    "EXECUTE_AT send failed | Client: %s | Seq: %d",
                    client_id,
                    seq_num,
                )

        if failed_clients:
            raise RuntimeError(
                f"Command {seq_num} partially sent. "
                f"Successful: {len(sent_clients)}/{MAX_CLIENTS}. "
                f"Failed clients: {failed_clients}. "
                "Pending command will be finalized after timeout."
            )

        self.logger.info(
            "EXECUTE_AT broadcast completed | Seq: %d | Clients: %d",
            seq_num,
            len(sent_clients),
        )

        return seq_num

    def handle_action_confirm(
        self,
        packet,
        address,
        clients,
        clients_lock,
    ):
        """Process an ACTION_CONFIRM packet from a registered client."""

        message = unpack_message(packet)

        if message["msg_type"] != ACTION_CONFIRM:
            raise ValueError("Expected ACTION_CONFIRM message")

        client_id, actual_time = unpack_action_confirm(
            message["payload"]
        )

        client_id = str(client_id)
        seq_num = message["seq_num"]

        # Verify the sender's registered address.
        with clients_lock:
            registered_address = clients.get(client_id)

        if registered_address is None:
            self.logger.warning(
                "ACTION_CONFIRM rejected: unregistered client %s",
                client_id,
            )
            return "unregistered"

        if registered_address != address:
            self.logger.warning(
                "ACTION_CONFIRM rejected: address mismatch | Client: %s",
                client_id,
            )
            return "address_mismatch"

        with self.lock:

            command = self.pending_commands.get(seq_num)

            if command is None:
                self.logger.warning(
                    "ACTION_CONFIRM rejected: unknown or completed command | "
                    "Client: %s | Seq: %d",
                    client_id,
                    seq_num,
                )
                return "unknown_command"

            if client_id not in command["expected_clients"]:
                return "unexpected_client"

            if command["expected_clients"][client_id] != address:
                return "address_mismatch"

            if client_id in command["confirmations"]:
                self.logger.warning(
                    "Duplicate ACTION_CONFIRM | Client: %s | Seq: %d",
                    client_id,
                    seq_num,
                )
                return "duplicate"

            command["confirmations"][client_id] = actual_time

            self.logger.info(
                "ACTION_CONFIRM received | Client: %s | Seq: %d | Actual: %d",
                client_id,
                seq_num,
                actual_time,
            )

            if (
                len(command["confirmations"])
                == len(command["expected_clients"])
            ):
                self._save_command_results(seq_num, command)
                del self.pending_commands[seq_num]

                self.logger.info(
                    "Command completed | Seq: %d",
                    seq_num,
                )

        return "accepted"

    def finalize_expired_commands(self, timeout_seconds=3):
        """Record commands that did not receive all confirmations in time."""

        current_time = time.monotonic()

        with self.lock:

            expired = []

            for seq_num, command in self.pending_commands.items():

                elapsed = current_time - command["created_at"]

                if elapsed >= timeout_seconds:
                    expired.append(seq_num)

            for seq_num in expired:

                command = self.pending_commands[seq_num]

                self._save_command_results(seq_num, command)

                self.logger.warning(
                    "Command timed out | Seq: %d | Confirmations: %d/%d",
                    seq_num,
                    len(command["confirmations"]),
                    len(command["expected_clients"]),
                )

                del self.pending_commands[seq_num]

        return len(expired)

    def _save_command_results(self, seq_num, command):
        """Calculate metrics and append client results to CSV."""

        confirmations = command["confirmations"]

        all_confirmed = (
            len(confirmations) == len(command["expected_clients"])
        )

        if all_confirmed and confirmations:
            execution_times = list(confirmations.values())

            divergence_ms = (
                max(execution_times) - min(execution_times)
            ) / 1000.0

        else:
            divergence_ms = ""

        rows = []

        for client_id in command["expected_clients"]:

            actual_time = confirmations.get(client_id)

            if actual_time is not None:
                target_error_ms = (
                    actual_time - command["execute_time"]
                ) / 1000.0

                status = "confirmed"

            else:
                target_error_ms = ""
                status = "missing"

            rows.append({
                "seq_num": seq_num,
                "client_id": client_id,
                "execute_at_us": command["execute_time"],
                "actual_time_us": (
                    actual_time if actual_time is not None else ""
                ),
                "target_time_error_ms": target_error_ms,
                "execution_divergence_ms": divergence_ms,
                "status": status,
            })

        fieldnames = [
            "seq_num",
            "client_id",
            "execute_at_us",
            "actual_time_us",
            "target_time_error_ms",
            "execution_divergence_ms",
            "status",
        ]

        self.csv_path.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        file_exists = (
            self.csv_path.exists()
            and self.csv_path.stat().st_size > 0
        )

        with self.csv_path.open(
            "a",
            newline="",
            encoding="utf-8",
        ) as csv_file:

            writer = csv.DictWriter(
                csv_file,
                fieldnames=fieldnames,
            )

            if not file_exists:
                writer.writeheader()

            writer.writerows(rows)
