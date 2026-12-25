# CDDAP Mini-RFC – Final Submission Draft

**Project:** CDDAP (Coordinated Deadline-Driven Action Protocol)
**Scope:** UDP communication, registration, clock synchronization, coordinated execution, deadline handling, and performance evaluation.
**Status:** Final submission draft — protocol version 1 implemented and evaluated on Linux with `tc netem`

## 1. Introduction

CDDAP is an application-layer protocol intended to coordinate a simulated action across multiple clients using a central server as the time authority and coordinator. The protocol uses UDP and a custom binary message format.

The current implementation demonstrates client registration (INIT/INIT_ACK), application-data exchange (DATA/DATA_ACK), and clock synchronization (SYNC_REQ/SYNC_RESP).

Coordinated execution is implemented using EXECUTE_AT commands, client-side deadline scheduling, late-command rejection, and ACTION_CONFIRM messages. The system records execution results for performance evaluation.

UDP does not guarantee delivery, ordering, or duplicate suppression. The current prototype uses request/acknowledgment exchanges but does not implement retransmission or a reliable-session layer.

The protocol supports four registered clients and a maximum application payload of 256 bytes. The specified command lead-time range is 300–1000 ms, with a general target-time tolerance of ±15 ms and scenario-specific acceptance criteria defined in Section 6.5.

### 1.1 Protocol Originality and Design Justification

Unlike NTP, which primarily provides clock synchronization, CDDAP combines clock-offset estimation with scheduled action execution and execution confirmation. Unlike MQTT-SN, which focuses on lightweight publish-subscribe messaging, CDDAP coordinates time-sensitive simulated actions between a central server and multiple clients.

CDDAP incorporates two protocol-specific mechanisms:

- **Deadline-aware execution:** Clients buffer commands until the specified execution timestamp and reject commands arriving after their deadline.
- **Execution confirmation and divergence measurement:** Clients report execution timestamps, enabling the server to measure synchronization accuracy across multiple clients.

These mechanisms combine clock synchronization, deadline management, and execution verification in one UDP-based application-layer protocol.

## 2. Protocol Architecture

### 2.1 Entities

- **Server (master/coordinator):** Listens on UDP port 5005, accepts INIT requests, registers up to four clients, receives DATA from registered clients, handles SYNC_REQ messages, and returns acknowledgments and synchronization responses.

- **Client (executor):** Sends an INIT request containing its client ID, validates INIT_ACK, sends DATA and validates DATA_ACK. It also periodically exchanges SYNC_REQ/SYNC_RESP messages with the server to estimate clock offset and network RTT.

- **Shared protocol module:** protocol.py defines the binary header, message/action codes, timestamp helper, packet encoding/decoding, and validation.

The current client uses a fixed server address (127.0.0.1:5005), so this configuration is intended for local testing.

### 2.2 Current Protocol Exchange

1. A client sends INIT; its payload is the UTF-8 decimal client ID (1–4).

2. The server validates the ID and registers the client's UDP address.

3. The server sends INIT_ACK with the same sequence number as the INIT.

4. A registered client sends DATA.

5. The server accepts DATA only from a registered address and sends DATA_ACK, echoing the DATA sequence number.

6. The server records received and transmitted protocol events in server.log.

7. A registered client periodically sends SYNC_REQ with its current timestamp and an empty payload.

8. The server records its receive timestamp (T2), generates its send timestamp (T3), and returns SYNC_RESP containing T1, T2, and T3.

9. The client records its receive timestamp (T4), validates the response, and calculates RTT and clock offset.

10. Duplicate synchronization sequence numbers are rejected. SYNC_REQ messages from unregistered clients are rejected.

A duplicate INIT from the same address is acknowledged. A client ID already registered from a different address is rejected. DATA from an unregistered address is rejected.

### 2.3 Current Message Registry

| Code | Name | Direction | Current purpose |
|---|---|---|---|
| 1 | INIT | Client → Server | Register client; payload is UTF-8 client ID |
| 2 | DATA | Client → Server | Send application data |
| 3 | INIT_ACK | Server → Client | Acknowledge registration; echoes sequence number |
| 4 | DATA_ACK | Server → Client | Acknowledge DATA; echoes sequence number |
| 5 | SYNC_REQ | Client → Server | Request clock synchronization |
| 6 | SYNC_RESP | Server → Client | Return synchronization timestamps |
| 7 | EXECUTE_AT | Server → Client | Schedule coordinated execution |
| 8 | ACTION_CONFIRM | Client → Server | Report execution timestamp |

