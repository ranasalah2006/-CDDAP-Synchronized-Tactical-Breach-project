# CDDAP — Coordinated Deadline-Driven Action Protocol

CSE361 Computer Networks — Project 3 (Synchronized Tactical Breach)

## Project Files (`CDDAP/`)

| File | Description |
| --- | --- |
| `protocol.py` | Shared 16-byte binary header (`!QIBBH`), pack/unpack functions |
| `server.py` | UDP server: client registration (INIT) and DATA exchange |
| `client.py` | UDP client: `python client.py <client_id>` |
| `test_protocol.py` | Unit tests for the packet format |
| `test_server.py` | 4-client server test |
| `run_baseline.py` | Automated Baseline (LAN) test script |
| `parse_server_log.py` | Converts `server.log` into `packets.csv` |
| `mini_rfc.md` | Mini-RFC draft (sections 1–3) |

## Running the Baseline Test (Phase 1)

**Requirements:** Python 3, Wireshark with Npcap (loopback support enabled).

**Steps:**

1. Open a terminal in the `CDDAP` folder.
2. In Wireshark, start capturing on **Adapter for loopback traffic capture**
   and apply the display filter `udp.port == 5005`.
3. Run:

   ```
   python run_baseline.py 1 42
   ```

   Arguments: number of runs, seed.
4. Stop the capture and export the displayed packets as pcap to
   `results/baseline_<timestamp>_seed42/run1/capture.pcap`.

**Expected output:** all 4 clients PASS, 16 packets logged, `BASELINE: PASS`.

**Each results folder contains:**

- `summary.csv` — one row per run (test status, duration, packets logged)
- `env.txt` — OS, Python version, seed and settings used
- `run1/server.log` and `run1/packets.csv` — every sent/received packet
- `run1/client1_output.txt` … `client4_output.txt` — client outputs
- `run1/unit_tests.txt` — unit test results
- `run1/capture.pcap` — Wireshark capture

## Demo Video

Link: <!-- TODO: paste the video link here (access: anyone with the link can view) -->
