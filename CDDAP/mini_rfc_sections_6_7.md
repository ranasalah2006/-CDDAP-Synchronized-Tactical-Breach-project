# 6. Experimental Evaluation Plan

## 6.1 Testbed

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

## 6.2 Procedure

`run_experiments.py` automates one run:

1. Start `server.py` and four `client.py` processes, and wait until all four
   are registered (INIT/INIT_ACK).
2. Wait 3 s so the 200 ms SYNC_REQ/SYNC_RESP exchange fills the rolling
   offset window.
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

## 6.3 Network conditions

| Scenario | Spec (`netem`) | Applied on Windows (exact) | Linux equivalent |
|---|---|---|---|
| Baseline | none | none | none |
| Symmetric Delay | `delay 50ms` | Clumsy Lag 50 ms, inbound + outbound | `tc qdisc add dev lo root netem delay 50ms` |
| High Jitter | `delay 40ms 20ms` | Clumsy Lag 40 ms + Jitter 80 ms, inbound + outbound | `tc qdisc add dev lo root netem delay 40ms 20ms` |
| Bursty Loss | `loss 5% burst` | `burst_loss.py`: drops 10 consecutive packets out of every 200 (5 % average) | `tc qdisc add dev lo root netem loss 5% 10%` |
| Late packets (extra) | delay + loss | Clumsy Lag 300 + Jitter 80, Drop 5 % turned on after registration; lead 300-500 ms, seed 42 | `netem delay 300ms 80ms loss 5%` |

Clumsy filter: `udp.DstPort == 5005 or udp.SrcPort == 5005`. Remove the
impairment with Clumsy Stop or Ctrl+C (Linux: `tc qdisc del dev lo root`).
Clumsy on loopback does not map 1:1 to netem: Lag 50 gave a measured RTT of
~150 ms. So the measured RTT (from the clients' sync CSVs) is reported next
to the settings.

## 6.4 Metrics

| Metric | Definition | Source |
|---|---|---|
| `execution_divergence_ms` | latest - earliest execution of one command over the 4 clients (complete commands only) | server CSV / client CSV |
| target-time error | `actual_time_us - execute_at_us` per client | server CSV |
| `calculated_clock_offset` | NTP offset `((T2-T1)+(T3-T4))/2`, rolling average of 5 | client sync CSV |
| `rtt_variance` / jitter | variance (std. dev.) of RTT samples | client sync CSV |
| `deadline_miss_count` | EXECUTE_AT received after its target time, dropped and logged `late_command` | client execution CSV |
| missing confirmations | split into EXECUTE_AT lost / ACTION_CONFIRM lost / late-dropped | server + client CSVs |

## 6.5 Acceptance criteria

| Scenario | Criterion | Checked as |
|---|---|---|
| Baseline | all clients within ±5 ms of each other | max divergence ≤ 5 ms |
| Symmetric Delay | execution within ±15 ms | max abs. target error ≤ 15 ms |
| High Jitter | execution within ±25 ms (rolling offset) | max abs. target error ≤ 25 ms |
| Bursty Loss | late packets identified and dropped | every EXECUTE_AT with `received ≥ target` is dropped and counted, none executed |

## 6.6 Results (5 runs per scenario, min / median / max over runs)

| Scenario | Measured RTT median (sd) | Median divergence | Max divergence | Max abs. target error | Completion | Verdict |
|---|---|---|---|---|---|---|
| Baseline | 0.45 ms (0.98) | 0.18 / 0.45 / 0.54 ms | 1.61 / 1.77 / 1.93 ms | 1.63 / 1.82 / 10.01 ms | 100 % | PASS 5/5 |
| Symmetric Delay | 150.3 ms (12.9) | 1.05 / 1.82 / 5.74 ms | 9.16 / 9.98 / 15.42 ms | 7.00 / 8.93 / 10.26 ms | 100 % | PASS 5/5 |
| High Jitter | 202.1 ms (30.7) | 9.13 / 11.47 / 12.56 ms | 23.64 / 26.87 / 35.27 ms | 16.18 / 19.21 / 28.49 ms | 100 % | 4/5 (run 1: 28.49 ms) |
| Bursty Loss | 1.13 ms (1.12) | 0.15 / 0.36 / 0.47 ms | 0.96 / 1.86 / 2.80 ms | 0.74 / 1.50 / 3.45 ms | 76 / 80 / 88 % | no late packets in these runs |
| Late packets (1 run) | 755 ms (30.1) | - | - | - | 17/50 complete | 78/78 late commands dropped, 0 executed late: PASS |

Late-packet run, fraction dropped by lead time (4 clients × 50 commands):
lead 300-349 ms: 71/72 late; 350-399 ms: 7/25; 400-499 ms: 0/92. The
estimated one-way delay was ~311-414 ms, so commands are dropped exactly when
the lead is shorter than the delay.

Bursty Loss, where the missing confirmations came from (runs 1-5):
EXECUTE_AT lost 8/17/20/16/15, ACTION_CONFIRM lost 10/20/14/20/14. In other
words, 40-60 % of "missing" commands were executed but their confirmation was
lost (ACTION_CONFIRM is not retransmitted).

# 7. Example Use Case Walkthrough

Trace from `experiment_runs_v2/baseline/run_01_20261209_021608/capture.pcap`
(3598 packets: 4 INIT, 4 INIT_ACK, 4 DATA, 4 DATA_ACK, 1591 SYNC_REQ,
1591 SYNC_RESP, 200 EXECUTE_AT, 200 ACTION_CONFIRM). Times are relative to
the first packet. Header = `!QIBBH` (timestamp_us, seq, type, action,
payload_len), 16 bytes.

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
