"""CDDAP Phase 2 - Measurement analysis (Member 4).

Reads the CSV files that every client writes during an experiment run:

    client_<id>_sync.csv        (client_sync.py)    offset, RTT, RTT variance
    client_<id>_execution.csv   (client_executor.py) target / actual execution time
    <any name>.csv from the server (server_commands.py), recognised by its columns:
        seq_num, client_id, execute_at_us, actual_time_us,
        target_time_error_ms, execution_divergence_ms, status (confirmed / missing)

and computes the project metrics, decides PASS/FAIL for each test scenario and
draws the graphs for the report.

Usage
-----
    python analyze.py <results_folder> [<results_folder> ...] [--out analysis]
    python analyze.py results/high_jitter/run1 --scenario high_jitter

Every folder below <results_folder> that contains client_*_execution.csv or
client_*_sync.csv is treated as ONE run. The scenario of a run is read from its
path (a folder named baseline, symmetric_delay / delay_50ms, high_jitter /
jitter, bursty_loss / loss, asymmetric) or given with --scenario.

Outputs (in --out, default "analysis")
--------------------------------------
    commands.csv    one row per run x command  (execution_divergence_ms, ...)
    clients.csv     one row per run x client   (calculated_clock_offset, rtt_variance, deadline_miss_count, ...)
    runs.csv        one row per run            (summary statistics + PASS/FAIL)
    scenarios.csv   one row per scenario       (min / median / max over runs + PASS count)
    divergence_vs_jitter.png, divergence_by_scenario.png, deadline_misses.png,
    sync_<run>.png  (RTT and clock offset over time, per client)

Execution time used for divergence
----------------------------------
If the execution CSV has a `local_time_us` column (the client's own clock at
execution), the true execution time is local_time_us - skew, because every
process runs on the same machine and the skew is known. Otherwise the analysis
falls back to `actual_time_us` (the client's ESTIMATE of server time), which
hides clock-offset errors and is reported as such.
"""

import argparse
import csv
import re
import statistics
import sys
from pathlib import Path

# ----- acceptance criteria (CSE361 project description, Project 3) --------
# divergence  = latest - earliest execution of one command across clients
# target error = |execution time - target time| of one client
ACCEPTANCE = {
    "baseline":        {"metric": "divergence",   "limit_ms": 5.0,
                        "text": "all clients execute within 5 ms of each other"},
    "symmetric_delay": {"metric": "target_error", "limit_ms": 15.0,
                        "text": "execution within +/-15 ms of target"},
    "high_jitter":     {"metric": "target_error", "limit_ms": 25.0,
                        "text": "execution within +/-25 ms of target"},
    "bursty_loss":     {"metric": "late_dropped", "limit_ms": None,
                        "text": "late packets identified and dropped"},
    "asymmetric":      {"metric": None, "limit_ms": None,
                        "text": "investigation only (offset bias)"},
}
SCENARIO_ORDER = ["baseline", "symmetric_delay", "high_jitter", "bursty_loss", "asymmetric"]
SCENARIO_PATTERNS = [
    ("asymmetric", r"asym"),
    ("high_jitter", r"jitter"),
    ("bursty_loss", r"loss|burst"),
    ("symmetric_delay", r"symmetric|delay"),
    ("baseline", r"baseline|lan"),
]
NUM_CLIENTS = 4

# ----- chart styling (validated categorical palette, light surface) -------
SERIES = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
TEXT, TEXT_2, GRID, SURFACE = "#191919", "#666666", "#e6e6e6", "#ffffff"


# ======================================================================
# Loading
# ======================================================================

