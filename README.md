CDDAP – Synchronized Tactical Breach
A Python-based client/server networking prototype that uses UDP messaging and clock synchronization to coordinate multiple clients. The project implements client registration, data exchange, and timestamp-based synchronization between clients and a central server.
Project status: Registration, DATA messaging, and clock synchronization (SYNC_REQ / SYNC_RESP) are implemented. Coordinated future execution (EXECUTE_AT), deadline buffering, late-action rejection, and ACTION_CONFIRM remain planned/future work unless completed in a later project update.

Features
- UDP client/server communication on port 5005.
- Binary packet format with a fixed 16-byte header.
- Client registration using INIT / INIT_ACK.
- Data exchange using DATA / DATA_ACK.
- Clock synchronization using SYNC_REQ / SYNC_RESP.
- Four-client registration capacity in the current server configuration.
- Duplicate synchronization sequence detection and rejection.
- Rejection of synchronization requests from unregistered clients.
- Client-side RTT and clock-offset estimation.
- Unit and manual tests for protocol validation and synchronization behavior.
Architecture
The system has three main parts:
- Server (CDDAP/server.py): receives UDP packets, manages registered clients, dispatches INIT/DATA/SYNC requests, and logs activity.
- Server synchronization (CDDAP/server_sync.py): validates synchronization requests, captures server receive/send timestamps (T2 and T3), and sends SYNC_RESP.
- Client synchronization (CDDAP/client_sync.py): periodically sends synchronization requests, processes responses, and calculates RTT and clock offset.
The shared packet definitions and serialization/validation logic are in CDDAP/protocol.py.
Protocol overview
All multi-byte header fields use network byte order (big-endian).
Field	Size
Timestamp	8 bytes
Sequence number	4 bytes
Message type	1 byte
Action command	1 byte
Payload length	2 bytes
Total header	16 bytes


The packet header format is !QIBBH. The maximum payload is 256 bytes.
Message	Type	Purpose
INIT	1	Register a client
DATA	2	Send client data
INIT_ACK	3	Acknowledge registration
DATA_ACK	4	Acknowledge data
SYNC_REQ	5	Request clock synchronization
SYNC_RESP	6	Return synchronization timestamps
EXECUTE_AT	7	Defined for coordinated execution
ACTION_CONFIRM	8	Defined for action confirmation


A synchronization response carries the three timestamps T1, T2, and T3 in its payload. The client records T4 when it receives the response.

The client can calculate:
RTT    = (T4 - T1) - (T3 - T2)
Offset = ((T2 - T1) + (T3 - T4)) / 2
The offset estimates server time minus client time.
Requirements
- Python 3
- Git (to clone the repository)
The project uses Python's standard library for its core networking and synchronization implementation. No third-party package installation is expected for the core scripts.
Getting started
Clone the repository:
git clone https://github.com/ranasalah2006/-CDDAP-Synchronized-Tactical-Breach-project.git
cd -CDDAP-Synchronized-Tactical-Breach-project
Open a terminal in the CDDAP directory:
cd CDDAP
Run the server
Start the server first:
python server.py
The server listens on UDP port 5005. Keep this terminal running.
Run a client
Open another terminal in the same CDDAP directory and run a client with an ID from 1 to 4:
python client.py 1
Run additional clients in separate terminals using IDs 2, 3, and 4. The current client script performs registration, sends a data message, and then collects synchronization samples.

For clients on different computers, update the server address in the client configuration from the loopback address (127.0.0.1) to the server computer's reachable IP address. Ensure UDP port 5005 is allowed by the host firewall.
Running tests
Run the unit test modules from inside CDDAP:
python -m unittest test_client_sync test_protocol test_sync -v
The project development run completed 46 unit tests successfully. Manual UDP integration scripts are also provided:
python test_sync_registered.py
python test_sync_duplicate.py
python test_sync_unregistered.py
python test_sync_manual.py
These manual scripts require the server to be running first. Run them individually and allow the server to finish starting before launching each test. The four-client integration test is available as test_four_clients.py; consult the script before running it to follow its launch requirements.
Project structure
repository/
├── README.md
├── README.txt
├── .gitignore
└── CDDAP/
    ├── client.py
    ├── client_sync.py
    ├── protocol.py
    ├── server.py
    ├── server_sync.py
    ├── sync.py
    ├── mini_rfc.md
    ├── test_client_sync.py
    ├── test_protocol.py
    ├── test_sync.py
    ├── test_four_clients.py
    ├── test_sync_duplicate.py
    ├── test_sync_manual.py
    ├── test_sync_registered.py
    └── test_sync_unregistered.py
Documentation
See [mini_rfc.md](CDDAP/mini_rfc.md) for the protocol specification, packet details, synchronization flow, and implementation status.
Team and contributions
This is a collaborative academic networking project. Contributions are organized by project roles, including protocol design, server-side synchronization, client-side synchronization, and integration/testing. Refer to the repository's commit history and pull requests for the exact contribution history.
Limitations and future work
- UDP does not guarantee delivery, ordering, or duplicate suppression; the application handles selected cases at the protocol level.
- Clock offset estimates can be affected by network delay asymmetry.
- Coordinated execution scheduling, deadline buffering, late-action handling, and end-to-end action confirmation are future extensions unless implemented in a later version.
## Demo Video

[Watch the Phase 1 Demo Video](https://drive.google.com/file/d/11bZqfq7sQS8JZVUex3vzFRM_FjaakCVn/view?usp=sharing)