The protocol defines two action codes: NO_OP = 0 and TEST_ACTION = 1. TEST_ACTION is used to simulate scheduled execution during coordinated execution experiments.


### 2.4 Client Finite-State Machine (FSM)

The client follows the states and transitions below. After registration, clock synchronization runs periodically. Scheduled commands are accepted or rejected according to their execution deadline.

```mermaid
stateDiagram-v2
    [*] --> Unregistered
    Unregistered --> Registered: INIT_ACK received
    Unregistered --> Failed: Registration timeout

    Registered --> Registered: SYNC_REQ / SYNC_RESP
    Registered --> CommandReceived: EXECUTE_AT received

    CommandReceived --> Rejected: Deadline already passed
    CommandReceived --> Buffered: Deadline is in the future

    Buffered --> Executed: Target time reached
    Executed --> Registered: Send ACTION_CONFIRM
    Rejected --> Registered: Log deadline miss
```

**State descriptions:**

- **Unregistered:** The client sends INIT and waits for INIT_ACK.
- **Registered:** The client can exchange DATA and synchronization messages with the server.
- **CommandReceived:** The client checks the deadline of an incoming EXECUTE_AT command.
- **Buffered:** A valid command waits until its scheduled execution time.
- **Executed:** The client performs the simulated action and sends ACTION_CONFIRM.
- **Rejected:** An expired command is discarded and recorded as a deadline miss.
- **Failed:** Registration did not complete within the timeout.

Clock synchronization continues periodically while the client is registered, allowing the offset estimate to be updated during operation.


## 3. Message Formats

### 3.1 Encoding

Each UDP datagram consists of a 17-byte fixed header followed by 0–256 bytes of payload. Multi-byte fields use network byte order (big-endian). The Python format string is `!BQIBBH`. The maximum CDDAP packet size is 273 bytes, excluding UDP and IP headers.

| Field | Offset | Size | Encoding / meaning |
|---|---:|---:|---|
| Version | 0 | 1 byte | Unsigned protocol version; current value is 1 |
| Timestamp | 1 | 8 bytes | Unsigned 64-bit Unix timestamp in microseconds |
| Seq_Num | 9 | 4 bytes | Unsigned 32-bit sequence number |
| Message_Type | 13 | 1 byte | Message registry code |
| Action_Command | 14 | 1 byte | Action code; 0 is NO_OP |
| Payload_Length | 15 | 2 bytes | Unsigned payload length in bytes |
| Payload | 17 | 0–256 bytes | Message-specific data |

The Timestamp field in the current prototype is a wall-clock Unix timestamp generated by time.time_ns() // 1000. It is not a synchronized clock and must not be treated as proof of cross-host clock agreement.

Payload_Length excludes the header.

### 3.2 Validation

The decoder rejects datagrams that:

- Are shorter than the header.
- Contain an unsupported protocol version.
- Contain unknown message or action codes.
- Declare a payload longer than 256 bytes.
- Have an actual size different from 17 + Payload_Length.

The encoder rejects out-of-range timestamp and sequence values and payloads over the limit.

### 3.3 Example

An INIT with protocol version 1, timestamp 1,000,000, sequence 1, message type 1, action 0, and UTF-8 payload `1`:

```text
01 00 00 00 00 00 0F 42 40 00 00 00 01 01 00 00 01 31
```

Total datagram length: 18 bytes.

### 3.4 Synchronization Message Payloads

**SYNC_REQ (Message Type 5):**

- Direction: Client → Server.
- Payload length: 0 bytes.
- Header timestamp contains the client send timestamp (T1).
- Uses NO_OP as the action command.

**SYNC_RESP (Message Type 6):**

- Direction: Server → Client.
- Payload length: 24 bytes.
- Payload contains three unsigned 64-bit timestamps in network byte order.

| Timestamp | Meaning |
|---|---|
| T1 | Client request send time |
| T2 | Server request receive time |
| T3 | Server response send time |
| T4 | Client response receive time; recorded locally and not included in the response payload |

The SYNC_RESP header timestamp contains T3. The response echoes the request sequence number.

### 3.5 Coordinated Execution Payloads

| Message | Payload length | Contents |
|---|---:|---|
| EXECUTE_AT | 8 bytes | Absolute target execution timestamp in microseconds (unsigned 64-bit, `!Q`) |
| ACTION_CONFIRM | 10 bytes | Unsigned 16-bit client identifier and unsigned 64-bit actual execution timestamp in estimated server time (`!HQ`) |

The sequence number identifies the command and is echoed in its confirmation. The server associates confirmations with the registered client address and command sequence number. Both payload formats use network byte order.

### 3.6 Protocol Version Compliance

