
import socket
import sys
import time

from protocol import (
    INIT, INIT_ACK, DATA, DATA_ACK, SYNC_RESP, NO_OP,
    current_timestamp_us, pack_message, unpack_message
)
from client_sync import ClientSync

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

sync = None

try:
    # 1. Register client
    packet = pack_message(
        current_timestamp_us(),
        1,
        INIT,
        NO_OP,
        str(CLIENT_ID).encode()
    )

    client.sendto(packet, SERVER)
    print("INIT sent")

    response, address = client.recvfrom(272)
    message = unpack_message(response)

    if (
        address != SERVER
        or message["msg_type"] != INIT_ACK
        or message["seq_num"] != 1
        or message["action_command"] != NO_OP
        or message["payload_length"] != 0
    ):
        raise ValueError("Invalid INIT_ACK")

    print("Registration successful!")

    # 2. Send DATA
    packet = pack_message(
        current_timestamp_us(),
        2,
        DATA,
        NO_OP,
        b"Hello Server"
    )

    client.sendto(packet, SERVER)
    print("DATA sent")

    response, address = client.recvfrom(272)
    message = unpack_message(response)

    if (
        address != SERVER
        or message["msg_type"] != DATA_ACK
        or message["seq_num"] != 2
        or message["action_command"] != NO_OP
        or message["payload_length"] != 0
    ):
        raise ValueError("Invalid DATA_ACK")

    print("DATA acknowledged!")

    # 3. Start clock synchronization
    sync = ClientSync(
        sock=client,
        server_addr=SERVER,
        client_id=CLIENT_ID
    )

    client.settimeout(0.5)
    sync.start()

    print("\nClock synchronization started...")

    start_time = time.monotonic()

    while time.monotonic() - start_time < 5:
        try:
            response, address = client.recvfrom(272)

            # Capture T4 immediately after receiving the response
            t4 = sync.local_time_us()

            if address != SERVER:
                continue

            message = unpack_message(response)

            if message["msg_type"] == SYNC_RESP:
                valid = sync.handle_sync_response(message, t4)

                if valid:
                    stats = sync.stats()

                    print(
                        f"SYNC_RESP received | "
                        f"Samples: {stats['samples']}"
                    )

        except socket.timeout:
            continue

    # 4. Display synchronization results
    stats = sync.stats()

    print("\nSynchronization Results")
    print("-----------------------")
    print(f"Samples: {stats['samples']}")
    print(f"Last RTT: {stats['last_rtt_ms']} ms")
    print(f"Last Offset: {stats['last_offset_ms']} ms")
    print(f"Rolling Offset: {stats['rolling_offset_ms']} ms")
    print(f"RTT Variance: {stats['rtt_variance_ms2']} ms²")

    if stats["samples"] > 0:
        print("\nSynchronization completed successfully!")
    else:
        print("\nNo valid synchronization responses received.")

except socket.timeout:
    print("Error: Server did not respond")

except (ValueError, TypeError) as error:
    print("Error:", error)

finally:
    if sync:
        sync.stop()

    client.close()
