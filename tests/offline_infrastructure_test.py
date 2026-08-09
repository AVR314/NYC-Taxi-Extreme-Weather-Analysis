"""Offline controlled tests for acquisition/validation infrastructure.

All fixture data and generated reports live in TemporaryDirectory instances.
The test never calls the network and never writes to the production data paths.
"""

from __future__ import annotations

import copy
import hashlib
import importlib.util
import json
import sys
import tempfile
import types
import unittest
from unittest import mock
from pathlib import Path

import pandas as pd


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


PYARROW_INSTALLED = importlib.util.find_spec("pyarrow") is not None
DUCKDB_INSTALLED = importlib.util.find_spec("duckdb") is not None


def install_missing_dependency_stubs() -> None:
    """Permit pandas-only validator tests without pretending Arrow/DuckDB work."""
    if not DUCKDB_INSTALLED:
        sys.modules["duckdb"] = types.ModuleType("duckdb")
    if not PYARROW_INSTALLED:
        pyarrow = types.ModuleType("pyarrow")
        pyarrow.__path__ = []
        compute = types.ModuleType("pyarrow.compute")
        parquet = types.ModuleType("pyarrow.parquet")
        sys.modules["pyarrow"] = pyarrow
        sys.modules["pyarrow.compute"] = compute
        sys.modules["pyarrow.parquet"] = parquet


DOWNLOAD = load_module(
    "offline_download_raw_data",
    PROJECT_ROOT / "scripts" / "download_raw_data.py",
)
install_missing_dependency_stubs()
VALIDATE = load_module(
    "offline_validate_raw_data",
    PROJECT_ROOT / "scripts" / "validate_raw_data.py",
)

HAS_PYARROW = PYARROW_INSTALLED and hasattr(
    sys.modules.get("pyarrow.parquet"), "ParquetFile"
)
HAS_DUCKDB = DUCKDB_INSTALLED and hasattr(
    sys.modules.get("duckdb"), "connect"
)


def finish(result):
    return VALIDATE.finish_result(result)


def make_zone_frame(location_ids=(1, 2, 3), include_service_zone=True):
    data = {
        "LocationID": list(location_ids),
        "Borough": ["Manhattan"] * len(location_ids),
        "Zone": [f"Zone {index}" for index in range(len(location_ids))],
    }
    if include_service_zone:
        data["service_zone"] = ["Yellow Zone"] * len(location_ids)
    return pd.DataFrame(data)


def make_weather_frame() -> pd.DataFrame:
    calendar = pd.date_range("2015-01-01", "2024-12-31", freq="D")
    return pd.DataFrame(
        {
            "STATION": "USW00094728",
            "DATE": calendar.strftime("%Y-%m-%d"),
            "LATITUDE": 40.77898,
            "LONGITUDE": -73.96925,
            "ELEVATION": 42.7,
            "NAME": "NY CITY CENTRAL PARK, NY US",
            "PRCP": 0,
            "AWND": 25,
            "TMAX": 200,
            "TMIN": 100,
            "SNOW": 0,
            "PRCP_ATTRIBUTES": ",,W,",
            "AWND_ATTRIBUTES": ",,W,",
            "TMAX_ATTRIBUTES": ",,W,",
            "TMIN_ATTRIBUTES": ",,W,",
            "SNOW_ATTRIBUTES": ",,W,",
        }
    )


def validate_weather_frame(frame: pd.DataFrame, directory: Path):
    path = directory / "USW00094728.csv"
    frame.to_csv(path, index=False)
    result = VALIDATE.new_result()
    VALIDATE.validate_weather(path, result)
    return finish(result)


