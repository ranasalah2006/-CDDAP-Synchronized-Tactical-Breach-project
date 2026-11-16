
import socket
import sys

from protocol import (
    INIT, INIT_ACK, DATA, DATA_ACK, NO_OP,
    current_timestamp_us, pack_message, unpack_message
)

SERVER = ("127.0.0.1", 5005)

if len(sys.argv) != 2:
    sys.exit("Usage: python client.py <client_id>")

try:
    CLIENT_ID = int(sys.argv[1])
except ValueError:
    sys.exit("Client ID must be an integer")

if not 1 <= CLIENT_ID <= 4:
    sys.exit("Client ID must be between 1 and 4")

client = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
client.settimeout(3)

try:
    # Send INIT
    packet = pack_message(
        current_timestamp_us(),
        1,
        INIT,
        NO_OP,
        str(CLIENT_ID).encode()
    )

    client.sendto(packet, SERVER)
    print("INIT sent")

    # Receive INIT_ACK
    response, address = client.recvfrom(272)
    message = unpack_message(response)

    if (address != SERVER or
        message["msg_type"] != INIT_ACK or
        message["seq_num"] != 1 or
        message["action_command"] != NO_OP or
        message["payload_length"] != 0):
        raise ValueError("Invalid INIT_ACK")

    print("Registration successful!")

    # Send DATA
    packet = pack_message(
        current_timestamp_us(),
        2,
        DATA,
        NO_OP,
        b"Hello Server"
    )

    client.sendto(packet, SERVER)
    print("DATA sent")

    # Receive DATA_ACK
    response, address = client.recvfrom(272)
    message = unpack_message(response)

    if (address != SERVER or
        message["msg_type"] != DATA_ACK or
        message["seq_num"] != 2 or
        message["action_command"] != NO_OP or
        message["payload_length"] != 0):
        raise ValueError("Invalid DATA_ACK")

    print("DATA acknowledged!")
    print("Client completed successfully!")

except socket.timeout:
    print("Error: Server did not respond")

except (ValueError, TypeError) as error:
    print("Error:", error)

finally:
    client.close()
