# CDDAP Mini-RFC – Final Submission

**Project:** Coordinated Deadline-Driven Action Protocol (CDDAP)  
**Status:** Protocol version 1 implemented and evaluated on Linux with `tc netem`.

## 1. Introduction

CDDAP is a Python application-layer protocol for coordinating simulated actions across four UDP clients using a central server as the time authority. It supports registration, data exchange, clock synchronization, scheduled execution, deadline rejection and execution confirmation. The maximum payload is 256 bytes; command lead times range from 300 to 1000 ms. The general target-time tolerance is ±15 ms, with scenario-specific criteria in Section 6.5.

Unlike NTP [2], which focuses on clock synchronization, and MQTT-SN [7], which focuses on lightweight publish-subscribe messaging, CDDAP combines two protocol-specific mechanisms: deadline-aware execution (buffering valid commands and rejecting expired ones), and execution confirmation with divergence measurement across clients. UDP [1] provides the transport without guaranteed delivery, ordering or retransmission.

## 2. Protocol Architecture

The server listens on UDP port 5005, registers up to four clients and distributes scheduled commands. Clients register, exchange data, estimate clock offset and execute accepted commands. The shared `protocol.py` module defines packet serialization and validation using Python standard-library facilities [4,6]. The default local test address is `127.0.0.1:5005`.

### 2.1 Message registry

| Code | Message | Direction | Purpose |
|---|---|---|---|
| 1 | INIT | C → S | Register client ID |
| 2 | DATA | C → S | Application data |
| 3 | INIT_ACK | S → C | Registration acknowledgment |
| 4 | DATA_ACK | S → C | Data acknowledgment |
| 5 | SYNC_REQ | C → S | Request clock synchronization |
| 6 | SYNC_RESP | S → C | Return synchronization timestamps |
| 7 | EXECUTE_AT | S → C | Schedule simulated execution |
| 8 | ACTION_CONFIRM | C → S | Report execution timestamp |

Action codes: `NO_OP = 0`, `TEST_ACTION = 1`. Acknowledgments echo request sequence numbers.

### 2.2 Client finite-state machine

```mermaid
stateDiagram-v2
    [*] --> Unregistered
    Unregistered --> Registered: INIT_ACK
    Unregistered --> Failed: Timeout
    Registered --> Registered: SYNC_REQ / SYNC_RESP
    Registered --> CommandReceived: EXECUTE_AT
    CommandReceived --> Rejected: Late
    CommandReceived --> Buffered: Valid future deadline
    Buffered --> Executed: Target reached
    Executed --> Registered: ACTION_CONFIRM
    Rejected --> Registered: Log deadline miss
```

Synchronization continues periodically while registered. Registration and execution procedures are described in Section 4.

## 3. Message Formats

Version 1 uses a 17-byte fixed header followed by 0–256 payload bytes, with network byte order (big-endian). Python packing format: `!BQIBBH`. Maximum CDDAP datagram size: 273 bytes, excluding UDP/IP headers.

| Field | Offset | Bytes | Meaning |
|---|---:|---:|---|
| Version | 0 | 1 | Unsigned protocol version (1) |
| Timestamp | 1 | 8 | Unsigned Unix time in microseconds |
| Seq_Num | 9 | 4 | Unsigned sequence number |
| Message_Type | 13 | 1 | Message registry code |
| Action_Command | 14 | 1 | Action code |
| Payload_Length | 15 | 2 | Unsigned payload size, excluding header |
| Payload | 17 | 0–256 | Message-specific data |

The timestamp is generated using `time.time_ns() // 1000`; it is not inherently synchronized across hosts. The encoder inserts version 1 automatically and rejects out-of-range timestamps, sequence numbers and oversized payloads. The decoder rejects unsupported versions, unknown message/action codes, short headers, oversized payload declarations and datagrams whose size differs from `17 + Payload_Length`. The earlier unversioned format is incompatible with version 1.

| Message | Payload |
|---|---|
| INIT | UTF-8 decimal client ID (1–4) |
| SYNC_REQ | Empty; header timestamp is T1 |
| SYNC_RESP | 24 bytes: T1, T2, T3 (`!QQQ`); header timestamp is T3 |
| EXECUTE_AT | 8 bytes: absolute target timestamp (`!Q`) |
| ACTION_CONFIRM | 10 bytes: client ID and estimated-server execution timestamp (`!HQ`) |

