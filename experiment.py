
"""
CDDAP - Experiment Results Analyzer

Analyzes coordinated execution results from server_commands.csv.

Generates:
- Per-command summary CSV
- Experiment summary CSV
- Execution divergence plot
- Target-time error plot
"""

import argparse
import math
from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd


MAX_CLIENTS = 4
EXPECTED_CLIENT_IDS = {1, 2, 3, 4}

REQUIRED_COLUMNS = {
    "seq_num",
    "client_id",
    "execute_at_us",
    "actual_time_us",
    "target_time_error_ms",
    "execution_divergence_ms",
    "status",
}


def load_results(csv_path):
    """Load and validate the server results CSV."""

    if not csv_path.exists():
        raise FileNotFoundError(
            f"CSV file not found: {csv_path}"
        )

    df = pd.read_csv(csv_path)

    missing = REQUIRED_COLUMNS - set(df.columns)

    if missing:
        raise ValueError(
            f"Missing columns: {', '.join(sorted(missing))}"
        )

    if df.empty:
        raise ValueError("CSV file is empty.")

    numeric_columns = [
        "seq_num",
        "client_id",
        "execute_at_us",
        "actual_time_us",
        "target_time_error_ms",
        "execution_divergence_ms",
    ]

    for column in numeric_columns:
        df[column] = pd.to_numeric(
            df[column],
            errors="coerce"
        )

    # Sequence numbers and client IDs are required.
    if df["seq_num"].isna().any():
        raise ValueError("CSV contains invalid sequence numbers.")

    if df["client_id"].isna().any():
        raise ValueError("CSV contains invalid client IDs.")

    if not (df["client_id"] % 1 == 0).all():
        raise ValueError("Client IDs must be integers.")

    df["client_id"] = df["client_id"].astype(int)

    df["status"] = (
        df["status"]
        .fillna("UNKNOWN")
        .astype(str)
        .str.strip()
        .str.lower()
    )

    return df


def remove_duplicate_confirmations(df):
    """Keep only one valid confirmation per client and command."""

    # Prefer valid confirmed records when duplicates exist.
    df = df.copy()

    df["is_valid_confirmation"] = (
        (df["status"] == "confirmed")
        & df["actual_time_us"].notna()
    )

    df = df.sort_values(
        "is_valid_confirmation",
        ascending=False
    )

    df = df.drop_duplicates(
        subset=["seq_num", "client_id"],
        keep="first"
    )

    return df.drop(columns=["is_valid_confirmation"])


def build_command_summary(df):
    """Calculate metrics for every command."""

    rows = []

    for seq_num, group in df.groupby("seq_num"):

        # Only accept the four expected client IDs.
        confirmed = group[
            (group["status"] == "confirmed")
            & group["actual_time_us"].notna()
            & group["client_id"].isin(EXPECTED_CLIENT_IDS)
        ].copy()

        confirmed_ids = set(confirmed["client_id"].unique())

        missing_ids = EXPECTED_CLIENT_IDS - confirmed_ids

        confirmed_clients = len(confirmed_ids)
        missing_confirmations = len(missing_ids)

        # An experiment command is complete only when
        # all four expected clients have confirmed.
        command_status = (
            "COMPLETE"
            if confirmed_ids == EXPECTED_CLIENT_IDS
            else "INCOMPLETE"
        )

        actual_times = confirmed["actual_time_us"]

        # Calculate divergence only for complete commands.
        if command_status == "COMPLETE":
            divergence = (
                actual_times.max() - actual_times.min()
            ) / 1000.0
        else:
            divergence = math.nan

        target_errors = (
            confirmed["target_time_error_ms"].dropna()
        )

        execute_times = group["execute_at_us"].dropna()

        execute_at = (
            execute_times.iloc[0]
            if not execute_times.empty
            else math.nan
        )

        rows.append({
            "seq_num": seq_num,
            "execute_at_us": execute_at,
            "expected_clients": MAX_CLIENTS,
            "confirmed_clients": confirmed_clients,
            "missing_confirmations": missing_confirmations,
            "missing_client_ids": ",".join(
                str(client_id)
                for client_id in sorted(missing_ids)
            ),
            "execution_divergence_ms": divergence,

            "mean_target_error_ms": (
                target_errors.mean()
                if not target_errors.empty
                else math.nan
            ),

            "mean_absolute_target_error_ms": (
                target_errors.abs().mean()
                if not target_errors.empty
                else math.nan
            ),

            "max_abs_target_error_ms": (
                target_errors.abs().max()
                if not target_errors.empty
                else math.nan
            ),

            "status": command_status,
        })

    return pd.DataFrame(rows).sort_values("seq_num")


