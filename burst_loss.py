
import pydivert
import time

FILTER = (
    "udp and outbound and loopback and "
    "(udp.DstPort == 5005 or udp.SrcPort == 5005)"
)

CYCLE = 200
BURST_SIZE = 10

seen = 0
dropped = 0
forwarded = 0

print("CDDAP Burst Loss started")
print("Pattern: 190 forwarded, 10 dropped")
print("Average loss: 5%")
print("Press CTRL+C to stop")

try:
    with pydivert.WinDivert(FILTER) as divert:
        for packet in divert:
            position = seen % CYCLE

            if position >= CYCLE - BURST_SIZE:
                dropped += 1
                print(
                    f"DROPPED packet #{seen + 1} "
                    f"| Total dropped: {dropped}"
                )
            else:
                divert.send(packet)
                forwarded += 1

            seen += 1

except KeyboardInterrupt:
    print("\nBurst Loss stopped.")

finally:
    print(f"Packets captured: {seen}")
    print(f"Packets forwarded: {forwarded}")
    print(f"Packets dropped: {dropped}")

    if seen:
        print(f"Actual loss: {dropped / seen * 100:.2f}%")
