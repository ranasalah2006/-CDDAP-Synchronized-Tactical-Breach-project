# 6. Experimental Evaluation Plan

## 6.1 Testbed

All five processes (1 server, 4 clients) run on one Windows machine over the
loopback interface, UDP port 5005. Because every process shares the same
physical clock, the true clock offset between client and server is 0. That
lets us measure execution time two ways and check the synchronization math
directly:

- `actual_time_us`: the client's _estimated_ server time at execution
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

| Scenario             | Spec (`netem`)    | Applied on Windows (exact)                                                                  | Linux equivalent                                 |
| -------------------- | ----------------- | ------------------------------------------------------------------------------------------- | ------------------------------------------------ |
| Baseline             | none              | none                                                                                        | none                                             |
| Symmetric Delay      | `delay 50ms`      | Clumsy Lag 50 ms, inbound + outbound                                                        | `tc qdisc add dev lo root netem delay 50ms`      |
| High Jitter          | `delay 40ms 20ms` | Clumsy Lag 40 ms + Jitter 80 ms, inbound + outbound                                         | `tc qdisc add dev lo root netem delay 40ms 20ms` |
| Bursty Loss          | `loss 5% burst`   | `burst_loss.py`: drops 10 consecutive packets out of every 200 (5 % average)                | `tc qdisc add dev lo root netem loss 5% 10%`     |
| Clock skew (extra)   | none              | none; clients started with `--skew-ms 0 37 -25 60`                                          | same                                             |
| Late packets (extra) | delay + loss      | Clumsy Lag 300 + Jitter 80, Drop 5 % turned on after registration; lead 300-500 ms, seed 42 | `netem delay 300ms 80ms loss 5%`                 |

