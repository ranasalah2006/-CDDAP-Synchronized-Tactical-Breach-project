# CDDAP – Coordinated Deadline-Driven Action Protocol

CDDAP is a Python application-layer networking prototype that coordinates simulated, time-sensitive actions across multiple UDP clients through a central server. The server acts as the time authority and command coordinator.

The project covers client registration, application-data exchange, clock-offset estimation, scheduled execution, deadline rejection, execution confirmations, and performance evaluation.

## Project phases

### Phase 1 – UDP protocol and client/server communication

- UDP server listening on port `5005`.
- Support for one server and up to four registered clients.
- Client registration using `INIT` and `INIT_ACK`.
- Application-data exchange using `DATA` and `DATA_ACK`.
- Shared binary packet serialization, deserialization, and validation.
- Sequence-number and registered-client/address validation.
- Rejection of malformed packets, invalid payload lengths, unsupported versions, and messages from unregistered clients.

### Phase 2 – Clock synchronization and coordinated execution

- Four-timestamp synchronization using `SYNC_REQ` and `SYNC_RESP`.
- Client-side RTT and server-minus-client clock-offset estimation.
- Periodic synchronization every 200 ms, with a rolling 30-sample offset window and RTT-variance calculation.
- Server broadcasts `EXECUTE_AT` commands containing an absolute target timestamp.
- Clients schedule on-time commands, reject commands that arrive after their deadline, and send `ACTION_CONFIRM` messages after execution.
- Server collects confirmations, identifies incomplete commands, and measures execution divergence.

The client uses a monotonic performance counter (`time.perf_counter_ns()`) for waiting until a scheduled local deadline. Wall-clock timestamps are still used for synchronization and reporting.

### Phase 3 – Protocol versioning and timing refinement

- Added a one-byte protocol version field. The current protocol version is **1**.
- Updated the packet header from the earlier unversioned 16-byte format to a **17-byte** versioned header.
- Packet serialization inserts the current version, and deserialization rejects unsupported versions.
- Updated packet validation, offsets, payload-length checks, and protocol documentation to match version 1.
- Refined scheduled execution timing using `time.perf_counter_ns()`.

**Compatibility:** Version 1 is not wire-compatible with the earlier unversioned packet format. Historical packet captures and experiment results produced with the old header remain historical evidence; they should not be treated as version 1 captures.

## Protocol specification

| Property | Current value |
|---|---|
| Transport | UDP |
| Server port | `5005` |
| Maximum registered clients | 4 |
| Protocol version | 1 |
| Python header format | `!BQIBBH` |
| Fixed header size | 17 bytes |
| Maximum payload | 256 bytes |
| Maximum CDDAP datagram | 273 bytes (header + payload) |
| Byte order | Network byte order (big-endian) |

### Packet header

| Field | Size | Description |
|---|---:|---|
| Version | 1 byte | Protocol version; current value is 1 |
| Timestamp | 8 bytes | Unsigned 64-bit Unix timestamp in microseconds |
| Sequence number | 4 bytes | Unsigned 32-bit sequence number |
| Message type | 1 byte | Message registry code |
| Action command | 1 byte | Action code |
| Payload length | 2 bytes | Payload size in bytes |
| Payload | 0–256 bytes | Message-specific data |

The fixed header is 17 bytes; the payload is not included in the header size.

### Message types

| Code | Message | Purpose |
|---:|---|---|
| 1 | `INIT` | Client registration request |
| 2 | `DATA` | Application-data message |
| 3 | `INIT_ACK` | Registration acknowledgement |
| 4 | `DATA_ACK` | Data acknowledgement |
| 5 | `SYNC_REQ` | Clock synchronization request |
| 6 | `SYNC_RESP` | Clock synchronization response |
| 7 | `EXECUTE_AT` | Scheduled execution command |
| 8 | `ACTION_CONFIRM` | Execution confirmation |

Action codes include `NO_OP = 0` and `TEST_ACTION = 1`.

### Clock synchronization

The client records request-send time **T1** and response-receive time **T4**. The server records request-receive time **T2** and response-send time **T3**.

```text
RTT    = (T4 - T1) - (T3 - T2)
Offset = ((T2 - T1) + (T3 - T4)) / 2
```

The offset represents estimated server time minus client time. The estimate assumes approximately symmetric one-way network delays and can be biased by asymmetric delays. The timestamp exchange estimates an offset; it does not physically synchronize operating-system clocks.

## Testing and experimental evaluation

