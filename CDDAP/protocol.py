"""
CDDAP Phase 3: Shared binary packet format.

All multi-byte integers use network byte order (big-endian).
Header format: Version, Timestamp, SeqNum, Message_Type,
Action_Command, Payload_Length.
"""

import struct
import time


# Protocol version
PROTOCOL_VERSION = 1

# Header format and sizes
HEADER_FORMAT = "!BQIBBH"
HEADER_SIZE = struct.calcsize(HEADER_FORMAT)
MAX_PAYLOAD = 256


# Message types
INIT = 1
DATA = 2
INIT_ACK = 3
DATA_ACK = 4
SYNC_REQ = 5
SYNC_RESP = 6
EXECUTE_AT = 7
ACTION_CONFIRM = 8


# Mapping message types to names
MESSAGE_NAMES = {
    INIT: "INIT",
    DATA: "DATA",
    INIT_ACK: "INIT_ACK",
    DATA_ACK: "DATA_ACK",
    SYNC_REQ: "SYNC_REQ",
    SYNC_RESP: "SYNC_RESP",
    EXECUTE_AT: "EXECUTE_AT",
    ACTION_CONFIRM: "ACTION_CONFIRM",
}


# Action commands
NO_OP = 0
TEST_ACTION = 1

VALID_MESSAGE_TYPES = set(MESSAGE_NAMES)
VALID_ACTION_COMMANDS = {NO_OP, TEST_ACTION}


def current_timestamp_us():
    """Return current Unix timestamp in microseconds."""
    return time.time_ns() // 1_000


# Validate payload size for each message type
def validate_payload(msg_type, payload):
    expected_lengths = {
        SYNC_REQ: 0,
        SYNC_RESP: 24,
        EXECUTE_AT: 8,
        ACTION_CONFIRM: 10,
    }

    if msg_type in expected_lengths:
        if len(payload) != expected_lengths[msg_type]:
            raise ValueError("Invalid payload length for message type")


# Pack synchronization timestamps
def pack_sync_response(t1, t2, t3):
    for timestamp in (t1, t2, t3):
        if type(timestamp) is not int or not 0 <= timestamp <= 0xFFFFFFFFFFFFFFFF:
            raise ValueError("Invalid synchronization timestamp")

    return struct.pack("!QQQ", t1, t2, t3)


# Unpack synchronization timestamps
def unpack_sync_response(payload):
    if len(payload) != 24:
        raise ValueError("Invalid SYNC_RESP payload length")

    return struct.unpack("!QQQ", payload)


# Pack execution deadline
def pack_execute_at(execute_time):
    return struct.pack("!Q", execute_time)


# Unpack execution deadline
def unpack_execute_at(payload):
    if len(payload) != 8:
        raise ValueError("EXECUTE_AT payload must be 8 bytes")

    return struct.unpack("!Q", payload)[0]


# Pack action confirmation
def pack_action_confirm(client_id, actual_time):
    return struct.pack("!HQ", client_id, actual_time)


# Unpack action confirmation
def unpack_action_confirm(payload):
    if len(payload) != 10:
        raise ValueError("ACTION_CONFIRM payload must be 10 bytes")

    return struct.unpack("!HQ", payload)


# Convert header and payload into a complete binary packet
def pack_message(timestamp, seq_num, msg_type,
                 action_command=NO_OP, payload=b""):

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

    validate_payload(msg_type, payload)

    header = struct.pack(
        HEADER_FORMAT,
        PROTOCOL_VERSION,
        timestamp,
        seq_num,
        msg_type,
        action_command,
        len(payload),
    )

    return header + payload


# Decode a received binary packet
def unpack_message(packet):

    if not isinstance(packet, (bytes, bytearray, memoryview)):
        raise TypeError("packet must be bytes-like")

    packet = bytes(packet)

    if len(packet) < HEADER_SIZE:
        raise ValueError("packet is shorter than the CDDAP header")

    version, timestamp, seq_num, msg_type, action_command, payload_len = struct.unpack(
        HEADER_FORMAT, packet[:HEADER_SIZE]
    )

    # Validate protocol version
    if version != PROTOCOL_VERSION:
        raise ValueError(f"Unsupported protocol version: {version}")

    if msg_type not in VALID_MESSAGE_TYPES:
        raise ValueError(f"unknown message type: {msg_type}")

    if action_command not in VALID_ACTION_COMMANDS:
        raise ValueError(f"unknown action command: {action_command}")

    if payload_len > MAX_PAYLOAD:
        raise ValueError(f"payload length exceeds {MAX_PAYLOAD} bytes")

    if len(packet) != HEADER_SIZE + payload_len:
        raise ValueError("packet size does not match Payload_Length")

    payload = packet[HEADER_SIZE:]

    validate_payload(msg_type, payload)

    return {
        "version": version,
        "timestamp": timestamp,
        "seq_num": seq_num,
        "msg_type": msg_type,
        "msg_type_name": MESSAGE_NAMES[msg_type],
        "action_command": action_command,
        "payload_length": payload_len,
        "payload": payload,
    }