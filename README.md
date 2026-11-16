# CDDAP — Coordinated Deadline-Driven Action Protocol

CSE361 Computer Networks — Project 3 (Synchronized Tactical Breach)

## Project Files (`CDDAP/`)

| File | Description |
| --- | --- |
| `protocol.py` | Shared 16-byte binary header (`!QIBBH`), pack/unpack functions |
| `server.py` | UDP server: client registration (INIT) and DATA exchange |
| `client.py` | UDP client: `python client.py <client_id>` (client_id = 1 to 4) |
| `test_protocol.py` | Unit tests for the packet format |
| `test_server.py` | Server test: registers 4 clients and checks INIT_ACK / DATA_ACK |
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

**What each run does (test plan):**

| Step | Test | Pass condition |
| --- | --- | --- |
| 1 | `python -m unittest test_protocol` | all 21 unit tests pass |
| 2 | Fresh server + `client.py 1..4` in parallel | every client prints `Client completed successfully!` |
| 3 | Fresh server + `python test_server.py` | `ALL SERVER TESTS PASSED!` |
| 4 | Event check on each server log (steps 2 and 3) | exactly **16 events**: 4 × INIT, 4 × INIT_ACK, 4 × DATA, 4 × DATA_ACK, and no WARNING lines |

The baseline prints `BASELINE: PASS` only if all four steps pass. If any client fails,
or the server logs fewer, more, or different events than expected, it prints `BASELINE: FAIL`.
Steps 2 and 3 each use a new server so their client IDs (1–4) do not clash.

**Expected output:**

```
    4 clients: PASS | events: 16/16 (INIT=4, INIT_ACK=4, DATA=4, DATA_ACK=4) OK
    test_server.py: PASS | events: 16/16 (INIT=4, INIT_ACK=4, DATA=4, DATA_ACK=4) OK
BASELINE: PASS
```

The Wireshark capture therefore shows **32 packets**: 16 from the clients and 16 from `test_server.py`.

**Running the tests manually (optional):**

```
python -m unittest test_protocol -v
python server.py              # terminal 1
python test_server.py         # terminal 2
python client.py 1            # or run clients 1-4 (restart the server first)
```

**Each results folder contains:**

- `summary.csv` — one row per run (each test status, event counts, duration, final result)
- `env.txt` — OS, Python version, seed and settings used
- `run1/unit_tests.txt` — unit test results
- `run1/client1_output.txt` … `client4_output.txt` — client outputs
- `run1/clients_server.log`, `run1/clients_packets.csv` — server events for the 4-client test
- `run1/server_test_output.txt`, `run1/server_test_server.log`, `run1/server_test_packets.csv` — server test
- `run1/capture.pcap` — Wireshark capture

## Demo Video

[Watch the Phase 1 Demo Video](https://drive.google.com/file/d/11bZqfq7sQS8JZVUex3vzFRM_FjaakCVn/view?usp=sharing)