def read_csv(path):
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def to_float(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def client_id_from_name(path):
    match = re.search(r"client_?(\d+)", path.name)
    return int(match.group(1)) if match else None


def detect_scenario(path):
    text = str(path).lower().replace("\\", "/")
    for name, pattern in SCENARIO_PATTERNS:
        if re.search(pattern, text):
            return name
    return "unknown"


def find_runs(roots):
    """Every folder that holds client CSVs is one run."""
    run_dirs = set()
    for root in roots:
        root = Path(root)
        if not root.exists():
            sys.exit(f"Folder not found: {root}")
        for csv_path in root.rglob("*.csv"):
            if csv_path.name.endswith(("_execution.csv", "_sync.csv")) \
                    and csv_path.name.startswith("client_"):
                parent = csv_path.parent
                # run_experiments.py layout: <run>/client_N/client_N_*.csv
                if re.fullmatch(r"client_?\d+", parent.name):
                    parent = parent.parent
                run_dirs.add(parent)
            elif is_server_csv(csv_path):
                run_dirs.add(csv_path.parent)
    return sorted(run_dirs)


SERVER_COLUMNS = {"seq_num", "client_id", "execute_at_us", "status"}


def is_server_csv(path):
    """The server CSV is recognised by its header, whatever its file name."""
    try:
        with open(path, newline="", encoding="utf-8") as f:
            header = next(csv.reader(f), [])
    except (OSError, UnicodeDecodeError):
        return False
    return SERVER_COLUMNS.issubset({h.strip() for h in header})


def load_server(run_dir):
    for path in sorted(run_dir.glob("*.csv")):
        if is_server_csv(path):
            return read_csv(path)
    return None


def load_run(run_dir):
    sync, execution = {}, {}
    for pattern in ("client_*_sync.csv", "client_*/client_*_sync.csv"):
        for path in sorted(run_dir.glob(pattern)):
            sync[client_id_from_name(path)] = read_csv(path)
    for pattern in ("client_*_execution.csv", "client_*/client_*_execution.csv"):
        for path in sorted(run_dir.glob(pattern)):
            execution[client_id_from_name(path)] = read_csv(path)
    return sync, execution


# ======================================================================
# Statistics helpers
# ======================================================================

def summary(values):
    values = [v for v in values if v is not None]
    if not values:
        return {"min": None, "median": None, "max": None, "p95": None, "n": 0}
    ordered = sorted(values)
    p95 = ordered[min(len(ordered) - 1, int(round(0.95 * (len(ordered) - 1))))]
    return {"min": ordered[0], "median": statistics.median(ordered),
            "max": ordered[-1], "p95": p95, "n": len(ordered)}


def r(value, digits=3):
    return "" if value is None else round(value, digits)


# ======================================================================
# Per-run analysis
# ======================================================================

def analyze_client_sync(rows):
    rtts = [to_float(x["rtt_ms"]) for x in rows]
    offsets = [to_float(x["rolling_offset_ms"]) for x in rows]
    variances = [to_float(x["rtt_variance_ms2"]) for x in rows]
    skew = to_float(rows[0]["skew_ms"]) if rows else 0.0
    final_offset = offsets[-1] if offsets else None
    return {
        "skew_ms": skew or 0.0,
        "sync_samples": len(rows),
        "final_rolling_offset_ms": final_offset,
        # offset should be -skew; the remainder is the synchronization error
        "offset_error_ms": None if final_offset is None else final_offset + (skew or 0.0),
        "offset": summary(offsets),
        "rtt": summary(rtts),
        "rtt_variance": summary(variances),
    }


def analyze_run(run_dir, scenario):
    sync_rows, exec_rows = load_run(run_dir)
    clients = sorted(set(sync_rows) | set(exec_rows))
    notes = []

    client_stats = {}
    for cid in clients:
        stats = analyze_client_sync(sync_rows.get(cid, []))
        rows = exec_rows.get(cid, [])
        reasons = {}
        for row in rows:
            if row.get("executed") != "1":
                reason = row.get("rejection_reason") or "unknown"
                reasons[reason] = reasons.get(reason, 0) + 1
        stats.update({
            "executed": sum(row.get("executed") == "1" for row in rows),
            "deadline_miss_count": sum(row.get("deadline_miss") == "1" for row in rows),
            "rejections": reasons,
        })
        client_stats[cid] = stats

    # Which clock to measure execution with (see module docstring).
    has_local = any("local_time_us" in rows[0] for rows in exec_rows.values() if rows)
    if not has_local:
        notes.append("divergence measured with actual_time_us (estimated server time)")

    def execution_time_us(row, cid):
        if has_local and row.get("local_time_us"):
            skew_us = client_stats[cid]["skew_ms"] * 1000
            return to_float(row["local_time_us"]) - skew_us
        return to_float(row.get("actual_time_us"))

    # Gather every command any client heard about.
    commands = {}
    late_ok, late_total, consistency_errors = 0, 0, 0
    for cid, rows in exec_rows.items():
        for row in rows:
            command_id = row["command_id"]
            entry = commands.setdefault(command_id, {"target": to_float(row["target_time_us"]),
                                                     "exec": {}, "seen_by": set()})
            entry["seen_by"].add(cid)
            received = to_float(row.get("received_at_us"))
            target = to_float(row.get("target_time_us"))
            executed = row.get("executed") == "1"
            missed = row.get("deadline_miss") == "1"
            is_late = received is not None and target is not None and received >= target
            if is_late:
                late_total += 1
                if missed and not executed:
                    late_ok += 1
                else:
                    consistency_errors += 1     # late but executed, or not flagged
            elif executed and missed:
                consistency_errors += 1         # on time but flagged as a miss
            if executed:
                entry["exec"][cid] = execution_time_us(row, cid)

    command_rows = []
    for command_id, entry in sorted(commands.items(), key=lambda kv: to_float(kv[0]) or 0):
        times = [t for t in entry["exec"].values() if t is not None]
        divergence = (max(times) - min(times)) / 1000 if len(times) >= 2 else None
        errors = [abs(t - entry["target"]) / 1000 for t in times] if entry["target"] else []
        command_rows.append({
            "command_id": command_id,
            "clients_executed": len(times),
            "clients_missing": NUM_CLIENTS - len(times),
            "execution_divergence_ms": divergence,
            "max_target_error_ms": max(errors) if errors else None,
        })

    divergence = summary([c["execution_divergence_ms"] for c in command_rows])
    target_error = summary([c["max_target_error_ms"] for c in command_rows])
    # measured network jitter = standard deviation of RTT (sqrt of variance)
    jitter = summary([
        (s["rtt_variance"]["median"] or 0) ** 0.5
        for s in client_stats.values() if s["rtt_variance"]["n"]
    ])
    incomplete = sum(c["clients_executed"] < NUM_CLIENTS for c in command_rows)
    server = analyze_server(load_server(run_dir))

    result = {
        "run": run_dir,
        "scenario": scenario,
        "clients": len(clients),
        "commands": len(command_rows),
        "incomplete_commands": incomplete,
        "divergence": divergence,
        "target_error": target_error,
        "measured_jitter_ms": jitter["median"],
        "deadline_miss_count": sum(s["deadline_miss_count"] for s in client_stats.values()),
        "late_packets": late_total,
        "late_dropped": late_ok,
        "consistency_errors": consistency_errors,
        "server": server,
        "true_time": has_local,
        "client_stats": client_stats,
        "command_rows": command_rows,
        "notes": notes,
    }
    result["verdict"], result["reason"] = evaluate(result)
    return result


def analyze_server(rows):
    """Server view: confirmations received and divergence per command."""
    if rows is None:
        return None
    commands = {}
    for row in rows:
        entry = commands.setdefault(row["seq_num"], {"confirmed": 0, "missing": 0,
                                                     "divergence": None, "errors": []})
        status = (row.get("status") or "").strip().lower()
        if status == "confirmed":
            entry["confirmed"] += 1
        else:
            entry["missing"] += 1
        divergence = to_float(row.get("execution_divergence_ms"))
        if divergence is not None:
            entry["divergence"] = divergence
        error = to_float(row.get("target_time_error_ms"))
        if error is not None:
            entry["errors"].append(abs(error))
    return {
        "commands": len(commands),
        "missing_confirmations": sum(c["missing"] for c in commands.values()),
        "fully_confirmed": sum(c["missing"] == 0 and c["confirmed"] >= NUM_CLIENTS
                               for c in commands.values()),
        "divergence": summary([c["divergence"] for c in commands.values()]),
        "target_error": summary([max(c["errors"]) for c in commands.values() if c["errors"]]),
    }


def evaluate(run):
    """PASS / FAIL / N/A for one run, with the reason."""
    rule = ACCEPTANCE.get(run["scenario"])
    if rule is None or rule["metric"] is None:
        return "N/A", (rule["text"] if rule else "unknown scenario: no acceptance rule")
    if run["clients"] < NUM_CLIENTS:
        return "FAIL", f"only {run['clients']} of {NUM_CLIENTS} clients produced data"
    if run["commands"] == 0:
        return "FAIL", "no commands found"
    if run["consistency_errors"]:
        return "FAIL", f"{run['consistency_errors']} late/on-time commands handled wrongly"

    if rule["metric"] == "late_dropped":
        if run["late_packets"] == 0:
            return "N/A", "no late packets occurred in this run (late-drop path not exercised)"
        return "PASS", f"{run['late_dropped']}/{run['late_packets']} late packets dropped and logged"

    # Without loss, every command must be executed by every client.
    if run["incomplete_commands"]:
        return "FAIL", f"{run['incomplete_commands']} commands not executed by all clients"
    server = run.get("server")
    if server and server["missing_confirmations"]:
        return "FAIL", f"server is missing {server['missing_confirmations']} ACTION_CONFIRMs"

    worst = run[rule["metric"]]["max"]
    # The server only knows the time each client CLAIMS (its estimate of server
    # time), so it is used only when the clients' true time (local_time_us) is
    # not available. Both values are still written to runs.csv.
    if server and not run.get("true_time") and server[rule["metric"]]["max"] is not None:
        worst = max(v for v in (worst, server[rule["metric"]]["max"]) if v is not None)
    limit = rule["limit_ms"]
    label = "max divergence" if rule["metric"] == "divergence" else "max target error"
    if worst is None:
        return "FAIL", f"{label} could not be computed"
    verdict = "PASS" if worst <= limit else "FAIL"
    return verdict, f"{label} {worst:.2f} ms (limit {limit:g} ms)"


# ======================================================================
# Output files
# ======================================================================

def write_csv(path, rows, columns):
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)


