import socket
import time
import argparse
from pathlib import Path

from protocol import (
    INIT,
    INIT_ACK,
    DATA,
    DATA_ACK,
    SYNC_RESP,
    EXECUTE_AT,
    NO_OP,
    HEADER_SIZE,
    MAX_PAYLOAD,
    current_timestamp_us,
    pack_message,
    unpack_message
)

from client_sync import ClientSync
from client_executor import ClientExecutor

SERVER = ("127.0.0.1", 5005)

parser = argparse.ArgumentParser()

parser.add_argument(
    "client_id",
    type=int,
    choices=range(1, 5)
)

parser.add_argument(
    "--skew-ms",
    type=float,
    default=0.0
)

parser.add_argument(
    "--duration",
    type=float,
    default=60.0
)

parser.add_argument(
    "--output-dir",
    default="results"
)

parser.add_argument(
    "--phase1",
    action="store_true"
)

args = parser.parse_args()

CLIENT_ID = args.client_id

output_dir = Path(args.output_dir)
output_dir.mkdir(parents=True, exist_ok=True)

client = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
client.settimeout(3)

sync = None
executor = None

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

    response, address = client.recvfrom(HEADER_SIZE + MAX_PAYLOAD)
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

    response, address = client.recvfrom(HEADER_SIZE + MAX_PAYLOAD)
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
    if args.phase1:
        print("\nClient completed successfully!")
        raise SystemExit(0)

    # 3. Initialize synchronization and executor

    sync = ClientSync(
        sock=client,
        server_addr=SERVER,
        client_id=CLIENT_ID,
        skew_ms=args.skew_ms,
        csv_path=output_dir / f"client_{CLIENT_ID}_sync.csv"
    )

    executor = ClientExecutor(
        sock=client,
        server_addr=SERVER,
        client_id=CLIENT_ID,
        sync=sync,
        csv_path=output_dir / f"client_{CLIENT_ID}_execution.csv"
    )

    client.settimeout(0.5)

    sync.start()
    executor.start()

    print("\nClock synchronization started...")
    print("Client executor started...")

    # 4. Receive and route messages

    end_time = time.monotonic() + args.duration

    while time.monotonic() < end_time:

        try:
            packet, addr = client.recvfrom(1024)
            t4 = sync.local_time_us()
            received_at = sync.estimated_server_time_us()

        except socket.timeout:
            continue

        if addr != SERVER:
            continue

        try:
            msg = unpack_message(packet)

        except ValueError:
            continue

        if msg["msg_type"] == SYNC_RESP:
            sync.handle_sync_response(msg, t4=t4)

        elif msg["msg_type"] == EXECUTE_AT:
            executor.handle_execute_at(msg, received_at)

    # 5. Display synchronization results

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

    # 6. Display execution results

    executor.stop()
    execution_stats = executor.stats()

    print("\nExecution Results")
    print("-----------------------")
    print(f"Executed commands: {execution_stats['executed_count']}")
    print(f"Deadline misses: {execution_stats['deadline_miss_count']}")
    print(f"Pending commands: {execution_stats['pending_commands']}")

    print("\nClient completed successfully!")

except socket.timeout:
    print("Error: Server did not respond")

except (ValueError, TypeError, OSError) as error:
    print("Error:", error)

except KeyboardInterrupt:
    print("\nClient stopped by user")

finally:

    if executor:
        executor.stop()

    if sync:
        sync.stop()

    client.close()