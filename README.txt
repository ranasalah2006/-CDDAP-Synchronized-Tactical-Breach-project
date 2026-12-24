CDDAP – SYNCHRONIZED TACTICAL BREACH
=====================================

PROJECT OVERVIEW
----------------
CDDAP (Coordinated Deadline-Driven Action Protocol) is a Python networking prototype that uses UDP communication between a central server and multiple clients. The current implementation covers client registration, application-data exchange, and clock synchronization.

CURRENT IMPLEMENTATION STATUS
------------------------------
Implemented:
- UDP communication on port 5005.
- Client registration using INIT / INIT_ACK.
- Application-data exchange using DATA / DATA_ACK.
- Four-timestamp clock synchronization using SYNC_REQ / SYNC_RESP.
- Client-side RTT and clock-offset calculations, including rolling offset and RTT variance.
- Validation of registered clients and rejection of duplicate synchronization sequence numbers.
- Protocol, synchronization, and client-executor test modules.

The repository also contains client-side execution/scheduling code. However, the full coordinated deadline-driven workflow should only be considered complete after server-side command distribution, deadline handling, confirmation, and the required end-to-end experiments are demonstrated. See CDDAP/mini_rfc.md for the authoritative implementation status and assignment checklist.

PROTOCOL SUMMARY
----------------
Transport protocol: UDP
Server port: 5005
Maximum registered clients: 4
Packet header format: !QIBBH
Header size: 16 bytes
Maximum payload: 256 bytes
Multi-byte values use network byte order (big-endian).

Header fields:
- Timestamp: 8 bytes
- Sequence number: 4 bytes
- Message type: 1 byte
- Action command: 1 byte
- Payload length: 2 bytes

Message types:
1 - INIT: register a client
2 - DATA: send application data
3 - INIT_ACK: acknowledge registration
4 - DATA_ACK: acknowledge data
5 - SYNC_REQ: request clock synchronization
6 - SYNC_RESP: return synchronization timestamps
7 - EXECUTE_AT: coordinated-execution message type
8 - ACTION_CONFIRM: execution-confirmation message type

CLOCK SYNCHRONIZATION
---------------------
The client records:
T1 - request send time
T4 - response receive time

The server records:
T2 - request receive time
T3 - response send time

Calculations:
RTT = (T4 - T1) - (T3 - T2)
Offset = ((T2 - T1) + (T3 - T4)) / 2

The offset estimates server time minus client time. The calculation assumes approximately symmetric one-way network delays.

REQUIREMENTS
------------
- Python 3
- Git

The basic networking scripts use Python's standard library and do not require third-party packages.

HOW TO RUN
----------
1. Clone the repository:

git clone https://github.com/ranasalah2006/-CDDAP-Synchronized-Tactical-Breach-project.git

2. Open the project folder:

cd ./-CDDAP-Synchronized-Tactical-Breach-project/CDDAP

3. Start the server in the first terminal:

python server.py

4. Start a client in another terminal:

python client.py 1

Use client IDs 1 through 4 for additional clients, each in a separate terminal. The default address is 127.0.0.1:5005 for local testing. For testing across computers, configure the client with the server computer's reachable IP address and allow UDP port 5005 through the firewall.

RUNNING TESTS
-------------
From the CDDAP directory, run all discoverable unit tests:

python -m unittest discover -v

The main protocol and synchronization test modules can also be run explicitly:

python -m unittest test_client_sync test_protocol test_sync -v

Manual integration scripts:
python test_sync_registered.py
python test_sync_duplicate.py
python test_sync_unregistered.py
python test_sync_manual.py

Start the server before running manual UDP integration scripts. Run them individually unless their instructions specify otherwise.

PROJECT STRUCTURE
-----------------
Repository root:
- README.md       Main GitHub project documentation
- README.txt      Plain-text copy of the project documentation
- .gitignore      Files and folders excluded from Git tracking
- CDDAP/          Source code, protocol specification, and tests

Important files inside CDDAP:
- protocol.py: packet structure, message constants, encoding, decoding, and validation.
- server.py: UDP server and message handling.
- server_sync.py: server-side synchronization handling.
- client.py: client communication.
- client_sync.py and sync.py: client-side synchronization logic.
- client_executor.py: client-side command execution/scheduling component.
- mini_rfc.md: detailed protocol specification, synchronization flow, implementation status, and assignment requirements.
- test_*.py: protocol, synchronization, and execution tests.

DEMO
----
Phase 1 Demo Video:
https://drive.google.com/file/d/11bZqfq7sQS8JZVUex3vzFRM_FjaakCVn/view?usp=sharing

LIMITATIONS
-----------
- UDP does not guarantee packet delivery, ordering, or duplicate suppression.
- Clock-offset estimates may be affected by asymmetric network delays.
- The repository should not be presented as a fully completed coordinated deadline-driven system until all remaining execution, measurement, and network-impairment requirements have been verified.

For the detailed technical specification and current progress, read CDDAP/mini_rfc.md.
