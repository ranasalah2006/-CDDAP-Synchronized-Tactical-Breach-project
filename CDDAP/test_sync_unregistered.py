import socket

from protocol import (
    SYNC_REQ,
    NO_OP,
    HEADER_SIZE,
    MAX_PAYLOAD,
    current_timestamp_us,
    pack_message,
)

server = ("127.0.0.1", 5005)

client = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
client.settimeout(2)

try:
    request = pack_message(
        timestamp=current_timestamp_us(),
        seq_num=20,
        msg_type=SYNC_REQ,
        action_command=NO_OP,
    )

    client.sendto(request, server)
    print("SYNC_REQ sent from unregistered client")

    try:
        response, address = client.recvfrom(HEADER_SIZE + MAX_PAYLOAD)

        if address != server:
            raise ValueError("Response received from unknown address")

        print("ERROR: Server responded to unregistered client!")

    except socket.timeout:
        print("Unregistered client rejected successfully!")

finally:
    client.close()