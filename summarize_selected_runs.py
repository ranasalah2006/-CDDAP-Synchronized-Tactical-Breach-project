"""CDDAP - rebuild experiment summaries from the SELECTED runs only.

Reads selected_runs.csv (scenario, run_label, run_dir), validates every run
from its raw CSVs (server_commands.csv + client_N/client_N_{execution,sync}.csv)
and writes:

  experiment_runs/selected_runs_summary.csv   one row per selected run
  experiment_runs/scenario_summary.csv        min / median / max over runs

Nothing is modified or deleted; the old runs_summary.csv files are left as-is.

Manifest column "role": stats (the 5 runs per scenario used for
min/median/max), pcap_evidence (extra runs with capture.pcap), late_demo
(late-packet demonstration). scenario_summary.csv uses role=stats only.

Usage (from the repository root):
    python summarize_selected_runs.py [--manifest selected_runs.csv]
"""

import argparse
import csv
import statistics
from pathlib import Path

CLIENTS = (1, 2, 3, 4)
EXPECTED_COMMANDS = 50

# CSE361 Project 3 acceptance criteria (ms). None = not a numeric criterion.
CRITERIA = {
    "baseline": (5.0, "all clients execute within +/-5 ms of each other"),
    "symmetric_delay": (15.0, "execution within +/-15 ms"),
    "high_jitter": (25.0, "execution within +/-25 ms"),
    "bursty_loss": (None, "late packets identified and dropped"),
    "late_packets": (None, "late packets identified and dropped"),
}


def read_rows(path):
    if not path.exists():
        return []
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def pct(values, q):
    values = sorted(values)
    if not values:
        return None
    k = (len(values) - 1) * q
    lo, hi = int(k), min(int(k) + 1, len(values) - 1)
    return values[lo] + (values[hi] - values[lo]) * (k - lo)


def rnd(value, digits=3):
    return "" if value is None else round(value, digits)


def analyze_run(root, scenario, label, run_dir, role="stats"):
    run_path = root / run_dir
    server = read_rows(run_path / "server_commands.csv")
    if not server:
        raise SystemExit(f"Missing/empty server_commands.csv in {run_path}")

    execution, sync = {}, {}
    for cid in CLIENTS:
        folder = run_path / f"client_{cid}"
        execution[cid] = {
            int(r["command_id"]): r
            for r in read_rows(folder / f"client_{cid}_execution.csv")
        }
        sync[cid] = read_rows(folder / f"client_{cid}_sync.csv")

    seqs = sorted({int(r["seq_num"]) for r in server})
    keys = {(r["seq_num"], r["client_id"]) for r in server}
    confirmed = [r for r in server if r["status"] == "confirmed"]
    missing = [r for r in server if r["status"] != "confirmed"]

    # Why is each server-side confirmation missing? (checked on the client side)
    causes = {"execute_at_lost": 0, "confirm_lost": 0, "late_dropped": 0, "other_rejection": 0}
    for row in missing:
        client_row = execution[int(row["client_id"])].get(int(row["seq_num"]))
        if client_row is None:
            causes["execute_at_lost"] += 1
        elif client_row["executed"] == "1":
            causes["confirm_lost"] += 1
        elif client_row["deadline_miss"] == "1":
            causes["late_dropped"] += 1
        else:
            causes["other_rejection"] += 1

    by_seq = {}
    for row in confirmed:
        by_seq.setdefault(row["seq_num"], []).append(int(row["actual_time_us"]))
    divergence = [
        (max(times) - min(times)) / 1000.0
        for times in by_seq.values() if len(times) == len(CLIENTS)
    ]
    abs_err = [abs(float(r["target_time_error_ms"])) for r in confirmed]

    client_rows = [r for cid in CLIENTS for r in execution[cid].values()]
    deadline_misses = sum(r["deadline_miss"] == "1" for r in client_rows)
    late_received = sum(
        int(r["received_at_us"]) >= int(r["target_time_us"]) for r in client_rows
    )

    rtt = [float(r["rtt_ms"]) for cid in CLIENTS for r in sync[cid]]
    offsets = [float(r["offset_ms"]) for cid in CLIENTS for r in sync[cid]]

    # Variable lead time (lead_times.csv) -> lead range and late split by lead.
    leads = {int(r["seq_num"]): int(r["lead_ms"])
             for r in read_rows(run_path / "lead_times.csv")}
    late_leads = [leads[int(r["command_id"])] for r in client_rows
                  if r["deadline_miss"] == "1" and int(r["command_id"]) in leads]
    ontime_leads = [leads[int(r["command_id"])] for r in client_rows
                    if r["executed"] == "1" and int(r["command_id"]) in leads]

    limit, text = CRITERIA[scenario]
    notes = []
    if len(seqs) < EXPECTED_COMMANDS:
        notes.append(f"only {len(seqs)}/{EXPECTED_COMMANDS} commands")
    if limit is not None:
        # Baseline: "within +/-5 ms of each other" -> execution divergence.
        # Delay / jitter: "execution within +/-X ms" of the target time ->
        # every client's |target-time error| (same rule as CDDAP/analyze.py).
        checked = divergence if scenario == "baseline" else abs_err
        worst = max(checked) if checked else None
        verdict = "PASS" if worst is not None and worst <= limit else "FAIL"
    else:
        if late_received == 0:
            verdict = "NOT_EXERCISED"
            notes.append("no late EXECUTE_AT arrived, late-drop path not exercised")
        else:
            executed_late = sum(
                r["executed"] == "1"
                and int(r["received_at_us"]) >= int(r["target_time_us"])
                for r in client_rows
            )
            verdict = ("PASS" if deadline_misses == late_received
                       and executed_late == 0 else "FAIL")

    return {
        "scenario": scenario,
        "run": label,
        "role": role,
        "run_dir": run_dir,
        "has_pcap": int((run_path / "capture.pcap").exists()),
        "commands_sent": len(seqs),
        "server_rows": len(server),
        "duplicate_rows": len(server) - len(keys),
        "confirmed_rows": len(confirmed),
        "missing_rows": len(missing),
        "complete_commands": len(divergence),
        "incomplete_commands": len(seqs) - len(divergence),
        "command_completion_pct": rnd(100.0 * len(divergence) / len(seqs), 1),
        "missing_execute_at_lost": causes["execute_at_lost"],
        "missing_confirm_lost": causes["confirm_lost"],
        "missing_late_dropped": causes["late_dropped"],
        "missing_other": causes["other_rejection"],
        "client_executed": sum(r["executed"] == "1" for r in client_rows),
        "deadline_miss_count": deadline_misses,
        "divergence_min_ms": rnd(min(divergence) if divergence else None),
        "divergence_median_ms": rnd(statistics.median(divergence) if divergence else None),
        "divergence_p95_ms": rnd(pct(divergence, 0.95)),
        "divergence_max_ms": rnd(max(divergence) if divergence else None),
        "abs_target_error_median_ms": rnd(statistics.median(abs_err) if abs_err else None),
        "abs_target_error_max_ms": rnd(max(abs_err) if abs_err else None),
        "rtt_median_ms": rnd(statistics.median(rtt) if rtt else None),
        "rtt_stdev_ms": rnd(statistics.pstdev(rtt) if rtt else None),
        "clock_offset_median_ms": rnd(statistics.median(offsets) if offsets else None),
        "late_received": late_received,
        "lead_ms_min": min(leads.values()) if leads else "",
        "lead_ms_max": max(leads.values()) if leads else "",
        "late_lead_ms_max": max(late_leads) if late_leads else "",
        "ontime_lead_ms_min": min(ontime_leads) if ontime_leads else "",
        "criterion": text,
        "verdict": verdict,
        "notes": "; ".join(notes),
    }