The implemented 17-byte header uses `!BQIBBH` and includes a dedicated one-byte protocol version field. The current protocol version is 1. The version is automatically inserted during packet serialization, and packets containing unsupported protocol versions are rejected during deserialization. The earlier unversioned wire format is not compatible with version 1.

## 4. Communication Procedures

The current implementation supports a four-timestamp clock synchronization exchange using SYNC_REQ and SYNC_RESP.

The server acts as the time authority. The client estimates the server-minus-client clock offset and network RTT using the timestamps exchanged between both sides.

### 4.1 Four-Timestamp Exchange

1. Client records T1 and sends SYNC_REQ.
2. Server receives the request and records T2.
3. Server records T3 and sends SYNC_RESP containing T1, T2, and T3.
4. Client receives the response and records T4.

### 4.2 Clock Offset Calculation

With client time as C and server time as S, the NTP-style offset estimate (server minus client) is:

```text
offset = ((t2 - t1) + (t3 - t4)) / 2
```

A positive offset means the server clock is ahead of the client clock.

### 4.3 Round-Trip Time Calculation

Estimated network round-trip delay, excluding server processing time:

```text
RTT = (t4 - t1) - (t3 - t2)
```

The RTT estimate measures the sum of forward and return network delays, excluding server processing time. The clock-offset estimate, rather than the RTT formula itself, depends on approximately symmetric one-way delays.

### 4.4 Synchronization Estimation

The client synchronization module periodically sends synchronization requests.

The client sends synchronization requests every 200 ms and uses a rolling window of 30 samples to estimate clock offset. This helps smooth fluctuations caused by network delay.

The implementation also calculates RTT variance.

Invalid or duplicate synchronization responses are ignored. Duplicate synchronization sequence numbers are rejected by the server.

The estimated offset may be biased under asymmetric network delays because the calculation assumes approximately symmetric one-way delays.

### 4.5 Coordinated Execution

After synchronizing the clocks, the server sends an `EXECUTE_AT` command to the registered clients.

The command contains a target execution time. The clients use their estimated clock offset to understand when they should execute the action.

Each client follows these steps:

1. Receive the `EXECUTE_AT` command.
2. Check whether the execution deadline has already passed.
3. If the command is late, reject it and increase the deadline-miss counter.
4. Otherwise, wait until the target time and execute the action.
5. Send an `ACTION_CONFIRM` message containing the client ID and actual execution timestamp.

The client converts the remaining time into a local monotonic deadline using `time.perf_counter_ns()` and compares against the same clock while waiting. This avoids the coarse resolution observed with `time.monotonic_ns()` on the tested Windows/Python 3.12 environment. Wall-clock timestamps remain in use for synchronization and reporting.

The server collects the confirmations and calculates the difference between client execution times.

## 5. Reliability & Performance Features

### 5.1 Reliability and Error Handling

CDDAP uses UDP for communication between the server and clients. UDP is fast, but it does not guarantee that messages will arrive.

To handle possible problems, the protocol uses the following methods:

- **Packet validation:** Messages with invalid headers, payload sizes, or message types are rejected.
- **Sequence numbers:** Each message has a sequence number to help identify commands and detect duplicates.
- **Client registration:** The server checks whether a client is registered before accepting its messages.
- **Duplicate handling:** Duplicate synchronization requests and execution confirmations are rejected.
- **Late commands:** If an `EXECUTE_AT` command arrives after its deadline, the client does not execute it.
- **Missing confirmations:** If the server does not receive all expected `ACTION_CONFIRM` messages, the command is recorded as incomplete.

UDP messages are not automatically retransmitted, so packet loss can still affect the system.

### 5.2 Synchronization Performance

CDDAP uses four timestamps (T1, T2, T3, and T4) to calculate clock offset and round-trip time (RTT).

The client periodically synchronizes with the server and uses a rolling average to reduce changes in the estimated clock offset.

RTT variance is also calculated to measure how much network delay changes between messages.

A larger rolling window can make the offset estimate more stable, but it may respond more slowly to changes in clock offset.

### 5.3 Performance Measurement

The system measures:

- **Execution divergence:** The time difference between the earliest and latest client executions.
- **Clock offset:** The estimated difference between server and client clocks.
- **RTT variance:** How much network round-trip delay changes.
- **Deadline misses:** Commands rejected because they arrived too late.
- **Missing confirmations:** Commands that did not receive confirmations from all four clients.

## 6. Experimental Evaluation Plan

### 6.1 Testbed

