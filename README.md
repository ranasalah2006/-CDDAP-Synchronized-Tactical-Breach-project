# CDDAP – Synchronized Tactical Breach

CDDAP (Coordinated Deadline-Driven Action Protocol) is a Python networking prototype that uses UDP communication between a central server and multiple clients. The current implementation focuses on client registration, application-data exchange, and clock synchronization.

## Current status

**Implemented**
- UDP communication between one server and up to four clients.
- Client registration using `INIT` and `INIT_ACK`.
- Data exchange using `DATA` and `DATA_ACK`.
- Clock synchronization using `SYNC_REQ` and `SYNC_RESP`.
- RTT, clock-offset, rolling-average, and RTT-variance calculations.
- Scheduled command broadcasting using `EXECUTE_AT`.
- Client-side deadline scheduling and late-command rejection.
- Execution confirmations using `ACTION_CONFIRM`.
- Execution-divergence measurement and CSV logging.
- Automated 50-command experiments under different network conditions.

**Testing and experimental results**

The repository includes protocol and synchronization tests, multi-client tests, experiment CSVs, and packet captures.

Experiments cover baseline, symmetric delay, high jitter, bursty loss, clock skew, and late packets.

The results and acceptance criteria are documented in `CDDAP/mini_rfc.md`, Section 6. Not every experiment has the same result: the bursty-loss scenario is marked N/A for late-packet rejection because no packets arrived late during those runs. A separate late-packet experiment verifies that behavior.

**Known limitations**

- UDP does not guarantee message delivery.
- Lost confirmations are not automatically retransmitted.
- Clock-offset estimates may be inaccurate when network delays are asymmetric.
- Experiments were performed on one Windows machine, so performance on multiple physical computers is not yet established.

## Features and protocol

- Transport: UDP
- Server port: `5005`
- Maximum registered clients: `4`
- Header format: `!QIBBH`
- Fixed header size: `16 bytes`
- Maximum payload: `256 bytes`
- Multi-byte fields: network byte order (big-endian)

| Field | Size |
|---|---:|
| Timestamp | 8 bytes |
| Sequence number | 4 bytes |
| Message type | 1 byte |
| Action command | 1 byte |
| Payload length | 2 bytes |
| **Total** | **16 bytes** |

| Message | Code | Purpose |
|---|---:|---|
| INIT | 1 | Register a client |
| DATA | 2 | Send application data |
| INIT_ACK | 3 | Acknowledge registration |
| DATA_ACK | 4 | Acknowledge data |
| SYNC_REQ | 5 | Request clock synchronization |
| SYNC_RESP | 6 | Return synchronization timestamps |
| EXECUTE_AT | 7 | Send a scheduled execution command to clients |
| ACTION_CONFIRM | 8 | Confirm execution and report the actual execution time |

### Clock synchronization

The client records:
- **T1:** request send time
- **T4:** response receive time

The server records:
- **T2:** request receive time
- **T3:** response send time

The client estimates round-trip time and server-minus-client clock offset:

```text
RTT    = (T4 - T1) - (T3 - T2)
Offset = ((T2 - T1) + (T3 - T4)) / 2
```

These estimates assume approximately symmetric one-way network delays.

## Requirements

- Python 3
- Git

The core networking code uses Python's standard library; no third-party package installation is required for the basic server/client scripts.

## Getting started

Clone the repository:

```bash
git clone https://github.com/ranasalah2006/-CDDAP-Synchronized-Tactical-Breach-project.git
cd ./-CDDAP-Synchronized-Tactical-Breach-project
cd CDDAP
```

### 1. Start the server

In a terminal opened in the `CDDAP` directory:

```bash
python server.py
```

The server listens on UDP port `5005`. Keep it running.

### 2. Start a client

Open another terminal in the same `CDDAP` directory:

```bash
python client.py 1
```

Use client IDs from `1` to `4` for additional clients, each in a separate terminal.

The default client address is `127.0.0.1:5005`, which is suitable for local testing. For computers on a network, configure the client with the server computer's reachable IP address and allow UDP port 5005 through the firewall.

## Running tests

From inside the `CDDAP` directory, run the discovered unit tests:

```bash
python -m unittest discover -v
```

You can also run the main protocol and synchronization test modules explicitly:

```bash
python -m unittest test_client_sync test_protocol test_sync -v
```

Manual integration scripts include:

```bash
python test_sync_registered.py
python test_sync_duplicate.py
python test_sync_unregistered.py
python test_sync_manual.py
```

Start the server before running a manual UDP integration test. Run the scripts individually unless a test's instructions say otherwise. See each test script for its exact setup.

## Repository structure

```text
repository/
├── README.md
├── .gitignore
└── CDDAP/
    ├── client.py
    ├── client_sync.py
    ├── client_executor.py
    ├── protocol.py
    ├── server.py
    ├── server_sync.py
    ├── sync.py
    ├── mini_rfc.md
    └── test_*.py
```

- `protocol.py`: packet format, message constants, encoding, decoding, and validation.
- `server.py` and `server_sync.py`: UDP server, registration, data handling, and synchronization responses.
- `client.py`, `client_sync.py`, and `sync.py`: client communication and clock-synchronization logic.
- `client_executor.py`: client-side command scheduling/execution component.
- `mini_rfc.md`: detailed protocol specification, timing formulas, testing requirements, and implementation status.

## Documentation

Read [CDDAP/mini_rfc.md](CDDAP/mini_rfc.md) for the detailed Mini-RFC, packet definitions, synchronization flow, implementation status, and remaining assignment requirements.

## Demo

[Watch the Phase 1 Demo Video](https://drive.google.com/file/d/11bZqfq7sQS8JZVUex3vzFRM_FjaakCVn/view?usp=sharing)

## Limitations

- UDP does not guarantee delivery, ordering, or duplicate suppression.
- Clock-offset estimates can be biased by asymmetric network delays.
- The current prototype should not be described as the complete coordinated deadline-driven protocol until the remaining execution, measurement, and impairment-testing requirements are completed.

## Team contributions

This is a collaborative academic project. The repository history and pull requests provide the detailed record of individual contributions.