class ZoneLookupTests(unittest.TestCase):
    def validate_frame(self, frame: pd.DataFrame):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "taxi_zone_lookup.csv"
            frame.to_csv(path, index=False)
            result = VALIDATE.new_result()
            VALIDATE.validate_zone_lookup(path, result)
            return finish(result)

    def test_valid_lookup_passes(self):
        self.assertEqual(self.validate_frame(make_zone_frame())["validation_status"], "passed")

    def test_literal_categories_are_preserved_and_empty_field_is_missing(self):
        frame = pd.DataFrame(
            [
                {
                    "LocationID": 264,
                    "Borough": "Unknown",
                    "Zone": "N/A",
                    "service_zone": "N/A",
                },
                {
                    "LocationID": 265,
                    "Borough": "N/A",
                    "Zone": "Outside of NYC",
                    "service_zone": "N/A",
                },
                {
                    "LocationID": 266,
                    "Borough": "Queens",
                    "Zone": None,
                    "service_zone": "Boro Zone",
                },
            ]
        )
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "taxi_zone_lookup.csv"
            frame.to_csv(path, index=False)
            parsed = VALIDATE.read_zone_lookup_csv(path)
            result = VALIDATE.new_result()
            VALIDATE.validate_zone_lookup(path, result)
            result = finish(result)

        self.assertEqual(parsed.loc[0, "Borough"], "Unknown")
        self.assertEqual(parsed.loc[0, "Zone"], "N/A")
        self.assertEqual(parsed.loc[0, "service_zone"], "N/A")
        self.assertEqual(parsed.loc[1, "Borough"], "N/A")
        self.assertEqual(parsed.loc[1, "Zone"], "Outside of NYC")
        self.assertEqual(parsed.loc[1, "service_zone"], "N/A")
        self.assertTrue(pd.isna(parsed.loc[2, "Zone"]))
        self.assertEqual(
            result["checks"]["missing_values"]["details"],
            {"LocationID": 0, "Borough": 0, "Zone": 1, "service_zone": 0},
        )

    def test_duplicate_location_id_fails(self):
        self.assertEqual(
            self.validate_frame(make_zone_frame((1, 1, 2)))["validation_status"],
            "failed",
        )

    def test_noninteger_location_id_fails(self):
        self.assertEqual(
            self.validate_frame(make_zone_frame((1, 2.5, 3)))["validation_status"],
            "failed",
        )

    def test_missing_required_column_fails(self):
        self.assertEqual(
            self.validate_frame(make_zone_frame(include_service_zone=False))["validation_status"],
            "failed",
        )