All five processes (1 server, 4 clients) run on one Windows machine over the
loopback interface, UDP port 5005. Because every process shares the same
physical clock, the true clock offset between client and server is 0. That
lets us measure execution time two ways and check the synchronization math
directly:

- `actual_time_us`: the client's *estimated* server time at execution
  (local time + rolling offset). This is what the client reports in
  ACTION_CONFIRM, and what the server writes to `server_commands.csv`.
- `local_time_us`: the client's real local clock at execution, logged in
  `client_N_execution.csv`. `CDDAP/analyze.py` uses it to compute the "true"
  divergence.

Software: Python 3, Npcap/Wireshark `dumpcap` for captures, Clumsy (WinDivert)
and `burst_loss.py` (pydivert) for impairments.

The version 1 runs use the same single-machine loopback setup on Ubuntu 26.04.1
(WSL2, kernel 6.18) with Python 3.14.4, `tc netem` and `tcpdump`.

### 6.2 Procedure

`run_experiments.py` automates one run:

1. Start `server.py` and four `client.py` processes, and wait until all four
   are registered (INIT/INIT_ACK).
2. Wait for synchronization warm-up. Historical runs used 3 s by default;
   the version 1 runs used 8 s to allow the 30-sample
   window (200 ms request interval) to fill under baseline conditions.
3. Send 50 `EXECUTE_AT` commands, 0.75 s apart, each with
   `target = server_now + lead`. The lead is 500 ms by default. Variable
   leads (`--lead-ms`..`--lead-ms-max`, seeded) are logged in
   `lead_times.csv`.
4. Collect ACTION_CONFIRM packets. A command that does not get all 4
   confirmations within 3 s is recorded as `missing`, never as successful.
5. Copy the raw CSVs into `experiment_runs*/<scenario>/run_XX_<timestamp>/`
   and analyse them. `runs_summary.csv` gets one appended row per run.

Each scenario is repeated 5 times (5 × 50 commands × 4 clients = 1000
client executions). We report min / median / max over the 5 runs. A
`capture.pcap` is stored for 2 runs of every scenario.

### 6.3 Network conditions

| Scenario | Spec (`netem`) | Applied on Windows (exact) | Linux equivalent |
|---|---|---|---|
| Baseline | none | none | none |
| Symmetric Delay | `delay 50ms` | Clumsy Lag 50 ms, inbound + outbound | `tc qdisc add dev lo root netem delay 50ms` |
| High Jitter | `delay 40ms 20ms` | Clumsy Lag 40 ms + Jitter 80 ms, inbound + outbound | `tc qdisc add dev lo root netem delay 40ms 20ms` |
| Bursty Loss | `loss 5% burst` | `burst_loss.py`: drops 10 consecutive packets out of every 200 (5 % average) | `tc qdisc add dev lo root netem loss gemodel 0.53% 10%` |
| Clock skew (extra) | none | none; clients started with `--skew-ms 0 37 -25 60` | same |
| Late packets (extra) | delay + loss | Clumsy Lag 300 + Jitter 80, Drop 5 % turned on after registration; lead 300-500 ms, seed 42 | `netem delay 300ms 80ms loss 5%` |

