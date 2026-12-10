
"""CDDAP Phase 1 - UDP Server.

Handles client registration, DATA exchange, and synchronization.
"""

import socket
import logging
import threading
from pathlib import Path

from protocol import (
    INIT,
    DATA,
    INIT_ACK,
    DATA_ACK,
    SYNC_REQ,
    ACTION_CONFIRM,
    NO_OP,
    current_timestamp_us,
    pack_message,
    unpack_message,
)

from server_sync import handle_sync
from server_commands import ServerCommandCoordinator


# Server configuration
HOST = "0.0.0.0"
PORT = 5005
MAX_CLIENTS = 4

# Registered clients: client_id -> (IP, Port)
clients = {}

# Lock for accessing registered clients
clients_lock = threading.Lock()


# Logging configuration
log_file = Path(__file__).with_name("server.log")

logger = logging.getLogger("CDDAP_Server")
logger.setLevel(logging.INFO)
logger.handlers.clear()

formatter = logging.Formatter(
    "%(asctime)s.%(msecs)03d | %(levelname)s | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)

console_handler = logging.StreamHandler()
console_handler.setFormatter(formatter)

file_handler = logging.FileHandler(log_file, encoding="utf-8")
file_handler.setFormatter(formatter)

logger.addHandler(console_handler)
logger.addHandler(file_handler)


def send_ack(server_socket, address, seq_num, msg_type):
    """Send an acknowledgment using the original sequence number."""

    packet = pack_message(
        timestamp=current_timestamp_us(),
        seq_num=seq_num,
        msg_type=msg_type,
        action_command=NO_OP,
    )

    server_socket.sendto(packet, address)

    logger.info(
        "%s sent | Address: %s | Seq: %d",
        "INIT_ACK" if msg_type == INIT_ACK else "DATA_ACK",
        address,
        seq_num,
    )


def register_client(message, address, server_socket):
    """Validate and register a client."""

    try:
        client_id = message["payload"].decode("utf-8").strip()

        if not client_id:
            logger.warning("INIT rejected: empty client ID | %s", address)
            return

        if not client_id.isdigit() or not 1 <= int(client_id) <= MAX_CLIENTS:
            logger.warning("INIT rejected: invalid client ID | %s", address)
            return

        with clients_lock:
            if client_id in clients:
                if clients[client_id] == address:
                    status = "already_registered"
                else:
                    status = "duplicate"
            elif len(clients) >= MAX_CLIENTS:
                status = "full"
            else:
                clients[client_id] = address
                status = "registered"

            total_clients = len(clients)

        if status == "already_registered":
            logger.info(
                "Client %s already registered | %s",
                client_id,
                address,
            )
            send_ack(server_socket, address, message["seq_num"], INIT_ACK)
            return

        if status == "duplicate":
            logger.warning(
                "INIT rejected: duplicate client ID %s | %s",
                client_id,
                address,
            )
            return

        if status == "full":
            logger.warning("INIT rejected: maximum clients reached")
            return

        logger.info(
            "INIT received | Client ID: %s | Seq: %d | Timestamp: %d",
            client_id,
            message["seq_num"],
            message["timestamp"],
        )

        send_ack(server_socket, address, message["seq_num"], INIT_ACK)

        logger.info(
            "Client registered | ID: %s | Address: %s | Total: %d/%d",
            client_id,
            address,
            total_clients,
            MAX_CLIENTS,
        )

    except UnicodeDecodeError:
        logger.warning("INIT rejected: invalid UTF-8 payload | %s", address)


def get_client_id(address):
    """Get the ID of a registered client."""

    with clients_lock:
        for client_id, client_address in clients.items():
            if client_address == address:
                return client_id

    return None


def handle_data(message, address, server_socket):
    """Receive DATA from registered clients and acknowledge it."""

    client_id = get_client_id(address)

    if client_id is None:
        logger.warning(
            "DATA rejected: unregistered client | %s",
            address,
        )
        return

    logger.info(
        "DATA received | Client ID: %s | Seq: %d | "
        "Timestamp: %d | Payload: %r",
        client_id,
        message["seq_num"],
        message["timestamp"],
        message["payload"],
    )

    send_ack(
        server_socket,
        address,
        message["seq_num"],
        DATA_ACK,
    )


def process_packet(
    packet,
    address,
    server_socket,
    t2,
    command_coordinator,
):
    """Process an incoming packet in a separate thread."""

    try:
        message = unpack_message(packet)

        if message["msg_type"] == INIT:
            register_client(message, address, server_socket)

        elif message["msg_type"] == DATA:
            handle_data(message, address, server_socket)

        elif message["msg_type"] == SYNC_REQ:

            client_id = get_client_id(address)

            if client_id is None:
                logger.warning(
                    "SYNC_REQ rejected: unregistered client | %s",
                    address,
                )
                return

            logger.info(
                "SYNC_REQ received | Client ID: %s | Seq: %d | T1: %d | T2: %d",
                client_id,
                message["seq_num"],
                message["timestamp"],
                t2,
            )

            handle_sync(
                message,
                address,
                client_id,
                t2,
                server_socket,
                logger,
            )

        elif message["msg_type"] == ACTION_CONFIRM:

            result = command_coordinator.handle_action_confirm(
                packet,
                address,
                clients,
                clients_lock,
            )

            logger.info(
                "ACTION_CONFIRM processing result: %s | Address: %s | Seq: %d",
                result,
                address,
                message["seq_num"],
            )

        else:
            logger.warning(
                "Unexpected message type: %s | %s",
                message["msg_type_name"],
                address,
            )

    except (ValueError, TypeError) as error:
        logger.warning(
            "Invalid packet | Address: %s | Error: %s",
            address,
            error,
        )

    except Exception:
        logger.exception(
            "Error processing packet | Address: %s",
            address,
        )

def command_terminal(command_coordinator, server_socket, shutdown_event):
    """Read commands from the server terminal."""

    print("\nServer commands:")
    print("send [delay_ms] - Send EXECUTE_AT to all clients")
    print("quit            - Stop the server")

    while not shutdown_event.is_set():

        try:
            command = input("\nCDDAP> ").strip().lower()

        except EOFError:
            shutdown_event.set()
            break

        if command == "quit":
            logger.info("Shutdown requested from terminal")
            shutdown_event.set()
            break

        elif command == "send" or command.startswith("send "):

            parts = command.split()

            if len(parts) == 1:
                delay_ms = 500

            elif len(parts) == 2:
                try:
                    delay_ms = int(parts[1])
                except ValueError:
                    print("Invalid delay. Use a number in milliseconds.")
                    continue

            else:
                print("Usage: send [delay_ms]")
                continue

            try:
                with clients_lock:
                    registered_count = len(clients)

                if registered_count != MAX_CLIENTS:
                    print(
                        f"Waiting for clients: "
                        f"{registered_count}/{MAX_CLIENTS}"
                    )
                    continue

                seq_num = command_coordinator.send_execute_at(
                    server_socket,
                    clients,
                    clients_lock,
                    delay_ms=delay_ms,
                )

                print(f"Command sent successfully. Sequence: {seq_num}")

            except (ValueError, RuntimeError, OverflowError) as error:
                print("Cannot send command:", error)

        elif command == "":
            continue

        else:
            print("Unknown command. Use send or quit.")

def start_server():
    """Create and run the UDP server."""

    server_socket = socket.socket(
        socket.AF_INET,
        socket.SOCK_DGRAM,
    )

    shutdown_event = threading.Event()

    command_coordinator = ServerCommandCoordinator(
        logger=logger
    )

    try:
        server_socket.bind((HOST, PORT))
        server_socket.settimeout(0.5)

        logger.info("CDDAP UDP Server started")
        logger.info("Listening on %s:%d", HOST, PORT)
        logger.info("Maximum supported clients: %d", MAX_CLIENTS)

        # Start terminal command handler.
        terminal_thread = threading.Thread(
            target=command_terminal,
            args=(
                command_coordinator,
                server_socket,
                shutdown_event,
            ),
            daemon=True,
        )

        terminal_thread.start()

        while not shutdown_event.is_set():

            try:
                packet, address = server_socket.recvfrom(65535)

            except socket.timeout:
                command_coordinator.finalize_expired_commands()
                continue

            except ConnectionResetError:
                logger.warning(
                    "UDP connection reset by remote host. Continuing server..."
                )
                command_coordinator.finalize_expired_commands()
                continue

            # Capture server receive timestamp.
            t2 = current_timestamp_us()

            thread = threading.Thread(
                target=process_packet,
                args=(
                    packet,
                    address,
                    server_socket,
                    t2,
                    command_coordinator,
                ),
                daemon=True,
            )

            thread.start()

            # Check for expired commands.
            command_coordinator.finalize_expired_commands()

    except KeyboardInterrupt:
        logger.info("Server shutting down...")

    finally:
        shutdown_event.set()
        server_socket.close()
        logger.info("Server stopped")


if __name__ == "__main__":
    start_server()