class WeatherTests(unittest.TestCase):
    def test_complete_raw_units_pass(self):
        with tempfile.TemporaryDirectory() as directory:
            result = validate_weather_frame(make_weather_frame(), Path(directory))
        self.assertEqual(result["validation_status"], "passed")
        self.assertEqual(
            result["checks"]["calendar_coverage_2015_2024"]["details"]["expected_total_dates"],
            3653,
        )

    def test_missing_calendar_date_warns(self):
        frame = make_weather_frame()
        frame = frame.loc[frame["DATE"] != "2019-06-01"]
        with tempfile.TemporaryDirectory() as directory:
            result = validate_weather_frame(frame, Path(directory))
        self.assertEqual(result["validation_status"], "passed_with_warnings")
        self.assertIn(
            "2019-06-01",
            result["checks"]["calendar_coverage_2015_2024"]["details"]["missing_calendar_dates"],
        )

    def test_missing_awnd_includes_measurement_date(self):
        frame = make_weather_frame()
        frame.loc[frame["DATE"] == "2020-05-05", "AWND"] = None
        with tempfile.TemporaryDirectory() as directory:
            result = validate_weather_frame(frame, Path(directory))
        details = result["checks"]["AWND_missing_days"]["details"]
        self.assertEqual(result["validation_status"], "passed_with_warnings")
        self.assertIn("2020-05-05", details["dates"])

    def test_annual_completeness_below_90_percent_fails(self):
        frame = make_weather_frame()
        dates = pd.to_datetime(frame["DATE"])
        indices = frame.index[(dates.dt.year == 2018)][:40]
        frame.loc[indices, "AWND"] = None
        with tempfile.TemporaryDirectory() as directory:
            result = validate_weather_frame(frame, Path(directory))
        self.assertEqual(result["validation_status"], "failed")

    def test_preferred_overall_threshold_warns_without_hard_failure(self):
        frame = make_weather_frame()
        dates = pd.to_datetime(frame["DATE"])
        for year in range(2015, 2025):
            indices = frame.index[dates.dt.year == year][:20]
            frame.loc[indices, "AWND"] = None
        with tempfile.TemporaryDirectory() as directory:
            result = validate_weather_frame(frame, Path(directory))
        self.assertEqual(result["validation_status"], "passed_with_warnings")
        self.assertFalse(result["errors"])

    def test_tmin_above_tmax_fails(self):
        frame = make_weather_frame()
        frame.loc[0, "TMIN"] = 300
        with tempfile.TemporaryDirectory() as directory:
            result = validate_weather_frame(frame, Path(directory))
        self.assertEqual(result["validation_status"], "failed")

    def test_negative_precipitation_fails(self):
        frame = make_weather_frame()
        frame.loc[0, "PRCP"] = -1
        with tempfile.TemporaryDirectory() as directory:
            result = validate_weather_frame(frame, Path(directory))
        self.assertEqual(result["validation_status"], "failed")

    def test_negative_wind_fails(self):
        frame = make_weather_frame()
        frame.loc[0, "AWND"] = -1
        with tempfile.TemporaryDirectory() as directory:
            result = validate_weather_frame(frame, Path(directory))
        self.assertEqual(result["validation_status"], "failed")

    def test_missing_snow_remains_missing(self):
        frame = make_weather_frame()
        frame.loc[0, "SNOW"] = None
        with tempfile.TemporaryDirectory() as directory:
            result = validate_weather_frame(frame, Path(directory))
        snow = result["checks"]["weather_completeness"]["details"]["overall"]["SNOW"]
        self.assertEqual(snow["missing_days"], 1)
        self.assertTrue(
            result["checks"]["weather_completeness"]["details"][
                "SNOW_missing_values_were_not_replaced_with_zero"
            ]
        )

    def test_wrong_station_fails(self):
        frame = make_weather_frame()
        frame["STATION"] = "USW00000000"
        with tempfile.TemporaryDirectory() as directory:
            result = validate_weather_frame(frame, Path(directory))
        self.assertEqual(result["validation_status"], "failed")

    def test_quality_flags_and_traces_are_preserved(self):
        frame = make_weather_frame()
        frame.loc[0, "PRCP_ATTRIBUTES"] = ",X,W,"
        frame.loc[1, "PRCP_ATTRIBUTES"] = "T,,W,"
        frame.loc[2, "SNOW_ATTRIBUTES"] = "T,,W,"
        with tempfile.TemporaryDirectory() as directory:
            result = validate_weather_frame(frame, Path(directory))
        details = result["checks"]["NOAA_quality_attributes"]["details"]
        self.assertEqual(result["validation_status"], "passed_with_warnings")
        self.assertEqual(details["PRCP"]["quality_flagged_rows"], 1)
        self.assertEqual(details["PRCP"]["trace_rows"], 1)
        self.assertEqual(details["SNOW"]["trace_rows"], 1)

    def test_already_converted_metric_representation_fails(self):
        frame = make_weather_frame()
        frame["TMAX"] = 20.0
        frame["TMIN"] = 10.0
        frame["AWND"] = 2.5
        frame["PRCP"] = 1.0
        with tempfile.TemporaryDirectory() as directory:
            result = validate_weather_frame(frame, Path(directory))
        self.assertEqual(result["validation_status"], "failed")
        self.assertEqual(
            result["checks"]["weather_unit_representation"]["status"], "failed"
        )


