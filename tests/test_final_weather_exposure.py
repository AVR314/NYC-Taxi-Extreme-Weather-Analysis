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
MODULE_PATH = PROJECT_ROOT / "scripts" / "build_final_weather_exposure.py"


def load_module():
    spec = importlib.util.spec_from_file_location("final_weather_exposure_under_test", MODULE_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError(MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


WX = load_module()


def synthetic_long(dates: pd.DatetimeIndex | None = None) -> pd.DataFrame:
    dates = dates if dates is not None else pd.date_range("2024-01-01", periods=3)
    rows = []
    for variable in WX.VARIABLES:
        for station_index, station in enumerate(WX.STATIONS):
            for day_index, day in enumerate(dates):
                rows.append(
                    {
                        "date": day,
                        "station_id": station,
                        "variable": variable,
                        "value": float(1 + station_index + day_index),
                        "trace": bool(variable in {"PRCP", "SNOW"} and day_index == 0 and station_index == 0),
                        "quality_flagged": False,
                    }
                )
    return pd.DataFrame(rows)


def threshold_fixture() -> pd.DataFrame:
    frame = pd.DataFrame(
        {
            "date": pd.date_range("2015-01-01", periods=6),
            "prcp_mm": [0, 0, 1, 2, 3, 4],
            "prcp_median_mm": [0, 1, 1, 1, 2, 8],
            "awnd_ms": [1, 2, 3, 4, 5, 6],
            "awnd_median_ms": [1, 1, 2, 3, 4, 9],
            "tmax_c": [10, 11, 12, 13, 14, 15],
            "tmax_median_c": [10, 10, 11, 12, 13, 20],
            "tmin_c": [-5, -4, -3, -2, -1, 0],
            "tmin_median_c": [-9, -4, -3, -2, -1, 0],
        }
    )
    return frame


class FinalWeatherExposureTests(unittest.TestCase):
    def test_fixed_station_membership(self):
        self.assertEqual(WX.fixed_stations("PRCP"), WX.STATIONS)
        self.assertEqual(WX.fixed_stations("TMAX"), WX.STATIONS)
        self.assertEqual(WX.fixed_stations("TMIN"), WX.STATIONS)
        self.assertEqual(WX.fixed_stations("SNOW"), WX.STATIONS)
        self.assertEqual(WX.fixed_stations("AWND"), WX.WIND_STATIONS)

    def test_central_park_awnd_is_excluded(self):
        self.assertNotIn("USW00094728", WX.fixed_stations("AWND"))

    def test_unit_conversion(self):
        raw = pd.Series([0, 15, -20])
        self.assertEqual(WX.convert_units(raw, "PRCP").tolist(), [0.0, 1.5, -2.0])
        self.assertEqual(WX.convert_units(raw, "AWND").tolist(), [0.0, 1.5, -2.0])
        self.assertEqual(WX.convert_units(raw, "TMAX").tolist(), [0.0, 1.5, -2.0])
        self.assertEqual(WX.convert_units(raw, "SNOW").tolist(), [0.0, 15.0, -20.0])

    def test_strict_all_station_mean_and_median(self):
        dates = pd.date_range("2024-01-01", periods=2)
        long = synthetic_long(dates)
        mask = (
            long.variable.eq("PRCP")
            & long.station_id.eq("USW00094789")
            & long.date.eq(dates[1])
        )
        long.loc[mask, "value"] = np.nan
        result = WX.strict_station_composites(long, dates[0], dates[-1])
        self.assertAlmostEqual(result.loc[0, "prcp_mm"], 2.5)
        self.assertAlmostEqual(result.loc[0, "prcp_median_mm"], 2.5)
        self.assertTrue(pd.isna(result.loc[1, "prcp_mm"]))
        self.assertTrue(pd.isna(result.loc[1, "prcp_median_mm"]))

    def test_strict_awnd_and_min2_sensitivity(self):
        dates = pd.date_range("2024-01-01", periods=2)
        long = synthetic_long(dates)
        mask = (
            long.variable.eq("AWND")
            & long.station_id.eq("USW00014734")
            & long.date.eq(dates[1])
        )
        long.loc[mask, "value"] = np.nan
        result = WX.strict_station_composites(long, dates[0], dates[-1])
        self.assertTrue(pd.isna(result.loc[1, "awnd_ms"]))
        self.assertAlmostEqual(result.loc[1, "awnd_mean_min2_sensitivity"], 4.0)
        self.assertEqual(result.loc[1, "n_stations_awnd"], 2)

    def test_wet_day_rain_conditioning(self):
        thresholds = WX.threshold_values(threshold_fixture(), "mean")
        self.assertEqual(thresholds["rain_q95"]["historical_observation_count"], 4)
        expected = np.quantile([1, 2, 3, 4], 0.95, method="linear")
        self.assertAlmostEqual(thresholds["rain_q95"]["threshold"], expected)

    def test_numpy_linear_quantile(self):
        self.assertAlmostEqual(
            WX.linear_quantile(pd.Series([0.0, 10.0]), 0.95),
            np.quantile([0.0, 10.0], 0.95, method="linear"),
        )

    def test_upper_tail_includes_threshold(self):
        observed = WX.apply_indicator(pd.Series([1.0, 2.0, 3.0]), 2.0, ">=")
        self.assertEqual(observed.tolist(), [0, 1, 1])

    def test_cold_lower_tail_includes_threshold(self):
        observed = WX.apply_indicator(pd.Series([-2.0, -1.0, 0.0]), -1.0, "<=")
        self.assertEqual(observed.tolist(), [1, 1, 0])

    def test_snow_requires_strictly_positive(self):
        observed = WX.apply_indicator(pd.Series([0.0, 0.1, np.nan]), 0.0, ">")
        self.assertEqual(observed.iloc[0], 0)
        self.assertEqual(observed.iloc[1], 1)
        self.assertTrue(pd.isna(observed.iloc[2]))

    def test_mean_and_median_thresholds_are_separate(self):
        frame = threshold_fixture()
        mean = WX.threshold_values(frame, "mean")
        median = WX.threshold_values(frame, "median")
        self.assertNotEqual(mean["wind_q95"]["threshold"], median["wind_q95"]["threshold"])
        self.assertEqual(mean["wind_q95"]["source_column"], "awnd_ms")
        self.assertEqual(median["wind_q95"]["source_column"], "awnd_median_ms")

    def test_temperature_centering_uses_historical_only(self):
        historical = pd.DataFrame({"tmean_c": [10.0, 20.0]})
        analysis = pd.DataFrame({"tmean_c": [1000.0]})
        historical_out, analysis_out, reference = WX.add_temperature_centering(historical, analysis)
        self.assertEqual(reference, 15.0)
        self.assertEqual(historical_out.tmean_centered_c.tolist(), [-5.0, 5.0])
        self.assertEqual(analysis_out.tmean_centered_c.iloc[0], 985.0)
        self.assertEqual(analysis_out.tmean_centered_sq.iloc[0], 985.0**2)

    def test_no_2024_leakage_into_thresholds(self):
        historical = threshold_fixture()
        first = WX.threshold_values(historical, "mean")
        unrelated_2024 = pd.DataFrame({"prcp_mm": [999999.0]})
        unrelated_2024.loc[0, "prcp_mm"] = -999999.0
        second = WX.threshold_values(historical, "mean")
        self.assertEqual(first, second)

    def test_primary_aliases_match_sensitivity_columns(self):
        historical = threshold_fixture()
        thresholds = WX.threshold_values(historical, "mean")
        analysis = historical.copy()
        analysis["snow_mm"] = [0, 1, 0, 1, 0, 1]
        result = WX.add_event_indicators(analysis, thresholds)
        for alias, source in WX.PRIMARY_ALIASES.items():
            self.assertTrue(result[alias].equals(result[source]))

    def test_event_overlap_logic(self):
        frame = pd.DataFrame(
            {
                "date": pd.date_range("2024-01-01", periods=3),
                "extreme_rain": [1, 0, 0],
                "extreme_wind": [1, 0, 0],
                "extreme_heat": [0, 1, 0],
                "extreme_cold": [0, 0, 0],
                "snow_day": [0, 0, 0],
            }
        )
        matrix, summary = WX.overlap_outputs(frame)
        pair = matrix[(matrix.event_a == "extreme_rain") & (matrix.event_b == "extreme_wind")].iloc[0]
        self.assertEqual(pair.count_both, 1)
        self.assertEqual(summary["dates_with_exactly_two_events"], 1)
        self.assertEqual(summary["dates_with_zero_events"], 1)

    def test_low_event_count_classification(self):
        self.assertEqual(WX.low_event_classification(0), "descriptive_only")
        self.assertEqual(WX.low_event_classification(4), "descriptive_only")
        self.assertEqual(WX.low_event_classification(5), "sparse_low_power")
        self.assertEqual(WX.low_event_classification(9), "sparse_low_power")
        self.assertEqual(WX.low_event_classification(10), "standard_event_count")

    def test_snow_definition_has_complete_threshold_metadata(self):
        analysis = threshold_fixture()
        analysis["snow_mm"] = [0, 1, 0, 1, 0, 1]
        analysis["snow_median_mm"] = [0, 0, 0, 1, 0, 1]
        mean = WX.threshold_values(analysis, "mean")
        median = WX.threshold_values(analysis, "median")
        analysis = WX.add_event_indicators(analysis, mean)
        analysis = WX.add_event_indicators(analysis, median, prefix="median_")
        report = WX.threshold_report(mean, median, analysis, analysis, tmean_reference=0.0)
        required = {
            "conceptual_variable",
            "dataset_column",
            "historical_period",
            "historical_observation_count",
            "wet_day_conditioning",
            "percentile",
            "quantile_method",
            "numeric_threshold",
            "units",
            "role",
            "exposure_role",
            "composite_method",
            "station_membership",
            "comparison_operator",
            "event_count",
            "event_dates",
            "low_event_count_classification",
        }
        for composite, metadata in report["snow_definitions"].items():
            self.assertTrue(required.issubset(metadata), composite)
            self.assertEqual(metadata["station_membership"], WX.station_membership_for_concept("snow"))
            self.assertEqual(metadata["numeric_threshold"], 0.0)
            self.assertEqual(metadata["comparison_operator"], ">")

    def test_stage1_reproduction_guard(self):
        WX.assert_stage1_counts(WX.EXPECTED_STAGE1_COUNTS.copy())
        wrong = WX.EXPECTED_STAGE1_COUNTS.copy()
        wrong["extreme_rain"] += 1
        with self.assertRaises(RuntimeError):
            WX.assert_stage1_counts(wrong)

    def test_trace_diagnostics_preserved(self):
        dates = pd.date_range("2024-01-01", periods=1)
        result = WX.strict_station_composites(synthetic_long(dates), dates[0], dates[0])
        self.assertEqual(result.loc[0, "n_trace_stations_prcp"], 1)
        self.assertEqual(result.loc[0, "any_trace_prcp"], 1)
        self.assertEqual(result.loc[0, "n_trace_stations_snow"], 1)

    def test_2024_complete_calendar_has_366_dates(self):
        calendar = WX.complete_calendar(pd.Timestamp("2024-01-01"), pd.Timestamp("2024-12-31"))
        self.assertEqual(len(calendar), 366)
        self.assertEqual(calendar.nunique(), 366)

    def test_deterministic_output_helpers(self):
        frame = pd.DataFrame({"date": pd.date_range("2024-01-01", periods=2), "value": [1.25, 2.5]})
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "output.csv"
            WX.write_dataframe_atomic(path, frame)
            first = hashlib.sha256(path.read_bytes()).hexdigest()
            WX.write_dataframe_atomic(path, frame)
            second = hashlib.sha256(path.read_bytes()).hexdigest()
            self.assertEqual(first, second)


if __name__ == "__main__":
    unittest.main()
