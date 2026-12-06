
import unittest

from sync import (
    calculate_rtt,
    calculate_offset,
    RollingAverage,
    RTTVariance,
)


class TestSynchronization(unittest.TestCase):

    # Test RTT calculation.
    def test_rtt(self):
        result = calculate_rtt(1000, 1050, 1060, 1110)
        self.assertEqual(result, 100)

    # RTT cannot be negative.
    def test_negative_rtt(self):
        with self.assertRaises(ValueError):
            calculate_rtt(1000, 1050, 1200, 1100)

    # Test clock offset calculation.
    def test_offset(self):
        result = calculate_offset(1000, 1060, 1070, 1110)
        self.assertEqual(result, 10)

    # Test average of recent offset measurements.
    def test_rolling_average(self):
        avg = RollingAverage(5)

        for value in [10, 12, 9, 11, 8]:
            avg.add(value)

        self.assertEqual(avg.average(), 10)

        # The oldest measurement is removed.
        avg.add(15)
        self.assertEqual(avg.average(), 11)

    # Test RTT variance for a changing network.
    def test_rtt_variance(self):
        tracker = RTTVariance(5)

        for value in [50, 150, 100]:
            tracker.add(value)

        self.assertAlmostEqual(tracker.variance(), 1666.67, places=2)

    # A stable network has zero RTT variance.
    def test_stable_rtt(self):
        tracker = RTTVariance(5)

        for value in [100, 100, 100]:
            tracker.add(value)

        self.assertEqual(tracker.variance(), 0)




if __name__ == "__main__":
    unittest.main()