SCENARIO_METRICS = [
    "commands_sent", "command_completion_pct", "missing_rows",
    "divergence_median_ms", "divergence_max_ms", "abs_target_error_max_ms",
    "rtt_median_ms", "rtt_stdev_ms", "clock_offset_median_ms", "deadline_miss_count",
]


def scenario_rows(runs):
    out = []
    for scenario in CRITERIA:
        group = [r for r in runs
                 if r["scenario"] == scenario and r["role"] == "stats"]
        if not group:
            continue
        row = {"scenario": scenario, "runs": len(group)}
        for metric in SCENARIO_METRICS:
            values = [float(r[metric]) for r in group if r[metric] != ""]
            row[f"{metric}_min"] = rnd(min(values)) if values else ""
            row[f"{metric}_median"] = rnd(statistics.median(values)) if values else ""
            row[f"{metric}_max"] = rnd(max(values)) if values else ""
        verdicts = {r["verdict"] for r in group}
        row["runs_pass"] = sum(r["verdict"] == "PASS" for r in group)
        row["verdict"] = ("FAIL" if "FAIL" in verdicts else
                          "NOT_EXERCISED" if verdicts == {"NOT_EXERCISED"} else "PASS")
        out.append(row)
    return out


def write(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(f"wrote {path} ({len(rows)} rows)")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--manifest", default="selected_runs.csv")
    parser.add_argument("--root", default=".")
    parser.add_argument("--out-dir", default="experiment_runs")
    args = parser.parse_args()

    root = Path(args.root).resolve()
    manifest = read_rows(Path(args.manifest))
    runs = [
        analyze_run(root, m["scenario"], m["run_label"],
                    m["run_dir"].replace("\\", "/"), m.get("role") or "stats")
        for m in manifest
    ]
    out = root / args.out_dir
    write(out / "selected_runs_summary.csv", runs)
    write(out / "scenario_summary.csv", scenario_rows(runs))


if __name__ == "__main__":
    main()