An INIT with version 1, timestamp 1,000,000, sequence 1, type 1, action 0 and payload `1` occupies 18 bytes:

```text
01 00 00 00 00 00 0F 42 40 00 00 00 01 01 00 00 01 31
```

## 4. Communication Procedures

### 4.1 Registration and data exchange

The client sends INIT and waits for INIT_ACK. The server validates the ID and registers its UDP address. A repeated INIT from the same address is acknowledged; an already registered ID from another address is rejected. Registered clients exchange DATA/DATA_ACK. DATA and SYNC_REQ from unregistered addresses are rejected. Registration has a 3 s timeout and no automatic retry.

### 4.2 Clock synchronization

The client sends SYNC_REQ at T1; the server receives it at T2 and sends SYNC_RESP at T3 containing T1, T2 and T3. The client records T4 on reception. The NTP-style estimates are:

```text
RTT    = (T4 - T1) - (T3 - T2)
Offset = ((T2 - T1) + (T3 - T4)) / 2
```

Positive offset means the server clock is ahead. RTT excludes server processing time; the offset estimate assumes symmetric one-way delays. Requests are sent every 200 ms, and version 1 uses a 30-sample rolling offset estimate (approximately 6 s of history). RTT variance is also calculated. Invalid or duplicate synchronization responses are ignored; duplicate requests are rejected by the server.

### 4.3 Coordinated execution and completion

The server distributes EXECUTE_AT to registered clients. A client checks synchronization, command validity and deadline; expired commands are rejected and logged. Valid commands are buffered until their target time. Remaining time is converted to a local monotonic deadline using `time.perf_counter_ns()`; wall-clock timestamps remain in use for synchronization and reporting. After simulated execution, ACTION_CONFIRM echoes the command sequence and reports client ID and actual execution time. The server matches confirmations against registered addresses and sequence numbers, rejects duplicates and records incomplete commands after 3 s. Version 1 has no protocol-level shutdown handshake; the server and clients are stopped locally.

## 5. Reliability & Performance Features

Packet validation, registration checks, sequence numbers, duplicate rejection and deadline checks prevent invalid messages from being treated as successful executions. Missing confirmations are recorded rather than assumed successful. UDP control messages are not retransmitted; loss may affect either delivery or confirmation. Rolling averaging reduces offset fluctuations but slows response to genuine clock changes. Execution and synchronization CSVs, `server.log` and packet captures provide evidence for evaluation.

## 6. Experimental Evaluation Plan

### 6.1 Testbed and procedure

Historical tests used Windows loopback, Python 3, Clumsy [5], `burst_loss.py` and Npcap/Wireshark. Version 1 tests used Ubuntu 26.04.1 (WSL2, kernel 6.18), Python 3.14.4, `tc netem` [3] and `tcpdump`. Both use one server and four clients on a shared physical clock.

`run_experiments.py` starts the processes, waits for registration and synchronization (3 s historical warm-up; 8 s for version 1), then sends 50 commands at 0.75 s intervals with a default 500 ms lead. Variable leads are seeded and logged in `lead_times.csv`. Five runs per main scenario yield 1000 expected client confirmations; two runs per scenario include PCAPs. Raw CSVs and `runs_summary.csv` are retained under experiment output directories.

### 6.2 Network conditions

| Scenario | Windows (historical) | Linux netem |
|---|---|---|
| Baseline | None | None |
| Symmetric delay | Lag 50 ms, both directions | `delay 50ms` |
| High jitter | Lag 40 ms + jitter 80 ms, both directions | `delay 40ms 20ms` |
| Bursty loss | 10 consecutive drops per 200 packets | `loss gemodel 0.53% 10%` |
| Late packets (extra) | Lag 300 ms + jitter 80 ms + 5% drop | `delay 300ms 80ms loss 5%` |

Linux settings use `tc qdisc add dev lo root netem` followed by the impairment; removal uses `tc qdisc del dev lo root`. The Gilbert model targets 5% average loss with mean bursts of 10 packets. The earlier `loss 5% 10%` setting dropped only 200/17,215 packets (1.2%) and was replaced. Late-packet tests use variable leads of 300–500 ms. A separate historical clock-skew test uses 0/+37/−25/+60 ms offsets.