The repository contains automated protocol, synchronization, server, and client-executor tests, as well as experiment-running and analysis tools.

From the `CDDAP` directory:

```bash
python -m unittest discover -v
```

Main protocol and synchronization test modules:

```bash
python -m unittest test_client_sync test_protocol test_sync -v
```

Manual UDP integration scripts (start the server first and run scripts individually):

```bash
python test_sync_registered.py
python test_sync_duplicate.py
python test_sync_unregistered.py
python test_sync_manual.py
```

### Experiment scenarios

The evaluation tooling covers:

- Baseline operation.
- Symmetric network delay.
- High jitter.
- Bursty packet loss.
- Configured client clock skew.
- Delayed/late command delivery.

The historical multi-run evaluation and its acceptance criteria are documented in [Section 6 of the Mini-RFC](CDDAP/mini_rfc.md). Those Windows experiments predate the version 1 header and the later high-resolution scheduling fix, so they remain historical evidence and should not be mixed with the newer version 1 results, which are listed below and in the same section.

**Version 1 baseline verification (earlier single run):** The initial documented baseline used four clients, 50 commands, a 500 ms lead time, and an 8-second synchronization warm-up. After the scheduling fix, it recorded:

| Metric | Result |
|---|---:|
| Complete commands | 50/50 |
| Confirmations | 200/200 |
| Mean execution divergence | 0.71114 ms |
| Maximum execution divergence | 1.395 ms |
| Mean absolute target error | 0.313075 ms |
| Maximum absolute target error | 1.053 ms |

All nine client-executor unit tests passed after the scheduling fix. This was one baseline run using reported estimated-server execution timestamps; it does not independently verify true-time measurements or establish performance under every impairment scenario.

### Linux network-emulation support and latest results

Linux experiment support was added using `tc netem`. The repository now includes:

- `netem.sh`: apply, inspect, and remove an impairment profile.
- `run_experiment.sh`: run an experiment, save logs/results, capture packets for selected runs, and remove the impairment when the run exits.
- `NETEM.md`: setup instructions, exact profiles, measured-loss notes, and Windows/Linux comparison.
- `experiment_runs_linux/` and `experiment_runs_linux_burst5/`: version 1 Linux experiment outputs, CSV summaries, and packet captures.

The documented Linux profiles are Baseline, Symmetric Delay, High Jitter, Bursty Loss, and Late Packets. On loopback, netem delay affects both directions; for example, `delay 50ms` produces approximately 100 ms RTT. See [NETEM.md](NETEM.md) before running or removing an impairment.

**Latest committed Linux evidence (25 December 2026):** five runs per scenario, each with four clients and 50 commands (200 expected confirmations per run). Verdicts come from `CDDAP/analyze.py`.

| Test set | Confirmations | Maximum divergence | Maximum target error | Result |
|---|---:|---:|---:|---|
| Baseline | 1000/1000 | 2.27 ms | 4.12 ms | PASS 5/5 |
| Symmetric Delay | 1000/1000 | 3.33 ms | 5.42 ms | PASS 5/5 |
| High Jitter | 1000/1000 | 7.21 ms | 5.82 ms | PASS 5/5 |
| Late Packets | 749/1000 | 26.70 ms | 16.94 ms | PASS 5/5: all 147 late commands were dropped |
| Bursty Loss, Gilbert model (5.5% measured loss) | 860/1000 | 3.28 ms | 4.18 ms | N/A: no command arrived late, so the late-drop criterion was not exercised |
| Bursty Loss, initial setting (1.2% measured loss) | 982/1000 | 6.66 ms | 7.72 ms | Lighter than the intended 5% loss; must not be labelled as a 5% test |

All 30 runs sent all 50 commands. In `runs_summary.csv`, the status `partial` means that some confirmations are missing, not that the run stopped early. Missing confirmations are expected in the loss and late-packet scenarios because nothing is retransmitted and late commands are rejected.

The corrected Linux loss profile uses the Gilbert model `loss gemodel 0.53% 10%`, which targets approximately 5% average loss with burst behavior. The earlier `loss 5% 10%` setting measured only about 1.2% loss in the recorded run set. The distinction and the exact commands are documented in [NETEM.md](NETEM.md).

Do not combine these version 1 Linux results with the historical Windows results as if they were one controlled experiment, and do not report Bursty Loss as a pass: its verdict is N/A, and the late-drop rule is covered by Late Packets. The loss runs also illustrate that a missing confirmation does not necessarily prove that the client did not execute the command: `ACTION_CONFIRM` is not retransmitted.