def run_name(run, base):
    try:
        return str(run["run"].relative_to(base)).replace("\\", "/")
    except ValueError:
        return str(run["run"]).replace("\\", "/")


def write_outputs(runs, out_dir, base):
    command_rows, client_rows, run_rows = [], [], []
    for run in runs:
        name = run_name(run, base)
        for c in run["command_rows"]:
            command_rows.append({"run": name, "scenario": run["scenario"], **{
                k: r(v) if isinstance(v, float) else v for k, v in c.items()}})
        for cid, s in sorted(run["client_stats"].items()):
            client_rows.append({
                "run": name, "scenario": run["scenario"], "client_id": cid,
                "skew_ms": s["skew_ms"], "sync_samples": s["sync_samples"],
                "calculated_clock_offset_ms": r(s["final_rolling_offset_ms"]),
                "offset_error_ms": r(s["offset_error_ms"]),
                "offset_min_ms": r(s["offset"]["min"]), "offset_max_ms": r(s["offset"]["max"]),
                "rtt_median_ms": r(s["rtt"]["median"]), "rtt_max_ms": r(s["rtt"]["max"]),
                "rtt_variance_median_ms2": r(s["rtt_variance"]["median"], 6),
                "rtt_variance_max_ms2": r(s["rtt_variance"]["max"], 6),
                "executed": s["executed"], "deadline_miss_count": s["deadline_miss_count"],
                "rejections": "; ".join(f"{k}={v}" for k, v in sorted(s["rejections"].items())),
            })
        d, t = run["divergence"], run["target_error"]
        run_rows.append({
            "run": name, "scenario": run["scenario"], "clients": run["clients"],
            "commands": run["commands"], "incomplete_commands": run["incomplete_commands"],
            "divergence_min_ms": r(d["min"]), "divergence_median_ms": r(d["median"]),
            "divergence_p95_ms": r(d["p95"]), "divergence_max_ms": r(d["max"]),
            "target_error_median_ms": r(t["median"]), "target_error_max_ms": r(t["max"]),
            "measured_jitter_ms": r(run["measured_jitter_ms"]),
            "deadline_miss_count": run["deadline_miss_count"],
            "late_packets": run["late_packets"], "late_dropped": run["late_dropped"],
            **server_columns(run.get("server")),
            "verdict": run["verdict"], "reason": run["reason"],
            "notes": "; ".join(run["notes"]),
        })

    write_csv(out_dir / "commands.csv", command_rows,
              ["run", "scenario", "command_id", "clients_executed", "clients_missing",
               "execution_divergence_ms", "max_target_error_ms"])
    write_csv(out_dir / "clients.csv", client_rows, list(client_rows[0]) if client_rows else ["run"])
    write_csv(out_dir / "runs.csv", run_rows, list(run_rows[0]) if run_rows else ["run"])

    scenario_rows = []
    for scenario in ordered_scenarios(runs):
        group = [x for x in runs if x["scenario"] == scenario]
        medians = summary([x["divergence"]["median"] for x in group])
        maxes = summary([x["divergence"]["max"] for x in group])
        errors = summary([x["target_error"]["max"] for x in group])
        scenario_rows.append({
            "scenario": scenario, "runs": len(group),
            "runs_passed": sum(x["verdict"] == "PASS" for x in group),
            "verdict": scenario_verdict(group),
            "criterion": ACCEPTANCE.get(scenario, {}).get("text", ""),
            "divergence_median_min_ms": r(medians["min"]),
            "divergence_median_median_ms": r(medians["median"]),
            "divergence_median_max_ms": r(medians["max"]),
            "divergence_max_over_runs_ms": r(maxes["max"]),
            "target_error_max_over_runs_ms": r(errors["max"]),
            "measured_jitter_median_ms": r(summary([x["measured_jitter_ms"] for x in group])["median"]),
            "deadline_miss_total": sum(x["deadline_miss_count"] for x in group),
        })
    write_csv(out_dir / "scenarios.csv", scenario_rows,
              list(scenario_rows[0]) if scenario_rows else ["scenario"])
    return run_rows, scenario_rows


