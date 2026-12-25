"""Draws the four figures of the experiments section from the raw CSV files.

Run from the repository root:   python make_report_figures.py [output_folder]
Needs matplotlib. Default output folder: report_figures
"""
import csv
import statistics
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

SCENARIOS = [
    ("Baseline", "experiment_runs_linux/baseline"),
    ("Symmetric Delay", "experiment_runs_linux/symmetric_delay"),
    ("High Jitter", "experiment_runs_linux/high_jitter"),
    ("Bursty Loss", "experiment_runs_linux_burst5/bursty_loss"),
    ("Late Packets", "experiment_runs_linux/late_packets/bursty_loss"),
]
BLUE, ORANGE = "#257de0", "#f47230"
INK, INK_2, GRID = "#191919", "#666666", "#e6e6e6"
plt.rcParams.update({"font.size": 9, "axes.edgecolor": GRID, "axes.labelcolor": INK_2,
                     "xtick.color": INK_2, "ytick.color": INK, "text.color": INK,
                     "axes.spines.top": False, "axes.spines.right": False,
                     "axes.axisbelow": True, "axes.titlesize": 9.5,
                     "axes.titlelocation": "left"})


def read(path):
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def run_dirs(folder):
    runs = sorted(Path(folder).glob("run_*"))
    if not runs:
        sys.exit(f"No runs in {folder}. Run this from the repository root.")
    return runs


def executions(run):
    return [row for c in range(1, 5)
            for row in read(run / f"client_{c}" / f"client_{c}_execution.csv")]


def sync(run, client):
    return read(run / f"client_{client}" / f"client_{client}_sync.csv")


def timing(run):
    """(divergence per command, max abs. target error per command), true time, ms."""
    errors = {}
    for row in executions(run):
        if row["executed"] == "1":
            error = (float(row["local_time_us"]) - float(row["target_time_us"])) / 1000
            errors.setdefault(row["command_id"], []).append(error)
    divergence = [max(v) - min(v) for v in errors.values() if len(v) > 1]
    return divergence, [max(map(abs, v)) for v in errors.values()]


def jitter(run):
    """Median over clients of the RTT standard deviation in the 30-sample window."""
    return statistics.median(
        statistics.median(float(r["rtt_variance_ms2"]) for r in sync(run, c)) ** 0.5
        for c in range(1, 5))


def save(fig, out, name):
    fig.tight_layout()
    fig.savefig(out / name, dpi=200)
    plt.close(fig)
    print("wrote", out / name)


def figure_timing(out):
    fig, axes = plt.subplots(1, 2, figsize=(6.5, 3.0), sharey=True)
    labels = []
    for i, (name, folder) in enumerate(SCENARIOS):
        runs = run_dirs(folder)
        labels.append(f"{name}\njitter {statistics.median(map(jitter, runs)):.1f} ms")
        for k, run in enumerate(runs):
            y = i + (k - 2) * 0.13
            for ax, values in zip(axes, timing(run)):
                ax.plot([statistics.median(values), max(values)], [y, y], color=BLUE, lw=1.2)
                ax.plot(statistics.median(values), y, "o", color=BLUE, ms=4.5)
                ax.plot(max(values), y, "|", color=BLUE, ms=5)
    for ax, limits in ((axes[0], {0: 5}), (axes[1], {1: 15, 2: 25})):
        for row, limit in limits.items():
            ax.plot([limit, limit], [row - .42, row + .42], color=INK, lw=1.2, ls="--")
            ax.annotate(f"limit {limit} ms", (limit, row), xytext=(4, 0),
                        textcoords="offset points", va="center", fontsize=8, color=INK_2)
        ax.set_xlim(0, 32)
        ax.grid(axis="x", color=GRID, lw=.8)
        ax.tick_params(length=0)
    axes[0].set_yticks(range(len(labels)), labels)
    axes[0].invert_yaxis()
    axes[0].set_title("Execution divergence")
    axes[1].set_title("Largest target error per command")
    for ax in axes:
        ax.set_xlabel("ms (dot: run median, tick: run maximum)")
    save(fig, out, "fig1_timing_by_scenario.png")