Clumsy filter: `udp.DstPort == 5005 or udp.SrcPort == 5005`. Remove the
impairment with Clumsy Stop or Ctrl+C (Linux: `tc qdisc del dev lo root`).
Clumsy on loopback does not map 1:1 to netem: Lag 50 gave a measured RTT of
~150 ms. So the measured RTT (from the clients' sync CSVs) is reported next
to the settings.

On Linux, `loss gemodel 0.53% 10%` is a Gilbert model with 5 % average loss in
bursts of 10 packets on average. A first Linux set used `loss 5% 10%`, which
dropped only 1.2 % (200 of 17,215 packets), so it was replaced.

### 6.4 Metrics

| Metric | Definition | Source |
|---|---|---|
| `execution_divergence_ms` | latest - earliest execution of one command over the 4 clients (complete commands only) | server CSV / client CSV |
| target-time error | `abs(true execution time - execute_at_us)` per client, true time = `local_time_us - skew` | client execution CSV |
| `calculated_clock_offset` | NTP offset `((T2-T1)+(T3-T4))/2`, rolling average of 5 in original runs and 30 in later high-jitter runs and all Linux runs | client sync CSV |
| `rtt_variance` / jitter | variance of RTT samples (ms²); standard deviation (ms) is reported separately as jitter | client sync CSV |
| `deadline_miss_count` | EXECUTE_AT received after its target time, dropped and logged `late_command` | client execution CSV |
| missing confirmations | split into EXECUTE_AT lost / ACTION_CONFIRM lost / late-dropped | server + client CSVs |

### 6.5 Acceptance criteria

| Scenario | Criterion | Checked as |
|---|---|---|
| Baseline | all clients within ±5 ms of each other | max divergence ≤ 5 ms |
| Symmetric Delay | execution within ±15 ms | max abs. target error ≤ 15 ms |
| High Jitter | execution within ±25 ms (rolling offset) | max abs. target error ≤ 25 ms |
| Bursty Loss | late packets identified and dropped | every EXECUTE_AT with `received ≥ target` is dropped and counted, none executed |

Decision rules (implemented in `CDDAP/analyze.py`, the single source of the
reported numbers):

- A run with fewer than 4 clients reporting is a FAIL.
- In scenarios without loss, a command that is not executed and confirmed by
  all 4 clients is a FAIL.
- Bursty Loss is a PASS only if every `EXECUTE_AT` with `received ≥ target`
  was dropped and logged, and no on-time command was dropped.
- A Bursty Loss run in which no packet arrived late is **N/A**: the late-drop
  path was not exercised, so the criterion cannot be claimed from that run.
- A scenario passes only if all of its runs pass (N/A runs do not count as
  failures).

### 6.6 Results (5 runs per scenario, min / median / max over runs)

Historical results below predate the version 1 header and high-resolution scheduling fix. Produced by `CDDAP/analyze.py` (true execution time). Measured RTT and
completion come from the same runs' sync and server CSVs.

| Scenario | Measured RTT median (sd) | Median divergence | Max divergence | Max abs. target error (true time) | Completion | Verdict |
|---|---|---|---|---|---|---|
| Baseline | 0.45 ms (0.98) | 0.41 / 0.45 / 0.63 ms | 1.40 / 1.72 / 1.95 ms | 1.47 / 1.74 / 9.74 ms | 100 % | PASS 5/5 |
| Symmetric Delay | 150.3 ms (12.9) | 1.42 / 1.94 / 5.57 ms | 8.65 / 12.32 / 18.86 ms | 10.77 / 11.39 / 14.54 ms | 100 % | PASS 5/5 |
| High Jitter | 202.1 ms (30.7) | 10.93 / 12.94 / 13.80 ms | 25.30 / 30.26 / 34.28 ms | 20.50 / 23.63 / 24.47 ms | 100 % | PASS 5/5 |
| High Jitter, rolling window 30 (10 runs) | 206.3 ms (33.8) | 4.28 / 5.59 / 8.39 ms | 9.02 / 13.50 / 16.73 ms | 7.49 / 9.44 / 25.45 ms | 100 % | 9/10 (4/5, then 5/5) |
| Bursty Loss | 1.13 ms (1.12) | 0.27 / 0.46 / 0.68 ms | 1.00 / 1.82 / 3.10 ms | 0.76 / 1.21 / 3.45 ms | 76 / 80 / 88 % | N/A (no late packets) |
| Baseline + clock skew 0/37/-25/60 ms (1 run) | 0.46-0.70 ms (per client) | 0.58 ms | 1.62 ms | 1.60 ms | 100 % | PASS (offset errors ≤ 0.07 ms) |
| Late packets (1 run) | 755 ms (30.1) | - | - | - | 17/50 complete | PASS: 78/78 late commands dropped, 0 executed late |

After the main runs the rolling window in `client_sync.py` was raised from 5 to
30 samples (6 s of history) and High Jitter was repeated 10 times in two batches
of five (`reem_window30_prepared`, `reem_window30_validation_prepared`). The sync
CSVs confirm that every run used the 30-sample average. Although the network was
slightly harsher (RTT std. dev. over all samples 33.8 ms against 31.1 ms), the
median divergence fell from 12.94 to 5.59 ms, commands with a target error above
15 ms fell from 44 of 250 to 1 of 500, and the worst final offset error fell from
22.72 to 11.87 ms. The one failing run (batch 1, run 4) failed on a single command
(#48): all four clients executed it 24.9–25.5 ms late together, although it had
arrived about 350 ms before the deadline, and its divergence was only 0.54 ms.
This pattern is consistent with a machine-wide scheduling stall, although the cause was not independently established. Under
the rule that every run must pass, the result is reported as 9/10. On Windows,
only High Jitter was repeated with window 30; all other scenarios used window 5.

The verdict uses the true execution time. The server-side value (the
clients' own estimate of server time) is kept in `runs.csv` for reference.
In High Jitter run 1 the server-side maximum target error is 28.49 ms, but the
true maximum is 24.25 ms. Under jitter the client keeps updating its rolling
offset, so its estimate at the moment of execution can be a few ms off the
real time. This run, and High Jitter overall (worst 24.47 ms), is close to
the 25 ms limit. In Symmetric Delay the true target errors (up to 14.54 ms)
are larger than the server-side ones (up to 10.26 ms) because of the offset
bias described in 6.7. Note that the High Jitter impairment (Clumsy Lag 40 +
Jitter 80, RTT sd ≈ 31 ms) is harsher than netem `delay 40ms 20ms`.

Late-packet run, fraction dropped by lead time (4 clients × 50 commands):
lead 300-349 ms: 71/72 late; 350-399 ms: 7/25; 400-499 ms: 0/92. The
estimated one-way delay was ~311-414 ms, so commands are dropped exactly when
the lead is shorter than the delay.

Bursty Loss, where the missing confirmations came from (runs 1-5):
EXECUTE_AT lost 8/17/20/16/15, ACTION_CONFIRM lost 10/20/14/20/14. In other
words, 40-60 % of "missing" commands were executed but their confirmation was
lost (ACTION_CONFIRM is not retransmitted).

**Version 1 baseline verification (one run):** Following the version-field implementation and scheduling fix, a separate baseline experiment used 50 commands, four clients, a 500 ms lead and an 8 s synchronization warm-up. The results below are from `baseline_summary.csv` generated by the experiment runner and use reported estimated-server execution timestamps, not independently verified true-time measurements.

| Metric | Before scheduling fix (version 1) | After scheduling fix (version 1) |
|---|---:|---:|
| Complete commands | 50/50 | 50/50 |
| Confirmations | 200/200 | 200/200 |
| Mean execution divergence | 1.1975 ms | 0.71114 ms |
| Maximum execution divergence | 15.979 ms | 1.395 ms |
| Mean absolute target error | 6.28129 ms | 0.313075 ms |
| Maximum absolute target error | 14.964 ms | 1.053 ms |

All nine executor unit tests passed after the fix. The latest reported baseline divergence and target error meet the numerical limits. This single run does not establish compliance across all impairment scenarios; the repeated version 1 runs below do that.

**Version 1 results on Linux (5 runs per scenario):** Produced by `CDDAP/analyze.py` (true execution time) with the 30-sample window. Timing values are in ms, as min / median / max over runs.

| Scenario | Measured RTT median | Median divergence | Max divergence | Max abs. target error | Confirmed | Verdict |
|---|---|---|---|---|---|---|
| Baseline | 0.9 | 0.27 / 0.35 / 0.55 | 1.24 / 1.79 / 2.27 | 1.28 / 1.96 / 4.12 | 1000/1000 | PASS 5/5 |
| Symmetric Delay | 101.0 | 0.31 / 0.46 / 0.67 | 0.75 / 1.96 / 3.33 | 1.68 / 3.09 / 5.42 | 1000/1000 | PASS 5/5 |
| High Jitter | 81.2 | 2.63 / 2.80 / 3.60 | 4.77 / 6.00 / 7.21 | 3.97 / 5.48 / 5.82 | 1000/1000 | PASS 5/5 |
| Bursty Loss | 0.9 | 0.29 / 0.45 / 0.60 | 1.02 / 1.20 / 3.28 | 1.49 / 3.03 / 4.18 | 860/1000 | N/A (no late packets) |
| Late packets (extra) | 591.5 | 7.05 / 9.73 / 11.48 | 17.90 / 24.02 / 26.70 | 14.60 / 14.79 / 16.94 | 749/1000 | PASS 5/5: 147/147 late commands dropped |

In Bursty Loss, netem dropped 919 of 16,622 packets (5.5 %). Of the 140 missing
confirmations, 92 were lost `EXECUTE_AT` packets and 48 were lost `ACTION_CONFIRM`
packets of executed commands. The data is in `experiment_runs_linux/` and, for
Bursty Loss, `experiment_runs_linux_burst5/`. The runs are not a like-for-like
comparison with Windows: the header, execution timing, delay and jitter differ.

### 6.7 Limitations of the method

**Loss alone produces no late packets.** Packet loss discards packets; it
does not delay them, and CDDAP does not retransmit `EXECUTE_AT`. A command
either arrives on time or never arrives. That is why the Bursty Loss
runs are N/A on both platforms, and why separate late-packet runs (delay + loss,
variable lead 300-500 ms) were needed to exercise the late-drop path.

**Asymmetric delay biases the offset.** The offset formula
`((T2 - T1) + (T3 - T4)) / 2` assumes equal forward and return delays. If
they differ, the computed offset is off by `(forward - return) / 2`.
`test_client_sync.py` (`test_asymmetric_delay_biases_offset`) shows a +20 ms
bias for 40 ms forward / 0 ms return. The Symmetric Delay runs show the same
effect in real data: the measured offset is about -4 ms although the true
offset is 0, so Clumsy delayed the two directions about 8 ms differently.
No method based on round-trip timestamps can remove this bias without extra
information about the path.

**No artificial clock skew in the scenario runs.** All scenario runs use
skew = 0, so they characterize synchronization behavior with a shared physical clock, but do not establish that the
offset corrects a wrong clock. Evidence for that comes from
`test_client_sync.py` (skews +37, -25 and +60 ms recovered to within 2 ms)
and from one end-to-end Baseline run with skews 0 / +37 / -25 / +60 ms
(`experiment_runs_skew/baseline/run_01_20261209_040015`, 50 commands,
`--skew-ms 0 37 -25 60`). In that run the calculated offsets were
+0.065 / -36.979 / +25.011 / -59.988 ms, i.e. offset errors of
0.065 / 0.021 / 0.011 / 0.012 ms. All 200 executions were confirmed, with a
max divergence of 1.62 ms and a max true target error of 1.60 ms: PASS.
The tested fixed offsets, including +60 ms, were corrected to within the reported measurement errors in this run.

**No retransmission of control messages.** `ACTION_CONFIRM` is sent once.
In Bursty Loss, 40-60 % of the "missing" confirmations on Windows, and 48 of 140
on Linux, belong to commands that were in fact executed. Registration (`INIT`)
is also sent once, with a 3 s timeout, so a lost INIT or INIT_ACK stops that client.

**Windows impairment tool.** Clumsy on loopback does not map 1:1 to netem.
Lag 50 gave ~150 ms RTT, so we report measured RTT next to each setting
(see 6.3).

**Smoothing window.** Five samples were not enough under about 30 ms of jitter
(RTT std. dev.); 30 samples more than halved the divergence but react more
slowly when a client's clock really changes. Minimum-RTT filtering is a
possible next step.

**Single machine.** All processes share one CPU and one clock. This gives an
exact true-time reference, but operating-system scheduling delays add to the
measured divergence (for example, Baseline run 1 command 40, where all four
clients ran about 10 ms late together), and clock drift between different
physical machines is not included.

## 7. Example Use Case Walkthrough

Trace from `experiment_runs_v2/baseline/run_01_20261209_021608/capture.pcap`
(3598 packets: 4 INIT, 4 INIT_ACK, 4 DATA, 4 DATA_ACK, 1591 SYNC_REQ,
1591 SYNC_RESP, 200 EXECUTE_AT, 200 ACTION_CONFIRM). Times are relative to
the first packet. This historical capture predates protocol version 1 and uses the original unversioned header `!QIBBH` (timestamp_us, seq, type, action, payload_len), 16 bytes. The original packet lengths and timestamps below are preserved; the current version 1 header is specified in Section 3. Version 1 captures (17-byte header) are stored with the first two runs of each scenario in `experiment_runs_linux/` and `experiment_runs_linux_burst5/`.

**1. Registration**

```
0.000000  c1:63061 -> 5005  INIT      seq=1 len=17 payload='1'
0.000885  5005 -> c1:63061  INIT_ACK  seq=1 len=16
...       (clients 2, 3, 4 the same; all 4 registered within 8.4 ms)
```

**2. Clock synchronization (client 1, one sample)**

```
1.007912  c1 -> server  SYNC_REQ   seq=1005 len=16  T1=...369464280
1.009699  server -> c1  SYNC_RESP  seq=1005 len=40  T1=...369464280 T2=...369465294 T3=...369466007
```

The client stamps T4 on arrival. It computes RTT = (T4-T1)-(T3-T2) and
offset = ((T2-T1)+(T3-T4))/2, then adds the offset to its 5-sample rolling
average. One SYNC_REQ is sent every 200 ms for the whole run.

**3. Command broadcast**

```
3.143428  server -> c1  EXECUTE_AT seq=1 act=TEST_ACTION len=24 hdr_ts=...371599756 execute_at=...372099756
3.144174  server -> c2  (identical packet)
3.144397  server -> c3  (identical packet)
3.144727  server -> c4  (identical packet)
```

The deadline is `hdr_ts + 500 000 µs`. Client 1 logged
`received_at_us = ...371600640`, which is 499.1 ms before the deadline, so the
command was buffered. The client then waits on its monotonic clock until its
offset-adjusted time reaches the target.

**4. Execution and confirmation**

```
3.643078  c2 -> server  ACTION_CONFIRM seq=1 len=26 client=2 actual=...372099275
3.643110  c3 -> server  ACTION_CONFIRM seq=1 len=26 client=3 actual=...372098871
3.643111  c1 -> server  ACTION_CONFIRM seq=1 len=26 client=1 actual=...372099293
3.643178  c4 -> server  ACTION_CONFIRM seq=1 len=26 client=4 actual=...372098743
```

The server matches each ACTION_CONFIRM by (seq, client_id, registered address)
and rejects duplicates. Once all 4 have confirmed it writes command 1:
target errors -0.46 / -0.48 / -0.89 / -1.01 ms, execution divergence
(372099293 - 372098743) = 0.55 ms → within the ±5 ms Baseline tolerance.

**5. Late command (from `experiment_runs_late/.../capture.pcap`)**

Command 1 was sent with a 309 ms lead. Client 1 received it at estimated
server time `...227390692`, which is 73.1 ms after its target `...227317573`.
The client did not execute it. It logged `executed=0, deadline_miss=1,
rejection_reason=late_command` and sent no ACTION_CONFIRM, and the server
recorded the row as `missing`. Command 3 (lead 478 ms) arrived 88.5 ms before
its target and was executed normally.


## 8. Limitations & Future Work

Although CDDAP demonstrated coordinated execution across four UDP clients under different network conditions, several limitations remain.

### 8.1 Limitations

**Packet Loss and Reliability:** CDDAP does not retransmit lost `EXECUTE_AT` commands or `ACTION_CONFIRM` messages. Consequently, packet loss can prevent a client from receiving an execution command or prevent the server from receiving confirmation of a successfully executed action.

**Clock Synchronization under Asymmetric Delay:** The clock-offset calculation assumes approximately symmetric network delays. When forward and return paths have different delays, the estimated offset becomes biased, reducing synchronization accuracy.

**Synchronization Window Trade-off:** Increasing the rolling-average window from 5 to 30 samples improved synchronization stability under high jitter. However, a larger window responds more slowly to actual clock-offset changes.

**Single-Machine Testing:** Experiments were conducted on one machine (Windows, and later Linux under WSL2) using multiple client processes. Therefore, the results do not fully represent distributed execution across physical machines with independent clocks and clock drift.

**Network Simulation Limitations:** The historical experiments used Clumsy and a custom burst-loss script on Windows, which do not perfectly reproduce Linux `netem` behavior. The version 1 experiments used `netem` on loopback, which does not fully represent real-world network conditions.

**Protocol Versioning:** Version 1 is implemented and rejects unsupported versions. Earlier unversioned captures and experiments are historical evidence and are not wire-compatible with version 1. Version 1 captures and repeated impairment tests on Linux are reported in Section 6.6.

### 8.2 Future Work

Potential improvements include:

1. **Reliable Command Delivery:** Introduce deadline-aware retransmission and acknowledgment mechanisms for critical commands.
2. **Improved Clock Synchronization:** Investigate minimum-RTT filtering and adaptive offset estimation to reduce sensitivity to network jitter.
3. **Adaptive Synchronization Window:** Dynamically adjust the smoothing window based on network conditions and clock stability.
4. **Distributed Hardware Testing:** Evaluate CDDAP across multiple physical machines with independent clocks.
5. **Cross-Platform Validation:** Repeat the version 1 experiments on Windows under matching measured network conditions, so that they can be compared directly with the Linux results.

## 9. References

[1] J. Postel, *User Datagram Protocol*, RFC 768, Internet Engineering Task Force (IETF), August 1980. https://www.rfc-editor.org/rfc/rfc768

[2] D. Mills, J. Martin, J. Burbank, and W. Kasch, *Network Time Protocol Version 4: Protocol and Algorithms Specification*, RFC 5905, IETF, June 2010. https://www.rfc-editor.org/rfc/rfc5905

[3] Linux man-pages project, *tc-netem(8) — Network Emulator*, Linux manual pages. https://man7.org/linux/man-pages/man8/tc-netem.8.html

[4] Python Software Foundation, *struct — Interpret Bytes as Packed Binary Data*, Python documentation. https://docs.python.org/3/library/struct.html

[5] Jagt, *Clumsy — Network Condition Simulation for Windows*, project repository. https://github.com/jagt/clumsy

[6] Python Software Foundation, *socket — Low-level Networking Interface*, Python documentation. https://docs.python.org/3/library/socket.html

[7] A. Stanford-Clark and H. L. Truong, *MQTT For Sensor Networks (MQTT-SN), Protocol Specification, Version 1.2*, 2013.