## Requirements

- Python 3
- Git

The basic server/client scripts use the Python standard library and do not require third-party packages. Optional experiment tooling may require additional tools such as Clumsy, Wireshark/Npcap `dumpcap`, and `pydivert` on Windows.

## Getting started

Clone the repository:

```bash
git clone https://github.com/ranasalah2006/-CDDAP-Synchronized-Tactical-Breach-project.git
cd ./-CDDAP-Synchronized-Tactical-Breach-project/CDDAP
```

Start the server in one terminal:

```bash
python server.py
```

Start a client in another terminal:

```bash
python client.py 1
```

Use client IDs from `1` to `4` for additional clients, each in a separate terminal. The current client configuration uses `127.0.0.1:5005`, so the basic setup is intended for local testing. Network-wide testing requires configuring a reachable server address and allowing UDP port 5005 through the firewall.

## Experiment runner

The experiment runner is located in the repository root. Run it from there, for example:

```bash
python run_experiments.py --profile baseline --repetitions 1 --commands 50 --lead-ms 500 --output-dir experiment_runs_v2
```

Impairment scenarios require their corresponding tools and setup. See [NETEM.md](NETEM.md) for documented Windows Clumsy settings, Linux `tc netem` equivalents, burst-loss procedure, and packet-capture commands. Apply network impairment only in the intended test environment and remove it after each experiment.

## Repository guide

- `README.md`: main project overview and getting-started guide.
- `README.txt`: plain-text project documentation.
- `.gitignore`: excludes generated and local development files.
- `NETEM.md`: Windows and Linux network impairment setup, exact `tc netem` profiles, and experiment instructions.
- `netem.sh` and `run_experiment.sh`: Linux impairment management and automated experiment runner.
- `run_experiments.py`: automated experiment runner.
- `burst_loss.py`: burst packet-loss helper.
- `experiment.py`: experiment support.
- `summarize_selected_runs.py`: selected-run summary utility.
- `selected_runs.csv`: selected experiment-run data.
- `experiment_runs*/`: experiment outputs, CSV files, and packet captures.
- `CDDAP/`: protocol implementation, Mini-RFC, and tests.

Important files inside `CDDAP/`:

- `protocol.py`: versioned packet structure, message constants, encoding, decoding, and validation.
- `server.py`: UDP server and message handling.
- `server_sync.py`: server-side clock synchronization.
- `server_commands.py`: scheduled command distribution and confirmation collection.
- `client.py`: client communication and integration.
- `client_sync.py` and `sync.py`: clock synchronization and offset estimation.
- `client_executor.py`: deadline checking, scheduling, execution, confirmations, and client-side logging.
- `analyze.py`: experiment result analysis and metrics.
- `mini_rfc.md`: detailed protocol specification, implementation details, experiment methodology, results, acceptance criteria, and limitations.
- `test_*.py`: automated tests.

## Documentation and demo

- [Detailed Mini-RFC](CDDAP/mini_rfc.md)
- [Network impairment and experiment setup](NETEM.md)
- [Final (Phase 3) demo video](https://drive.google.com/file/d/15abnT8wPbHqMkDnIneL9iX2dkUHWhqMF/view?usp=sharing)
- [Phase 1 demo video](https://drive.google.com/file/d/11bZqfq7sQS8JZVUex3vzFRM_FjaakCVn/view?usp=sharing)

## Known limitations

- UDP does not guarantee delivery, ordering, or duplicate suppression.
- The protocol does not automatically retransmit lost `EXECUTE_AT` commands or `ACTION_CONFIRM` messages.
- Missing confirmations may indicate that a command or its confirmation was lost.
- Clock-offset estimates can be biased by asymmetric network delays.
- The historical Windows experiments were performed on one machine using loopback communication; the newer Linux netem runs also use a local test setup. Multi-computer performance has not been established.
- Historical impairment results predate protocol version 1 and the scheduling fix. The newer Linux version 1 set has five runs for every scenario, but Bursty Loss is N/A for its late-drop criterion because no packet arrived late; Late Packets covers that criterion.
- Baseline and impairment results must be interpreted by test set and measured network conditions; do not generalize one scenario's results to all scenarios.

## Team contributions

This is a collaborative academic project. Individual contributions are recorded in the repository's commit and pull-request history. This README describes the shared project and does not assign unverified responsibilities to individual contributors.
