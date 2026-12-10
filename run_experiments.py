
"""Automate CDDAP Phase 2 experiments on Windows/Linux.

This runner orchestrates the existing server.py and client.py without editing
team members' files. Network impairment is external: apply the requested
profile with a supported OS/network tool before running.
"""

import argparse
import csv
import random
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path


ROOT = Path(__file__).resolve().parent
CDDAP_DIR = ROOT / "CDDAP"
SERVER_SCRIPT = CDDAP_DIR / "server.py"
CLIENT_SCRIPT = CDDAP_DIR / "client.py"
ANALYZER_SCRIPT = ROOT / "experiment.py"
SERVER_CSV = CDDAP_DIR / "server_commands.csv"
SERVER_LOG = CDDAP_DIR / "server.log"

CLIENT_COUNT = 4
DEFAULT_COMMANDS = 50
DEFAULT_REPETITIONS = 5
DEFAULT_LEAD_MS = 500
MIN_LEAD_MS = 300
MAX_LEAD_MS = 1000

ANALYZER_PROFILES = {
    "baseline": "baseline",
    "symmetric_delay": "symmetric_delay",
    "high_jitter": "jitter",
    "bursty_loss": "packet_loss",
}


class ExperimentError(RuntimeError):
    pass


def parse_args():
    parser = argparse.ArgumentParser(
        description="Run CDDAP coordinated-execution experiments."
    )

    parser.add_argument(
        "--profile",
        choices=tuple(ANALYZER_PROFILES),
        default="baseline"
    )

    parser.add_argument("--repetitions", type=int, default=5)
    parser.add_argument("--commands", type=int, default=50)
    parser.add_argument("--lead-ms", type=int, default=500)
    parser.add_argument(
        "--lead-ms-max",
        type=int,
        default=None,
        help=(
            "If set, every command gets a random lead time between "
            "--lead-ms and --lead-ms-max (uniform, reproducible with --seed)."
        )
    )
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument(
        "--skew-ms",
        type=float,
        nargs=4,
        default=None,
        metavar=("C1", "C2", "C3", "C4"),
        help=(
            "Artificial clock skew (ms) for clients 1-4, passed to "
            "client.py --skew-ms. Example: --skew-ms 0 37 -25 60"
        )
    )

    parser.add_argument(
        "--command-interval",
        type=float,
        default=0.75
    )

    parser.add_argument(
        "--impairment-ready",
        action="store_true",
        help="Confirm that network impairment is already active."
    )

    parser.add_argument(
        "--output-dir",
        default=str(ROOT / "experiment_runs")
    )

    parser.add_argument("--startup-timeout", type=float, default=30.0)
    parser.add_argument("--sync-warmup", type=float, default=3.0)
    parser.add_argument(
        "--pause-before-commands",
        action="store_true",
        help=(
            "Pause after all clients register and clock synchronization "
            "warmup finishes, before sending commands."
        )
    )

    return parser.parse_args()


def ensure_files():
    required = [
        SERVER_SCRIPT,
        CLIENT_SCRIPT,
        ANALYZER_SCRIPT
    ]

    missing = [
        str(path) for path in required
        if not path.is_file()
    ]

    if missing:
        raise ExperimentError(
            "Required files not found:\n" + "\n".join(missing)
        )


def terminate_process(process, graceful_input=None):
    if process is None or process.poll() is not None:
        return

    try:
        if graceful_input is not None and process.stdin:
            process.stdin.write(graceful_input + "\n")
            process.stdin.flush()
            process.wait(timeout=5)
            return
    except (BrokenPipeError, OSError, subprocess.TimeoutExpired):
        pass

    process.terminate()

    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=5)


def appended_server_log(start_offset):
    if not SERVER_LOG.exists():
        return ""

    with SERVER_LOG.open(
        "r",
        encoding="utf-8",
        errors="replace"
    ) as handle:
        handle.seek(start_offset)
        return handle.read()


def wait_for_clients(start_offset, server, timeout):
    deadline = time.monotonic() + timeout
    registered_ids = set()

    while time.monotonic() < deadline:

        if server.poll() is not None:
            raise ExperimentError(
                "Server exited before all clients registered."
            )

        log_text = appended_server_log(start_offset)

        for client_id in range(1, CLIENT_COUNT + 1):
            if f"Client registered | ID: {client_id} |" in log_text:
                registered_ids.add(client_id)

        if len(registered_ids) == CLIENT_COUNT:
            return

        time.sleep(0.25)

    raise ExperimentError(
        f"Only {len(registered_ids)}/4 clients registered. "
        "Check port 5005 and the logs."
    )


