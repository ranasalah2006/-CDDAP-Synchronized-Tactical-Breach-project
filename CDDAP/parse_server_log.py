"""Convert server.log into a CSV of packet events (one row per sent/received packet).

Usage: python3 parse_server_log.py <server.log> <out.csv>
"""

import csv
import re
import sys

# Example lines:
# 2026-11-01 23:31:00 | INFO | INIT received | Client ID: 1 | Seq: 1 | Timestamp: 1761...
# 2026-11-01 23:31:00 | INFO | INIT_ACK sent | Address: ('127.0.0.1', 50000) | Seq: 1
EVENT_RE = re.compile(r"^(INIT|DATA|INIT_ACK|DATA_ACK) (received|sent)$")
FIELD_RE = re.compile(r"^(Client ID|Seq|Timestamp|Address): (.*)$")

COLUMNS = ["log_time", "direction", "msg_type", "client_id", "seq_num",
           "timestamp_us", "address"]


def parse(log_path):
    rows = []
    with open(log_path, encoding="utf-8") as f:
        for line in f:
            parts = [p.strip() for p in line.rstrip("\n").split(" | ")]
            if len(parts) < 3:
                continue
            match = EVENT_RE.match(parts[2])
            if not match:
                continue
            row = dict.fromkeys(COLUMNS, "")
            row["log_time"] = parts[0]
            row["msg_type"] = match.group(1)
            row["direction"] = "rx" if match.group(2) == "received" else "tx"
            for part in parts[3:]:
                field = FIELD_RE.match(part)
                if not field:
                    continue
                key, value = field.groups()
                if key == "Client ID":
                    row["client_id"] = value
                elif key == "Seq":
                    row["seq_num"] = value
                elif key == "Timestamp":
                    row["timestamp_us"] = value
                elif key == "Address":
                    row["address"] = value
            rows.append(row)
    return rows


def main():
    if len(sys.argv) != 3:
        sys.exit("usage: parse_server_log.py <server.log> <out.csv>")
    rows = parse(sys.argv[1])
    with open(sys.argv[2], "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    print(len(rows))


if __name__ == "__main__":
    main()