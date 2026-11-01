"""CDDAP Phase 1 - UDP Server Tests."""

import socket

from protocol import (
    INIT,
    DATA,
    INIT_ACK,
    DATA_ACK,
    current_timestamp_us,
    pack_message,
    unpack_message,
)

SERVER_ADDRESS = ("127.0.0.1", 5005)
TIMEOUT = 3
clients = []


def test_four_clients():
    try:
        # Register four clients
        for client_id in range(1, 5):
            client_socket = socket.socket(
                socket.AF_INET,
                socket.SOCK_DGRAM,
            )
            client_socket.settimeout(TIMEOUT)
            clients.append(client_socket)

            packet = pack_message(
                current_timestamp_us(),
                1,
                INIT,
                payload=str(client_id).encode("utf-8"),
            )

            client_socket.sendto(packet, SERVER_ADDRESS)

            response, _ = client_socket.recvfrom(1024)
            ack = unpack_message(response)

            assert ack["msg_type"] == INIT_ACK
            assert ack["seq_num"] == 1

            print(f"Client {client_id}: INIT_ACK PASS")

        # Send DATA from all clients
        for client_id, client_socket in enumerate(clients, start=1):
            packet = pack_message(
                current_timestamp_us(),
                2,
                DATA,
                payload=f"Hello from Client {client_id}".encode("utf-8"),
            )

            client_socket.sendto(packet, SERVER_ADDRESS)

            response, _ = client_socket.recvfrom(1024)
            ack = unpack_message(response)

            assert ack["msg_type"] == DATA_ACK
            assert ack["seq_num"] == 2

            print(f"Client {client_id}: DATA_ACK PASS")

        print("\nALL SERVER TESTS PASSED!")

    finally:
        for client_socket in clients:
            client_socket.close()


if __name__ == "__main__":
    test_four_clients()