### 6.3 Metrics

| Metric | Definition |
|---|---|
| Execution divergence | Latest minus earliest execution for complete commands |
| Absolute target error | Absolute difference between true execution and target |
| Clock offset | Rolling estimate of server-minus-client time |
| RTT variance / jitter | Variance in ms²; standard deviation in ms |
| Deadline misses | Expired commands rejected and logged |
| Missing confirmations | Lost command, lost confirmation or late rejection |

`actual_time_us` is estimated server time reported by clients; `local_time_us - skew` provides the shared-clock true-time reference. `CDDAP/analyze.py` uses true-time measurements for the scenario verdicts.

### 6.4 Historical Windows results

These results predate version 1 and the scheduling fix. Timing values are in ms; triplets are min/median/max over runs.

| Scenario | RTT median (SD) | Median divergence | Max divergence | Max abs. error | Completion | Verdict |
|---|---|---|---|---|---|---|
| Baseline | 0.45 (0.98) | 0.41/0.45/0.63 | 1.40/1.72/1.95 | 1.47/1.74/9.74 | 100% | 5/5 |
| Delay | 150.3 (12.9) | 1.42/1.94/5.57 | 8.65/12.32/18.86 | 10.77/11.39/14.54 | 100% | 5/5 |
| Jitter (5 samples) | 202.1 (30.7) | 10.93/12.94/13.80 | 25.30/30.26/34.28 | 20.50/23.63/24.47 | 100% | 5/5 |
| Jitter (30 samples) | 206.3 (33.8) | 4.28/5.59/8.39 | 9.02/13.50/16.73 | 7.49/9.44/25.45 | 100% | 9/10 |
| Bursty loss | 1.13 (1.12) | 0.27/0.46/0.68 | 1.00/1.82/3.10 | 0.76/1.21/3.45 | 76/80/88% | N/A |

Increasing the window from 5 to 30 samples reduced median jitter-scenario divergence from 12.94 to 5.59 ms. One of ten runs failed: all four clients executed one command 24.9–25.5 ms late, consistent with a scheduling stall but not independently established. The clock-skew run confirmed 200/200 executions, with 1.62 ms maximum divergence, 1.60 ms maximum true target error and offset errors ≤0.07 ms. The separate late-packet run rejected 78/78 late commands, with 17/50 complete commands.

### 6.5 Acceptance criteria

| Scenario | Required criterion |
|---|---|
| Baseline | Maximum divergence ≤5 ms |
| Symmetric delay | Maximum absolute target error ≤15 ms |
| High jitter | Maximum absolute target error ≤25 ms |
| Bursty loss | All late arrivals dropped and logged; no on-time commands dropped |

Fewer than four reporting clients is a failure. Without loss, every command must receive four confirmations. Loss runs with no late arrivals are N/A for late rejection, not proof of a pass. A scenario passes only when all applicable runs pass.

### 6.6 Version 1 results on Linux

Five runs per scenario, 30-sample window, true-time analysis from `CDDAP/analyze.py`. Timing values are in ms; triplets are min/median/max over runs.

| Scenario | Measured RTT median | Median divergence | Max divergence | Max abs. target error | Confirmed | Verdict |
|---|---|---|---|---|---|---|
| Baseline | 0.9 | 0.27 / 0.35 / 0.55 | 1.24 / 1.79 / 2.27 | 1.28 / 1.96 / 4.12 | 1000/1000 | PASS 5/5 |
| Symmetric Delay | 101.0 | 0.31 / 0.46 / 0.67 | 0.75 / 1.96 / 3.33 | 1.68 / 3.09 / 5.42 | 1000/1000 | PASS 5/5 |
| High Jitter | 81.2 | 2.63 / 2.80 / 3.60 | 4.77 / 6.00 / 7.21 | 3.97 / 5.48 / 5.82 | 1000/1000 | PASS 5/5 |
| Bursty Loss | 0.9 | 0.29 / 0.45 / 0.60 | 1.02 / 1.20 / 3.28 | 1.49 / 3.03 / 4.18 | 860/1000 | N/A (no late packets) |
| Late packets (extra) | 591.5 | 7.05 / 9.73 / 11.48 | 17.90 / 24.02 / 26.70 | 14.60 / 14.79 / 16.94 | 749/1000 | PASS 5/5: 147/147 late commands dropped |

