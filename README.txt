CDDAP - SYNCHRONIZED TACTICAL BREACH
=====================================

PROJECT OVERVIEW
----------------
CDDAP (Coordinated Deadline-Driven Action Protocol) is an application-layer
networking prototype written in Python. It coordinates a simulated action
across multiple clients using a central server as the time authority.

The system uses UDP and a custom binary packet format. It supports up to four
registered clients and includes client registration, data exchange, clock
synchronization, scheduled command execution, execution confirmations, and
performance experiments.

PROJECT PHASES
--------------

PHASE 1 - UDP PROTOCOL AND CLIENT/SERVER COMMUNICATION
------------------------------------------------------
The first phase establishes the basic communication protocol.

Implemented features:
- UDP server listening on port 5005.
- Support for one server and up to four clients.
- Client registration using INIT and INIT_ACK.
- Application-data exchange using DATA and DATA_ACK.
- Shared packet encoding, decoding, and validation.
- Sequence numbers and client-address validation.
- Rejection of malformed packets, invalid payload lengths, and messages
  from unregistered clients.
- Protocol and server unit tests.

PHASE 2 - CLOCK SYNCHRONIZATION AND COORDINATED EXECUTION
---------------------------------------------------------
The second phase extends the protocol to coordinate actions at a target time.

Clock synchronization:
- Clients periodically send SYNC_REQ messages; the server responds with
  SYNC_RESP.
- Four timestamps are used:
    T1: client request-send time
    T2: server request-receive time
    T3: server response-send time
    T4: client response-receive time
- Estimated round-trip time:
    RTT = (T4 - T1) - (T3 - T2)
- Estimated server-minus-client clock offset:
    Offset = ((T2 - T1) + (T3 - T4)) / 2
- The client uses a rolling offset estimate and calculates RTT variance.
- Synchronization requests are sent every 200 ms. The documented rolling
  window was increased to 30 samples for the later high-jitter validation.

Coordinated execution:
- The server sends EXECUTE_AT commands to all four registered clients.
- Each command contains a target execution timestamp.
- The client checks synchronization status and whether the command arrived
  before its deadline.
- Late commands are rejected and recorded as deadline misses.
- On-time commands are scheduled and executed by the client executor.
- Clients send ACTION_CONFIRM messages containing the client ID and actual
  execution timestamp.
- The server collects confirmations, detects duplicates, records incomplete
  commands after timeout, and calculates execution divergence.

PHASE 3 - PROTOCOL VERSIONING AND FINAL EVALUATION
--------------------------------------------------
- Added a one-byte protocol version field (current version: 1). The header
  grew from 16 to 17 bytes, and unsupported versions are rejected.
- Commands are timed with the monotonic clock time.perf_counter_ns().
- Final evaluation on Linux with tc netem, five runs per scenario.

Version 1 is not compatible with the earlier unversioned packets. The Windows
packet captures from Phase 2 use the old 16-byte header.

FINAL RESULTS (VERSION 1, LINUX, TC NETEM)
------------------------------------------
Five runs per scenario, four clients, 50 commands per run (1000 expected
confirmations per scenario). Verdicts come from CDDAP/analyze.py.

- Baseline: PASS 5/5. 1000/1000 confirmed, maximum divergence 2.27 ms.
- Symmetric delay: PASS 5/5. 1000/1000 confirmed, maximum target error
  5.42 ms.
- High jitter: PASS 5/5. 1000/1000 confirmed, maximum target error 5.82 ms.
- Late packets: PASS 5/5. All 147 late commands were dropped; 749/1000
  confirmed.
- Bursty loss (5.5 percent measured loss): N/A, because no command arrived
  late. 860/1000 confirmed.

Raw data: experiment_runs_linux/ and experiment_runs_linux_burst5/.

EARLIER WINDOWS EVALUATION (PHASE 2)
------------------------------------
These runs used the old 16-byte header and must not be mixed with the final
Linux results above.

The experiment tools automate runs with four clients and one server. A normal
run sends 50 commands, 0.75 seconds apart, with a default lead time of
500 ms. Each main scenario was repeated five times. Two runs per scenario
include packet captures.