Clumsy filter: `udp.DstPort == 5005 or udp.SrcPort == 5005`. Remove the
impairment with Clumsy Stop or Ctrl+C (Linux: `tc qdisc del dev lo root`).
Clumsy on loopback does not map 1:1 to netem: Lag 50 gave a measured RTT of
~150 ms. So the measured RTT (from the clients' sync CSVs) is reported next
to the settings.

## 6.4 Metrics

| Metric                    | Definition                                                                             | Source                              |
| ------------------------- | -------------------------------------------------------------------------------------- | ----------------------------------- | ---------------------------------------------- | -------------------- |
| `execution_divergence_ms` | latest - earliest execution of one command over the 4 clients (complete commands only) | server CSV / client CSV             |
| target-time error         | `                                                                                      | true execution time - execute_at_us | `per client, true time =`local_time_us - skew` | client execution CSV |
| `calculated_clock_offset` | NTP offset `((T2-T1)+(T3-T4))/2`, rolling average of 5                                 | client sync CSV                     |
| `rtt_variance` / jitter   | variance (std. dev.) of RTT samples                                                    | client sync CSV                     |
| `deadline_miss_count`     | EXECUTE_AT received after its target time, dropped and logged `late_command`           | client execution CSV                |
| missing confirmations     | split into EXECUTE_AT lost / ACTION_CONFIRM lost / late-dropped                        | server + client CSVs                |

## 6.5 Acceptance criteria

| Scenario        | Criterion                                | Checked as                                                                      |
| --------------- | ---------------------------------------- | ------------------------------------------------------------------------------- |
| Baseline        | all clients within ±5 ms of each other   | max divergence ≤ 5 ms                                                           |
| Symmetric Delay | execution within ±15 ms                  | max abs. target error ≤ 15 ms                                                   |
| High Jitter     | execution within ±25 ms (rolling offset) | max abs. target error ≤ 25 ms                                                   |
| Bursty Loss     | late packets identified and dropped      | every EXECUTE_AT with `received ≥ target` is dropped and counted, none executed |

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

## 6.6 Results (5 runs per scenario, min / median / max over runs)

Produced by `CDDAP/analyze.py` (true execution time). Measured RTT and
completion come from the same runs' sync and server CSVs.

| Scenario                                     | Measured RTT median (sd)  | Median divergence        | Max divergence           | Max abs. target error (true time) | Completion     | Verdict                                            |
| -------------------------------------------- | ------------------------- | ------------------------ | ------------------------ | --------------------------------- | -------------- | -------------------------------------------------- |
| Baseline                                     | 0.45 ms (0.98)            | 0.41 / 0.45 / 0.63 ms    | 1.40 / 1.72 / 1.95 ms    | 1.47 / 1.74 / 9.74 ms             | 100 %          | PASS 5/5                                           |
| Symmetric Delay                              | 150.3 ms (12.9)           | 1.42 / 1.94 / 5.57 ms    | 8.65 / 12.32 / 18.86 ms  | 10.77 / 11.39 / 14.54 ms          | 100 %          | PASS 5/5                                           |
| High Jitter                                  | 202.1 ms (30.7)           | 10.93 / 12.94 / 13.80 ms | 25.30 / 30.26 / 34.28 ms | 20.50 / 23.63 / 24.47 ms          | 100 %          | PASS 5/5                                           |
| High Jitter, rolling window 30 (10 runs)     | 206.3 ms (33.8)           | 4.28 / 5.59 / 8.39 ms    | 9.02 / 13.50 / 16.73 ms  | 7.49 / 9.44 / 25.45 ms            | 100 %          | 9/10 (4/5, then 5/5)                               |
| Bursty Loss                                  | 1.13 ms (1.12)            | 0.27 / 0.46 / 0.68 ms    | 1.00 / 1.82 / 3.10 ms    | 0.76 / 1.21 / 3.45 ms             | 76 / 80 / 88 % | N/A (no late packets)                              |
| Baseline + clock skew 0/37/-25/60 ms (1 run) | 0.46-0.70 ms (per client) | 0.58 ms                  | 1.62 ms                  | 1.60 ms                           | 100 %          | PASS (offset errors ≤ 0.07 ms)                     |
| Late packets (1 run)                         | 755 ms (30.1)             | -                        | -                        | -                                 | 17/50 complete | PASS: 78/78 late commands dropped, 0 executed late |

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
This is a machine-wide scheduling stall, not a synchronization error, but under
the rule that every run must pass, the result is reported as 9/10. Only High
Jitter was repeated with window 30; all other scenarios used window 5.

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

## 6.7 Limitations of the method

**Loss alone produces no late packets.** Packet loss discards packets; it
does not delay them, and CDDAP does not retransmit `EXECUTE_AT`. A command
either arrives on time or never arrives. That is why the five Bursty Loss
runs are N/A, and why a separate late-packet run (delay + loss, variable lead
300-500 ms) was needed to exercise the late-drop path.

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
skew = 0, so they show that synchronization adds no error, but not that the
offset corrects a wrong clock. Evidence for that comes from
`test_client_sync.py` (skews +37, -25 and +60 ms recovered to within 2 ms)
and from one end-to-end Baseline run with skews 0 / +37 / -25 / +60 ms
(`experiment_runs_skew/baseline/run_01_20261209_040015`, 50 commands,
`--skew-ms 0 37 -25 60`). In that run the calculated offsets were
+0.065 / -36.979 / +25.011 / -59.988 ms, i.e. offset errors of
0.065 / 0.021 / 0.011 / 0.012 ms. All 200 executions were confirmed, with a
max divergence of 1.62 ms and a max true target error of 1.60 ms: PASS.
A skew of up to 60 ms is fully corrected by the offset.

**No retransmission of control messages.** `ACTION_CONFIRM` is sent once.
In Bursty Loss, 40-60 % of the "missing" confirmations belong to commands
that were in fact executed. Registration (`INIT`) is also sent once, with a
3 s timeout, so a lost INIT or INIT_ACK stops that client.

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
