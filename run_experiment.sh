#!/usr/bin/env bash
# CDDAP - run one experiment scenario on Linux (tc netem + tcpdump).
#
#   sudo ./run_experiment.sh <scenario> [--no-netem]
#
# Scenarios: baseline symmetric_delay high_jitter bursty_loss late_packets
#
# Every repetition: apply netem, run run_experiments.py (1 server, 4 clients),
# record a pcap for the first PCAP_RUNS repetitions, remove netem. Netem is
# also removed on error or Ctrl+C.
#
# --no-netem   do not touch tc (you applied an impairment yourself, or want none)
#
# Settings:  sudo REPS=1 COMMANDS=10 ./run_experiment.sh baseline
#   REPS=5  COMMANDS=50  LEAD_MS=500  PCAP_RUNS=2  IFACE=lo  PYTHON=python3
#   SYNC_WARMUP=8  OUT_DIR=experiment_runs_linux
#
# SYNC_WARMUP=8: the clock offset is averaged over 30 samples, one per 200 ms,
# so the window needs 6 s to fill before the first command.
#
# bursty_loss and late_packets: netem starts after the 4 clients registered,
# because INIT and DATA are not retransmitted and a lost one stops the client.

set -euo pipefail
cd "$(dirname "$0")"

export IFACE="${IFACE:-lo}"
REPS="${REPS:-5}"
COMMANDS="${COMMANDS:-50}"
PCAP_RUNS="${PCAP_RUNS:-2}"
SYNC_WARMUP="${SYNC_WARMUP:-8}"
PYTHON="${PYTHON:-python3}"
OUT_DIR="${OUT_DIR:-experiment_runs_linux}"

die() { echo "ERROR: $*" >&2; exit 1; }
usage() { sed -n '4,6s/^# *//p' "$0" >&2; exit 2; }

SCENARIO="${1:-}"
USE_NETEM=1
case "${2:-}" in
  "") ;;
  --no-netem) USE_NETEM=0 ;;
  *) usage ;;
esac

PROFILE="$SCENARIO"     # name that run_experiments.py knows
AFTER_REGISTER=0        # 1 = apply netem only after registration
LEAD=(--lead-ms "${LEAD_MS:-500}")
case "$SCENARIO" in
  baseline)                    USE_NETEM=0 ;;
  symmetric_delay|high_jitter) ;;
  bursty_loss)                 AFTER_REGISTER=1 ;;
  late_packets)
    PROFILE=bursty_loss
    AFTER_REGISTER=1
    OUT_DIR="$OUT_DIR/late_packets"
    LEAD=(--lead-ms "${LEAD_MS:-300}" --lead-ms-max 500)
    ;;
  *) usage ;;
esac
(( USE_NETEM )) || AFTER_REGISTER=0
if   (( ! USE_NETEM ));     then NETEM_WHEN="not applied by this script"
elif (( AFTER_REGISTER )); then NETEM_WHEN="applied after client registration"
else                            NETEM_WHEN="applied before the server started"
fi

# ---- checks before starting ----
[[ $EUID -eq 0 ]] || die "run this with sudo (tc and tcpdump need root)."
"$PYTHON" -c 'import pandas, matplotlib' 2>/dev/null \
  || die "pandas/matplotlib missing. Install: sudo apt install python3-pandas python3-matplotlib"
if (( PCAP_RUNS > 0 )); then
  command -v tcpdump >/dev/null || die "tcpdump missing. Install: sudo apt install tcpdump (or use PCAP_RUNS=0)"
fi

WORK="$(mktemp -d)"
RUNNER_PID=""
TCPDUMP_PID=""
SERVER_CSV="CDDAP/server_commands.csv"   # tracked in git, overwritten by every run
[[ ! -f "$SERVER_CSV" ]] || cp -p "$SERVER_CSV" "$WORK/server_commands.csv"

stop_tcpdump() {
  [[ -n "$TCPDUMP_PID" ]] || return 0
  kill "$TCPDUMP_PID" 2>/dev/null || true
  wait "$TCPDUMP_PID" 2>/dev/null || true
  TCPDUMP_PID=""
}