class HashAndReportTests(unittest.TestCase):
    def test_identity_states(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "fixture.bin"
            path.write_bytes(b"original")
            digest = hashlib.sha256(b"original").hexdigest()

            manual = VALIDATE.new_result()
            self.assertTrue(VALIDATE.assess_file_identity(path, None, manual))
            self.assertEqual(manual["file_identity_status"], "manually_supplied_unrecorded")

            matching_entry = {
                "byte_origin": "downloaded",
                "acquisition_sha256": digest,
                "acquisition_file_size": len(b"original"),
                "retrieval_timestamp": "2026-01-01T00:00:00+00:00",
            }
            matching = VALIDATE.new_result()
            self.assertTrue(VALIDATE.assess_file_identity(path, matching_entry, matching))
            self.assertEqual(matching["file_identity_status"], "downloaded_and_unchanged")

            path.write_bytes(b"modified")
            modified = VALIDATE.new_result()
            self.assertFalse(VALIDATE.assess_file_identity(path, matching_entry, modified))
            self.assertEqual(finish(modified)["validation_status"], "failed")

            path.write_bytes(b"original")
            wrong_size = dict(matching_entry, acquisition_file_size=999)
            mismatch = VALIDATE.new_result()
            self.assertFalse(VALIDATE.assess_file_identity(path, wrong_size, mismatch))
            self.assertEqual(finish(mismatch)["validation_status"], "failed")

    def test_report_manifest_link_hash_size_and_determinism(self):
        original_root = VALIDATE.PROJECT_ROOT
        original_manifest = VALIDATE.MANIFEST_PATH
        original_reports = VALIDATE.REPORT_DIRECTORY
        original_now = VALIDATE.utc_now
        try:
            with tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                path = root / "data" / "raw" / "metadata" / "fixture.csv"
                path.parent.mkdir(parents=True)
                make_zone_frame().to_csv(path, index=False)
                digest, size = VALIDATE.calculate_sha256(path)
                seed_entry = {
                    "dataset": "synthetic_zone",
                    "byte_origin": "downloaded",
                    "acquisition_sha256": digest,
                    "acquisition_file_size": size,
                    "sha256": digest,
                    "file_size": size,
                    "retrieval_timestamp": "2026-01-01T00:00:00+00:00",
                    "requested_url": "https://example.invalid/offline-fixture",
                }
                seed_manifest = {"manifest_version": 2, "files": [seed_entry]}

                VALIDATE.PROJECT_ROOT = root
                VALIDATE.MANIFEST_PATH = root / "data_manifest.json"
                VALIDATE.REPORT_DIRECTORY = root / "reports" / "data_validation"
                VALIDATE.utc_now = lambda: "2026-02-03T04:05:06+00:00"
                spec = VALIDATE.ValidationSpec(
                    dataset="synthetic_zone",
                    label="Synthetic Zone",
                    organization="Offline Test",
                    requested_url="https://example.invalid/offline-fixture",
                    path=path,
                    source_format="synthetic CSV",
                    unit_convention="not applicable",
                    dataset_version="fixture-v1",
                    kind="zone",
                )

                report_bytes = []
                for _ in range(2):
                    manifest = copy.deepcopy(seed_manifest)
                    result = VALIDATE.new_result()
                    self.assertTrue(
                        VALIDATE.assess_file_identity(path, manifest["files"][0], result)
                    )
                    VALIDATE.validate_zone_lookup(path, result)
                    result["warnings"].append("preserved synthetic warning")
                    result["errors"].append("preserved synthetic error")
                    report_path = VALIDATE.persist_validation(spec, result, manifest)
                    report_bytes.append(report_path.read_bytes())

                    report = json.loads(report_path.read_text(encoding="utf-8"))
                    written_manifest = json.loads(
                        VALIDATE.MANIFEST_PATH.read_text(encoding="utf-8")
                    )
                    entry = written_manifest["files"][0]
                    self.assertEqual(entry["validation_report"], "reports/data_validation/synthetic_zone.validation.json")
                    self.assertEqual(report["current_sha256"], digest)
                    self.assertEqual(report["current_file_size"], size)
                    self.assertIn("preserved synthetic warning", report["warnings"])
                    self.assertIn("preserved synthetic error", report["errors"])
                self.assertEqual(report_bytes[0], report_bytes[1])
        finally:
            VALIDATE.PROJECT_ROOT = original_root
            VALIDATE.MANIFEST_PATH = original_manifest
            VALIDATE.REPORT_DIRECTORY = original_reports
            VALIDATE.utc_now = original_now


class DownloaderHelperTests(unittest.TestCase):
    def test_error_payload_rejection(self):
        cases = [
            ("text/html", b"<html>error</html>"),
            ("application/xml", b"<?xml version='1.0'?><error/>"),
            ("application/json", b'{"error": "bad"}'),
            ("text/plain", b"Access denied"),
        ]
        for content_type, payload in cases:
            with self.subTest(content_type=content_type):
                with self.assertRaises(RuntimeError):
                    DOWNLOAD.reject_error_payload(content_type, payload)

    def test_csv_structural_validation(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "lookup.csv"
            make_zone_frame().to_csv(path, index=False)
            details = DOWNLOAD.validate_csv_structure(
                path, frozenset(DOWNLOAD.ZONE_REQUIRED_COLUMNS)
            )
            self.assertEqual(details["row_count"], 3)
            path.write_text("wrong,header\n1,2\n", encoding="utf-8")
            with self.assertRaises(RuntimeError):
                DOWNLOAD.validate_csv_structure(
                    path, frozenset(DOWNLOAD.ZONE_REQUIRED_COLUMNS)
                )

    def test_timeout_and_irrelevant_arguments_rejected_without_network(self):
        spec = DOWNLOAD.build_spec("zone", None, None)
        with self.assertRaises(ValueError):
            DOWNLOAD.download(spec, overwrite=False, timeout=0)
        with self.assertRaises(ValueError):
            DOWNLOAD.build_spec("zone", 2024, 1)

    def test_safe_cleanup(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "temporary.part"
            path.write_bytes(b"fixture")
            self.assertTrue(DOWNLOAD.safe_unlink(path, "offline test"))
            self.assertFalse(path.exists())

    def test_manifest_failure_rolls_back_overwrite(self):
        original_manifest_path = DOWNLOAD.MANIFEST_PATH
        try:
            with tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                destination = root / "raw.csv"
                temporary = root / "download.part"
                destination.write_bytes(b"old bytes")
                temporary.write_bytes(b"new bytes")
                DOWNLOAD.MANIFEST_PATH = root / "data_manifest.json"
                DOWNLOAD.MANIFEST_PATH.write_text(
                    json.dumps({"manifest_version": 2, "files": []}), encoding="utf-8"
                )
                with self.assertRaises(TypeError):
                    DOWNLOAD.promote_with_manifest_transaction(
                        temporary,
                        destination,
                        {"not_json_serializable": {1, 2, 3}},
                        overwrite=True,
                    )
                self.assertEqual(destination.read_bytes(), b"old bytes")
                self.assertEqual(
                    json.loads(DOWNLOAD.MANIFEST_PATH.read_text(encoding="utf-8")),
                    {"manifest_version": 2, "files": []},
                )
        finally:
            DOWNLOAD.MANIFEST_PATH = original_manifest_path

    @unittest.skipUnless(HAS_PYARROW, "PyArrow is not installed in the offline environment")
    def test_parquet_structural_validation(self):
        import pyarrow as pa
        import pyarrow.parquet as pq

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "fixture.parquet"
            table = pa.table(
                {
                    "tpep_pickup_datetime": [pd.Timestamp("2024-01-01 00:00:00")],
                    "tpep_dropoff_datetime": [pd.Timestamp("2024-01-01 00:05:00")],
                    "passenger_count": [1.0],
                    "trip_distance": [1.0],
                    "PULocationID": [1],
                    "DOLocationID": [2],
                    "fare_amount": [10.0],
                    "tip_amount": [2.0],
                    "total_amount": [12.0],
                    "payment_type": [1],
                }
            )
            pq.write_table(table, path)
            details = DOWNLOAD.validate_parquet_structure(
                path, frozenset(DOWNLOAD.TAXI_REQUIRED_COLUMNS)
            )
            self.assertEqual(details["row_count"], 1)


class TaxiRuntimeTests(unittest.TestCase):
    @unittest.skipUnless(
        HAS_PYARROW and HAS_DUCKDB,
        "Pinned PyArrow and DuckDB dependencies are unavailable offline",
    )
    def test_synthetic_taxi_parquet_runtime(self):
        import pyarrow as pa
        import pyarrow.parquet as pq

        original_values = {
            "PROJECT_ROOT": VALIDATE.PROJECT_ROOT,
            "MANIFEST_PATH": VALIDATE.MANIFEST_PATH,
            "REPORT_DIRECTORY": VALIDATE.REPORT_DIRECTORY,
            "ZONE_LOOKUP_PATH": VALIDATE.ZONE_LOOKUP_PATH,
            "TAXI_BATCH_SIZE": VALIDATE.TAXI_BATCH_SIZE,
        }
        try:
            with tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                taxi_path = root / "data" / "raw" / "taxi" / "yellow_tripdata_2024-01.parquet"
                zone_path = root / "data" / "raw" / "metadata" / "taxi_zone_lookup.csv"
                taxi_path.parent.mkdir(parents=True)
                zone_path.parent.mkdir(parents=True)
                make_zone_frame().to_csv(zone_path, index=False)

                rows = [
                    {
                        "tpep_pickup_datetime": pd.Timestamp("2024-01-10 10:00:00"),
                        "tpep_dropoff_datetime": pd.Timestamp("2024-01-10 10:10:00"),
                        "passenger_count": 1.0,
                        "trip_distance": 2.0,
                        "PULocationID": 1.0,
                        "DOLocationID": 2.0,
                        "fare_amount": 12.0,
                        "tip_amount": 2.0,
                        "total_amount": 14.0,
                        "payment_type": 1.0,
                    },
                    {
                        "tpep_pickup_datetime": pd.Timestamp("2024-02-01 00:10:00"),
                        "tpep_dropoff_datetime": pd.Timestamp("2024-02-01 00:20:00"),
                        "passenger_count": 1.0,
                        "trip_distance": 1.0,
                        "PULocationID": 1.0,
                        "DOLocationID": 2.0,
                        "fare_amount": 8.0,
                        "tip_amount": 1.0,
                        "total_amount": 9.0,
                        "payment_type": 1.0,
                    },
                    {
                        "tpep_pickup_datetime": pd.Timestamp("2024-01-31 23:59:00"),
                        "tpep_dropoff_datetime": pd.Timestamp("2024-02-01 00:01:00"),
                        "passenger_count": 1.0,
                        "trip_distance": 0.5,
                        "PULocationID": 2.0,
                        "DOLocationID": 3.0,
                        "fare_amount": 6.0,
                        "tip_amount": 1.0,
                        "total_amount": 7.0,
                        "payment_type": 1.0,
                    },
                    {
                        "tpep_pickup_datetime": pd.Timestamp("2024-01-15 12:00:00"),
                        "tpep_dropoff_datetime": pd.Timestamp("2024-01-15 12:05:00"),
                        "passenger_count": None,
                        "trip_distance": 1.0,
                        "PULocationID": 1.0,
                        "DOLocationID": 2.0,
                        "fare_amount": 7.0,
                        "tip_amount": 0.0,
                        "total_amount": 7.0,
                        "payment_type": 2.0,
                    },
                    {
                        "tpep_pickup_datetime": pd.Timestamp("2024-01-20 09:00:00"),
                        "tpep_dropoff_datetime": pd.Timestamp("2024-01-20 08:59:00"),
                        "passenger_count": -1.0,
                        "trip_distance": -2.0,
                        "PULocationID": 2.5,
                        "DOLocationID": 999.0,
                        "fare_amount": -3.0,
                        "tip_amount": -1.0,
                        "total_amount": -4.0,
                        "payment_type": 1.0,
                    },
                    {
                        "tpep_pickup_datetime": pd.Timestamp("2024-01-05 10:00:00"),
                        "tpep_dropoff_datetime": pd.Timestamp("2024-01-06 11:00:00"),
                        "passenger_count": 8.0,
                        "trip_distance": 150.0,
                        "PULocationID": 1.0,
                        "DOLocationID": 2.0,
                        "fare_amount": 1500.0,
                        "tip_amount": 1200.0,
                        "total_amount": 2700.0,
                        "payment_type": 0.0,
                    },
                    {
                        "tpep_pickup_datetime": pd.Timestamp("2023-12-31 23:00:00"),
                        "tpep_dropoff_datetime": pd.Timestamp("2023-12-31 23:10:00"),
                        "passenger_count": 1.0,
                        "trip_distance": 1.0,
                        "PULocationID": 1.0,
                        "DOLocationID": 2.0,
                        "fare_amount": 8.0,
                        "tip_amount": 1.0,
                        "total_amount": 9.0,
                        "payment_type": 1.0,
                    },
                    {
                        "tpep_pickup_datetime": pd.Timestamp("2025-12-31 23:00:00"),
                        "tpep_dropoff_datetime": pd.Timestamp("2025-12-31 23:10:00"),
                        "passenger_count": 1.0,
                        "trip_distance": 1.0,
                        "PULocationID": 1.0,
                        "DOLocationID": 2.0,
                        "fare_amount": 8.0,
                        "tip_amount": 1.0,
                        "total_amount": 9.0,
                        "payment_type": 7.0,
                    },
                ]
                rows.append(dict(rows[0]))
                composite_duplicate = dict(rows[0])
                composite_duplicate["passenger_count"] = 2.0
                rows.append(composite_duplicate)
                nonfinite = dict(rows[2])
                nonfinite["tpep_pickup_datetime"] = pd.Timestamp("2024-01-25 13:00:00")
                nonfinite["tpep_dropoff_datetime"] = pd.Timestamp("2024-01-25 13:05:00")
                nonfinite["fare_amount"] = float("inf")
                rows.append(nonfinite)

                table = pa.Table.from_pandas(pd.DataFrame(rows), preserve_index=False)
                pq.write_table(table, taxi_path, row_group_size=3)
                taxi_hash, taxi_size = VALIDATE.calculate_sha256(taxi_path)
                zone_hash, zone_size = VALIDATE.calculate_sha256(zone_path)
                manifest = {
                    "manifest_version": 2,
                    "files": [
                        {
                            "dataset": "nyc_tlc_taxi_zone_lookup",
                            "validation_status": "passed",
                            "validated_sha256": zone_hash,
                            "validated_file_size": zone_size,
                        },
                        {
                            "dataset": "nyc_tlc_yellow_taxi_2024_01",
                            "byte_origin": "downloaded",
                            "acquisition_sha256": taxi_hash,
                            "acquisition_file_size": taxi_size,
                            "sha256": taxi_hash,
                            "file_size": taxi_size,
                            "retrieval_timestamp": "2026-01-01T00:00:00+00:00",
                        },
                    ],
                }

                VALIDATE.PROJECT_ROOT = root
                VALIDATE.MANIFEST_PATH = root / "data_manifest.json"
                VALIDATE.REPORT_DIRECTORY = root / "reports" / "data_validation"
                VALIDATE.ZONE_LOOKUP_PATH = zone_path
                VALIDATE.TAXI_BATCH_SIZE = 3
                spec = VALIDATE.ValidationSpec(
                    dataset="nyc_tlc_yellow_taxi_2024_01",
                    label="Synthetic January Taxi",
                    organization="Offline Test",
                    requested_url="https://example.invalid/offline-fixture",
                    path=taxi_path,
                    source_format="synthetic Parquet",
                    unit_convention="synthetic",
                    dataset_version="fixture-v1",
                    kind="taxi",
                    year=2024,
                    month=1,
                )
                result = VALIDATE.new_result()
                self.assertTrue(
                    VALIDATE.assess_file_identity(taxi_path, manifest["files"][1], result)
                )
                with mock.patch.object(
                    VALIDATE.pd,
                    "read_parquet",
                    side_effect=AssertionError("full-file pandas load is forbidden"),
                ):
                    VALIDATE.validate_taxi(spec, result, manifest)
                report_path = VALIDATE.persist_validation(spec, result, manifest)
                report = json.loads(report_path.read_text(encoding="utf-8"))

                checks = report["checks"]
                self.assertEqual(
                    checks["streamed_row_count"]["details"],
                    {
                        "metadata_rows": 11,
                        "processed_rows": 11,
                        "batch_size": 3,
                        "number_of_batches": 4,
                    },
                )

                boundaries = checks["nominal_month_boundaries"]["details"]
                self.assertEqual(boundaries["pickup_records_outside_nominal_month"], 3)
                self.assertEqual(
                    boundaries["dropoffs_in_immediately_following_month_cross_boundary_diagnostic"],
                    2,
                )
                self.assertEqual(
                    boundaries["pickup"],
                    {
                        "inside_nominal_month": 8,
                        "in_another_month_of_analysis_year": 1,
                        "before_analysis_year": 1,
                        "after_analysis_year": 1,
                        "outside_nominal_month_total": 3,
                        "exact_out_of_month_dates": {
                            "2023-12-31": 1,
                            "2024-02-01": 1,
                            "2025-12-31": 1,
                        },
                    },
                )
                self.assertEqual(
                    boundaries["dropoff"],
                    {
                        "inside_nominal_month": 7,
                        "next_month_boundary_dropoffs": 2,
                        "nominal_month_pickups_dropping_off_just_after_month_end": 1,
                        "before_nominal_month": 1,
                        "before_analysis_year": 1,
                        "beyond_expected_immediate_boundary": 1,
                        "exact_anomalous_dates": {
                            "2023-12-31": 1,
                            "2025-12-31": 1,
                        },
                    },
                )

                self.assertEqual(
                    checks["duration_diagnostics"]["details"]["minimum_seconds"],
                    -60,
                )
                self.assertEqual(
                    checks["duration_diagnostics"]["details"]["maximum_seconds"],
                    90_000,
                )
                self.assertEqual(
                    checks["duration_diagnostics"]["details"]["nonpositive_count"],
                    1,
                )
                self.assertEqual(
                    checks["duration_diagnostics"]["details"]["over_24_hours_count"],
                    1,
                )

                distance = checks["distance_diagnostics"]["details"]
                self.assertEqual(distance["negative_count"], 1)
                self.assertEqual(distance["zero_count"], 0)
                self.assertEqual(distance["over_100_miles_count"], 1)
                self.assertEqual(distance["minimum"], -2)
                self.assertEqual(distance["maximum"], 150)

                monetary = checks["monetary_diagnostics"]["details"]
                self.assertEqual(
                    monetary["fare_amount"],
                    {
                        "negative_count": 1,
                        "zero_count": 0,
                        "absolute_value_over_1000_count": 1,
                        "minimum": -3,
                        "maximum": 1500,
                        "diagnostic_absolute_threshold": 1000.0,
                    },
                )
                self.assertEqual(
                    monetary["tip_amount"],
                    {
                        "negative_count": 1,
                        "zero_count": 1,
                        "absolute_value_over_1000_count": 1,
                        "minimum": -1,
                        "maximum": 1200,
                        "diagnostic_absolute_threshold": 1000.0,
                    },
                )
                self.assertEqual(
                    monetary["total_amount"],
                    {
                        "negative_count": 1,
                        "zero_count": 0,
                        "absolute_value_over_1000_count": 1,
                        "minimum": -4,
                        "maximum": 2700,
                        "diagnostic_absolute_threshold": 1000.0,
                    },
                )

                passenger = checks["passenger_count_diagnostics"]["details"]
                self.assertEqual(passenger["missing_count"], 1)
                self.assertEqual(
                    passenger["observed_value_distribution"],
                    {"-1": 1, "1": 7, "2": 1, "8": 1},
                )
                self.assertEqual(passenger["outside_0_6_count"], 2)
                self.assertEqual(passenger["unexpected_values"], {"-1": 1, "8": 1})

                payment = checks["payment_type_diagnostics"]["details"]
                self.assertEqual(
                    payment["observed_value_distribution"],
                    {"0": 1, "1": 8, "2": 1, "7": 1},
                )
                self.assertEqual(payment["payment_type_zero_count"], 1)
                self.assertEqual(payment["unexpected_code_count"], 2)
                self.assertEqual(payment["unexpected_codes"], {"0": 1, "7": 1})

                duplicates = checks["duplicate_detection"]["details"]
                self.assertEqual(
                    duplicates["full_row"],
                    {
                        "duplicate_groups": 1,
                        "rows_participating": 2,
                        "excess_rows": 1,
                    },
                )
                self.assertEqual(
                    duplicates["composite_key"],
                    {
                        "duplicate_groups": 1,
                        "rows_participating": 3,
                        "excess_rows": 2,
                    },
                )

                self.assertEqual(
                    checks["invalid_numerical_values"]["details"]["non_finite"]["fare_amount"],
                    1,
                )
                location = checks["zone_lookup_compatibility"]["details"]
                self.assertEqual(
                    location["invalid_format_counts"],
                    {"PULocationID": 1, "DOLocationID": 0},
                )
                self.assertEqual(location["unmatched_pickup_row_count"], 0)
                self.assertEqual(location["unmatched_pickup_distinct_ids"], [])
                self.assertEqual(location["unmatched_dropoff_row_count"], 1)
                self.assertEqual(location["unmatched_dropoff_distinct_ids"], [999])

                performance = checks["performance_metadata"]["details"]
                self.assertEqual(performance["parquet_metadata_row_count"], 11)
                self.assertEqual(performance["streamed_row_count"], 11)
                self.assertEqual(performance["row_group_count"], 4)
                self.assertEqual(performance["batch_size"], 3)
                self.assertEqual(performance["number_of_batches"], 4)
                self.assertEqual(performance["duckdb_memory_limit"], "1GB")
                self.assertEqual(performance["duckdb_threads"], 2)
                self.assertFalse(performance["full_file_pandas_load_used"])
        finally:
            for name, value in original_values.items():
                setattr(VALIDATE, name, value)


if __name__ == "__main__":
    unittest.main(verbosity=2)
