"""Handle server synchronization requests."""

import threading

from protocol import (
    SYNC_RESP,
    NO_OP,
    current_timestamp_us,
    pack_message,
    pack_sync_response,
)

# Store received sequence numbers for each client
sync_sequences = {}
sync_lock = threading.Lock()


def handle_sync(message, address, client_id, t2, server_socket, logger):
    """Validate a sync request and send a sync response."""

    seq_num = message["seq_num"]
    t1 = message["timestamp"]

    # Validate synchronization request
    if message["action_command"] != NO_OP or message["payload"]:
        logger.warning(
            "SYNC_REQ rejected: malformed request | Client ID: %s | Seq: %d",
            client_id,
            seq_num,
        )
        return

    # Check for duplicate sequence numbers
    with sync_lock:
        if client_id not in sync_sequences:
            sync_sequences[client_id] = set()

        if seq_num in sync_sequences[client_id]:
            logger.warning(
                "SYNC_REQ rejected: duplicate sequence | Client ID: %s | Seq: %d",
                client_id,
                seq_num,
            )
            return

        sync_sequences[client_id].add(seq_num)

    # Server send timestamp
    t3 = current_timestamp_us()

    # Pack T1, T2, and T3 into payload
    payload = pack_sync_response(t1, t2, t3)

    response = pack_message(
        timestamp=t3,
        seq_num=seq_num,
        msg_type=SYNC_RESP,
        action_command=NO_OP,
        payload=payload,
    )

    server_socket.sendto(response, address)

    logger.info(
        "SYNC_RESP sent | Client ID: %s | Seq: %d | T1: %d | T2: %d | T3: %d",
        client_id,
        seq_num,
        t1,
        t2,
        t3,
    )