cleanup() {
  local code=$?
  trap - EXIT
  trap '' INT TERM
  set +e
  # The runner has its own process group, so this stops server + clients too.
  [[ -z "$RUNNER_PID" ]] || kill -- "-$RUNNER_PID" 2>/dev/null
  stop_tcpdump
  (( USE_NETEM )) && bash ./netem.sh remove
  [[ ! -f "$WORK/server_commands.csv" ]] || cp -p "$WORK/server_commands.csv" "$SERVER_CSV"
  # Results should belong to the user who called sudo, not to root.
  if [[ -n "${SUDO_UID:-}" ]]; then
    chown -R "$SUDO_UID:$SUDO_GID" "${OUT_DIR%/late_packets}" CDDAP/__pycache__ CDDAP/server.log 2>/dev/null
  fi
  rm -rf "$WORK"
  exit "$code"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

mkdir -p "$OUT_DIR"
mkfifo "$WORK/stdin"
exec 9<>"$WORK/stdin"
FAILED=0

for ((i = 1; i <= REPS; i++)); do
  echo
  echo "=== $SCENARIO: repetition $i/$REPS ==="
  LOG="$WORK/run.log"
  : > "$LOG"
  touch "$WORK/started"

  if (( USE_NETEM && ! AFTER_REGISTER )); then bash ./netem.sh apply "$SCENARIO"; fi

  if (( i <= PCAP_RUNS )); then
    # -Z root: otherwise tcpdump drops to its own user and cannot write here.
    tcpdump -i "$IFACE" -U -Z root -w "$WORK/capture.pcap" udp port 5005 2>"$WORK/tcpdump.log" &
    TCPDUMP_PID=$!
    sleep 1
    kill -0 "$TCPDUMP_PID" 2>/dev/null || { cat "$WORK/tcpdump.log" >&2; die "tcpdump did not start."; }
  fi

  CMD=("$PYTHON" -u run_experiments.py --profile "$PROFILE" --repetitions 1
       --commands "$COMMANDS" "${LEAD[@]}" --sync-warmup "$SYNC_WARMUP" --seed "$((41 + i))" --output-dir "$OUT_DIR")
  [[ "$PROFILE" == baseline ]] || CMD+=(--impairment-ready)
  (( ! AFTER_REGISTER )) || CMD+=(--pause-before-commands)

  setsid "${CMD[@]}" <&9 9>&- > >(tee "$LOG") 2>&1 &
  RUNNER_PID=$!

  if (( AFTER_REGISTER )); then
    until grep -q "warmup is complete" "$LOG"; do
      kill -0 "$RUNNER_PID" 2>/dev/null || break
      sleep 0.2
    done
    if kill -0 "$RUNNER_PID" 2>/dev/null; then
      echo
      echo "(Linux: no Clumsy and no ENTER needed, netem is applied automatically)"
      bash ./netem.sh apply "$SCENARIO"
      echo >&9            # the ENTER that run_experiments.py is waiting for
    fi
  fi

  # Exit code 1 also means "some confirmations missing", which is normal under
  # loss. A real failure is a run that printed ERROR.
  wait "$RUNNER_PID" || true
  RUNNER_PID=""
  sleep 1
  stop_tcpdump

  RUN_DIR="$(find "$OUT_DIR/$PROFILE" -maxdepth 1 -type d -name 'run_*' -newer "$WORK/started" 2>/dev/null | sort | tail -n 1)"
  if [[ -n "$RUN_DIR" ]]; then
    {
      echo "scenario: $SCENARIO"
      echo "kernel:   $(uname -r)"
      echo "command:  ${CMD[*]}"
      echo "netem:    $NETEM_WHEN"
      tc -s qdisc show dev "$IFACE"
    } > "$RUN_DIR/netem.txt"
    [[ ! -f "$WORK/capture.pcap" ]] || mv "$WORK/capture.pcap" "$RUN_DIR/capture.pcap"
    echo "Saved: $RUN_DIR"
  fi
  if [[ -z "$RUN_DIR" ]] || grep -q "^ERROR:" "$LOG"; then
    echo "Repetition $i FAILED." >&2
    FAILED=$((FAILED + 1))
  fi

  if (( USE_NETEM )); then bash ./netem.sh remove; fi
done

echo
echo "Finished: $((REPS - FAILED))/$REPS repetitions ran. Results: $OUT_DIR/$PROFILE"
(( FAILED == 0 ))
