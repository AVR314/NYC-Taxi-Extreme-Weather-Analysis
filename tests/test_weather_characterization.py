from __future__ import annotations

import hashlib
import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd


PROJECT_ROOT = Path(__file__).resolve().parents[1]
MODULE_PATH = PROJECT_ROOT / "scripts" / "characterize_shortlisted_weather_stations.py"


def load_module():
    spec = importlib.util.spec_from_file_location("weather_characterization_under_test", MODULE_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError(MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


CHAR = load_module()


def synthetic_long() -> pd.DataFrame:
    dates = pd.date_range("2024-01-01", periods=4, freq="D")
    rows = []
    for variable in CHAR.VARIABLES:
        for station_index, station in enumerate(CHAR.STATIONS):
            for day_index, day in enumerate(dates):
                value = float(day_index + station_index)
                if station == "USW00014734" and day_index == 2:
                    value = np.nan
                rows.append(
                    {
                        "date": day,
                        "station_id": station,
                        "variable": variable,
                        "value": value,
                        "trace": False,
                        "quality_flagged": False,
                    }
                )
    return pd.DataFrame(rows)


class WeatherCharacterizationTests(unittest.TestCase):
    def test_unit_conversion(self):
        raw = pd.Series([0, 15, -20])
        self.assertEqual(CHAR.convert_units(raw, "PRCP").tolist(), [0.0, 1.5, -2.0])
        self.assertEqual(CHAR.convert_units(raw, "AWND").tolist(), [0.0, 1.5, -2.0])
        self.assertEqual(CHAR.convert_units(raw, "TMAX").tolist(), [0.0, 1.5, -2.0])
        self.assertEqual(CHAR.convert_units(raw, "SNOW").tolist(), [0.0, 15.0, -20.0])

    def test_pairwise_logic_uses_only_overlapping_clean_dates(self):
        long = synthetic_long()
        result = CHAR.pairwise_agreement(long, periods=("analysis_2024",))
        row = result[(result.variable == "PRCP") & (result.station_a == "USW00094728") & (result.station_b == "USW00014734")].iloc[0]
        self.assertEqual(row.paired_dates, 3)
        self.assertAlmostEqual(row.mean_signed_difference_a_minus_b, -2.0)

    def test_awnd_excludes_central_park(self):
        self.assertNotIn("USW00094728", CHAR.eligible_stations("AWND"))
        self.assertEqual(CHAR.eligible_stations("AWND"), CHAR.WIND_STATIONS)
        result = CHAR.pairwise_agreement(synthetic_long(), periods=("analysis_2024",))
        wind = result[result.variable == "AWND"]
        self.assertNotIn("USW00094728", set(wind.station_a) | set(wind.station_b))

    def test_station_median_and_mean_composite(self):
        daily = CHAR.daily_summary(synthetic_long(), "PRCP", pd.Timestamp("2024-01-01"), pd.Timestamp("2024-01-04"))
        first = daily.iloc[0]
        self.assertEqual(first.n_stations_available, 4)
        self.assertAlmostEqual(first["mean"], 1.5)
        self.assertAlmostEqual(first["median"], 1.5)

    def test_minimum_station_availability(self):
        composites = CHAR.composite_series(synthetic_long())
        options = CHAR.availability_options(composites)
        self.assertEqual(options["PRCP"]["4"]["analysis_2024"]["days_retained"], 3)
        self.assertEqual(len(options["PRCP"]["4"]["analysis_2024"]["missing_dates"]), 363)
        self.assertIn("2024-01-03", options["PRCP"]["4"]["analysis_2024"]["missing_dates"])
        self.assertEqual(options["AWND"]["2"]["analysis_2024"]["days_retained"], 4)

    def test_event_concordance(self):
        dates = pd.date_range("2024-01-01", periods=4)
        rows = []
        values = {"USW00094728": [0, 1, 1, 0], "USW00014732": [0, 1, 0, 1]}
        for station, station_values in values.items():
            for day, value in zip(dates, station_values):
                rows.append({"date": day, "station_id": station, "variable": "PRCP", "value": value, "trace": False, "quality_flagged": False})
        long = pd.DataFrame(rows)
        result = CHAR.event_concordance(long, periods=("analysis_2024",))
        row = next(item for item in result if item["station_a"] == "USW00094728" and item["station_b"] == "USW00014732")
        self.assertEqual(row["both_measurable"], 1)
        self.assertEqual(row["neither_measurable"], 1)
        self.assertEqual(row["station_a_only_measurable"], 1)
        self.assertEqual(row["station_b_only_measurable"], 1)
        self.assertEqual(row["agreement_percentage"], 50.0)

    def test_missingness_overlap(self):
        result = CHAR.missingness_overlap(synthetic_long())
        prcp = result["analysis_2024"]["PRCP"]
        self.assertEqual(prcp["observed_station_count_distribution"]["4"], 3)
        self.assertEqual(prcp["observed_station_count_distribution"]["3"], 1)
        awnd = result["analysis_2024"]["AWND"]
        self.assertEqual(awnd["intended_station_count"], 3)
        self.assertEqual(awnd["observed_station_count_distribution"]["2"], 1)

    def test_deterministic_atomic_json_output(self):
        value = {"z": np.float64(1.25), "a": [pd.Timestamp("2024-01-01"), np.int64(2)]}
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "report.json"
            CHAR.write_text_atomic(path, CHAR.stable_json(value))
            first = hashlib.sha256(path.read_bytes()).hexdigest()
            CHAR.write_text_atomic(path, CHAR.stable_json(value))
            second = hashlib.sha256(path.read_bytes()).hexdigest()
            self.assertEqual(first, second)
            self.assertEqual(path.read_text(encoding="utf-8"), '{\n  "a": [\n    "2024-01-01",\n    2\n  ],\n  "z": 1.25\n}\n')


if __name__ == "__main__":
    unittest.main()