def server_columns(server):
    if not server:
        return {"server_csv": "no", "server_commands": "", "server_missing_confirmations": "",
                "server_divergence_median_ms": "", "server_divergence_max_ms": "",
                "server_target_error_max_ms": ""}
    return {
        "server_csv": "yes",
        "server_commands": server["commands"],
        "server_missing_confirmations": server["missing_confirmations"],
        "server_divergence_median_ms": r(server["divergence"]["median"]),
        "server_divergence_max_ms": r(server["divergence"]["max"]),
        "server_target_error_max_ms": r(server["target_error"]["max"]),
    }


def ordered_scenarios(runs):
    present = {x["scenario"] for x in runs}
    return [s for s in SCENARIO_ORDER if s in present] + sorted(present - set(SCENARIO_ORDER))


def scenario_verdict(group):
    verdicts = {x["verdict"] for x in group}
    if verdicts == {"N/A"}:
        return "N/A"
    return "FAIL" if "FAIL" in verdicts else "PASS"


# ======================================================================
# Graphs
# ======================================================================

def style_axes(ax, title, xlabel, ylabel):
    ax.set_facecolor(SURFACE)
    ax.set_title(title, color=TEXT, fontsize=12, loc="left", pad=10)
    ax.set_xlabel(xlabel, color=TEXT_2)
    ax.set_ylabel(ylabel, color=TEXT_2)
    ax.grid(True, color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(GRID)
    ax.tick_params(colors=TEXT_2)


def limit_line(ax, limit, label, horizontal=True):
    if limit is None:
        return
    if horizontal:
        ax.axhline(limit, color=TEXT_2, linewidth=1, linestyle="--")
        ax.annotate(label, xy=(1, limit), xycoords=("axes fraction", "data"),
                    xytext=(-4, 4), textcoords="offset points", ha="right",
                    color=TEXT_2, fontsize=8)


def make_graphs(runs, out_dir, base, subtitle=""):
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        print("[!] matplotlib not installed - graphs skipped (pip install matplotlib)")
        return []
    files = []
    scenarios = ordered_scenarios(runs)
    color_of = {s: SERIES[i % len(SERIES)] for i, s in enumerate(SCENARIO_ORDER)}

    # 1) Execution divergence vs measured network jitter (one dot per run)
    fig, ax = plt.subplots(figsize=(8, 4.8), facecolor=SURFACE)
    for scenario in scenarios:
        group = [x for x in runs if x["scenario"] == scenario
                 and x["divergence"]["median"] is not None]
        if not group:
            continue
        xs = [x["measured_jitter_ms"] or 0 for x in group]
        ys = [x["divergence"]["median"] for x in group]
        tops = [x["divergence"]["max"] - x["divergence"]["median"] for x in group]
        color = color_of.get(scenario, TEXT_2)
        ax.errorbar(xs, ys, yerr=[[0] * len(ys), tops], fmt="none",
                    ecolor=color, elinewidth=1.5, capsize=3)
        ax.scatter(xs, ys, s=64, color=color, edgecolors=SURFACE, linewidths=2,
                   label=scenario.replace("_", " "), zorder=3)
    style_axes(ax, "Execution divergence vs. network jitter" + subtitle,
               "Measured RTT jitter (std. dev., ms)",
               "Execution divergence (ms) - dot: median, bar: max")
    ax.set_ylim(bottom=0)
    ax.set_xlim(left=0)
    ax.legend(frameon=False, labelcolor=TEXT, fontsize=9)
    fig.tight_layout()
    files.append(save(fig, out_dir / "divergence_vs_jitter.png", plt))

    # 2) Divergence distribution per scenario (all commands of all runs)
    data = [[c["execution_divergence_ms"] for x in runs if x["scenario"] == s
             for c in x["command_rows"] if c["execution_divergence_ms"] is not None]
            for s in scenarios]
    if any(data):
        fig, ax = plt.subplots(figsize=(8, 4.8), facecolor=SURFACE)
        positions = [i for i, d in enumerate(data) if d]
        ax.boxplot([data[i] for i in positions], positions=positions, widths=0.45,
                   patch_artist=True, showfliers=True,
                   boxprops={"facecolor": "#cce3fd", "edgecolor": SERIES[0], "linewidth": 1.5},
                   medianprops={"color": SERIES[0], "linewidth": 2},
                   whiskerprops={"color": SERIES[0]}, capprops={"color": SERIES[0]},
                   flierprops={"marker": "o", "markersize": 4,
                               "markerfacecolor": SERIES[0], "markeredgecolor": SURFACE})
        ax.set_xticks(range(len(scenarios)))
        ax.set_xticklabels([s.replace("_", "\n") for s in scenarios])
        style_axes(ax, "Execution divergence per command, by scenario" + subtitle,
                   "", "Latest - earliest execution (ms)")
        limit_line(ax, ACCEPTANCE["baseline"]["limit_ms"], "baseline limit 5 ms")
        ax.set_ylim(bottom=0)
        fig.tight_layout()
        files.append(save(fig, out_dir / "divergence_by_scenario.png", plt))

    # 3) Deadline misses per scenario
    fig, ax = plt.subplots(figsize=(8, 4.2), facecolor=SURFACE)
    totals = [sum(x["deadline_miss_count"] for x in runs if x["scenario"] == s) for s in scenarios]
    bars = ax.bar(range(len(scenarios)), totals, width=0.5, color=SERIES[0])
    for bar, total in zip(bars, totals):
        ax.annotate(str(total), xy=(bar.get_x() + bar.get_width() / 2, bar.get_height()),
                    xytext=(0, 3), textcoords="offset points", ha="center",
                    color=TEXT, fontsize=9)
    ax.set_xticks(range(len(scenarios)))
    ax.set_xticklabels([s.replace("_", "\n") for s in scenarios])
    style_axes(ax, "Deadline misses (late EXECUTE_AT dropped), all runs" + subtitle,
               "", "Commands dropped")
    ax.yaxis.get_major_locator().set_params(integer=True)
    fig.tight_layout()
    files.append(save(fig, out_dir / "deadline_misses.png", plt))

    # 4) RTT and rolling clock offset over time, per client, for each run
    for run in runs:
        sync_rows, _ = load_run(run["run"])
        if not sync_rows:
            continue
        fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(8, 6.4), sharex=True, facecolor=SURFACE)
        for i, cid in enumerate(sorted(sync_rows)):
            rows = sync_rows[cid]
            if not rows:
                continue
            t0 = to_float(rows[0]["local_time_us"])
            xs = [(to_float(x["local_time_us"]) - t0) / 1e6 for x in rows]
            color = SERIES[i % len(SERIES)]
            skew = to_float(rows[0]["skew_ms"]) or 0
            ax1.plot(xs, [to_float(x["rtt_ms"]) for x in rows], color=color,
                     linewidth=2, label=f"client {cid}")
            ax2.plot(xs, [to_float(x["rolling_offset_ms"]) for x in rows], color=color,
                     linewidth=2, label=f"client {cid} (skew {skew:+g} ms)")
            ax2.axhline(-skew, color=color, linewidth=1, linestyle=":")
        name = run_name(run, base)
        style_axes(ax1, f"RTT per sync exchange - {name}{subtitle}", "", "RTT (ms)")
        style_axes(ax2, "Rolling clock offset (dotted: expected = -skew)", "Time since first sync (s)",
                   "Offset (ms)")
        ax1.set_ylim(bottom=0)
        ax1.legend(frameon=False, labelcolor=TEXT, fontsize=8, ncol=4)
        ax2.legend(frameon=False, labelcolor=TEXT, fontsize=8, ncol=2)
        fig.tight_layout()
        safe = re.sub(r"[^A-Za-z0-9]+", "_", name).strip("_") or "run"
        files.append(save(fig, out_dir / f"sync_{safe}.png", plt))
    return files


