"""CDDAP - Phase 1: Baseline (LAN) scenario, no network impairment.

Cross-platform (Windows / Linux / macOS), needs only Python 3.
Each run: start server.py -> (optional) capture with Wireshark's dumpcap ->
run test_protocol.py unit tests -> fresh server + 4 real clients (client.py 1..4)
-> fresh server + test_server.py -> check each server logged exactly 16 events
(4 x INIT, INIT_ACK, DATA, DATA_ACK) -> stop server -> save logs, CSV and pcap under results/.

Usage:   python run_baseline.py [runs] [seed]
Example: python run_baseline.py 1 42
"""

import csv
import os
import platform
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

import parse_server_log

PORT = 5005  # must match PORT in server.py
NUM_CLIENTS = 4
# Each client: INIT rx, INIT_ACK tx, DATA rx, DATA_ACK tx -> 4 events per client
EXPECTED_PER_TYPE = {"INIT": NUM_CLIENTS, "INIT_ACK": NUM_CLIENTS,
                     "DATA": NUM_CLIENTS, "DATA_ACK": NUM_CLIENTS}
EXPECTED_EVENTS = sum(EXPECTED_PER_TYPE.values())  # 16
HERE = Path(__file__).resolve().parent
PY = sys.executable

WINDOWS_DUMPCAP = [
    r"C:\Program Files\Wireshark\dumpcap.exe",
    r"C:\Program Files (x86)\Wireshark\dumpcap.exe",
]


def find_dumpcap():
    found = shutil.which("dumpcap")
    if found:
        return found
    for path in WINDOWS_DUMPCAP:
        if os.path.exists(path):
            return path
    return None


def find_loopback_interface(dumpcap):
    """Return the dumpcap interface number of the loopback adapter, or None."""
    try:
        out = subprocess.run([dumpcap, "-D"], capture_output=True,
                             text=True, timeout=15).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    for line in out.splitlines():
        low = line.lower()
        if "loopback" in low or low.split(". ")[-1].startswith("lo"):
            return line.split(".")[0].strip()
    return None


def start_capture(dumpcap, iface, pcap_path, log_path):
    if not dumpcap or not iface:
        return None
    log = open(log_path, "w", encoding="utf-8")
    proc = subprocess.Popen(
        [dumpcap, "-i", iface, "-f", f"udp port {PORT}", "-P", "-w", str(pcap_path)],
        stdout=log, stderr=subprocess.STDOUT,
    )
    time.sleep(2)  # give dumpcap time to start
    if proc.poll() is not None:
        log.close()
        return None
    return proc


def stop(proc):
    if proc and proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


def run_to_file(args, out_path):
    with open(out_path, "w", encoding="utf-8") as out:
        result = subprocess.run(args, cwd=HERE, stdout=out,
                                stderr=subprocess.STDOUT, timeout=60)
    return "PASS" if result.returncode == 0 else "FAIL"


def main():
    runs = int(sys.argv[1]) if len(sys.argv) > 1 else 1
    seed = sys.argv[2] if len(sys.argv) > 2 else "42"
    env = dict(os.environ, PYTHONHASHSEED=seed, PYTHONIOENCODING="utf-8")

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    out_dir = HERE / "results" / f"baseline_{stamp}_seed{seed}"
    out_dir.mkdir(parents=True)

    dumpcap = find_dumpcap()
    iface = find_loopback_interface(dumpcap) if dumpcap else None
    if not dumpcap:
        print("[!] Wireshark (dumpcap) not found - pcap skipped. Capture manually in Wireshark.")
    elif not iface:
        print("[!] No loopback adapter found - reinstall Npcap with "
              "'Support loopback traffic' enabled. pcap skipped.")

    (out_dir / "env.txt").write_text(
        f"date: {datetime.now().isoformat(timespec='seconds')}\n"
        f"os: {platform.platform()}\n"
        f"python: {platform.python_version()}\n"
        f"seed: {seed}\nruns: {runs}\nport: {PORT}\n"
        f"capture: {'dumpcap iface ' + iface if iface else 'none'}\n"
        f"impairment: none (baseline)\n",
        encoding="utf-8",
    )

    summary_rows = []
    all_ok = True

    for run in range(1, runs + 1):
        print(f"=== Run {run}/{runs} ===")
        run_dir = out_dir / f"run{run}"
        run_dir.mkdir()

        capture = start_capture(dumpcap, iface, run_dir / "capture.pcap",
                                run_dir / "dumpcap.txt")

        # 1) Protocol unit tests (no server needed)
        unit = run_to_file([PY, "-m", "unittest", "test_protocol"],
                           run_dir / "unit_tests.txt")
        print(f"    unit tests: {unit}")

        # 2) Main baseline: fresh server + 4 real clients in parallel
        t0 = time.perf_counter()
        clients, ev_clients = server_session(
            run_dir, "clients", env, lambda: run_clients(run_dir, env))
        duration_ms = round((time.perf_counter() - t0) * 1000)
        print(f"    4 clients: {clients} | events: {ev_clients['detail']}")

        # 3) Server test (test_server.py) on its own fresh server, so its
        #    client IDs 1-4 do not clash with the clients registered above
        server_test, ev_server = server_session(
            run_dir, "server_test", env,
            lambda: run_to_file([PY, "test_server.py"],
                                run_dir / "server_test_output.txt"))
        print(f"    test_server.py: {server_test} | events: {ev_server['detail']}")

        stop(capture)

        events_ok = "PASS" if ev_clients["ok"] and ev_server["ok"] else "FAIL"
        pcap = "yes" if (run_dir / "capture.pcap").exists() else "no"
        run_ok = all(r == "PASS" for r in (unit, clients, server_test, events_ok))
        all_ok = all_ok and run_ok
        summary_rows.append([run, seed, unit, clients, server_test,
                             ev_clients["total"], ev_server["total"],
                             EXPECTED_EVENTS, events_ok, duration_ms, pcap,
                             "PASS" if run_ok else "FAIL"])
        print(f"    events check: {events_ok} | {duration_ms} ms | pcap: {pcap}")

    with open(out_dir / "summary.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["run", "seed", "unit_tests", "clients", "server_test",
                         "events_clients", "events_server_test", "events_expected",
                         "events_check", "duration_ms", "pcap", "result"])
        writer.writerows(summary_rows)

    print(f"\nResults saved in: {out_dir}")
    print("BASELINE: PASS" if all_ok else "BASELINE: FAIL")
    sys.exit(0 if all_ok else 1)