def count_csv_rows(path):
    if not path.exists() or path.stat().st_size == 0:
        return 0

    with path.open(
        "r",
        newline="",
        encoding="utf-8"
    ) as handle:
        return max(0, sum(1 for _ in csv.DictReader(handle)))


def count_confirmed_rows(path):
    if not path.exists() or path.stat().st_size == 0:
        return 0

    with path.open(
        "r",
        newline="",
        encoding="utf-8"
    ) as handle:
        return sum(
            1 for row in csv.DictReader(handle)
            if row.get("status") == "confirmed"
        )


def run_one(args, output_root, repetition):

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")

    run_dir = (
        output_root
        / args.profile
        / f"run_{repetition:02d}_{stamp}"
    )

    run_dir.mkdir(parents=True, exist_ok=True)

    if SERVER_CSV.exists():
        SERVER_CSV.unlink()

    log_offset = (
        SERVER_LOG.stat().st_size
        if SERVER_LOG.exists()
        else 0
    )

    server_console = (
        run_dir / "server_console.log"
    ).open("w", encoding="utf-8")

    server = None
    clients = []
    client_logs = []

    try:

        print(f"\n[Run {repetition}/{args.repetitions}] Starting server...")

        server = subprocess.Popen(
            [sys.executable, "-u", str(SERVER_SCRIPT)],
            cwd=CDDAP_DIR,
            stdin=subprocess.PIPE,
            stdout=server_console,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1
        )

        bind_deadline = time.monotonic() + 10

        while time.monotonic() < bind_deadline:

            if server.poll() is not None:
                raise ExperimentError(
                    "Server failed to start. Check server_console.log."
                )

            if "Listening on 0.0.0.0:5005" in appended_server_log(log_offset):
                break

            time.sleep(0.2)

        else:
            raise ExperimentError(
                "Timed out waiting for server on UDP port 5005."
            )

        print("Starting four clients...")

        client_duration = (
            args.startup_timeout
            + args.sync_warmup
            + args.commands * args.command_interval
            + 15.0
        )

        for client_id in range(1, CLIENT_COUNT + 1):

            client_log = (
                run_dir / f"client_{client_id}.log"
            ).open("w", encoding="utf-8")

            client_logs.append(client_log)

            client_output = run_dir / f"client_{client_id}"

            process = subprocess.Popen(
                [
                    sys.executable,
                    "-u",
                    str(CLIENT_SCRIPT),
                    str(client_id),
                    "--duration",
                    str(client_duration),
                    "--output-dir",
                    str(client_output)
                ] + (
                    ["--skew-ms", str(args.skew_ms[client_id - 1])]
                    if args.skew_ms
                    else []
                ),
                cwd=CDDAP_DIR,
                stdout=client_log,
                stderr=subprocess.STDOUT,
                text=True
            )

            clients.append(process)

        wait_for_clients(
            log_offset,
            server,
            args.startup_timeout
        )

        print("All four clients registered.")

        print(
            f"Waiting {args.sync_warmup}s for clock synchronization..."
        )

        time.sleep(args.sync_warmup)

        if server.poll() is not None:
            raise ExperimentError("Server stopped before broadcasting.")

        if args.pause_before_commands:
            print("\nAll four clients are registered and clock sync warmup is complete.")
            print("Enable the required network impairment in Clumsy now.")
            try:
                input("When Clumsy is running, press ENTER to send commands...")
            except EOFError as error:
                raise ExperimentError(
                    "Could not read confirmation from the terminal. "
                    "Run this script from an interactive PowerShell window."
                ) from error

            if server.poll() is not None:
                raise ExperimentError("Server stopped while waiting for confirmation.")

        if not server.stdin:
            raise ExperimentError("Server input is unavailable.")

        print(
            f"Sending {args.commands} commands "
            f"with {args.lead_ms}ms lead time..."
        )

        rng = random.Random(args.seed + repetition)
        lead_log = (run_dir / "lead_times.csv").open(
            "w", newline="", encoding="utf-8"
        )
        lead_writer = csv.writer(lead_log)
        lead_writer.writerow(["seq_num", "lead_ms"])

        for command_index in range(args.commands):

            if server.poll() is not None:
                lead_log.close()
                raise ExperimentError(
                    "Server stopped while sending commands."
                )

            lead_ms = (
                rng.randint(args.lead_ms, args.lead_ms_max)
                if args.lead_ms_max
                else args.lead_ms
            )
            lead_writer.writerow([command_index + 1, lead_ms])

            server.stdin.write(f"send {lead_ms}\n")
            server.stdin.flush()

            if command_index + 1 < args.commands:
                time.sleep(args.command_interval)

        lead_log.close()

        expected_rows = args.commands * CLIENT_COUNT

        wait_deadline = time.monotonic() + 15

        while time.monotonic() < wait_deadline:

            rows = count_csv_rows(SERVER_CSV)

            if rows >= expected_rows:
                break

            if server.poll() is not None:
                break

            time.sleep(0.25)

        # Allow pending commands to be finalized.
        time.sleep(3.5)

        for process in clients:
            try:
                process.wait(timeout=20)
            except subprocess.TimeoutExpired:
                terminate_process(process)

        raw_csv = run_dir / "server_commands.csv"

        if SERVER_CSV.exists():
            shutil.copy2(SERVER_CSV, raw_csv)
        else:
            raise ExperimentError(
                "Server did not produce server_commands.csv."
            )

        row_count = count_csv_rows(raw_csv)
        confirmed_count = count_confirmed_rows(raw_csv)

        if row_count == 0:
            raise ExperimentError(
                "Server results CSV is empty."
            )

        analyzer_dir = run_dir / "analysis"

        analyzer = subprocess.run(
            [
                sys.executable,
                str(ANALYZER_SCRIPT),
                "--input",
                str(raw_csv),
                "--profile",
                ANALYZER_PROFILES[args.profile],
                "--output-dir",
                str(analyzer_dir)
            ],
            cwd=ROOT,
            capture_output=True,
            text=True
        )

        (run_dir / "analyzer.log").write_text(
            analyzer.stdout + "\n" + analyzer.stderr,
            encoding="utf-8"
        )

        if analyzer.returncode != 0:
            raise ExperimentError(
                f"Analyzer failed. Check {run_dir / 'analyzer.log'}"
            )

        result = {
            "profile": args.profile,
            "run": repetition,
            "commands_requested": args.commands,
            "server_csv_rows": row_count,
            "confirmed_rows": confirmed_count,
            "missing_rows": row_count - confirmed_count,
            "expected_csv_rows": expected_rows,
            "run_directory": str(run_dir),
            # A run is complete only when every client confirmed every
            # command. Rows with status "missing" do not count.
            "status": (
                "complete"
                if confirmed_count == expected_rows
                else "partial"
            )
        }

        print(
            f"Run finished: {confirmed_count}/{expected_rows} "
            f"confirmed ({row_count} result rows)."
        )

        return result

    finally:

        for process in clients:
            terminate_process(process)

        terminate_process(
            server,
            graceful_input="quit"
        )

        for handle in client_logs:
            handle.close()

        server_console.close()