Test scenarios:
- Baseline: no artificial network impairment.
- Symmetric delay: Clumsy Lag 50 ms in both directions.
- High jitter: Clumsy Lag 40 ms plus Jitter 80 ms in both directions.
- Bursty loss: burst_loss.py drops 10 consecutive packets out of every 200
  (5 percent average loss).
- Clock skew: clients use configured clock offsets (0, 37, -25, and 60 ms).
- Late packets: Clumsy Lag 300 ms plus Jitter 80 ms and 5 percent packet drop,
  with command lead times between 300 and 500 ms.

Windows results (see CDDAP/mini_rfc.md, Section 6.4):
- Baseline: 100 percent completion; PASS in 5/5 runs. Maximum execution
  divergence across runs was 1.95 ms.
- Symmetric delay: 100 percent completion; PASS in 5/5 runs. Maximum
  execution divergence was 18.86 ms; maximum true target-time error was
  14.54 ms.
- High jitter with the original 5-sample rolling window: 100 percent
  completion; maximum true target-time error was 24.47 ms. The reported
  maximum divergence reached 34.28 ms.
- High jitter with a 30-sample rolling window: 9/10 runs passed. Median
  divergence improved to 5.59 ms, but one run failed the strict per-run
  acceptance rule.
- Bursty loss: completion ranged from 76 to 88 percent. These runs were
  marked N/A for the late-packet rejection criterion because no packet
  arrived after its deadline in those runs. Packet loss alone does not prove
  late-packet rejection.
- Clock-skew test: one reported run passed, with 1.62 ms maximum divergence.
- Separate late-packet test: 78/78 commands that arrived late were dropped;
  zero late commands were executed. 17 of 50 commands received complete
  confirmations from all four clients in that run.

These Windows results were collected on one machine using local loopback
communication. They do not establish performance across multiple
physical computers.

PROTOCOL SPECIFICATION
----------------------
Transport: UDP
Server port: 5005
Maximum registered clients: 4
Protocol version: 1
Header format: !BQIBBH
Fixed header size: 17 bytes
Maximum payload: 256 bytes
Byte order: network byte order (big-endian)

Header fields:
- Version: 1 byte (current value 1)
- Timestamp: 8 bytes (unsigned 64-bit)
- Sequence number: 4 bytes (unsigned 32-bit)
- Message type: 1 byte
- Action command: 1 byte
- Payload length: 2 bytes (unsigned 16-bit)

Message types:
1 - INIT: client registration request
2 - DATA: application-data message
3 - INIT_ACK: registration acknowledgement
4 - DATA_ACK: data acknowledgement
5 - SYNC_REQ: clock synchronization request
6 - SYNC_RESP: clock synchronization response
7 - EXECUTE_AT: scheduled execution command
8 - ACTION_CONFIRM: execution confirmation

Action codes include NO_OP (0) and TEST_ACTION (1).

IMPORTANT TIMING NOTE
---------------------
The timestamp values are generated from local wall-clock time. The
four-timestamp exchange estimates the clock offset; it does not physically
synchronize operating-system clocks. The offset calculation assumes
approximately symmetric one-way network delays, so asymmetric delay can
bias the estimate.

REQUIREMENTS AND TOOLS
----------------------
Basic server/client operation:
- Python 3
- Git
- Python standard library

Experiment and packet-capture tooling:
- Windows: Clumsy (WinDivert), Wireshark/Npcap dumpcap, and pydivert for
  the burst-loss helper.
- Linux: tc netem and tcpdump, used by netem.sh and run_experiment.sh.

The basic server/client scripts do not require third-party packages.
Additional experiment tools may require separate installation and suitable
permissions.

HOW TO RUN THE BASIC SYSTEM
---------------------------
1. Clone the repository:

git clone https://github.com/ranasalah2006/-CDDAP-Synchronized-Tactical-Breach-project.git

2. Open the CDDAP source directory:

cd ./-CDDAP-Synchronized-Tactical-Breach-project/CDDAP

3. Start the server in the first terminal:

python server.py

4. Start a client in another terminal:

python client.py 1

Use client IDs 1 through 4 for additional clients, each in a separate
terminal. The default server address is 127.0.0.1:5005 for local testing.
For computers on a network, configure the client with the server's reachable
IP address and allow UDP port 5005 through the firewall.

RUNNING TESTS
-------------
From the CDDAP directory:

python -m unittest test_protocol test_sync test_client_sync test_client_executor test_executor_sync test_server_commands test_analyze -v