def figure_offset(out):
    rows = sync(run_dirs(SCENARIOS[2][1])[0], 1)
    start = float(rows[0]["t1_us"])
    t = [(float(r["t1_us"]) - start) / 1e6 for r in rows]
    fig, ax = plt.subplots(figsize=(6.5, 2.3))
    ax.axhline(0, color=INK_2, lw=.8)
    ax.plot(t, [float(r["offset_ms"]) for r in rows], "o", ms=3, color=ORANGE,
            mew=0, alpha=.75, label="single sample")
    ax.plot(t, [float(r["rolling_offset_ms"]) for r in rows], color=BLUE, lw=2,
            label="rolling average (30 samples)")
    ax.set_xlabel("Time since the first synchronization (s)")
    ax.set_ylabel("Clock offset (ms)")
    ax.tick_params(length=0)
    ax.grid(axis="y", color=GRID, lw=.8)
    ax.set_xlim(0, t[-1])
    ax.legend(frameon=False, ncols=2, loc="lower right", bbox_to_anchor=(1, 1), fontsize=8)
    save(fig, out, "fig2_offset_high_jitter.png")


def figure_loss(out):
    fig, ax = plt.subplots(figsize=(6.5, 2.2))
    labels = []
    for i, run in enumerate(run_dirs(SCENARIOS[3][1])):
        received = len(executions(run))
        confirmed = sum(r["status"] == "confirmed" for r in read(run / "server_commands.csv"))
        counters = (run / "netem.txt").read_text().split("Sent ")[1].split()
        sent, dropped = int(counters[2]), int(counters[5].rstrip(","))
        labels.append(f"Run {i + 1} ({100 * dropped / (sent + dropped):.1f} % loss)")
        parts = [(200 - received, BLUE, "EXECUTE_AT lost"),
                 (received - confirmed, ORANGE, "executed, ACTION_CONFIRM lost")]
        left = 0
        for value, color, label in parts:
            ax.barh(i, value, left=left, height=.6, color=color, edgecolor="white", lw=1.5,
                    label=label if i == 0 else None)
            ax.text(left + value / 2, i, str(value), ha="center", va="center",
                    fontsize=8, color="white", weight="bold")
            left += value
    ax.set_yticks(range(5), labels)
    ax.invert_yaxis()
    ax.set_xlabel("Missing confirmations (out of 200 per run)")
    ax.grid(axis="x", color=GRID, lw=.8)
    ax.tick_params(length=0)
    ax.legend(frameon=False, ncols=2, loc="lower right", bbox_to_anchor=(1, 1), fontsize=8)
    save(fig, out, "fig3_bursty_loss.png")


def figure_late(out):
    total, late = {}, {}
    for run in run_dirs(SCENARIOS[4][1]):
        lead = {r["seq_num"]: float(r["lead_ms"]) for r in read(run / "lead_times.csv")}
        for row in executions(run):
            b = min(int(lead[row["command_id"]] // 20 * 20), 480)
            total[b] = total.get(b, 0) + 1
            late[b] = late.get(b, 0) + (row["deadline_miss"] == "1")
    fig, ax = plt.subplots(figsize=(6.5, 2.3))
    for b in sorted(total):
        share = 100 * late[b] / total[b]
        ax.bar(b + 10, share, width=18, color=BLUE)
        ax.text(b + 10, share + 1.5, f"{late[b]}/{total[b]}", ha="center", fontsize=8)
    ax.axvline(380, color=INK, lw=1.2, ls="--")
    ax.annotate("longest netem delay (380 ms)", (380, 60), xytext=(5, 0),
                textcoords="offset points", fontsize=8, color=INK_2)
    ax.set_xticks(range(300, 501, 20))
    ax.set_ylim(0, 72)
    ax.set_xlabel("Command lead time (ms)")
    ax.set_ylabel("Arrived late and\ndropped (%)")
    ax.grid(axis="y", color=GRID, lw=.8)
    ax.tick_params(length=0)
    save(fig, out, "fig4_late_packets.png")


if __name__ == "__main__":
    out_dir = Path(sys.argv[1] if len(sys.argv) > 1 else "report_figures")
    out_dir.mkdir(parents=True, exist_ok=True)
    for figure in (figure_timing, figure_offset, figure_loss, figure_late):
        figure(out_dir)