def main():

    args = parse_args()

    if args.repetitions < 1 or args.commands < 1:
        print("ERROR: repetitions and commands must be positive.")
        return 2

    if not MIN_LEAD_MS <= args.lead_ms <= MAX_LEAD_MS:
        print("ERROR: lead time must be between 300 and 1000 ms.")
        return 2

    if args.lead_ms_max is not None and not (
        args.lead_ms <= args.lead_ms_max <= MAX_LEAD_MS
    ):
        print("ERROR: --lead-ms-max must be between --lead-ms and 1000.")
        return 2

    if args.command_interval < 0:
        print("ERROR: command interval cannot be negative.")
        return 2

    if args.profile != "baseline" and not args.impairment_ready:
        print(
            "ERROR: Configure network impairment first. "
            "Then use --impairment-ready."
        )
        return 2

    try:

        ensure_files()

        output_root = Path(args.output_dir).resolve()
        output_root.mkdir(parents=True, exist_ok=True)

        results = []

        for repetition in range(1, args.repetitions + 1):

            results.append(
                run_one(args, output_root, repetition)
            )

        summary_path = (
            output_root
            / args.profile
            / "runs_summary.csv"
        )

        summary_path.parent.mkdir(
            parents=True,
            exist_ok=True
        )

        # Append instead of overwrite, so runs made in separate
        # invocations are not lost from the summary.
        write_header = (
            not summary_path.exists()
            or summary_path.stat().st_size == 0
        )

        with summary_path.open(
            "a",
            newline="",
            encoding="utf-8"
        ) as handle:

            writer = csv.DictWriter(
                handle,
                fieldnames=list(results[0].keys())
            )

            if write_header:
                writer.writeheader()

            writer.writerows(results)

        print("\nAll requested runs finished.")
        print(f"Run summary: {summary_path}")

        return (
            0
            if all(item["status"] == "complete" for item in results)
            else 1
        )

    except (
        ExperimentError,
        OSError,
        subprocess.SubprocessError
    ) as error:

        print(f"\nERROR: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