def save(fig, path, plt):
    fig.savefig(path, dpi=150, facecolor=SURFACE)
    plt.close(fig)
    return path


# ======================================================================
# Main
# ======================================================================

def main(argv=None):
    parser = argparse.ArgumentParser(description="Analyze CDDAP experiment results.")
    parser.add_argument("folders", nargs="+", help="results folder(s) to scan")
    parser.add_argument("--out", default="analysis", help="output folder (default: analysis)")
    parser.add_argument("--scenario", choices=list(ACCEPTANCE),
                        help="force the scenario for every run found")
    parser.add_argument("--no-graphs", action="store_true")
    parser.add_argument("--subtitle", default="", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)

    run_dirs = find_runs(args.folders)
    if not run_dirs:
        sys.exit("No client_*_execution.csv or client_*_sync.csv files found.")
    base = Path(args.folders[0]) if len(args.folders) == 1 else Path(".")
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    runs = [analyze_run(d, args.scenario or detect_scenario(d)) for d in run_dirs]
    run_rows, scenario_rows = write_outputs(runs, out_dir, base)
    graphs = [] if args.no_graphs else make_graphs(runs, out_dir, base, args.subtitle)

    print(f"Analyzed {len(runs)} run(s)\n")
    for row in run_rows:
        print(f"  [{row['verdict']:>4}] {row['scenario']:<16} {row['run']}")
        print(f"         divergence median/max: {row['divergence_median_ms']} / "
              f"{row['divergence_max_ms']} ms | target error max: {row['target_error_max_ms']} ms | "
              f"deadline misses: {row['deadline_miss_count']}")
        if row["server_csv"] == "yes":
            print(f"         server: {row['server_commands']} commands, divergence max "
                  f"{row['server_divergence_max_ms']} ms, missing confirmations "
                  f"{row['server_missing_confirmations']}")
        print(f"         {row['reason']}" + (f"  ({row['notes']})" if row["notes"] else ""))
    print("\nScenarios:")
    for row in scenario_rows:
        print(f"  [{row['verdict']:>4}] {row['scenario']:<16} "
              f"{row['runs_passed']}/{row['runs']} runs passed - {row['criterion']}")
    print(f"\nOutputs written to: {out_dir}")
    for path in graphs:
        print(f"  {path.name}")
    return 0 if all(row["verdict"] != "FAIL" for row in scenario_rows) else 1


if __name__ == "__main__":
    sys.exit(main())