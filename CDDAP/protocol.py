
"""
CDDAP Phase 1:shared binary packet format
==
All multi-byte integers use network byte order (big-endian).
Header format: Timestamp, SeqNum, Message_Type, Action_Command, Payload_Length.
"""

import struct #3shan t7awel from number & data to bytes w el.3aks
import time #to get current timestamp in microsecond

HEADER_FORMAT = "!QIBBH" #for Header format w fields w sizes
                  #(!-> network byte order (big endian),Q->(unsigned integer) 8 bytes, I->(unsigned integer) 4 bytes, B-> 1 byte, B-> 1 byte, H-> 2 bytes)
HEADER_SIZE = struct.calcsize(HEADER_FORMAT)  # calculate bytes requird for format the result ---> 16 bytes
MAX_PAYLOAD = 256 #max for additional data 

# define Message types
INIT = 1 # client request to initiate connection
DATA = 2 #client request to send data
INIT_ACK = 3 #server confirmation of connection initiation
DATA_ACK = 4 #server confirmation of data receipt

#maping of message types to their names for easy reference
MESSAGE_NAMES = {
    INIT: "INIT",
    DATA: "DATA",
    INIT_ACK: "INIT_ACK",
    DATA_ACK: "DATA_ACK",
}

# Action commands
NO_OP = 0 #no action required
TEST_ACTION = 1 #test action command

# to check if the message type is valid or not
VALID_MESSAGE_TYPES = set(MESSAGE_NAMES)

#function to get current timestamp in microseconds
def current_timestamp_us():
    """Return the current Unix timestamp in microseconds"""
    return time.time_ns() // 1_000


VALID_ACTION_COMMANDS = {NO_OP, TEST_ACTION}


#function to prepare the message before sending into bytes
def pack_message(timestamp, seq_num, msg_type, action_command=NO_OP, payload=b""):
    """Encode one CDDAP packet as header + payload bytes."""

    if type(timestamp) is not int or not 0 <= timestamp <= 0xFFFFFFFFFFFFFFFF:
        raise ValueError("timestamp must be an unsigned 64-bit integer")

    if type(seq_num) is not int or not 0 <= seq_num <= 0xFFFFFFFF:
        raise ValueError("seq_num must be an unsigned 32-bit integer")

    #check if message type is a valid 8-bit integer
    if type(msg_type) is not int or not 0 <= msg_type <= 0xFF:
        raise ValueError("msg_type must be an unsigned 8-bit integer")

    if msg_type not in VALID_MESSAGE_TYPES:
        raise ValueError(f"unknown message type: {msg_type}")

    #check if action command is a valid 8-bit integer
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

    #full packet is header + payload
    return header + payload


#to restore the message from bytes to its original format
def unpack_message(packet):
    """Validate and decode one CDDAP packet"""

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