def build_experiment_summary(
    command_summary,
    confirmed_results,
    profile
):
    """Calculate overall experiment metrics."""

    complete = command_summary[
        command_summary["status"] == "COMPLETE"
    ]

    divergence = (
        complete["execution_divergence_ms"].dropna()
    )

    # Use individual client errors, not command averages.
    target_errors = (
        confirmed_results["target_time_error_ms"].dropna()
    )

    summary = {
        "profile": profile,

        "total_commands": len(command_summary),

        "complete_commands": len(complete),

        "incomplete_commands": int(
            (command_summary["status"] == "INCOMPLETE").sum()
        ),

        "mean_execution_divergence_ms": (
            divergence.mean()
            if not divergence.empty
            else math.nan
        ),

        "max_execution_divergence_ms": (
            divergence.max()
            if not divergence.empty
            else math.nan
        ),

        "mean_target_error_ms": (
            target_errors.mean()
            if not target_errors.empty
            else math.nan
        ),

        "mean_absolute_target_error_ms": (
            target_errors.abs().mean()
            if not target_errors.empty
            else math.nan
        ),

        "max_absolute_target_error_ms": (
            target_errors.abs().max()
            if not target_errors.empty
            else math.nan
        ),

        "total_missing_confirmations": int(
            command_summary["missing_confirmations"].sum()
        ),

        "total_confirmed_clients": int(
            command_summary["confirmed_clients"].sum()
        ),
    }

    return pd.DataFrame([summary])


def create_plots(command_summary, confirmed_results, output_dir, profile):
    """Generate experiment plots."""

    # Execution Divergence Plot
    complete = command_summary[
        command_summary["status"] == "COMPLETE"
    ]

    divergence_data = complete.dropna(
        subset=["execution_divergence_ms"]
    )

    if not divergence_data.empty:

        plt.figure(figsize=(10, 5))

        plt.plot(
            divergence_data["seq_num"],
            divergence_data["execution_divergence_ms"],
            marker="o"
        )

        plt.xlabel("Command Sequence Number")
        plt.ylabel("Execution Divergence (ms)")
        plt.title(f"Execution Divergence - {profile}")

        plt.grid(True)
        plt.tight_layout()

        plt.savefig(
            output_dir / f"{profile}_execution_divergence.png"
        )

        plt.close()

    else:
        print("No complete commands for divergence plot.")

    # Target-Time Error Plot
    if not confirmed_results.empty:

        error_data = (
            confirmed_results
            .dropna(subset=["target_time_error_ms"])
            .groupby("seq_num")["target_time_error_ms"]
            .mean()
            .reset_index()
        )

        if not error_data.empty:

            plt.figure(figsize=(10, 5))

            plt.plot(
                error_data["seq_num"],
                error_data["target_time_error_ms"],
                marker="o"
            )

            plt.axhline(0, linestyle="--")

            plt.xlabel("Command Sequence Number")
            plt.ylabel("Mean Target-Time Error (ms)")
            plt.title(f"Mean Target-Time Error - {profile}")

            plt.grid(True)
            plt.tight_layout()

            plt.savefig(
                output_dir / f"{profile}_target_error.png"
            )

            plt.close()

    else:
        print("No confirmed clients for target-error plot.")


def main():

    parser = argparse.ArgumentParser(
        description="Analyze CDDAP experiment results."
    )

    parser.add_argument(
        "--input",
        default="CDDAP/server_commands.csv",
        help="Input CSV file"
    )

    parser.add_argument(
        "--profile",
        required=True,
        choices=[
            "baseline",
            "symmetric_delay",
            "jitter",
            "asymmetric_delay",
            "packet_loss",
        ],
        help="Experiment profile"
    )

    parser.add_argument(
        "--output-dir",
        default="experiment_results",
        help="Output directory"
    )

    args = parser.parse_args()

    input_path = Path(args.input)
    output_dir = Path(args.output_dir)

    output_dir.mkdir(
        parents=True,
        exist_ok=True
    )

    # Load results.
    results = load_results(input_path)

    # Remove duplicate client confirmations.
    results = remove_duplicate_confirmations(results)

    # Get valid client confirmations for target-error metrics.
    confirmed_results = results[
        (results["status"] == "confirmed")
        & results["actual_time_us"].notna()
        & results["client_id"].isin(EXPECTED_CLIENT_IDS)
    ].copy()

    # Calculate command metrics.
    command_summary = build_command_summary(results)

    # Calculate experiment metrics.
    experiment_summary = build_experiment_summary(
        command_summary,
        confirmed_results,
        args.profile
    )

    # Save CSV files.
    command_output = (
        output_dir / f"{args.profile}_command_summary.csv"
    )

    summary_output = (
        output_dir / f"{args.profile}_summary.csv"
    )

    command_summary.to_csv(
        command_output,
        index=False
    )

    experiment_summary.to_csv(
        summary_output,
        index=False
    )

    # Generate plots.
    create_plots(
        command_summary,
        confirmed_results,
        output_dir,
        args.profile
    )

    print("\nExperiment analysis completed.")

    print(f"Profile: {args.profile}")
    print(f"Input: {input_path}")
    print(f"Command summary: {command_output}")
    print(f"Experiment summary: {summary_output}")

    print("\nSummary:")
    print(
        experiment_summary.to_string(index=False)
    )


if __name__ == "__main__":
    main()
