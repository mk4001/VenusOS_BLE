import unittest

from victron_ble_mqtt_gateway.venus_dbus import VoltageSocEstimator

HOUR = 3600.0


class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


def make(clock: FakeClock, max_gap_s=None) -> VoltageSocEstimator:
    return VoltageSocEstimator(
        "lead_acid_12v",
        charge_voltage=13.2,
        rest_s=4 * HOUR,
        full_after_charge_s=24 * HOUR,
        clock=clock,
        max_gap_s=max_gap_s,
    )


class ContinuousReadingsTest(unittest.TestCase):
    def test_full_after_continuous_charge(self) -> None:
        clock = FakeClock()
        est = make(clock, max_gap_s=180)
        self.assertAlmostEqual(est.update(12.45), 75.0)
        for _ in range(int(24 * HOUR / 60) + 1):
            clock.now += 60
            est.update(13.6)
        self.assertEqual(est.soc, 100.0)
        self.assertEqual(est.state, "charging")

    def test_curve_again_after_rest(self) -> None:
        clock = FakeClock()
        est = make(clock, max_gap_s=180)
        est.update(13.6)
        for _ in range(int(4 * HOUR / 60) + 1):
            clock.now += 60
            est.update(12.24)
        self.assertEqual(est.state, "rest")
        self.assertAlmostEqual(est.soc, 50.0)


class GapTest(unittest.TestCase):
    def test_gap_during_charge_restarts_charge_timer(self) -> None:
        clock = FakeClock()
        est = make(clock, max_gap_s=180)
        est.update(12.45)
        est.update(13.6)                # charging starts
        clock.now += 30 * HOUR          # sensor out of range
        self.assertAlmostEqual(est.update(13.6), 75.0)
        self.assertEqual(est.state, "charging")
        for _ in range(int(23 * HOUR / 60)):  # 23 h of readings after the gap
            clock.now += 60
            est.update(13.6)
        self.assertAlmostEqual(est.soc, 75.0)

    def test_without_gap_detection_gap_counts_as_charge(self) -> None:
        # Documents the old behaviour the fix addresses.
        clock = FakeClock()
        est = make(clock, max_gap_s=None)
        est.update(12.45)
        est.update(13.6)
        clock.now += 30 * HOUR
        self.assertEqual(est.update(13.6), 100.0)

    def test_gap_during_settling_restarts_rest_timer(self) -> None:
        clock = FakeClock()
        est = make(clock, max_gap_s=180)
        est.update(12.45)
        est.update(13.6)
        clock.now += 60
        est.update(12.7)                # settling after charge
        clock.now += 5 * HOUR           # gap longer than rest_s
        est.update(12.7)
        self.assertEqual(est.state, "settling")
        self.assertAlmostEqual(est.soc, 75.0)

    def test_gap_at_rest_holds_last_soc_until_rested_again(self) -> None:
        clock = FakeClock()
        est = make(clock, max_gap_s=180)
        self.assertAlmostEqual(est.update(12.45), 75.0)   # first value: rest assumed
        clock.now += 10 * HOUR
        self.assertAlmostEqual(est.update(12.24), 75.0)   # unknown gap -> settling
        self.assertEqual(est.state, "settling")
        for _ in range(int(4 * HOUR / 60)):
            clock.now += 60
            est.update(12.24)
        self.assertEqual(est.state, "rest")
        self.assertAlmostEqual(est.soc, 50.0)

    def test_short_pause_is_not_a_gap(self) -> None:
        clock = FakeClock()
        est = make(clock, max_gap_s=180)
        est.update(12.45)
        est.update(13.6)
        clock.now += 120
        est.update(13.6)
        self.assertEqual(est._charge_since, 0.0)


if __name__ == "__main__":
    unittest.main()
