
from collections import deque


# Calculate round-trip network delay, excluding server processing time.
def calculate_rtt(t1, t2, t3, t4):
    rtt = (t4 - t1) - (t3 - t2)

    if rtt < 0:
        raise ValueError("Invalid RTT")

    return rtt


# Calculate the clock offset between server and client.
# T2-T1 = forward delay + clock offset
# T3-T4 = clock offset - return delay
# Adding cancels the delays (assuming symmetric network delays).
# Divide by 2 because the clock offset appears twice.
def calculate_offset(t1, t2, t3, t4):
    offset = ((t2 - t1) + (t3 - t4)) / 2
    return offset


# Store recent clock offsets and calculate their rolling average.
class RollingAverage:
    def __init__(self, window_size=5):
        if window_size <= 0:
            raise ValueError("Window size must be positive")

        # Automatically remove the oldest value when full.
        self.values = deque(maxlen=window_size)

    # Add a new clock offset measurement.
    def add(self, value):
        self.values.append(value)

    # Calculate average offset.
    def average(self):
        if not self.values:
            return 0.0

        return sum(self.values) / len(self.values)


# Store recent RTT measurements and calculate their variance.
class RTTVariance:
    def __init__(self, window_size=5):
        if window_size <= 0:
            raise ValueError("Window size must be positive")

        self.values = deque(maxlen=window_size)

    # Add a new RTT measurement.
    def add(self, rtt):
        if rtt < 0:
            raise ValueError("RTT cannot be negative")

        self.values.append(rtt)

    # Calculate variance of recent RTT measurements.
    def variance(self):
        if not self.values:
            return 0.0

        average = sum(self.values) / len(self.values)

        return sum((rtt - average) ** 2 for rtt in self.values) / len(self.values)
