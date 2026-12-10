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
| Bursty Loss | `sudo tc qdisc add dev lo root netem loss 5% 10%` | `sudo tc qdisc del dev lo root` |

Check the active profile: `tc qdisc show dev lo`

Bursty loss note: netem has no `burst` keyword. `loss 5% 10%` is 5% random
loss with 10% correlation (losses cluster). A stricter Gilbert-Elliott
alternative is `loss gemodel 1% 10% 70% 0.1%`.

Automated (applies, runs 5 x 50 commands, captures pcap for 2 runs, removes):

```
sudo ./run_experiments.sh baseline
sudo ./run_experiments.sh symmetric_delay
sudo ./run_experiments.sh high_jitter
sudo ./run_experiments.sh bursty_loss
```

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
