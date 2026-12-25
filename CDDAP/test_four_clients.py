from email.mime import message
import socket
import threading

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

SERVER = ("127.0.0.1", 5005)


def test_client(client_id):
    client = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    client.settimeout(5)

    try:
        # Register client
        init_packet = pack_message(
            timestamp=current_timestamp_us(),
            seq_num=1,
            msg_type=INIT,
            action_command=NO_OP,
            payload=str(client_id).encode(),
        )

        client.sendto(init_packet, SERVER)
        response, _ = client.recvfrom(HEADER_SIZE + MAX_PAYLOAD)

        if unpack_message(response)["msg_type"] != INIT_ACK:
            print(f"Client {client_id}: Registration failed")
            return

        # Send synchronization request
        t1 = current_timestamp_us()

        request = pack_message(
            timestamp=t1,
            seq_num=2,
            msg_type=SYNC_REQ,
            action_command=NO_OP,
        )

        client.sendto(request, SERVER)
        response, _ = client.recvfrom(HEADER_SIZE + MAX_PAYLOAD)

        message = unpack_message(response)

        if message["msg_type"] != SYNC_RESP:
            print(f"Client {client_id}: Invalid response")
            return

        t4 = current_timestamp_us()
        t1, t2, t3 = unpack_sync_response(message["payload"])

        rtt = (t4 - t1) - (t3 - t2)
        offset = ((t2 - t1) + (t3 - t4)) / 2

        print(
            f"Client {client_id}: SUCCESS | "
            f"RTT: {rtt} us | Offset: {offset} us"
        )

    except socket.timeout:
        print(f"Client {client_id}: TIMEOUT")

    except Exception as error:
        print(f"Client {client_id}: ERROR - {error}")

    finally:
        client.close()


threads = []

for client_id in range(1, 5):
    thread = threading.Thread(
        target=test_client,
        args=(client_id,),
    )
    threads.append(thread)

for thread in threads:
    thread.start()

for thread in threads:
    thread.join()
