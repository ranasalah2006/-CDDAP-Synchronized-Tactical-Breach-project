
"""CDDAP Phase 1 - UDP Server.

Handles client registration and DATA exchange.
"""

import socket
import logging
from pathlib import Path

from protocol import (
    INIT,
    DATA,
    INIT_ACK,
    DATA_ACK,
    NO_OP,
    current_timestamp_us,
    pack_message,
    unpack_message,
)

# Server configuration
HOST = "0.0.0.0"
PORT = 5005
MAX_CLIENTS = 4

# Registered clients: client_id -> (IP, Port)
clients = {}

# Logging configuration
log_file = Path(__file__).with_name("server.log")

logger = logging.getLogger("CDDAP_Server")
logger.setLevel(logging.INFO)
logger.handlers.clear()

formatter = logging.Formatter(
    "%(asctime)s | %(levelname)s | %(message)s",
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

        if client_id in clients:
            if clients[client_id] == address:
                logger.info(
                    "Client %s already registered | %s",
                    client_id,
                    address,
                )
                send_ack(
                    server_socket, address,
                    message["seq_num"], INIT_ACK
                )
            else:
                logger.warning(
                    "INIT rejected: duplicate client ID %s | %s",
                    client_id,
                    address,
                )
            return

        if len(clients) >= MAX_CLIENTS:
            logger.warning("INIT rejected: maximum clients reached")
            return

        clients[client_id] = address

        logger.info(
            "INIT received | Client ID: %s | Seq: %d | Timestamp: %d",
            client_id,
            message["seq_num"],
            message["timestamp"],
        )

        send_ack(
            server_socket, address,
            message["seq_num"], INIT_ACK
        )

        logger.info(
            "Client registered | ID: %s | Address: %s | Total: %d/%d",
            client_id,
            address,
            len(clients),
            MAX_CLIENTS,
        )

    except UnicodeDecodeError:
        logger.warning("INIT rejected: invalid UTF-8 payload | %s", address)


def handle_data(message, address, server_socket):
    """Receive DATA from registered clients and acknowledge it."""

    client_id = next(
        (
            cid for cid, client_address in clients.items()
            if client_address == address
        ),
        None,
    )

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
        server_socket, address,
        message["seq_num"], DATA_ACK
    )


def start_server():
    """Create and run the UDP server."""

    server_socket = socket.socket(
        socket.AF_INET,
        socket.SOCK_DGRAM,
    )

    try:
        server_socket.bind((HOST, PORT))

        logger.info("CDDAP UDP Server started")
        logger.info("Listening on %s:%d", HOST, PORT)
        logger.info("Maximum supported clients: %d", MAX_CLIENTS)

        while True:
            packet, address = server_socket.recvfrom(65535)

            try:
                message = unpack_message(packet)

                if message["msg_type"] == INIT:
                    register_client(
                        message, address, server_socket
                    )

                elif message["msg_type"] == DATA:
                    handle_data(
                        message, address, server_socket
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

    except KeyboardInterrupt:
        logger.info("Server shutting down...")

    finally:
        server_socket.close()
        logger.info("Server stopped")


if __name__ == "__main__":
    start_server()
