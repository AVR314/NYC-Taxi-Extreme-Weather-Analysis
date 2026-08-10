from __future__ import annotations

import calendar
import importlib.util
import sys
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
MODULE_PATH = PROJECT_ROOT / "scripts" / "audit_noaa_station_candidates.py"


def load_module():
    spec = importlib.util.spec_from_file_location("noaa_station_audit_under_test", MODULE_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError(MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


AUDIT = load_module()


def dly_line(
    station_id: str,
    year: int,
    month: int,
    element: str,
    *,
    omitted: set[date] | None = None,
    quality_flagged: set[date] | None = None,
    traces: set[date] | None = None,
) -> str:
    omitted = omitted or set()
    quality_flagged = quality_flagged or set()
    traces = traces or set()
    blocks = []
    days_in_month = calendar.monthrange(year, month)[1]
    for day in range(1, 32):
        if day > days_in_month:
            blocks.append("-9999   ")
            continue
        current = date(year, month, day)
        if current in omitted:
            blocks.append("-9999   ")
            continue
        measurement = "T" if current in traces else " "
        quality = "X" if current in quality_flagged else " "
        blocks.append(f"{10:5d}{measurement}{quality}W")
    return f"{station_id}{year:04d}{month:02d}{element}{''.join(blocks)}"


def complete_station_text(*, awnd_omitted: set[date] | None = None) -> str:
    lines = []
    for year in AUDIT.YEARS:
        for month in range(1, 13):
            for variable in AUDIT.REQUIRED_VARIABLES:
                lines.append(
                    dly_line(
                        "USW00000001",
                        year,
                        month,
                        variable,
                        omitted=awnd_omitted if variable == "AWND" else None,
                    )
                )
    return "\n".join(lines) + "\n"


class NoaaStationAuditTests(unittest.TestCase):
    def test_station_batches_are_sorted_unique_and_bounded(self):
        station_ids = [f"USW{i:08d}" for i in range(80, -1, -1)] + ["USW00000001"]
        batches = AUDIT.station_batches(station_ids)

        self.assertEqual(sum(map(len, batches)), 81)
        self.assertTrue(all(len(batch) <= AUDIT.STATIONS_PER_API_REQUEST for batch in batches))
        self.assertEqual([item for batch in batches for item in batch], sorted(set(station_ids)))

    def test_spatial_roles_distinguish_the_three_airport_directions(self):
        laguardia = AUDIT.StationMetadata(
            "USW00014732", 40.7794, -73.8803, 3.4, "NY", "LAGUARDIA AP", "US"
        )
        jfk = AUDIT.StationMetadata(
            "USW00094789", 40.6392, -73.7639, 3.4, "NY", "JFK INTL AP", "US"
        )
        newark = AUDIT.StationMetadata(
            "USW00014734", 40.6825, -74.1694, 2.1, "NJ", "NEWARK", "US"
        )

        self.assertEqual(AUDIT.spatial_role(laguardia, 7.5), "northern/eastern NYC")
        self.assertEqual(AUDIT.spatial_role(jfk, 23.3), "southern/eastern NYC")
        self.assertEqual(AUDIT.spatial_role(newark, 20.0), "western metro")

    def test_fixed_width_station_metadata_accepts_latin1_name(self):
        line = (
            f"{'USW00000001':<11} {40.7800:8.4f} {-73.9700:9.4f} "
            f"{10.0:6.1f} {'NY':2} {'CAFÉ STATION':<30}"
        )
        stations = AUDIT.parse_station_metadata(line)
        self.assertEqual(len(stations), 1)
        self.assertEqual(stations[0].name, "CAFÉ STATION")

    def test_great_circle_and_radius_filtering(self):
        central = AUDIT.StationMetadata(
            "USW00094728",
            AUDIT.REFERENCE_LATITUDE,
            AUDIT.REFERENCE_LONGITUDE,
            42.7,
            "NY",
            "NY CITY CENTRAL PARK",
            "US",
        )
        far = AUDIT.StationMetadata(
            "USW00000002", 41.5, -73.96925, 10.0, "NY", "FAR", "US"
        )
        self.assertAlmostEqual(
            AUDIT.haversine_km(
                central.latitude,
                central.longitude,
                central.latitude,
                central.longitude,
            ),
            0.0,
        )
        candidates = AUDIT.stations_within_radius([far, central])
        self.assertEqual([item["metadata"].station_id for item in candidates], [central.station_id])

    def test_complete_calendar_includes_both_leap_years(self):
        values = AUDIT.complete_calendar()
        self.assertEqual(len(values), 3653)
        self.assertEqual(values[0], date(2015, 1, 1))
        self.assertEqual(values[-1], date(2024, 12, 31))
        self.assertIn(date(2016, 2, 29), values)
        self.assertIn(date(2024, 2, 29), values)

    def test_annual_completeness_and_hard_threshold(self):
        start = date(2021, 1, 1)
        all_days = [start + timedelta(days=index) for index in range(365)]
        passing = {
            value: AUDIT.Observation(10, "", "", "W") for value in all_days[:329]
        }
        failing = {
            value: AUDIT.Observation(10, "", "", "W") for value in all_days[:328]
        }
        pass_summary = AUDIT.annual_variable_summary(passing, 2021)
        fail_summary = AUDIT.annual_variable_summary(failing, 2021)
        self.assertGreaterEqual(
            pass_summary["completeness"], AUDIT.MINIMUM_ANNUAL_COMPLETENESS
        )
        self.assertLess(
            fail_summary["completeness"], AUDIT.MINIMUM_ANNUAL_COMPLETENESS
        )

    def test_quality_flag_is_excluded_from_clean_valid_count(self):
        observations = {
            date(2022, 1, 1): AUDIT.Observation(10, "", "", "W"),
            date(2022, 1, 2): AUDIT.Observation(10, "", "X", "W"),
        }
        summary = AUDIT.annual_variable_summary(observations, 2022)
        self.assertEqual(summary["valid_numeric_observations"], 1)
        self.assertEqual(summary["quality_flagged_observations"], 1)
        self.assertEqual(summary["missing_observations"], 363)

    def test_trace_is_preserved_as_clean_observation(self):
        observations = {
            date(2022, 1, 1): AUDIT.Observation(0, "T", "", "W"),
        }
        summary = AUDIT.annual_variable_summary(observations, 2022)
        self.assertEqual(summary["valid_numeric_observations"], 1)
        self.assertEqual(summary["trace_observations"], 1)

    def test_api_csv_attributes_preserve_trace_and_quality_flags(self):
        with tempfile.TemporaryDirectory(prefix="noaa_api_fixture_") as directory:
            path = Path(directory) / "fixture.csv"
            path.write_text(
                "STATION,DATE,PRCP,PRCP_ATTRIBUTES,AWND,AWND_ATTRIBUTES\n"
                'USW00000001,2024-01-01,0,"T,,W,2400",25,",X,W"\n',
                encoding="utf-8",
            )
            parsed = AUDIT.parse_api_csv_files([path], {"USW00000001"})
        station = parsed["USW00000001"]
        prcp = station["observations"]["PRCP"][date(2024, 1, 1)]
        awnd = station["observations"]["AWND"][date(2024, 1, 1)]
        self.assertEqual(prcp.measurement_flag, "T")
        self.assertEqual(prcp.quality_flag, "")
        self.assertEqual(awnd.quality_flag, "X")

    def test_one_variable_year_failure_prevents_full_eligibility(self):
        omitted = {
            date(2020, 1, 1) + timedelta(days=index) for index in range(38)
        }
        station = AUDIT.StationMetadata(
            "USW00000001", 40.78, -73.97, 10.0, "NY", "SYNTHETIC", "US"
        )
        inventory = {
            station.station_id: {
                variable: (1900, 2025) for variable in AUDIT.REQUIRED_VARIABLES
            }
        }
        result = AUDIT.station_audit(
            station, 0.2, complete_station_text(awnd_omitted=omitted), inventory
        )
        self.assertEqual(result["eligibility_class"], "VARIABLE-SPECIFIC")
        self.assertNotIn("AWND", result["variable_specific_eligible_variables"])
        self.assertTrue(
            any(reason.startswith("AWND 2020") for reason in result["failure_reasons"])
        )

    def test_complete_station_is_preferred(self):
        station = AUDIT.StationMetadata(
            "USW00000001", 40.78, -73.97, 10.0, "NY", "SYNTHETIC", "US"
        )
        inventory = {
            station.station_id: {
                variable: (1900, 2025) for variable in AUDIT.REQUIRED_VARIABLES
            }
        }
        result = AUDIT.station_audit(station, 0.2, complete_station_text(), inventory)
        self.assertEqual(result["eligibility_class"], "PREFERRED")
        self.assertEqual(result["failure_reasons"], [])

    def test_classification_is_deterministic(self):
        station = AUDIT.StationMetadata(
            "USW00000001", 40.78, -73.97, 10.0, "NY", "SYNTHETIC", "US"
        )
        inventory = {
            station.station_id: {
                variable: (1900, 2025) for variable in AUDIT.REQUIRED_VARIABLES
            }
        }
        text = complete_station_text()
        first = AUDIT.station_audit(station, 0.2, text, inventory)
        second = AUDIT.station_audit(station, 0.2, text, inventory)
        self.assertEqual(first, second)


if __name__ == "__main__":
    unittest.main()
