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
    unpack_sync_response,
)

server = ("127.0.0.1", 5005)

client = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
client.settimeout(3)

try:
    # Register client
    init_packet = pack_message(
        timestamp=current_timestamp_us(),
        seq_num=1,
        msg_type=INIT,
        action_command=NO_OP,
        payload=b"2",
    )

    client.sendto(init_packet, server)

    response, address = client.recvfrom(HEADER_SIZE + MAX_PAYLOAD)

    if address != server:
        raise ValueError("Response received from unknown address")

    message = unpack_message(response)

    if message["msg_type"] != INIT_ACK:
        raise ValueError("Registration failed")

    print("Client registered successfully!")

    # Send SYNC_REQ
    t1 = current_timestamp_us()

    sync_packet = pack_message(
        timestamp=t1,
        seq_num=2,
        msg_type=SYNC_REQ,
        action_command=NO_OP,
    )

    client.sendto(sync_packet, server)
    print("SYNC_REQ sent")

    # Receive SYNC_RESP
    response, address = client.recvfrom(HEADER_SIZE + MAX_PAYLOAD)
    t4 = current_timestamp_us()

    if address != server:
        raise ValueError("Response received from unknown address")

    message = unpack_message(response)

    if message["msg_type"] != SYNC_RESP:
        raise ValueError("Invalid SYNC_RESP")

    if message["seq_num"] != 2:
        raise ValueError("Sequence number mismatch")

    # Extract T1, T2, T3 from payload
    t1_response, t2, t3 = unpack_sync_response(message["payload"])

    if t1_response != t1:
        raise ValueError("T1 mismatch")

    if message["timestamp"] != t3:
        raise ValueError("T3 mismatch")

    # Calculate RTT and clock offset
    rtt = (t4 - t1) - (t3 - t2)
    offset = ((t2 - t1) + (t3 - t4)) / 2

    print("SYNC_RESP received successfully!")
    print("T1:", t1)
    print("T2:", t2)
    print("T3:", t3)
    print("T4:", t4)

    print("RTT:", rtt, "microseconds")
    print("Offset:", offset, "microseconds")

except socket.timeout:
    print("Error: Server did not respond")

except (ValueError, TypeError) as error:
    print("Error:", error)

finally:
    client.close()