Main protocol and synchronization tests:

python -m unittest test_client_sync test_protocol test_sync -v

Manual synchronization integration scripts (start the server first and run
the scripts individually):

python test_sync_registered.py
python test_sync_duplicate.py
python test_sync_unregistered.py
python test_sync_manual.py

RUNNING EXPERIMENTS
-------------------
Final Linux experiments, from the repository root:

sudo ./run_experiment.sh baseline
sudo ./run_experiment.sh symmetric_delay
sudo ./run_experiment.sh high_jitter
sudo ./run_experiment.sh bursty_loss
sudo ./run_experiment.sh late_packets

Each command applies netem, runs the experiment and removes netem at the end.

The Python runner used for the Windows runs is also in the repository root:

python run_experiments.py --profile baseline --repetitions 1 --commands 50 --lead-ms 500 --output-dir experiment_runs_v2

python run_experiments.py --profile symmetric_delay --repetitions 1 --commands 50 --lead-ms 500 --impairment-ready --output-dir experiment_runs_v2

python run_experiments.py --profile high_jitter --repetitions 1 --commands 50 --lead-ms 500 --impairment-ready --output-dir experiment_runs_v2

See NETEM.md for the documented Windows Clumsy settings, Linux tc netem
equivalents, burst-loss procedure, and packet-capture commands. Run impairment
tools only in the intended test environment and remove the impairment after
each experiment.

REPOSITORY GUIDE
----------------
Repository root:
- README.md: main formatted project overview.
- README.txt: plain-text project documentation.
- .gitignore: excludes generated and local development files.
- NETEM.md: network impairment setup and experiment commands.
- netem.sh: applies, shows and removes a Linux netem profile.
- run_experiment.sh: runs one full Linux scenario.
- run_experiments.py: automated experiment runner.
- burst_loss.py: burst packet-loss helper.
- experiment.py: experiment support.
- summarize_selected_runs.py: selected-run summary utility.
- selected_runs.csv: selected experiment-run data.
- experiment_runs*/: experiment outputs, CSV files, and packet captures.
- CDDAP/: protocol implementation, Mini-RFC, and tests.

Important files inside CDDAP:
- protocol.py: packet structure, constants, encoding, decoding, and validation.
- server.py: UDP server and message handling.
- server_sync.py: server-side clock synchronization.
- server_commands.py: EXECUTE_AT distribution and ACTION_CONFIRM collection.
- client.py: client communication and integration.
- client_sync.py and sync.py: clock synchronization and offset estimation.
- client_executor.py: deadline checking, command scheduling, execution,
  confirmation, and client-side CSV logging.
- analyze.py: experiment result analysis and metrics.
- mini_rfc.md: detailed protocol specification, implementation details,
  experiment methodology, results, acceptance criteria, and limitations.
- test_*.py: automated tests.

DOCUMENTATION AND DEMO
----------------------
Detailed technical documentation:
CDDAP/mini_rfc.md

Network impairment and experiment setup:
NETEM.md

Final (Phase 3) demo video:
https://drive.google.com/file/d/15abnT8wPbHqMkDnIneL9iX2dkUHWhqMF/view?usp=sharing

Phase 1 demo video:
https://drive.google.com/file/d/11bZqfq7sQS8JZVUex3vzFRM_FjaakCVn/view?usp=sharing

KNOWN LIMITATIONS
-----------------
- UDP does not guarantee delivery, ordering, or duplicate suppression.
- The protocol does not automatically retransmit lost EXECUTE_AT commands or
  ACTION_CONFIRM messages.
- Missing confirmations can mean a command or its confirmation was lost.
- Clock-offset estimates can be biased by asymmetric network delays.
- The experiments were performed on one machine (Windows, and later Linux
  under WSL2); multi-computer performance has not been established.
- Bursty-loss runs did not exercise late-command rejection; the separate
  delayed-packet experiment was used to test that behavior.
- On Windows, high-jitter validation with a 30-sample rolling window passed
  9 out of 10 runs, not all 10. The documented result must retain this
  qualification.

TEAM CONTRIBUTIONS
------------------
This is a collaborative academic project. Individual contributions are
available in the repository commit and pull-request history. This README
describes the shared project and does not assign unverified responsibilities
to individual team members.
