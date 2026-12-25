#!/usr/bin/env bash
# CDDAP - apply / remove one Linux netem profile.
#
#   sudo ./netem.sh apply <symmetric_delay|high_jitter|bursty_loss|late_packets>
#   sudo ./netem.sh remove
#        ./netem.sh status
#        ./netem.sh list
#
# The interface is "lo" (server and clients on one machine). For another one:
#   sudo IFACE=eth0 ./netem.sh apply high_jitter
#
# On loopback both directions leave through the same qdisc, so "delay 50ms"
# means 50 ms each way, about 100 ms RTT.

set -euo pipefail

IFACE="${IFACE:-lo}"
SCENARIOS="symmetric_delay high_jitter bursty_loss late_packets"

die() { echo "ERROR: $*" >&2; exit 1; }

usage() {
  sed -n '4,7s/^# *//p' "$0" >&2
  exit 2
}

netem_args() {
  case "$1" in
    symmetric_delay) echo "delay 50ms" ;;
    high_jitter)     echo "delay 40ms 20ms" ;;
    bursty_loss)     echo "loss gemodel 0.53% 10%" ;; # 5 % average, bursts of ~10 packets
    late_packets)    echo "delay 300ms 80ms loss 5%" ;;
    *) return 1 ;;
  esac
}

need_root() { [[ $EUID -eq 0 ]] || die "run this with sudo."; }

is_active() { tc qdisc show dev "$IFACE" | grep -q '^qdisc netem .* root'; }

# Deletes the root qdisc only when it is netem, never anything else.
remove_netem() {
  if is_active; then
    tc qdisc del dev "$IFACE" root
    echo "Removed netem from $IFACE."
  else
    echo "No netem on $IFACE, nothing to remove."
  fi
}

[[ $# -ge 1 ]] || usage
[[ "$1" == list ]] || command -v tc >/dev/null || die "tc not found. Install it: sudo apt install iproute2"

case "$1" in
  apply)
    [[ $# -eq 2 ]] || usage
    ARGS="$(netem_args "$2")" || die "unknown scenario '$2'. Choose one of: $SCENARIOS"
    need_root
    if is_active; then remove_netem; fi
    echo "+ tc qdisc add dev $IFACE root netem $ARGS"
    # shellcheck disable=SC2086  # ARGS is a list of words on purpose
    if ! tc qdisc add dev "$IFACE" root netem $ARGS; then
      die "tc failed. If it says 'qdisc kind is unknown', this kernel has no
netem module. WSL2: run 'wsl --update' then 'wsl --shutdown' in PowerShell
(kernel 6.6 or newer is needed; check with: uname -r).
Ubuntu: sudo apt install linux-modules-extra-\$(uname -r)"
    fi
    tc qdisc show dev "$IFACE"
    ;;
  remove) need_root; remove_netem ;;
  status) tc -s qdisc show dev "$IFACE" ;;
  list)
    for s in $SCENARIOS; do
      printf '%-16s tc qdisc add dev %s root netem %s\n' "$s" "$IFACE" "$(netem_args "$s")"
    done
    printf '%-16s tc qdisc del dev %s root\n' "(remove)" "$IFACE"
    ;;
  *) usage ;;
esac
