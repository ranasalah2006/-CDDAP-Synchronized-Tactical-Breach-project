DDAP Mini-RFC — Phase 1 Draft
Member 1: Protocol Design + Mini-RFC

Design note
This is the proposed Phase 1 format.py. The 16-byte header and 256-byte payload limit are design choices for this prototype.

1. Introduction

The Coordinated Deadline-Driven Action Protocol (CDDAP) is a custom application-layer protocol intended to coordinate actions across multiple distributed clients through a central server using UDP.

The server acts as the coordinator. Clients register with the server and exchange data messages using a compact binary packet format. Each packet contains a timestamp, a sequence number, a message type, an action command, and a payload length.

The Phase 1 prototype focuses on defining a shared packet format and demonstrating INIT and DATA exchanges between clients and the server. The protocol is designed to be extended in later phases with additional timing and execution behavior. UDP does not guarantee delivery, ordering, or duplicate protection; any required reliability behavior must be implemented by the application protocol.

This draft assumes Python 3 and a local test environment. The proposed fixed header is 16 bytes and the maximum application payload is 256 bytes.

2. Protocol Architecture and Communication Flow

2.1 Entities

- Server: listens on a UDP socket, receives client messages, registers clients after INIT, and sends INIT_ACK. It decodes DATA messages and may send DATA_ACK when the team enables that behavior.
- Client: has a configured client ID, sends INIT to register, waits for INIT_ACK, sends DATA messages with sequence numbers, and optionally waits for DATA_ACK.
- Shared protocol module: protocol.py defines the header layout, message type values, and pack_message/unpack_message functions used by both endpoints.

2.2 Message flow

1. Client sends INIT to the server. The client ID should be carried in the payload using the team's agreed encoding (the simple prototype may use UTF-8 text such as b"1").
2. Server validates the packet and registers the client ID.
3. Server responds with INIT_ACK. The ACK sequence number should echo the sequence number of the INIT it acknowledges.
4. After registration, the client sends DATA messages. Each sender increments its own Seq_Num for each new message.
5. If DATA_ACK is enabled, the server responds with DATA_ACK and echoes the DATA sequence number.
6. Both endpoints log message type, sequence number, and timestamp to support baseline testing.

The receiver must reject packets that are shorter than the header, contain an unknown message type, declare a payload larger than the configured maximum, or have a packet length inconsistent with Payload_Length.

2.3 State outline

Client states:
- WAIT_INIT_ACK: INIT has been sent and the client is waiting for INIT_ACK.
- READY: INIT_ACK has been validated; the client may send DATA.
- WAIT_DATA_ACK (optional): DATA has been sent and the client is waiting for DATA_ACK.
- STOPPED: the client exits.

Server states:
- LISTENING: waiting for UDP datagrams.
- REGISTERED: a client ID has been accepted after a valid INIT.
- DATA_RECEIVED: a valid DATA message has been decoded and processed.

Messages received out of order, such as DATA before INIT, should be rejected or ignored by the server. The exact timeout/retry behavior should be agreed by the team; it is not implied by UDP.

3. Packet Header and Encoding

3.1 Encoding rules

Each packet is a 16-byte fixed header followed by an optional payload of 0 to 256 bytes. Multi-byte integers use network byte order (big-endian). In Python, the struct format is !QIBBH:
- !: network byte order (big-endian)
- Q: unsigned 64-bit timestamp
- I: unsigned 32-bit sequence number
- B: unsigned 8-bit message type
- B: unsigned 8-bit action command
- H: unsigned 16-bit payload length

Timestamp is Unix time in microseconds for ordinary Phase 1 messages. Seq_Num is a per-sender sequence number. Message_Type identifies the packet's purpose. Action_Command is 0 (NO_OP) unless the message requests a test action. Payload_Length is the number of bytes in the payload, excluding the header.

3.2 Header table

Field | Offset (bytes) | Size (bytes) | Description
--- | ---: | ---: | ---
Timestamp | 0–7 | 8 | Unix timestamp in microseconds
Seq_Num | 8–11 | 4 | Per-sender sequence number
Message_Type | 12 | 1 | Message type code
Action_Command | 13 | 1 | Action code; 0 means NO_OP
Payload_Length | 14–15 | 2 | Payload length in bytes
Payload | 16 onward | 0–256 | Optional application data

3.3 Message type registry

Value | Name | Direction | Purpose
---: | --- | --- | ---
1 | INIT | Client → Server | Request registration; payload contains the client ID
2 | DATA | Client → Server | Send application data
3 | INIT_ACK | Server → Client | Confirm registration; echoes INIT Seq_Num
4 | DATA_ACK | Server → Client | Confirm DATA receipt if enabled; echoes DATA Seq_Num

3.4 Sample binary message

Example: INIT with Timestamp = 1,000,000, Seq_Num = 1, Message_Type = 1 (INIT), Action_Command = 0 (NO_OP), and an empty payload.

Header fields in hexadecimal:
- Timestamp (8 bytes): 00 00 00 00 00 0F 42 40
- Seq_Num (4 bytes): 00 00 00 01
- Message_Type (1 byte): 01
- Action_Command (1 byte): 00
- Payload_Length (2 bytes): 00 00

Complete packet (16 bytes):
00 00 00 00 00 0F 42 40 00 00 00 01 01 00 00 00

3.5 Implementation constants

The accompanying protocol.py file defines:
- HEADER_FORMAT = "!QIBBH"
- HEADER_SIZE = 16
- MAX_PAYLOAD = 256
- Message types INIT=1, DATA=2, INIT_ACK=3, DATA_ACK=4
- Action commands NO_OP=0 and TEST_ACTION=1

Integration note: the team must use the same constants and payload convention in server.py and client.py. If the team chooses a different ACK policy or message registry, update this draft and the implementation together.
