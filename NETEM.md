# CDDAP Network Impairment Commands (Phase 2)

All experiments use 4 clients + 1 server on one machine, UDP port 5005,
50 `EXECUTE_AT` commands per run, lead time 500 ms (allowed range 300-1000 ms),
command interval 0.75 s, 5 runs per scenario.

## Linux (tc netem) - reference testbed

Replace `lo` with your interface if the clients are on other hosts.
On loopback, netem delays packets in both directions, so `delay 50ms`
gives about 100 ms RTT.

| Scenario | Apply | Remove |
| --- | --- | --- |
| Baseline (LAN) | none | - |
| Symmetric Delay | `sudo tc qdisc add dev lo root netem delay 50ms` | `sudo tc qdisc del dev lo root` |
| High Jitter | `sudo tc qdisc add dev lo root netem delay 40ms 20ms` | `sudo tc qdisc del dev lo root` |
| Bursty Loss | `sudo tc qdisc add dev lo root netem loss gemodel 0.53% 10%` | `sudo tc qdisc del dev lo root` |
| Late Packets (extra) | `sudo tc qdisc add dev lo root netem delay 300ms 80ms loss 5%` | `sudo tc qdisc del dev lo root` |

Check the active profile: `tc qdisc show dev lo`

Bursty loss note: netem has no `burst` keyword. `loss gemodel 0.53% 10%` is a
Gilbert model: a burst starts with probability 0.53 % per packet and ends with
probability 10 %, so bursts last 10 packets on average and the average loss is
0.53 / (0.53 + 10) = 5 %. This matches `burst_loss.py` on Windows (10 packets
out of every 200). Do not use `loss 5% 10%`: netem's correlation lowers the
real rate. Measured over 40,000 packets, it dropped only 1.2 %, without bursts.
The first Linux set (`experiment_runs_linux/bursty_loss`) used that setting and
lost about 1.2 % (200 packets in 5 runs, see `netem.txt`), so it is light loss,
not the 5 % scenario. The 5 % set is in `experiment_runs_linux_burst5/`.

The same commands as a script (one profile at a time):

```
sudo ./netem.sh apply symmetric_delay   # or high_jitter, bursty_loss, late_packets
./netem.sh status
sudo ./netem.sh remove
```

Automated experiment (applies netem, runs 5 x 50 commands, captures a pcap for
2 runs, always removes netem, also on Ctrl+C):

```
sudo apt install iproute2 tcpdump python3-pandas python3-matplotlib
sudo ./run_experiment.sh baseline
sudo ./run_experiment.sh symmetric_delay
sudo ./run_experiment.sh high_jitter
sudo ./run_experiment.sh bursty_loss
sudo ./run_experiment.sh late_packets
```

Quick check: `sudo REPS=1 COMMANDS=10 ./run_experiment.sh high_jitter`.
Results go to `experiment_runs_linux/`, separate from the submitted Windows
runs. Each run folder has a `netem.txt` with the exact command and the qdisc
counters. Analyse with `python3 CDDAP/analyze.py experiment_runs_linux`.

Notes:
- The clients synchronize for 8 s before the first command (`SYNC_WARMUP=8`),
  so the 30-sample offset window (one sample per 200 ms) is full.
- `bursty_loss` and `late_packets` start netem after the 4 clients registered,
  because INIT and DATA are not retransmitted.
- On loopback tcpdump sees packets after netem, so dropped packets are not in
  the pcap. The drop count is in `netem.txt`.
- WSL2 needs kernel 6.6 or newer for netem (`uname -r`); update with
  `wsl --update` in PowerShell.

## Windows (what was actually used for the submitted runs)

Runs were made on Windows with `run_experiments.py`. Clumsy filter for all
Clumsy profiles: `udp.DstPort == 5005 or udp.SrcPort == 5005`.

| Scenario | Tool and exact settings | Runs (folder) | Measured RTT median (sd) |
| --- | --- | --- | --- |
| Baseline | none | `experiment_runs/baseline` (5) + `experiment_runs_v2/baseline` (2 with pcap) | 0.45 ms (1.0) |
| Symmetric Delay | Clumsy Lag 50 ms, Inbound + Outbound | `experiment_runs_v2/symmetric_delay` (5, 2 with pcap) | 150 ms (12.9) |
| High Jitter | Clumsy (build with Jitter field) Lag 40 ms + Jitter 80 ms, Inbound + Outbound | `experiment_runs_v2/high_jitter` (5, 2 with pcap) | 202 ms (30.7) |
| Bursty Loss | `burst_loss.py` (Administrator), drops 10 consecutive packets out of every 200 = 5 % average | `experiment_runs/bursty_loss*` (5) + `experiment_runs_v2/bursty_loss` (2 with pcap) | 1.1 ms (1.1) |
| Late packets | Clumsy Lag 300 + Jitter 80, Inbound + Outbound; Drop 5 % ticked after registration (`--pause-before-commands`); `--lead-ms 300 --lead-ms-max 500 --seed 42` | `experiment_runs_late/bursty_loss` (1, with pcap) | 755 ms (30.1) |

Commands used:

```
python run_experiments.py --profile baseline --repetitions 1 --commands 50 --lead-ms 500 --output-dir experiment_runs_v2
python run_experiments.py --profile symmetric_delay --repetitions 1 --commands 50 --lead-ms 500 --impairment-ready --output-dir experiment_runs_v2
python run_experiments.py --profile high_jitter --repetitions 1 --commands 50 --lead-ms 500 --impairment-ready --output-dir experiment_runs_v2
python burst_loss.py      # Administrator PowerShell, Clumsy stopped
python run_experiments.py --profile bursty_loss --repetitions 1 --commands 50 --lead-ms 500 --impairment-ready --output-dir experiment_runs_v2
python run_experiments.py --profile bursty_loss --repetitions 1 --commands 50 --lead-ms 300 --lead-ms-max 500 --seed 42 --impairment-ready --pause-before-commands --output-dir experiment_runs_late
```

Capture (2 runs per scenario):

```
& "E:\Programs\WireShark\dumpcap.exe" -i "\Device\NPF_Loopback" -f "udp port 5005" -F pcap -w pcaps\<scenario>_runN.pcap
```

Remove the impairment with Clumsy Stop, or Ctrl+C in `burst_loss.py`.

Notes:
- Clumsy on loopback does not map 1:1 to netem. Lag 50 gives ~150 ms RTT
  (netem `delay 50ms` on `lo` gives ~100 ms). Clumsy Jitter 20 made no
  visible difference, so 80 was used. Always report the measured RTT.
- The clock offset median in Symmetric Delay is about -4 ms, although the true
  offset is 0 (same machine). That means Clumsy delayed the two directions
  slightly differently (~8 ms asymmetry). The NTP formula assumes symmetric
  paths.
