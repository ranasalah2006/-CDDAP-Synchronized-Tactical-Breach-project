import socket

from protocol import (
    INIT,
    INIT_ACK,
    SYNC_REQ,
    SYNC_RESP,
    NO_OP,
    HEADER_SIZE,
    MAX_PAYLOAD,
    current_timestamp_us,
    pack_message,
    unpack_message,
)

server = ("127.0.0.1", 5005)

client = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
client.settimeout(2)

try:
    # Register client
    init_packet = pack_message(
        timestamp=current_timestamp_us(),
        seq_num=1,
        msg_type=INIT,
        action_command=NO_OP,
        payload=b"3",
    )

    client.sendto(init_packet, server)
    response, address = client.recvfrom(HEADER_SIZE + MAX_PAYLOAD)

    if address != server:
        raise ValueError("Response received from unknown address")

    message = unpack_message(response)

    if message["msg_type"] != INIT_ACK:
        raise ValueError("Registration failed")

    print("Client registered successfully!")

    # Create one synchronization request
    request = pack_message(
        timestamp=current_timestamp_us(),
        seq_num=10,
        msg_type=SYNC_REQ,
        action_command=NO_OP,
    )

    # Send first request
    client.sendto(request, server)
    response, address = client.recvfrom(HEADER_SIZE + MAX_PAYLOAD)

    if address != server:
        raise ValueError("Response received from unknown address")

    message = unpack_message(response)

    if message["msg_type"] != SYNC_RESP or message["seq_num"] != 10:
        raise ValueError("Invalid SYNC_RESP")

    print("First SYNC_REQ accepted!")

    # Send the same request again
    client.sendto(request, server)

    try:
        response, address = client.recvfrom(HEADER_SIZE + MAX_PAYLOAD)
        print("ERROR: Duplicate request was accepted!")

    except socket.timeout:
        print("Duplicate request rejected successfully!")

finally:
    client.close()