"""CDDAP - Phase 1: Baseline (LAN) scenario, no network impairment.

Cross-platform (Windows / Linux / macOS), needs only Python 3.
Each run: start server.py -> (optional) capture with Wireshark's dumpcap ->
run test_protocol.py unit tests and 4 real clients (client.py 1..4) in parallel
-> stop server -> save logs, CSV and pcap under results/.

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
        (HERE / "server.log").unlink(missing_ok=True)

        capture = start_capture(dumpcap, iface, run_dir / "capture.pcap",
                                run_dir / "dumpcap.txt")

        server_out = open(run_dir / "server_stdout.txt", "w", encoding="utf-8")
        server = subprocess.Popen([PY, "server.py"], cwd=HERE, env=env,
                                  stdout=server_out, stderr=subprocess.STDOUT)
        time.sleep(1)
        if server.poll() is not None:
            print(f"[!] Server failed to start (port {PORT} busy?) - see server_stdout.txt")
            server_out.close()
            stop(capture)
            all_ok = False
            continue

        unit = run_to_file([PY, "-m", "unittest", "test_protocol"],
                           run_dir / "unit_tests.txt")

        # Start the 4 real clients in parallel (client.py <client_id>)
        t0 = time.perf_counter()
        procs = []
        for cid in range(1, NUM_CLIENTS + 1):
            out = open(run_dir / f"client{cid}_output.txt", "w", encoding="utf-8")
            procs.append((cid, out, subprocess.Popen(
                [PY, "client.py", str(cid)], cwd=HERE, env=env,
                stdout=out, stderr=subprocess.STDOUT)))
        clients = "PASS"
        for cid, out, proc in procs:
            try:
                proc.wait(timeout=30)
            except subprocess.TimeoutExpired:
                proc.kill()
            out.close()
            text = (run_dir / f"client{cid}_output.txt").read_text(encoding="utf-8")
            ok = "Client completed successfully!" in text
            print(f"    client {cid}: {'PASS' if ok else 'FAIL'}")
            if not ok:
                clients = "FAIL"
        duration_ms = round((time.perf_counter() - t0) * 1000)

        time.sleep(0.5)
        stop(server)
        server_out.close()
        stop(capture)

        packets = 0
        log = HERE / "server.log"
        if log.exists():
            shutil.move(str(log), run_dir / "server.log")
            rows = parse_server_log.parse(run_dir / "server.log")
            packets = len(rows)
            with open(run_dir / "packets.csv", "w", newline="", encoding="utf-8") as f:
                writer = csv.DictWriter(f, fieldnames=parse_server_log.COLUMNS)
                writer.writeheader()
                writer.writerows(rows)

        pcap = "yes" if (run_dir / "capture.pcap").exists() else "no"
        if unit != "PASS" or clients != "PASS":
            all_ok = False
        summary_rows.append([run, seed, unit, clients, duration_ms, packets, pcap])
        print(f"    unit tests: {unit} | 4 clients: {clients} | "
              f"{duration_ms} ms | {packets} packets logged | pcap: {pcap}")

    with open(out_dir / "summary.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["run", "seed", "unit_tests", "clients",
                         "duration_ms", "packets_logged", "pcap"])
        writer.writerows(summary_rows)

    print(f"\nResults saved in: {out_dir}")
    print("BASELINE: PASS" if all_ok else "BASELINE: FAIL")
    sys.exit(0 if all_ok else 1)


if __name__ == "__main__":
    main()