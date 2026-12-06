import socket
import struct

from protocol import (
    SYNC_REQ,
    SYNC_RESP,
    NO_OP,
    current_timestamp_us,
    pack_message,
    unpack_message,
)

server = ("127.0.0.1", 5005)

client = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
client.settimeout(3)

try:
    request = pack_message(
        timestamp=current_timestamp_us(),
        seq_num=10,
        msg_type=SYNC_REQ,
        action_command=NO_OP,
    )

    client.sendto(request, server)
    print("SYNC_REQ sent")

    response, address = client.recvfrom(272)
    message = unpack_message(response)

    if message["msg_type"] != SYNC_RESP:
        raise ValueError("Invalid SYNC_RESP")

    t2 = struct.unpack("!Q", message["payload"])[0]
    t3 = message["timestamp"]

    print("SYNC_RESP received")
    print("Server receive timestamp:", t2)
    print("Server send timestamp:", t3)

except socket.timeout:
    print("Server did not respond")

finally:
    client.close()