Bursty loss dropped 919/16,622 packets (5.5%). Of 140 missing confirmations, 92 were lost EXECUTE_AT packets and 48 were lost ACTION_CONFIRM packets for executed commands. Evidence is stored in `experiment_runs_linux/` and `experiment_runs_linux_burst5/`. The separate late-packet runs exercise the rejection criterion absent from loss-only runs.

A separate Windows version 1 baseline verification confirmed 200/200 executions. After the scheduling fix, maximum reported divergence fell from 15.979 to 1.395 ms and maximum absolute target error from 14.964 to 1.053 ms. These are estimated-server timestamps, not independently verified true-time measurements. All nine executor unit tests passed after the fix.

### 6.7 Interpretation

Linux baseline, symmetric delay and high jitter satisfy their respective numerical limits in all five runs. Loss-only runs do not establish late rejection; the separate delayed-packet tests provide that evidence. Windows and Linux results are not directly comparable because the header, scheduling implementation and measured network conditions differ. Asymmetric delay biases the offset by half the forward-minus-return delay difference; the historical symmetric-delay tests showed approximately −4 ms offset despite a shared clock. Shared-clock testing excludes physical clock drift and includes OS scheduling effects.

## 7. Example Use Case Walkthrough

Historical evidence: `experiment_runs_v2/baseline/run_01_20261209_021608/capture.pcap` contains 3598 packets and uses the original 16-byte unversioned header (`!QIBBH`). The following excerpt preserves original packet lengths and relative timestamps:

```text
0.000000  c1 -> server  INIT      seq=1 len=17 payload='1'
0.000885  server -> c1  INIT_ACK  seq=1 len=16
1.007912  c1 -> server  SYNC_REQ  seq=1005 len=16
1.009699  server -> c1  SYNC_RESP seq=1005 len=40
3.143428  server -> c1  EXECUTE_AT seq=1 len=24
3.643111  c1 -> server  ACTION_CONFIRM seq=1 len=26
```

All four clients registered within 8.4 ms. After synchronization, the first command used a 500 ms lead; client 1 received it 499.1 ms before its target and buffered it. Four confirmations produced 0.55 ms divergence, within the baseline tolerance. A separate historical delayed-packet trace records a command received 73.1 ms after its target: the client logged `late_command`, did not execute and sent no confirmation; the server marked it missing.

Version 1 captures use the 17-byte header and are stored with the first two runs of each scenario in `experiment_runs_linux/` and `experiment_runs_linux_burst5/`. Historical packet lengths must not be interpreted as version 1 lengths.

## 8. Limitations & Future Work

CDDAP does not retransmit lost registration, command or confirmation messages. Asymmetric delays bias synchronization; larger rolling windows trade responsiveness for stability. Single-machine loopback tests do not establish behavior across independent physical clocks, and emulated network conditions do not fully represent real networks. Earlier unversioned packets are incompatible with version 1.

Future work includes deadline-aware retransmission, minimum-RTT filtering, adaptive synchronization windows, distributed hardware testing and matched-condition Windows/Linux version 1 comparisons.

## 9. References

[1] J. Postel, *User Datagram Protocol*, RFC 768, 1980. https://www.rfc-editor.org/rfc/rfc768

[2] D. Mills et al., *Network Time Protocol Version 4*, RFC 5905, 2010. https://www.rfc-editor.org/rfc/rfc5905

[3] Linux manual pages, *tc-netem(8)*. https://man7.org/linux/man-pages/man8/tc-netem.8.html

[4] Python Software Foundation, *struct*. https://docs.python.org/3/library/struct.html

[5] Jagt, *Clumsy*. https://github.com/jagt/clumsy

[6] Python Software Foundation, *socket*. https://docs.python.org/3/library/socket.html

[7] A. Stanford-Clark and H. L. Truong, *MQTT For Sensor Networks (MQTT-SN), Protocol Specification*, Version 1.2, 2013.