def run_clients(run_dir, env):
    """Start client.py 1..4 in parallel; PASS only if every client completes."""
    procs = []
    for cid in range(1, NUM_CLIENTS + 1):
        out = open(run_dir / f"client{cid}_output.txt", "w", encoding="utf-8")
        procs.append((cid, out, subprocess.Popen(
            [PY, "client.py", str(cid), "--phase1"], cwd=HERE, env=env,
            stdout=out, stderr=subprocess.STDOUT)))
    result = "PASS"
    for cid, out, proc in procs:
        try:
            proc.wait(timeout=30)
        except subprocess.TimeoutExpired:
            proc.kill()
        out.close()
        text = (run_dir / f"client{cid}_output.txt").read_text(encoding="utf-8")
        ok = proc.returncode == 0 and "Client completed successfully!" in text
        print(f"    client {cid}: {'PASS' if ok else 'FAIL'}")
        if not ok:
            result = "FAIL"
    return result


def server_session(run_dir, name, env, action):
    """Start a fresh server, run `action`, stop the server, check its events.

    Returns (action_result, events) where events = {ok, total, detail}.
    """
    log = HERE / "server.log"
    log.unlink(missing_ok=True)
    server_out = open(run_dir / f"{name}_server_stdout.txt", "w", encoding="utf-8")
    server = subprocess.Popen([PY, "server.py"], cwd=HERE, env=env,
                              stdout=server_out, stderr=subprocess.STDOUT)
    time.sleep(1)
    if server.poll() is not None:
        server_out.close()
        print(f"[!] Server failed to start (port {PORT} busy?)")
        return "FAIL", {"ok": False, "total": 0, "detail": "server did not start"}

    result = action()

    time.sleep(0.5)
    stop(server)
    server_out.close()

    if not log.exists():
        return result, {"ok": False, "total": 0, "detail": "no server.log"}
    saved_log = run_dir / f"{name}_server.log"
    shutil.move(str(log), saved_log)
    rows = parse_server_log.parse(saved_log)
    with open(run_dir / f"{name}_packets.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=parse_server_log.COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    return result, check_events(rows, saved_log)


def check_events(rows, log_path):
    """Baseline must log exactly 16 events: 4 x INIT, INIT_ACK, DATA, DATA_ACK,
    and the server must not have rejected anything (no WARNING lines)."""
    counts = {t: 0 for t in EXPECTED_PER_TYPE}
    for row in rows:
        counts[row["msg_type"]] = counts.get(row["msg_type"], 0) + 1
    warnings = sum(" | WARNING | " in line
                   for line in open(log_path, encoding="utf-8"))
    total = len(rows)
    ok = (total == EXPECTED_EVENTS and warnings == 0
          and all(counts.get(t, 0) == n for t, n in EXPECTED_PER_TYPE.items()))
    detail = f"{total}/{EXPECTED_EVENTS} (" + ", ".join(
        f"{t}={counts.get(t, 0)}" for t in EXPECTED_PER_TYPE) + ")"
    if warnings:
        detail += f", {warnings} warnings"
    return {"ok": ok, "total": total,
            "detail": detail + (" OK" if ok else " MISMATCH")}


if __name__ == "__main__":
    main()