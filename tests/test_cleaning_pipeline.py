"""Offline tests for the prespecified cleaning and daily aggregation pipeline."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq


PROJECT_ROOT = Path(__file__).resolve().parents[1]
MODULE_PATH = PROJECT_ROOT / "scripts" / "build_clean_taxi_daily.py"


def load_pipeline_module():
    spec = importlib.util.spec_from_file_location("cleaning_pipeline_under_test", MODULE_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError(MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


PIPELINE = load_pipeline_module()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


SCHEMA = pa.schema(
    [
        ("VendorID", pa.int32()),
        ("tpep_pickup_datetime", pa.timestamp("us")),
        ("tpep_dropoff_datetime", pa.timestamp("us")),
        ("passenger_count", pa.int64()),
        ("trip_distance", pa.float64()),
        ("RatecodeID", pa.int64()),
        ("store_and_fwd_flag", pa.string()),
        ("PULocationID", pa.int32()),
        ("DOLocationID", pa.int32()),
        ("payment_type", pa.int64()),
        ("fare_amount", pa.float64()),
        ("extra", pa.float64()),
        ("mta_tax", pa.float64()),
        ("tip_amount", pa.float64()),
        ("tolls_amount", pa.float64()),
        ("improvement_surcharge", pa.float64()),
        ("total_amount", pa.float64()),
        ("congestion_surcharge", pa.float64()),
        ("Airport_fee", pa.float64()),
    ]
)


def trip(
    pickup: str,
    dropoff: str,
    *,
    passenger_count=1,
    distance=1.0,
    payment_type=1,
    fare=10.0,
    tip=1.0,
    total=15.0,
    pu=1,
    do=2,
):
    provider_missing = payment_type == 0
    return {
        "VendorID": 2,
        "tpep_pickup_datetime": datetime.fromisoformat(pickup),
        "tpep_dropoff_datetime": datetime.fromisoformat(dropoff),
        "passenger_count": passenger_count,
        "trip_distance": distance,
        "RatecodeID": None if provider_missing else 1,
        "store_and_fwd_flag": None if provider_missing else "N",
        "PULocationID": pu,
        "DOLocationID": do,
        "payment_type": payment_type,
        "fare_amount": fare,
        "extra": 0.0,
        "mta_tax": 0.5,
        "tip_amount": tip,
        "tolls_amount": 0.0,
        "improvement_surcharge": 1.0,
        "total_amount": total,
        "congestion_surcharge": None if provider_missing else 2.5,
        "Airport_fee": None if provider_missing else 0.0,
    }


class CleaningPipelineIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory(prefix="cleaning_pipeline_test_")
        cls.root = Path(cls.temporary.name)
        raw_dir = cls.root / "data" / "raw" / "taxi"
        raw_dir.mkdir(parents=True)
        report_dir = cls.root / "reports" / "data_validation"
        processed_dir = cls.root / "data" / "processed"
        spec_path = cls.root / "docs" / "final_cleaning_specification.md"
        spec_path.parent.mkdir(parents=True)
        spec_path.write_text("synthetic frozen specification\n", encoding="utf-8")
        tip_decision_path = cls.root / "docs" / "final_tip_estimand_decision.md"
        tip_decision_path.write_text(
            "synthetic frozen tip-estimand decision\n", encoding="utf-8"
        )

        duplicate = trip(
            "2024-01-01 10:00:00",
            "2024-01-01 10:10:00",
            passenger_count=None,
        )
        january_rows = [
            duplicate,
            duplicate.copy(),
            trip("2024-02-01 08:00:00", "2024-02-01 08:10:00", distance=2),
            trip(
                "2024-01-02 10:00:00",
                "2024-01-02 09:59:00",
                distance=3,
                tip=0,
            ),
            trip(
                "2024-01-02 11:00:00",
                "2024-01-02 11:20:00",
                distance=0,
                tip=1,
            ),
            trip(
                "2024-01-02 12:00:00",
                "2024-01-02 12:30:00",
                distance=4,
                tip=10,
                total=-5,
            ),
            trip(
                "2024-01-03 09:00:00",
                "2024-01-03 09:10:00",
                passenger_count=None,
                distance=5,
                payment_type=0,
                fare=15,
                tip=0,
                total=30,
            ),
            trip(
                "2024-01-03 10:00:00",
                "2024-01-03 10:10:00",
                passenger_count=2,
                distance=6,
                fare=20,
                tip=0,
                total=30,
            ),
            trip(
                "2024-01-03 11:00:00",
                "2024-01-03 11:10:00",
                passenger_count=2,
                distance=7,
                fare=20,
                tip=-1,
                total=30,
            ),
            trip(
                "2024-01-03 12:00:00",
                "2024-01-03 12:10:00",
                passenger_count=2,
                distance=8,
                fare=0,
                tip=0,
                total=5,
            ),
            trip("2023-12-31 23:00:00", "2023-12-31 23:10:00"),
        ]
        february_rows = [
            trip(
                "2024-12-31 23:55:00",
                "2025-01-01 00:05:00",
                passenger_count=3,
                distance=9,
                fare=30,
                tip=3,
                total=40,
            ),
            trip(
                "2024-01-02 13:00:00",
                "2024-01-02 13:10:00",
                distance=2.5,
                fare=20,
                tip=40,
                total=25,
            ),
            trip("2024-01-04 08:00:00", "2024-01-04 12:00:00", distance=10),
            trip("2024-01-04 13:00:00", "2024-01-04 13:15:00", distance=150),
            trip(
                "2024-01-04 14:00:00",
                "2024-01-04 14:15:00",
                distance=12,
                total=600,
            ),
            trip(
                "2024-01-04 15:00:00",
                "2024-01-04 15:15:00",
                passenger_count=0,
                distance=13,
            ),
            trip(
                "2024-01-04 16:00:00",
                "2024-01-04 16:15:00",
                distance=14,
                fare=0.1,
                tip=10,
                total=12,
            ),
        ]
        cls.paths = (
            raw_dir / "yellow_tripdata_2024-01.parquet",
            raw_dir / "yellow_tripdata_2024-02.parquet",
        )
        pq.write_table(pa.Table.from_pylist(january_rows, schema=SCHEMA), cls.paths[0])
        pq.write_table(pa.Table.from_pylist(february_rows, schema=SCHEMA), cls.paths[1])
        manifest = {
            "manifest_version": 2,
            "files": [],
        }
        for index, path in enumerate(cls.paths, 1):
            digest = sha256_file(path)
            manifest["files"].append(
                {
                    "dataset": f"synthetic_{index}",
                    "local_relative_path": path.relative_to(cls.root).as_posix(),
                    "row_count": pq.ParquetFile(path).metadata.num_rows,
                    "sha256": digest,
                    "acquisition_sha256": digest,
                    "validated_sha256": digest,
                }
            )
        manifest_path = cls.root / "data_manifest.json"
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        config = PIPELINE.PipelineConfig(
            project_root=cls.root,
            input_paths=cls.paths,
            manifest_path=manifest_path,
            specification_path=spec_path,
            tip_decision_path=tip_decision_path,
            processed_dir=processed_dir,
            report_dir=report_dir,
            expected_raw_rows=18,
            expected_primary_rows=16,
            expected_stage1_rows=9,
            expected_stage1_monthly=None,
            expected_spec_sha256=sha256_file(spec_path),
            expected_tip_decision_sha256=sha256_file(tip_decision_path),
            memory_limit="512MB",
            threads=1,
        )
        cls.result = PIPELINE.run_pipeline(config)
        cls.primary = pq.read_table(
            processed_dir / "taxi_daily_primary_2024.parquet"
        ).to_pylist()
        cls.primary_by_date = {str(row["date"]): row for row in cls.primary}
        cls.stage1 = json.loads(
            (report_dir / "stage1_strict_reproduction.json").read_text(
                encoding="utf-8"
            )
        )
        cls.attrition = json.loads(
            (report_dir / "final_cleaning_attrition.json").read_text(
                encoding="utf-8"
            )
        )
        cls.tip_gate = json.loads(
            (report_dir / "tip_influence_gate.json").read_text(encoding="utf-8")
        )
        cls.tip_implementation = json.loads(
            (report_dir / "final_tip_estimand_implementation.json").read_text(
                encoding="utf-8"
            )
        )

    @classmethod
    def tearDownClass(cls):
        cls.temporary.cleanup()

    def test_pickup_year_boundary_and_null_safe_exact_deduplication(self):
        general = self.result["general_sample"]
        self.assertEqual(general["raw_rows"], 18)
        self.assertEqual(general["out_of_year_pickup_failures"], 1)
        self.assertEqual(general["exact_duplicate_excess_rows"], 1)
        self.assertEqual(general["remaining_primary_demand_rows"], 16)

    def test_wrong_nominal_month_uses_actual_pickup_date(self):
        self.assertEqual(self.primary_by_date["2024-02-01"]["daily_trips"], 1)

    def test_legitimate_cross_boundary_dropoff_is_retained(self):
        row = self.primary_by_date["2024-12-31"]
        self.assertEqual(row["daily_trips"], 1)
        self.assertEqual(row["n_duration_eligible"], 1)
        self.assertAlmostEqual(row["avg_duration_min"], 10.0)

    def test_invalid_outcomes_do_not_change_demand_or_each_other(self):
        row = self.primary_by_date["2024-01-02"]
        self.assertEqual(row["daily_trips"], 4)
        self.assertEqual(row["n_duration_eligible"], 3)
        self.assertEqual(row["n_distance_eligible"], 3)
        self.assertEqual(row["n_total_amount_eligible"], 3)

    def test_payment_zero_is_retained_for_demand(self):
        row = self.primary_by_date["2024-01-03"]
        self.assertEqual(row["daily_trips"], 4)
        self.assertEqual(row["daily_trips_excluding_payment_type_0"], 3)

    def test_card_tip_eligibility_negative_zero_and_nonpositive_fare(self):
        row = self.primary_by_date["2024-01-03"]
        self.assertEqual(row["n_card_tip_eligible"], 1)
        self.assertEqual(row["avg_tip_pct_card_candidate"], 0.0)
        self.assertEqual(row["avg_tip_pct_card_diagnostic"], 0.0)
        self.assertEqual(row["median_tip_pct_card"], 0.0)
        self.assertEqual(row["tip_pct_card_ratio"], 0.0)
        self.assertEqual(row["sum_card_tip_amount"], 0.0)
        self.assertEqual(row["sum_card_fare_amount"], 20.0)
        details = self.attrition["outcome_specific"]["card_tip_candidate"]
        self.assertEqual(details["negative_tip_failures_after_positive_fare"], 1)
        self.assertEqual(details["marginal_negative_tip_rows"], 1)
        self.assertEqual(details["nonpositive_fare_failures"], 1)
        self.assertEqual(details["marginal_nonpositive_fare_rows"], 1)
        self.assertEqual(details["nonpositive_fare_and_negative_tip_overlap"], 0)

    def test_primary_ratio_of_sums_components_and_diagnostic_mean(self):
        row = self.primary_by_date["2024-01-02"]
        self.assertEqual(row["n_card_tip_eligible"], 4)
        self.assertAlmostEqual(row["sum_card_tip_amount"], 51.0)
        self.assertAlmostEqual(row["sum_card_fare_amount"], 50.0)
        self.assertAlmostEqual(row["tip_pct_card_ratio"], 102.0)
        self.assertAlmostEqual(
            row["tip_pct_card_ratio"],
            100.0 * row["sum_card_tip_amount"] / row["sum_card_fare_amount"],
        )
        self.assertAlmostEqual(row["avg_tip_pct_card_diagnostic"], 77.5)
        self.assertEqual(
            row["avg_tip_pct_card_candidate"],
            row["avg_tip_pct_card_diagnostic"],
        )
        self.assertNotEqual(
            row["tip_pct_card_ratio"], row["avg_tip_pct_card_diagnostic"]
        )

    def test_robustness_median_uses_combined_underlying_trips(self):
        row = self.primary_by_date["2024-01-02"]
        # Underlying percentages span both source files: 0, 10, 100, 200.
        self.assertAlmostEqual(row["median_tip_pct_card"], 55.0)
        # Source-file medians are 10 and 200; their median would be 105.
        self.assertNotAlmostEqual(row["median_tip_pct_card"], 105.0)

    def test_signed_tip_sensitivity_includes_negative_tip_only(self):
        row = self.primary_by_date["2024-01-03"]
        self.assertEqual(row["n_card_tip_eligible"], 1)
        self.assertEqual(row["n_card_tip_signed_eligible"], 2)
        self.assertAlmostEqual(row["tip_pct_card_ratio_signed_sensitivity"], -2.5)
        # The fare-zero trip is excluded from both primary and signed samples.
        self.assertEqual(row["sum_card_fare_amount"], 20.0)

    def test_tip_implementation_report_records_formulas_and_checks(self):
        report = self.tip_implementation
        self.assertEqual(report["estimands"]["primary"]["column"], "tip_pct_card_ratio")
        self.assertEqual(
            report["estimands"]["robustness"]["column"], "median_tip_pct_card"
        )
        checks = report["validation_checks"]
        self.assertTrue(checks["all_daily_primary_fare_sums_positive"])
        self.assertEqual(checks["maximum_primary_formula_absolute_error"], 0.0)
        self.assertTrue(
            checks["deprecated_candidate_alias_equals_diagnostic_exactly"]
        )
        self.assertFalse(report["safety"]["inferential_model_run"])
        self.assertFalse(report["safety"]["weather_model_run"])

    def test_outcome_specific_denominators_and_combined_medians(self):
        row = self.primary_by_date["2024-01-02"]
        self.assertAlmostEqual(row["median_duration_min"], 20.0)
        self.assertAlmostEqual(row["median_trip_distance"], 3.0)
        self.assertAlmostEqual(row["median_total_amount"], 15.0)

    def test_existing_non_tip_daily_outputs_remain_unchanged(self):
        row = self.primary_by_date["2024-01-02"]
        self.assertEqual(row["daily_trips"], 4)
        self.assertEqual(row["n_duration_eligible"], 3)
        self.assertEqual(row["n_distance_eligible"], 3)
        self.assertEqual(row["n_total_amount_eligible"], 3)
        self.assertAlmostEqual(row["median_duration_min"], 20.0)
        self.assertAlmostEqual(row["median_trip_distance"], 3.0)
        self.assertAlmostEqual(row["median_total_amount"], 15.0)

    def test_stage1_strict_cascade_order_and_monthly_counts(self):
        self.assertEqual(self.stage1["observed_total"], 9)
        remaining = [
            item["rows_remaining"] for item in self.stage1["sequential_attrition"]
        ]
        self.assertEqual(remaining, [17, 17, 16, 15, 13, 11, 11, 10, 9])
        monthly = {
            item["source_month"]: item["retained_rows"]
            for item in self.stage1["month_by_source_file"]
        }
        self.assertEqual(monthly, {"01": 6, "02": 3})
        self.assertFalse(self.stage1["deduplication_applied"])

    def test_tip_influence_gate_detects_extreme_tiny_fare_ratio(self):
        self.assertEqual(self.tip_gate["tip_gate_status"], "requires_human_review")
        self.assertEqual(self.tip_gate["trip_tip_pct"]["maximum"], 10000.0)
        self.assertGreater(
            self.tip_gate["trip_tip_pct_exceedance"]["1000"]["count"], 0
        )

    def test_pipeline_never_imports_or_loads_pandas(self):
        source = MODULE_PATH.read_text(encoding="utf-8")
        self.assertNotIn("import pandas", source)
        self.assertNotIn("pd.read_parquet", source)
        self.assertNotIn("pandas.read_parquet", source)
        self.assertFalse(
            self.attrition["performance"]["full_annual_pandas_load_used"]
        )


if __name__ == "__main__":
    unittest.main()
