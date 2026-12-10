"""Tests for analyze.py (Member 4).

Builds small results folders with the SAME columns that client_sync.py and
client_executor.py write, then checks the metrics and PASS/FAIL decisions.

Run:  python -m unittest test_analyze -v
"""

import csv
import io
import random
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

import analyze

SYNC_COLUMNS = [
    "local_time_us", "client_id", "seq_num", "t1_us", "t2_us", "t3_us", "t4_us",
    "rtt_ms", "offset_ms", "rolling_offset_ms", "rtt_variance_ms2", "skew_ms",
]
EXEC_COLUMNS = [
    "client_id", "command_id", "received_at_us", "target_time_us", "actual_time_us",
    "executed", "deadline_miss", "rejection_reason",
]
SERVER_COLUMNS = [
    "seq_num", "client_id", "execute_at_us", "actual_time_us",
    "target_time_error_ms", "execution_divergence_ms", "status",
]
T0 = 1_800_000_000_000_000   # some time in microseconds


def make_server_csv(folder, errors_ms, commands=50, missing=(), name="server_commands.csv"):
    """Server CSV as described by Member 3: 4 rows per command (one per client),
    status confirmed / missing, divergence filled when all 4 confirmed."""
    rows = []
    for command in range(1, commands + 1):
        target = T0 + command * 1_000_000
        confirmed = [cid for cid in range(1, 5) if (cid, command) not in missing]
        actuals = {cid: target + int(errors_ms[cid - 1] * 1000) for cid in confirmed}
        divergence = ""
        if len(confirmed) == 4:
            divergence = (max(actuals.values()) - min(actuals.values())) / 1000
        for cid in range(1, 5):
            ok = cid in confirmed
            rows.append({
                "seq_num": command, "client_id": cid, "execute_at_us": target,
                "actual_time_us": actuals.get(cid, ""),
                "target_time_error_ms": errors_ms[cid - 1] if ok else "",
                "execution_divergence_ms": divergence,
                "status": "confirmed" if ok else "missing",
            })
    write(folder / name, SERVER_COLUMNS, rows)


def write(path, columns, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)


def make_run(folder, errors_ms, skews=(0, 37, -25, 60), rtt_ms=1.0, commands=50,
             late=(), late_but_executed=(), missing=(), extra_columns=None):
    """errors_ms[client] = execution error (ms) of that client for every command.
    late: command ids that arrive after the deadline (dropped correctly).
    late_but_executed: late command ids that are wrongly executed.
    missing: (client, command) pairs with no row at all (lost packet)."""
    rng = random.Random(7)
    for i, cid in enumerate(range(1, 5)):
        skew = skews[i]
        sync_rows = []
        for k in range(10):
            rtt = rtt_ms + rng.uniform(-0.05, 0.05)
            sync_rows.append({
                "local_time_us": T0 + k * 200_000, "client_id": cid, "seq_num": 1000 + k,
                "t1_us": 0, "t2_us": 0, "t3_us": 0, "t4_us": 0,
                "rtt_ms": round(rtt, 3), "offset_ms": -skew, "rolling_offset_ms": -skew,
                "rtt_variance_ms2": 0.0004, "skew_ms": skew,
            })
        write(folder / f"client_{cid}_sync.csv", SYNC_COLUMNS, sync_rows)

        exec_rows = []
        for command in range(1, commands + 1):
            if (cid, command) in missing:
                continue
            target = T0 + command * 1_000_000
            received = target - 500_000
            row = {"client_id": cid, "command_id": command, "received_at_us": received,
                   "target_time_us": target}
            if command in late or command in late_but_executed:
                row["received_at_us"] = target + 3_000
            if command in late:
                row.update(actual_time_us="", executed=0, deadline_miss=1,
                           rejection_reason="late_command")
            else:
                actual = target + int(errors_ms[i] * 1000)
                row.update(actual_time_us=actual, executed=1, deadline_miss=0,
                           rejection_reason="")
                if extra_columns:
                    row.update(extra_columns(cid, skew, actual))
            exec_rows.append(row)
        columns = EXEC_COLUMNS + (["local_time_us"] if extra_columns else [])
        write(folder / f"client_{cid}_execution.csv", columns, exec_rows)


