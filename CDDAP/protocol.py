"""
CDDAP Phase 1: shared binary packet format
All multi-byte integers use network byte order (big-endian).
Header format: Timestamp, SeqNum, Message_Type, Action_Command, Payload_Length.
"""

import struct
import time

HEADER_FORMAT = "!QIBBH"
HEADER_SIZE = struct.calcsize(HEADER_FORMAT)
MAX_PAYLOAD = 256

# Message types
INIT = 1
DATA = 2
INIT_ACK = 3
DATA_ACK = 4
SYNC_REQ = 5
SYNC_RESP = 6

MESSAGE_NAMES = {
    INIT: "INIT",
    DATA: "DATA",
    INIT_ACK: "INIT_ACK",
    DATA_ACK: "DATA_ACK",
    SYNC_REQ: "SYNC_REQ",
    SYNC_RESP: "SYNC_RESP",
}

# Action commands
NO_OP = 0
TEST_ACTION = 1

VALID_MESSAGE_TYPES = set(MESSAGE_NAMES)
VALID_ACTION_COMMANDS = {NO_OP, TEST_ACTION}


def current_timestamp_us():
    """Return the current Unix timestamp in microseconds."""
    return time.time_ns() // 1_000


def pack_sync_response(t1, t2, t3):
    """Pack synchronization timestamps into payload."""
    for timestamp in (t1, t2, t3):
        if type(timestamp) is not int or not 0 <= timestamp <= 0xFFFFFFFFFFFFFFFF:
            raise ValueError("Invalid synchronization timestamp")

    return struct.pack("!QQQ", t1, t2, t3)


def unpack_sync_response(payload):
    """Unpack synchronization timestamps from payload."""
    if not isinstance(payload, bytes) or len(payload) != 24:
        raise ValueError("Invalid SYNC_RESP payload")

    return struct.unpack("!QQQ", payload)


def pack_message(timestamp, seq_num, msg_type, action_command=NO_OP, payload=b""):
    """Encode one CDDAP packet as header + payload bytes."""

    if type(timestamp) is not int or not 0 <= timestamp <= 0xFFFFFFFFFFFFFFFF:
        raise ValueError("timestamp must be an unsigned 64-bit integer")

    if type(seq_num) is not int or not 0 <= seq_num <= 0xFFFFFFFF:
        raise ValueError("seq_num must be an unsigned 32-bit integer")

    if type(msg_type) is not int or not 0 <= msg_type <= 0xFF:
        raise ValueError("msg_type must be an unsigned 8-bit integer")

    if msg_type not in VALID_MESSAGE_TYPES:
        raise ValueError(f"unknown message type: {msg_type}")

    if type(action_command) is not int or not 0 <= action_command <= 0xFF:
        raise ValueError("action_command must be an unsigned 8-bit integer")

    if action_command not in VALID_ACTION_COMMANDS:
        raise ValueError(f"Unknown action command: {action_command}")

    if not isinstance(payload, bytes):
        raise TypeError("payload must be bytes")

    if len(payload) > MAX_PAYLOAD:
        raise ValueError(f"payload cannot exceed {MAX_PAYLOAD} bytes")

    header = struct.pack(
        HEADER_FORMAT,
        timestamp,
        seq_num,
        msg_type,
        action_command,
        len(payload),
    )

    return header + payload


def unpack_message(packet):
    """Validate and decode one CDDAP packet."""

    if not isinstance(packet, (bytes, bytearray, memoryview)):
        raise TypeError("packet must be bytes-like")

    packet = bytes(packet)

    if len(packet) < HEADER_SIZE:
        raise ValueError("packet is shorter than the CDDAP header")

    timestamp, seq_num, msg_type, action_command, payload_len = struct.unpack(
        HEADER_FORMAT, packet[:HEADER_SIZE]
    )

    if msg_type not in VALID_MESSAGE_TYPES:
        raise ValueError(f"unknown message type: {msg_type}")

    if action_command not in VALID_ACTION_COMMANDS:
        raise ValueError(f"unknown action command: {action_command}")

    if payload_len > MAX_PAYLOAD:
        raise ValueError(f"payload length exceeds {MAX_PAYLOAD} bytes")

    if len(packet) != HEADER_SIZE + payload_len:
        raise ValueError("packet size does not match Payload_Length")

    return {
        "timestamp": timestamp,
        "seq_num": seq_num,
        "msg_type": msg_type,
        "msg_type_name": MESSAGE_NAMES[msg_type],
        "action_command": action_command,
        "payload_length": payload_len,
        "payload": packet[HEADER_SIZE:],
    }