class AnalyzeTests(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "results"

    def tearDown(self):
        self.tmp.cleanup()

    def run_analyze(self, *extra):
        out = Path(self.tmp.name) / "analysis"
        with redirect_stdout(io.StringIO()):
            code = analyze.main([str(self.root), "--out", str(out), *extra])
        with open(out / "runs.csv", newline="", encoding="utf-8") as f:
            runs = {row["run"]: row for row in csv.DictReader(f)}
        return code, runs, out

    # ----- scenario detection -------------------------------------------

    def test_scenario_detection_from_folder_names(self):
        cases = {
            "results/baseline/run1": "baseline",
            "results/delay_50ms/run2": "symmetric_delay",
            "results/symmetric_delay/run1": "symmetric_delay",
            "results/high_jitter/run3": "high_jitter",
            "results/jitter_40_20/run1": "high_jitter",
            "results/bursty_loss/run1": "bursty_loss",
            "results/asymmetric_delay/run1": "asymmetric",
            "results/something/run1": "unknown",
        }
        for path, expected in cases.items():
            with self.subTest(path=path):
                self.assertEqual(analyze.detect_scenario(Path(path)), expected)

    # ----- baseline -----------------------------------------------------

    def test_baseline_pass(self):
        make_run(self.root / "baseline" / "run1", errors_ms=[0.5, 1.0, -1.0, 2.0])
        code, runs, out = self.run_analyze()
        row = runs["baseline/run1"]
        self.assertEqual(row["verdict"], "PASS")
        self.assertAlmostEqual(float(row["divergence_max_ms"]), 3.0, places=3)
        self.assertEqual(row["commands"], "50")
        self.assertEqual(code, 0)
        for name in ("commands.csv", "clients.csv", "runs.csv", "scenarios.csv"):
            self.assertTrue((out / name).exists(), name)

    def test_baseline_fail_when_divergence_over_5ms(self):
        make_run(self.root / "baseline" / "run1", errors_ms=[0, 0, 0, 8])
        code, runs, _ = self.run_analyze()
        self.assertEqual(runs["baseline/run1"]["verdict"], "FAIL")
        self.assertIn("max divergence 8.00", runs["baseline/run1"]["reason"])
        self.assertEqual(code, 1)

    def test_baseline_fail_when_a_command_is_not_executed_by_all(self):
        make_run(self.root / "baseline" / "run1", errors_ms=[0, 0, 0, 0],
                 missing={(3, 17)})
        _, runs, _ = self.run_analyze()
        self.assertEqual(runs["baseline/run1"]["verdict"], "FAIL")
        self.assertIn("not executed by all clients", runs["baseline/run1"]["reason"])

    def test_fail_when_a_client_has_no_data(self):
        folder = self.root / "baseline" / "run1"
        make_run(folder, errors_ms=[0, 0, 0, 0])
        (folder / "client_4_sync.csv").unlink()
        (folder / "client_4_execution.csv").unlink()
        _, runs, _ = self.run_analyze()
        self.assertEqual(runs["baseline/run1"]["verdict"], "FAIL")
        self.assertIn("only 3 of 4 clients", runs["baseline/run1"]["reason"])

    # ----- delay / jitter (target error) --------------------------------

    def test_symmetric_delay_uses_15ms_target_error(self):
        make_run(self.root / "symmetric_delay" / "run1", errors_ms=[10, -12, 5, 0])
        make_run(self.root / "symmetric_delay" / "run2", errors_ms=[0, 0, 0, 16])
        _, runs, _ = self.run_analyze()
        self.assertEqual(runs["symmetric_delay/run1"]["verdict"], "PASS")
        self.assertEqual(runs["symmetric_delay/run2"]["verdict"], "FAIL")

    def test_high_jitter_uses_25ms_target_error(self):
        make_run(self.root / "high_jitter" / "run1", errors_ms=[20, -24, 0, 10])
        make_run(self.root / "high_jitter" / "run2", errors_ms=[0, 0, -30, 0])
        _, runs, _ = self.run_analyze()
        self.assertEqual(runs["high_jitter/run1"]["verdict"], "PASS")
        self.assertEqual(runs["high_jitter/run2"]["verdict"], "FAIL")

    # ----- bursty loss --------------------------------------------------

    def test_bursty_loss_late_packets_dropped_is_pass(self):
        make_run(self.root / "bursty_loss" / "run1", errors_ms=[1, 2, 0, 1],
                 late={5, 6, 30}, missing={(2, 40), (4, 41)})
        _, runs, _ = self.run_analyze()
        row = runs["bursty_loss/run1"]
        self.assertEqual(row["verdict"], "PASS")
        self.assertEqual(row["deadline_miss_count"], str(3 * 4))
        self.assertEqual(row["late_dropped"], str(3 * 4))

    def test_bursty_loss_late_packet_executed_is_fail(self):
        make_run(self.root / "bursty_loss" / "run1", errors_ms=[0, 0, 0, 0],
                 late_but_executed={9})
        _, runs, _ = self.run_analyze()
        self.assertEqual(runs["bursty_loss/run1"]["verdict"], "FAIL")

    # ----- clock used for divergence ------------------------------------

    def test_local_time_column_is_corrected_by_skew(self):
        # Every client executes at exactly the same real moment; local clocks
        # differ only by the skew, so the true divergence must be ~0.
        def local(cid, skew, actual):
            return {"local_time_us": actual + int(skew * 1000)}
        make_run(self.root / "baseline" / "run1", errors_ms=[0, 0, 0, 0],
                 extra_columns=local)
        _, runs, _ = self.run_analyze()
        row = runs["baseline/run1"]
        self.assertEqual(row["verdict"], "PASS")
        self.assertAlmostEqual(float(row["divergence_max_ms"]), 0.0, places=3)
        self.assertEqual(row["notes"], "")

    def test_fallback_to_estimated_time_is_noted(self):
        make_run(self.root / "baseline" / "run1", errors_ms=[0, 0, 0, 0])
        _, runs, _ = self.run_analyze()
        self.assertIn("estimated server time", runs["baseline/run1"]["notes"])

    # ----- per-client metrics and scenario summary ----------------------

    def test_client_metrics_offset_error_and_scenarios(self):
        make_run(self.root / "baseline" / "run1", errors_ms=[0, 1, 0, 1])
        make_run(self.root / "baseline" / "run2", errors_ms=[0, 9, 0, 0])
        _, _, out = self.run_analyze()
        with open(out / "clients.csv", newline="", encoding="utf-8") as f:
            clients = list(csv.DictReader(f))
        self.assertEqual(len(clients), 8)
        c2 = next(c for c in clients if c["run"] == "baseline/run1" and c["client_id"] == "2")
        self.assertEqual(float(c2["calculated_clock_offset_ms"]), -37.0)
        self.assertEqual(float(c2["offset_error_ms"]), 0.0)
        with open(out / "scenarios.csv", newline="", encoding="utf-8") as f:
            scenario = next(csv.DictReader(f))
        self.assertEqual(scenario["runs"], "2")
        self.assertEqual(scenario["runs_passed"], "1")
        self.assertEqual(scenario["verdict"], "FAIL")

    # ----- server CSV (server_commands.py) -----------------------------

    def test_server_csv_is_found_by_its_columns_and_summarised(self):
        folder = self.root / "baseline" / "run1"
        make_run(folder, errors_ms=[0, 1, 0, 2])
        make_server_csv(folder, errors_ms=[0, 1, 0, 2], name="anything.csv")
        _, runs, _ = self.run_analyze()
        row = runs["baseline/run1"]
        self.assertEqual(row["server_csv"], "yes")
        self.assertEqual(row["server_commands"], "50")
        self.assertEqual(row["server_missing_confirmations"], "0")
        self.assertAlmostEqual(float(row["server_divergence_max_ms"]), 2.0, places=3)
        self.assertEqual(row["verdict"], "PASS")

    def test_server_missing_confirmations_fail_baseline(self):
        folder = self.root / "baseline" / "run1"
        make_run(folder, errors_ms=[0, 0, 0, 0])
        make_server_csv(folder, errors_ms=[0, 0, 0, 0], missing={(2, 10)})
        _, runs, _ = self.run_analyze()
        self.assertEqual(runs["baseline/run1"]["verdict"], "FAIL")
        self.assertIn("missing 1 ACTION_CONFIRM", runs["baseline/run1"]["reason"])

    def test_server_missing_confirmations_allowed_under_loss(self):
        folder = self.root / "bursty_loss" / "run1"
        make_run(folder, errors_ms=[0, 0, 0, 0], late={5})
        make_server_csv(folder, errors_ms=[0, 0, 0, 0],
                        missing={(c, 5) for c in range(1, 5)} | {(3, 20)})
        _, runs, _ = self.run_analyze()
        row = runs["bursty_loss/run1"]
        self.assertEqual(row["verdict"], "PASS")
        self.assertEqual(row["server_missing_confirmations"], "5")

    def test_worse_server_divergence_decides_verdict(self):
        folder = self.root / "baseline" / "run1"
        make_run(folder, errors_ms=[0, 0, 0, 1])            # clients say 1 ms
        make_server_csv(folder, errors_ms=[0, 0, 0, 7])     # server saw 7 ms
        _, runs, _ = self.run_analyze()
        self.assertEqual(runs["baseline/run1"]["verdict"], "FAIL")
        self.assertIn("7.00", runs["baseline/run1"]["reason"])

    def test_run_without_server_csv_still_works(self):
        make_run(self.root / "baseline" / "run1", errors_ms=[0, 0, 0, 0])
        _, runs, _ = self.run_analyze()
        self.assertEqual(runs["baseline/run1"]["server_csv"], "no")

    def test_graphs_are_created(self):
        try:
            import matplotlib  # noqa: F401
        except ImportError:
            self.skipTest("matplotlib not installed")
        make_run(self.root / "baseline" / "run1", errors_ms=[0, 1, 0, 2])
        make_run(self.root / "high_jitter" / "run1", errors_ms=[5, -10, 15, 0], rtt_ms=80)
        _, _, out = self.run_analyze()
        for name in ("divergence_vs_jitter.png", "divergence_by_scenario.png",
                     "deadline_misses.png", "sync_baseline_run1.png"):
            self.assertTrue((out / name).exists(), name)


if __name__ == "__main__":
    unittest.main(verbosity=2)
