"""Build prespecified 2024 NYC Yellow Taxi daily datasets without inference.

The frozen source of truth is docs/final_cleaning_specification.md. The annual
Parquet collection is queried directly with DuckDB under a fixed memory limit;
the full annual dataset is never loaded into pandas or copied to a processed
trip-level file.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import platform
import tempfile
import threading
import time
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Iterable

import duckdb
import pyarrow
import pyarrow.parquet as pq


PIPELINE_VERSION = "1.0.0"
TIP_ESTIMAND_IMPLEMENTATION_VERSION = "1.0.0"
ANALYSIS_YEAR = 2024
MEMORY_LIMIT = "2GB"
DUCKDB_THREADS = 1
EXPECTED_SPEC_SHA256 = (
    "47fe37bdbd47b529ce91072edf5f111bedaf4afbc8bd84458cf1814a3ca74cab"
)
EXPECTED_TIP_DECISION_SHA256 = (
    "e4d1070d876f06423198947787c0f4ddb116ee4c0bb999a972e095e0d3a72810"
)
EXPECTED_RAW_ROWS = 41_169_720
EXPECTED_PRIMARY_ROWS = 41_169_660
EXPECTED_STAGE1_ROWS = 39_119_562

EXPECTED_STAGE1_MONTHLY = {
    "01": 2_826_816,
    "02": 2_856_552,
    "03": 3_386_644,
    "04": 3_361_741,
    "05": 3_564_134,
    "06": 3_377_823,
    "07": 2_931_229,
    "08": 2_826_075,
    "09": 3_432_624,
    "10": 3_625_994,
    "11": 3_462_344,
    "12": 3_467_586,
}

RAW_COLUMNS = [
    "VendorID",
    "tpep_pickup_datetime",
    "tpep_dropoff_datetime",
    "passenger_count",
    "trip_distance",
    "RatecodeID",
    "store_and_fwd_flag",
    "PULocationID",
    "DOLocationID",
    "payment_type",
    "fare_amount",
    "extra",
    "mta_tax",
    "tip_amount",
    "tolls_amount",
    "improvement_surcharge",
    "total_amount",
    "congestion_surcharge",
    "Airport_fee",
]

TIP_QUANTILE_PERCENTAGES = [
    0,
    0.1,
    1,
    5,
    25,
    50,
    75,
    95,
    99,
    99.5,
    99.9,
    99.99,
    100,
]
TIP_THRESHOLDS = [50, 100, 200, 500, 1000]


@dataclass(frozen=True)
class PipelineConfig:
    project_root: Path
    input_paths: tuple[Path, ...]
    manifest_path: Path
    specification_path: Path
    tip_decision_path: Path
    processed_dir: Path
    report_dir: Path
    expected_raw_rows: int | None = EXPECTED_RAW_ROWS
    expected_primary_rows: int | None = EXPECTED_PRIMARY_ROWS
    expected_stage1_rows: int | None = EXPECTED_STAGE1_ROWS
    expected_stage1_monthly: dict[str, int] | None = None
    expected_spec_sha256: str | None = EXPECTED_SPEC_SHA256
    expected_tip_decision_sha256: str | None = EXPECTED_TIP_DECISION_SHA256
    external_test_result: dict[str, Any] | None = None
    memory_limit: str = MEMORY_LIMIT
    threads: int = DUCKDB_THREADS


class PeakDirectorySampler:
    """Sample temporary-directory size without claiming an exact peak."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.peak_bytes = 0
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def _measure(self) -> None:
        size = 0
        for path in self.root.rglob("*"):
            try:
                if path.is_file():
                    size += path.stat().st_size
            except FileNotFoundError:
                pass
        self.peak_bytes = max(self.peak_bytes, size)

    def _run(self) -> None:
        while not self._stop.wait(0.25):
            self._measure()

    def __enter__(self) -> "PeakDirectorySampler":
        self._thread.start()
        return self

    def __exit__(self, *_: object) -> None:
        self._stop.set()
        self._thread.join()
        self._measure()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(8 * 1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def write_json_atomic(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=path.name + ".", suffix=".tmp", dir=path.parent
    )
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary_name, path)
    except Exception:
        try:
            os.unlink(temporary_name)
        except FileNotFoundError:
            pass
        raise


def json_safe(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(key): json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_safe(item) for item in value]
    if isinstance(value, float) and (math.isnan(value) or math.isinf(value)):
        return None
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return value


def rows_as_dicts(
    connection: duckdb.DuckDBPyConnection,
    sql: str,
    parameters: Iterable[Any] | None = None,
) -> list[dict[str, Any]]:
    cursor = connection.execute(sql, list(parameters or []))
    names = [description[0] for description in cursor.description]
    return [dict(zip(names, row)) for row in cursor.fetchall()]


def scalar(
    connection: duckdb.DuckDBPyConnection,
    sql: str,
    parameters: Iterable[Any] | None = None,
) -> Any:
    return connection.execute(sql, list(parameters or [])).fetchone()[0]


def manifest_entries(manifest_path: Path) -> list[dict[str, Any]]:
    content = json.loads(manifest_path.read_text(encoding="utf-8"))
    entries = content.get("files")
    if not isinstance(entries, list):
        raise ValueError(f"Manifest has no files list: {manifest_path}")
    return entries


def verify_input_integrity(config: PipelineConfig) -> dict[str, Any]:
    if len(config.input_paths) == 0:
        raise ValueError("At least one Parquet input is required")
    entries = manifest_entries(config.manifest_path)
    by_relative = {str(item.get("local_relative_path")): item for item in entries}
    files: list[dict[str, Any]] = []
    total_rows = 0
    total_bytes = 0
    for path in config.input_paths:
        if not path.is_file():
            raise FileNotFoundError(path)
        try:
            relative = path.resolve().relative_to(config.project_root.resolve()).as_posix()
        except ValueError:
            relative = path.name
        entry = by_relative.get(relative)
        if entry is None:
            entry = next(
                (
                    item
                    for item in entries
                    if Path(str(item.get("local_relative_path", ""))).name == path.name
                ),
                None,
            )
        if entry is None:
            raise RuntimeError(f"No manifest entry for {path}")
        current_hash = sha256_file(path)
        expected_hashes = {
            key: entry.get(key)
            for key in ("sha256", "acquisition_sha256", "validated_sha256")
            if entry.get(key)
        }
        mismatches = {
            key: expected
            for key, expected in expected_hashes.items()
            if str(expected).lower() != current_hash
        }
        if mismatches:
            raise RuntimeError(
                f"Raw hash mismatch for {path.name}: {mismatches}; current={current_hash}"
            )
        metadata = pq.ParquetFile(path).metadata
        rows = metadata.num_rows
        size = path.stat().st_size
        if entry.get("row_count") is not None and int(entry["row_count"]) != rows:
            raise RuntimeError(f"Manifest row-count mismatch for {path.name}")
        total_rows += rows
        total_bytes += size
        files.append(
            {
                "path": relative,
                "sha256": current_hash,
                "file_size_bytes": size,
                "parquet_metadata_rows": rows,
            }
        )
    if config.expected_raw_rows is not None and total_rows != config.expected_raw_rows:
        raise RuntimeError(
            f"Raw row count mismatch: expected {config.expected_raw_rows:,}, "
            f"found {total_rows:,}"
        )
    specification_hash = sha256_file(config.specification_path)
    if (
        config.expected_spec_sha256 is not None
        and specification_hash != config.expected_spec_sha256.lower()
    ):
        raise RuntimeError(
            "Frozen cleaning specification hash mismatch: "
            f"expected {config.expected_spec_sha256}, found {specification_hash}"
        )
    tip_decision_hash = sha256_file(config.tip_decision_path)
    if (
        config.expected_tip_decision_sha256 is not None
        and tip_decision_hash != config.expected_tip_decision_sha256.lower()
    ):
        raise RuntimeError(
            "Frozen tip-estimand decision hash mismatch: "
            f"expected {config.expected_tip_decision_sha256}, "
            f"found {tip_decision_hash}"
        )
    return {
        "files": files,
        "file_count": len(files),
        "total_raw_rows": total_rows,
        "total_raw_bytes": total_bytes,
        "specification_sha256": specification_hash,
        "tip_decision_sha256": tip_decision_hash,
    }


def sql_path_list(paths: Iterable[Path]) -> str:
    quoted = ["'" + str(path.resolve()).replace("'", "''") + "'" for path in paths]
    return "[" + ",".join(quoted) + "]"


def full_struct(alias: str = "") -> str:
    prefix = alias + "." if alias else ""
    return ", ".join(f"{column}:={prefix}{column}" for column in RAW_COLUMNS)


def qualified_columns(alias: str = "") -> str:
    prefix = alias + "." if alias else ""
    return ", ".join(prefix + column for column in RAW_COLUMNS)


def create_source_views(
    connection: duckdb.DuckDBPyConnection, config: PipelineConfig
) -> None:
    paths = sql_path_list(config.input_paths)
    connection.execute(
        f"""
        CREATE VIEW annual_raw AS
        SELECT * EXCLUDE(filename, file_row_number),
               filename,
               file_row_number,
               regexp_extract(filename, '2024-(\\d{{2}})\\.parquet$', 1)
                   AS source_month
        FROM read_parquet(
            {paths}, filename=true, file_row_number=true, union_by_name=true
        )
        """
    )
    connection.execute(
        """
        CREATE VIEW in_year AS
        SELECT *
        FROM annual_raw
        WHERE tpep_pickup_datetime >= TIMESTAMP '2024-01-01 00:00:00'
          AND tpep_pickup_datetime <  TIMESTAMP '2025-01-01 00:00:00'
        """
    )


def create_exact_deduplication(
    connection: duckdb.DuckDBPyConnection,
) -> dict[str, int]:
    raw_struct = full_struct()
    aliased_struct = full_struct("a")
    partition_columns = qualified_columns("a")
    connection.execute(
        f"""
        CREATE TEMP TABLE duplicate_candidate_hashes AS
        SELECT candidate_hash
        FROM (
            SELECT hash(struct_pack({raw_struct})) AS candidate_hash,
                   count(*) AS row_count
            FROM in_year
            GROUP BY candidate_hash
        )
        WHERE row_count > 1
        """
    )
    connection.execute(
        f"""
        CREATE TEMP TABLE exact_duplicate_excess AS
        SELECT filename, file_row_number
        FROM (
            SELECT a.filename,
                   a.file_row_number,
                   row_number() OVER (
                       PARTITION BY {partition_columns}
                       ORDER BY a.source_month, a.filename, a.file_row_number
                   ) AS duplicate_rank
            FROM in_year a
            JOIN duplicate_candidate_hashes h
              ON hash(struct_pack({aliased_struct})) = h.candidate_hash
        )
        WHERE duplicate_rank > 1
        """
    )
    connection.execute(
        """
        CREATE VIEW primary_general AS
        SELECT i.*
        FROM in_year i
        ANTI JOIN exact_duplicate_excess e
          ON e.filename = i.filename
         AND e.file_row_number = i.file_row_number
        """
    )
    in_year_rows = int(scalar(connection, "SELECT count(*) FROM in_year"))
    duplicate_excess = int(
        scalar(connection, "SELECT count(*) FROM exact_duplicate_excess")
    )
    primary_rows = int(scalar(connection, "SELECT count(*) FROM primary_general"))
    return {
        "in_year_rows": in_year_rows,
        "out_of_year_pickup_failures": int(
            scalar(connection, "SELECT count(*) FROM annual_raw")
        )
        - in_year_rows,
        "exact_duplicate_excess_rows": duplicate_excess,
        "primary_general_rows": primary_rows,
    }


def create_enriched_view(connection: duckdb.DuckDBPyConnection) -> None:
    connection.execute(
        """
        CREATE VIEW primary_enriched AS
        SELECT *,
               CAST(tpep_pickup_datetime AS DATE) AS date,
               extract(epoch FROM (
                   tpep_dropoff_datetime - tpep_pickup_datetime
               )) / 60.0 AS duration_min,
               (
                   tpep_dropoff_datetime IS NOT NULL
                   AND isfinite(extract(epoch FROM (
                       tpep_dropoff_datetime - tpep_pickup_datetime
                   )) / 60.0)
                   AND extract(epoch FROM (
                       tpep_dropoff_datetime - tpep_pickup_datetime
                   )) / 60.0 > 0
                   AND extract(epoch FROM (
                       tpep_dropoff_datetime - tpep_pickup_datetime
                   )) / 60.0 <= 180
               ) AS duration_eligible,
               (
                   trip_distance IS NOT NULL
                   AND isfinite(trip_distance)
                   AND trip_distance > 0
                   AND trip_distance <= 100
               ) AS distance_eligible,
               (
                   total_amount IS NOT NULL
                   AND isfinite(total_amount)
                   AND total_amount >= 0.01
                   AND total_amount <= 500
               ) AS total_amount_eligible,
               (
                   passenger_count IS NOT NULL
                   AND isfinite(passenger_count::DOUBLE)
                   AND passenger_count >= 1
                   AND passenger_count <= 8
               ) AS passenger_eligible,
               (
                   payment_type = 1
                   AND fare_amount IS NOT NULL
                   AND isfinite(fare_amount)
                   AND fare_amount > 0
                   AND tip_amount IS NOT NULL
                   AND isfinite(tip_amount)
                   AND tip_amount >= 0
               ) AS card_tip_eligible,
               (
                   payment_type = 1
                   AND fare_amount IS NOT NULL
                   AND isfinite(fare_amount)
                   AND fare_amount > 0
                   AND tip_amount IS NOT NULL
                   AND isfinite(tip_amount)
               ) AS card_tip_signed_eligible
        FROM primary_general
        """
    )


def create_primary_daily(connection: duckdb.DuckDBPyConnection) -> None:
    connection.execute(
        """
        CREATE TEMP TABLE daily_primary AS
        SELECT date,
               count(*) AS daily_trips,
               avg(duration_min) FILTER (WHERE duration_eligible)
                   AS avg_duration_min,
               count(*) FILTER (WHERE duration_eligible)
                   AS n_duration_eligible,
               median(duration_min) FILTER (WHERE duration_eligible)
                   AS median_duration_min,
               avg(trip_distance) FILTER (WHERE distance_eligible)
                   AS avg_trip_distance,
               count(*) FILTER (WHERE distance_eligible)
                   AS n_distance_eligible,
               median(trip_distance) FILTER (WHERE distance_eligible)
                   AS median_trip_distance,
               avg(total_amount) FILTER (WHERE total_amount_eligible)
                   AS avg_total_amount,
               count(*) FILTER (WHERE total_amount_eligible)
                   AS n_total_amount_eligible,
               median(total_amount) FILTER (WHERE total_amount_eligible)
                   AS median_total_amount,
               100.0 * sum(tip_amount) FILTER (WHERE card_tip_eligible)
                   / sum(fare_amount) FILTER (WHERE card_tip_eligible)
                   AS tip_pct_card_ratio,
               median(100.0 * tip_amount / fare_amount)
                   FILTER (WHERE card_tip_eligible)
                   AS median_tip_pct_card,
               avg(100.0 * tip_amount / fare_amount)
                   FILTER (WHERE card_tip_eligible)
                   AS avg_tip_pct_card_diagnostic,
               sum(tip_amount) FILTER (WHERE card_tip_eligible)
                   AS sum_card_tip_amount,
               sum(fare_amount) FILTER (WHERE card_tip_eligible)
                   AS sum_card_fare_amount,
               avg(100.0 * tip_amount / fare_amount)
                   FILTER (WHERE card_tip_eligible)
                   AS avg_tip_pct_card_candidate,
               count(*) FILTER (WHERE card_tip_eligible)
                   AS n_card_tip_eligible,
               100.0 * sum(tip_amount) FILTER (WHERE card_tip_signed_eligible)
                   / sum(fare_amount) FILTER (WHERE card_tip_signed_eligible)
                   AS tip_pct_card_ratio_signed_sensitivity,
               count(*) FILTER (WHERE card_tip_signed_eligible)
                   AS n_card_tip_signed_eligible,
               count(*) FILTER (WHERE payment_type <> 0)
                   AS daily_trips_excluding_payment_type_0,
               avg(duration_min) FILTER (
                   WHERE isfinite(duration_min)
                     AND duration_min >= 1 AND duration_min <= 180
               ) AS avg_duration_min_stage1_sensitivity,
               count(*) FILTER (
                   WHERE isfinite(duration_min)
                     AND duration_min >= 1 AND duration_min <= 180
               ) AS n_duration_stage1_sensitivity,
               avg(duration_min) FILTER (
                   WHERE isfinite(duration_min)
                     AND duration_min > 0 AND duration_min <= 360
               ) AS avg_duration_min_360_sensitivity,
               count(*) FILTER (
                   WHERE isfinite(duration_min)
                     AND duration_min > 0 AND duration_min <= 360
               ) AS n_duration_360_sensitivity,
               median(trip_distance) FILTER (
                   WHERE isfinite(trip_distance) AND trip_distance > 0
               ) AS median_trip_distance_all_positive,
               count(*) FILTER (
                   WHERE isfinite(trip_distance) AND trip_distance > 0
               ) AS n_distance_all_positive,
               avg(total_amount) FILTER (
                   WHERE isfinite(total_amount)
                     AND total_amount > 0 AND total_amount <= 1000
               ) AS avg_total_amount_1000_sensitivity,
               count(*) FILTER (
                   WHERE isfinite(total_amount)
                     AND total_amount > 0 AND total_amount <= 1000
               ) AS n_total_amount_1000_sensitivity,
               avg(total_amount) FILTER (
                   WHERE isfinite(total_amount) AND abs(total_amount) <= 500
               ) AS avg_total_amount_signed_sensitivity,
               count(*) FILTER (
                   WHERE isfinite(total_amount) AND abs(total_amount) <= 500
               ) AS n_total_amount_signed_sensitivity
        FROM primary_enriched
        GROUP BY date
        ORDER BY date
        """
    )


def stage1_conditions() -> list[tuple[str, str]]:
    conditions: list[tuple[str, str]] = [
        (
            "pickup_in_2024",
            "tpep_pickup_datetime >= TIMESTAMP '2024-01-01' "
            "AND tpep_pickup_datetime < TIMESTAMP '2025-01-01'",
        ),
        (
            "dropoff_in_original_boundary",
            "tpep_dropoff_datetime >= TIMESTAMP '2024-01-01' "
            "AND tpep_dropoff_datetime < TIMESTAMP '2025-01-02'",
        ),
        ("dropoff_after_pickup", "tpep_dropoff_datetime > tpep_pickup_datetime"),
        (
            "duration_1_180_min",
            "extract(epoch FROM (tpep_dropoff_datetime - "
            "tpep_pickup_datetime))/60.0 BETWEEN 1 AND 180",
        ),
        ("distance_0_1_100_miles", "trip_distance BETWEEN 0.1 AND 100"),
        ("total_amount_0_01_500", "total_amount BETWEEN 0.01 AND 500"),
        ("fare_amount_0_500", "fare_amount BETWEEN 0 AND 500"),
        ("tip_amount_0_200", "tip_amount BETWEEN 0 AND 200"),
        (
            "passenger_missing_or_1_8",
            "passenger_count IS NULL OR passenger_count BETWEEN 1 AND 8",
        ),
    ]
    return conditions


def create_stage1_strict(
    connection: duckdb.DuckDBPyConnection,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    cumulative: list[str] = []
    select_items = ["count(*) AS raw_rows"]
    for name, condition in stage1_conditions():
        cumulative.append(f"({condition})")
        select_items.append(
            f"count(*) FILTER (WHERE {' AND '.join(cumulative)}) AS {name}"
        )
    counts = rows_as_dicts(
        connection, "SELECT " + ", ".join(select_items) + " FROM annual_raw"
    )[0]
    attrition: list[dict[str, Any]] = []
    previous = int(counts["raw_rows"])
    for name, _ in stage1_conditions():
        remaining = int(counts[name])
        attrition.append(
            {
                "rule": name,
                "starting_rows": previous,
                "rows_failing_at_stage": previous - remaining,
                "rows_remaining": remaining,
                "stage_retention_percent": 100.0 * remaining / previous,
                "cumulative_retention_percent": 100.0
                * remaining
                / int(counts["raw_rows"]),
            }
        )
        previous = remaining
    final_condition = " AND ".join(f"({value})" for _, value in stage1_conditions())
    connection.execute(
        f"""
        CREATE VIEW stage1_strict_rows AS
        SELECT *, CAST(tpep_pickup_datetime AS DATE) AS date
        FROM annual_raw
        WHERE {final_condition}
        """
    )
    connection.execute(
        """
        CREATE TEMP TABLE daily_stage1_strict AS
        SELECT date, count(*) AS daily_trips_stage1_strict
        FROM stage1_strict_rows
        GROUP BY date
        ORDER BY date
        """
    )
    monthly = rows_as_dicts(
        connection,
        """
        SELECT source_month, count(*) AS retained_rows
        FROM stage1_strict_rows
        GROUP BY source_month
        ORDER BY source_month
        """,
    )
    return attrition, monthly


def outcome_attrition(connection: duckdb.DuckDBPyConnection) -> dict[str, Any]:
    rows = rows_as_dicts(
        connection,
        """
        SELECT count(*) AS general_rows,

          count(*) FILTER (WHERE duration_min IS NULL OR NOT isfinite(duration_min))
            AS duration_missing_nonfinite,
          count(*) FILTER (WHERE isfinite(duration_min) AND duration_min <= 0)
            AS duration_lower_failure,
          count(*) FILTER (WHERE isfinite(duration_min) AND duration_min > 180)
            AS duration_upper_failure,
          count(*) FILTER (WHERE duration_eligible) AS duration_eligible,

          count(*) FILTER (WHERE trip_distance IS NULL OR NOT isfinite(trip_distance))
            AS distance_missing_nonfinite,
          count(*) FILTER (WHERE isfinite(trip_distance) AND trip_distance <= 0)
            AS distance_lower_failure,
          count(*) FILTER (WHERE isfinite(trip_distance) AND trip_distance > 100)
            AS distance_upper_failure,
          count(*) FILTER (WHERE distance_eligible) AS distance_eligible,

          count(*) FILTER (WHERE total_amount IS NULL OR NOT isfinite(total_amount))
            AS total_missing_nonfinite,
          count(*) FILTER (WHERE isfinite(total_amount) AND total_amount < 0.01)
            AS total_lower_failure,
          count(*) FILTER (WHERE isfinite(total_amount) AND total_amount > 500)
            AS total_upper_failure,
          count(*) FILTER (WHERE total_amount_eligible) AS total_eligible,

          count(*) FILTER (
            WHERE passenger_count IS NULL OR NOT isfinite(passenger_count::DOUBLE)
          ) AS passenger_missing_nonfinite,
          count(*) FILTER (
            WHERE passenger_count IS NOT NULL
              AND isfinite(passenger_count::DOUBLE) AND passenger_count < 1
          ) AS passenger_lower_failure,
          count(*) FILTER (
            WHERE passenger_count IS NOT NULL
              AND isfinite(passenger_count::DOUBLE) AND passenger_count > 8
          ) AS passenger_upper_failure,
          count(*) FILTER (WHERE passenger_eligible) AS passenger_eligible,

          count(*) FILTER (WHERE payment_type IS NULL OR payment_type <> 1)
            AS card_tip_not_card,
          count(*) FILTER (
            WHERE payment_type = 1 AND (
              fare_amount IS NULL OR NOT isfinite(fare_amount)
              OR tip_amount IS NULL OR NOT isfinite(tip_amount)
            )
          ) AS card_tip_missing_nonfinite,
          count(*) FILTER (
            WHERE payment_type = 1 AND isfinite(fare_amount)
              AND isfinite(tip_amount) AND fare_amount <= 0
          ) AS card_tip_nonpositive_fare,
          count(*) FILTER (
            WHERE payment_type = 1 AND isfinite(fare_amount)
              AND fare_amount > 0 AND isfinite(tip_amount) AND tip_amount < 0
          ) AS card_tip_negative_tip,
          count(*) FILTER (
            WHERE payment_type = 1 AND fare_amount IS NOT NULL
              AND isfinite(fare_amount) AND fare_amount <= 0
          ) AS card_tip_marginal_nonpositive_fare,
          count(*) FILTER (
            WHERE payment_type = 1 AND tip_amount IS NOT NULL
              AND isfinite(tip_amount) AND tip_amount < 0
          ) AS card_tip_marginal_negative_tip,
          count(*) FILTER (
            WHERE payment_type = 1
              AND fare_amount IS NOT NULL AND isfinite(fare_amount)
              AND fare_amount <= 0
              AND tip_amount IS NOT NULL AND isfinite(tip_amount)
              AND tip_amount < 0
          ) AS card_tip_nonpositive_fare_and_negative_tip_overlap,
          count(*) FILTER (WHERE card_tip_eligible) AS card_tip_eligible
        FROM primary_enriched
        """,
    )[0]
    general = int(rows["general_rows"])
    result = {
        "duration": {
            "general_sample_rows": general,
            "missing_or_nonfinite_failures": int(rows["duration_missing_nonfinite"]),
            "lower_bound_failures": int(rows["duration_lower_failure"]),
            "upper_bound_failures": int(rows["duration_upper_failure"]),
            "eligible_rows": int(rows["duration_eligible"]),
        },
        "distance": {
            "general_sample_rows": general,
            "missing_or_nonfinite_failures": int(rows["distance_missing_nonfinite"]),
            "lower_bound_failures": int(rows["distance_lower_failure"]),
            "upper_bound_failures": int(rows["distance_upper_failure"]),
            "eligible_rows": int(rows["distance_eligible"]),
        },
        "total_amount": {
            "general_sample_rows": general,
            "missing_or_nonfinite_failures": int(rows["total_missing_nonfinite"]),
            "lower_bound_failures": int(rows["total_lower_failure"]),
            "upper_bound_failures": int(rows["total_upper_failure"]),
            "eligible_rows": int(rows["total_eligible"]),
        },
        "passenger_count": {
            "general_sample_rows": general,
            "missing_or_nonfinite_failures": int(rows["passenger_missing_nonfinite"]),
            "lower_bound_failures": int(rows["passenger_lower_failure"]),
            "upper_bound_failures": int(rows["passenger_upper_failure"]),
            "eligible_rows": int(rows["passenger_eligible"]),
        },
        "card_tip_candidate": {
            "general_sample_rows": general,
            "not_card_rows": int(rows["card_tip_not_card"]),
            "missing_or_nonfinite_fare_or_tip": int(
                rows["card_tip_missing_nonfinite"]
            ),
            "nonpositive_fare_failures": int(rows["card_tip_nonpositive_fare"]),
            "negative_tip_failures_after_positive_fare": int(
                rows["card_tip_negative_tip"]
            ),
            "marginal_nonpositive_fare_rows": int(
                rows["card_tip_marginal_nonpositive_fare"]
            ),
            "marginal_negative_tip_rows": int(
                rows["card_tip_marginal_negative_tip"]
            ),
            "nonpositive_fare_and_negative_tip_overlap": int(
                rows["card_tip_nonpositive_fare_and_negative_tip_overlap"]
            ),
            "eligible_rows": int(rows["card_tip_eligible"]),
        },
    }
    for details in result.values():
        details["eligible_percent"] = 100.0 * details["eligible_rows"] / general
    return result


def overlap_and_monthly(connection: duckdb.DuckDBPyConnection) -> dict[str, Any]:
    flags = {
        "duration_failure": "NOT duration_eligible",
        "distance_failure": "NOT distance_eligible",
        "total_amount_failure": "NOT total_amount_eligible",
        "passenger_failure": "NOT passenger_eligible",
        "card_tip_failure": "NOT card_tip_eligible",
    }
    select_items = [
        f"count(*) FILTER (WHERE {condition}) AS {name}"
        for name, condition in flags.items()
    ]
    marginal = rows_as_dicts(
        connection,
        "SELECT " + ", ".join(select_items) + " FROM primary_enriched",
    )[0]
    pair_items = []
    names = list(flags)
    for left_index, left in enumerate(names):
        for right in names[left_index + 1 :]:
            pair_items.append(
                f"count(*) FILTER (WHERE {flags[left]} AND {flags[right]}) "
                f"AS {left}__and__{right}"
            )
    pairwise = rows_as_dicts(
        connection,
        "SELECT " + ", ".join(pair_items) + " FROM primary_enriched",
    )[0]
    score = " + ".join(f"CAST(({condition}) AS INTEGER)" for condition in flags.values())
    distribution = rows_as_dicts(
        connection,
        f"""
        SELECT failure_count, count(*) AS row_count
        FROM (SELECT {score} AS failure_count FROM primary_enriched)
        GROUP BY failure_count ORDER BY failure_count
        """,
    )
    summarized = {
        "exactly_0": 0,
        "exactly_1": 0,
        "exactly_2": 0,
        "three_or_more": 0,
    }
    for item in distribution:
        count = int(item["row_count"])
        failures = int(item["failure_count"])
        if failures == 0:
            summarized["exactly_0"] += count
        elif failures == 1:
            summarized["exactly_1"] += count
        elif failures == 2:
            summarized["exactly_2"] += count
        else:
            summarized["three_or_more"] += count
    monthly = rows_as_dicts(
        connection,
        """
        SELECT strftime(date, '%m') AS actual_pickup_month,
               count(*) AS primary_demand_rows,
               count(*) FILTER (WHERE duration_eligible) AS duration_eligible,
               count(*) FILTER (WHERE distance_eligible) AS distance_eligible,
               count(*) FILTER (WHERE total_amount_eligible) AS total_amount_eligible,
               count(*) FILTER (WHERE passenger_eligible) AS passenger_eligible,
               count(*) FILTER (WHERE card_tip_eligible) AS card_tip_eligible,
               count(*) FILTER (WHERE payment_type = 0) AS payment_type_0_rows
        FROM primary_enriched
        GROUP BY actual_pickup_month
        ORDER BY actual_pickup_month
        """,
    )
    return {
        "marginal_failure_counts": marginal,
        "pairwise_failure_overlaps": pairwise,
        "failure_count_distribution": distribution,
        "failure_count_summary": summarized,
        "month_by_actual_pickup_month": monthly,
        "overlap_note": (
            "Marginal and pairwise counts overlap and must not be added as "
            "sequential attrition. Card-tip failure includes non-card rows."
        ),
    }


def sensitivity_summary(connection: duckdb.DuckDBPyConnection) -> dict[str, Any]:
    annual = rows_as_dicts(
        connection,
        """
        SELECT count(*) FILTER (
                 WHERE isfinite(duration_min)
                   AND duration_min >= 1 AND duration_min <= 180
               ) AS duration_stage1_eligible,
               count(*) FILTER (
                 WHERE isfinite(duration_min)
                   AND duration_min > 0 AND duration_min <= 360
               ) AS duration_360_eligible,
               count(*) FILTER (
                 WHERE isfinite(trip_distance)
                   AND trip_distance >= 0.1 AND trip_distance <= 100
               ) AS distance_stage1_eligible,
               count(*) FILTER (
                 WHERE isfinite(trip_distance) AND trip_distance > 0
               ) AS distance_all_positive_for_median,
               count(*) FILTER (
                 WHERE isfinite(total_amount)
                   AND total_amount > 0 AND total_amount <= 1000
               ) AS total_amount_1000_eligible,
               count(*) FILTER (
                 WHERE isfinite(total_amount) AND abs(total_amount) <= 500
               ) AS total_amount_signed_eligible,
               count(*) FILTER (WHERE payment_type <> 0)
                   AS demand_excluding_payment_type_0,
               count(*) FILTER (
                 WHERE payment_type = 1
                   AND isfinite(fare_amount) AND fare_amount > 0
                   AND isfinite(tip_amount)
               ) AS card_tip_signed_eligible
        FROM primary_enriched
        """,
    )[0]
    return {"annual_eligible_counts": annual}


def quantile_map(percentages: list[float], values: list[Any]) -> dict[str, Any]:
    return {
        str(percentage): value for percentage, value in zip(percentages, values)
    }


def describe_small_series(values: list[float]) -> dict[str, Any]:
    finite = sorted(value for value in values if math.isfinite(value))
    if not finite:
        return {
            "count": 0,
            "minimum": None,
            "maximum": None,
            "mean": None,
            "median": None,
            "standard_deviation_sample": None,
        }
    count = len(finite)
    mean = sum(finite) / count
    if count % 2:
        median_value = finite[count // 2]
    else:
        median_value = (finite[count // 2 - 1] + finite[count // 2]) / 2
    standard_deviation = None
    if count > 1:
        standard_deviation = math.sqrt(
            sum((value - mean) ** 2 for value in finite) / (count - 1)
        )
    return {
        "count": count,
        "minimum": finite[0],
        "maximum": finite[-1],
        "mean": mean,
        "median": median_value,
        "standard_deviation_sample": standard_deviation,
    }


def percentile_nearest(values: list[float], percentage: float) -> float | None:
    finite = sorted(value for value in values if math.isfinite(value))
    if not finite:
        return None
    position = (len(finite) - 1) * percentage / 100.0
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return finite[lower]
    fraction = position - lower
    return finite[lower] * (1 - fraction) + finite[upper] * fraction


def tip_influence_gate(connection: duckdb.DuckDBPyConnection) -> dict[str, Any]:
    connection.execute(
        """
        CREATE VIEW candidate_card_tip AS
        SELECT date, fare_amount, tip_amount,
               100.0 * tip_amount / fare_amount AS trip_tip_pct
        FROM primary_enriched
        WHERE card_tip_eligible
        """
    )
    fractions = [percentage / 100.0 for percentage in TIP_QUANTILE_PERCENTAGES]
    fraction_sql = "[" + ",".join(str(value) for value in fractions) + "]"
    fare = rows_as_dicts(
        connection,
        f"""
        SELECT count(*) AS eligible_rows,
               min(fare_amount) AS minimum,
               max(fare_amount) AS maximum,
               avg(fare_amount) AS mean,
               median(fare_amount) AS median,
               quantile_cont(fare_amount, {fraction_sql}) AS quantiles,
               count(*) FILTER (WHERE fare_amount < 0.5) AS count_0_lt_fare_lt_0_5,
               count(*) FILTER (WHERE fare_amount < 1) AS count_0_lt_fare_lt_1,
               count(*) FILTER (WHERE fare_amount < 2) AS count_0_lt_fare_lt_2,
               count(*) FILTER (WHERE fare_amount < 5) AS count_0_lt_fare_lt_5
        FROM candidate_card_tip
        """,
    )[0]
    eligible = int(fare["eligible_rows"])
    fare["quantiles_percent"] = quantile_map(
        TIP_QUANTILE_PERCENTAGES, fare.pop("quantiles")
    )
    for key in list(fare):
        if key.startswith("count_"):
            fare[key.replace("count_", "fraction_")] = fare[key] / eligible

    tip = rows_as_dicts(
        connection,
        f"""
        SELECT min(trip_tip_pct) AS minimum,
               max(trip_tip_pct) AS maximum,
               avg(trip_tip_pct) AS mean,
               median(trip_tip_pct) AS median,
               quantile_cont(trip_tip_pct, {fraction_sql}) AS quantiles
        FROM candidate_card_tip
        """,
    )[0]
    tip["quantiles_percent"] = quantile_map(
        TIP_QUANTILE_PERCENTAGES, tip.pop("quantiles")
    )
    exceedance: dict[str, Any] = {}
    for threshold in TIP_THRESHOLDS:
        count = int(
            scalar(
                connection,
                "SELECT count(*) FROM candidate_card_tip WHERE trip_tip_pct > ?",
                [threshold],
            )
        )
        exceedance[str(threshold)] = {
            "count": count,
            "fraction": count / eligible,
            "percent": 100.0 * count / eligible,
        }

    connection.execute(
        """
        CREATE TEMP TABLE daily_tip_estimands AS
        SELECT date,
               count(*) AS n_card_tip_eligible,
               avg(trip_tip_pct) AS arithmetic_mean_trip_percentages,
               100.0 * sum(tip_amount) / sum(fare_amount) AS ratio_of_sums,
               median(trip_tip_pct) AS median_trip_percentage
        FROM candidate_card_tip
        GROUP BY date ORDER BY date
        """
    )
    daily = rows_as_dicts(connection, "SELECT * FROM daily_tip_estimands ORDER BY date")
    series_names = [
        "arithmetic_mean_trip_percentages",
        "ratio_of_sums",
        "median_trip_percentage",
    ]
    descriptions = {
        name: describe_small_series([float(row[name]) for row in daily])
        for name in series_names
    }
    correlations = rows_as_dicts(
        connection,
        """
        SELECT corr(arithmetic_mean_trip_percentages, ratio_of_sums)
                   AS arithmetic_mean__ratio_of_sums,
               corr(arithmetic_mean_trip_percentages, median_trip_percentage)
                   AS arithmetic_mean__median,
               corr(ratio_of_sums, median_trip_percentage)
                   AS ratio_of_sums__median
        FROM daily_tip_estimands
        """,
    )[0]
    pair_definitions = [
        (
            "arithmetic_mean__vs__ratio_of_sums",
            "arithmetic_mean_trip_percentages",
            "ratio_of_sums",
        ),
        (
            "arithmetic_mean__vs__median",
            "arithmetic_mean_trip_percentages",
            "median_trip_percentage",
        ),
        ("ratio_of_sums__vs__median", "ratio_of_sums", "median_trip_percentage"),
    ]
    largest_differences: dict[str, Any] = {}
    for label, left, right in pair_definitions:
        differences = []
        for row in daily:
            left_value = float(row[left])
            right_value = float(row[right])
            absolute = abs(left_value - right_value)
            relative = None if right_value == 0 else 100.0 * absolute / abs(right_value)
            differences.append(
                {
                    "date": row["date"],
                    "left_value": left_value,
                    "right_value": right_value,
                    "absolute_difference": absolute,
                    "relative_difference_percent_vs_right": relative,
                }
            )
        differences.sort(
            key=lambda item: (-item["absolute_difference"], str(item["date"]))
        )
        largest_differences[label] = differences[:10]

    daily_influence: dict[str, Any] = {}
    for threshold in TIP_THRESHOLDS:
        influence_rows = rows_as_dicts(
            connection,
            """
            SELECT date,
                   count(*) AS eligible_rows,
                   count(*) FILTER (WHERE trip_tip_pct > ?) AS above_threshold_rows,
                   avg(trip_tip_pct) AS mean_all,
                   avg(trip_tip_pct) FILTER (WHERE trip_tip_pct <= ?)
                       AS mean_omitting_above_threshold
            FROM candidate_card_tip
            GROUP BY date ORDER BY date
            """,
            [threshold, threshold],
        )
        affected = []
        for row in influence_rows:
            if int(row["above_threshold_rows"]) == 0:
                continue
            all_mean = float(row["mean_all"])
            omitted = row["mean_omitting_above_threshold"]
            if omitted is None:
                continue
            omitted_mean = float(omitted)
            absolute_change = abs(all_mean - omitted_mean)
            relative_change = (
                None
                if all_mean == 0
                else 100.0 * absolute_change / abs(all_mean)
            )
            affected.append(
                {
                    "date": row["date"],
                    "eligible_rows": int(row["eligible_rows"]),
                    "above_threshold_rows": int(row["above_threshold_rows"]),
                    "above_threshold_fraction": int(row["above_threshold_rows"])
                    / int(row["eligible_rows"]),
                    "mean_all": all_mean,
                    "mean_omitting_above_threshold": omitted_mean,
                    "absolute_change_percentage_points": absolute_change,
                    "relative_change_percent": relative_change,
                }
            )
        absolute_values = [
            row["absolute_change_percentage_points"] for row in affected
        ]
        relative_values = [
            row["relative_change_percent"]
            for row in affected
            if row["relative_change_percent"] is not None
        ]
        affected.sort(
            key=lambda item: (
                -item["absolute_change_percentage_points"],
                str(item["date"]),
            )
        )
        daily_influence[str(threshold)] = {
            "affected_days": len(affected),
            "absolute_change_percentage_points": {
                "maximum": max(absolute_values) if absolute_values else None,
                "median": percentile_nearest(absolute_values, 50),
                "p95": percentile_nearest(absolute_values, 95),
                "p99": percentile_nearest(absolute_values, 99),
            },
            "relative_change_percent": {
                "maximum": max(relative_values) if relative_values else None,
                "median": percentile_nearest(relative_values, 50),
                "p95": percentile_nearest(relative_values, 95),
                "p99": percentile_nearest(relative_values, 99),
            },
            "largest_daily_influences": affected[:10],
        }

    return {
        "gate_version": "1.0.0",
        "tip_gate_status": "requires_human_review",
        "automatic_materiality_decision_made": False,
        "status_reason": (
            "The prespecified candidate estimand is conditional and no numeric "
            "definition of material domination was approved. The complete gate "
            "must receive human review before card-tip inference."
        ),
        "candidate_definition": {
            "payment_type": 1,
            "fare_requirement": "finite and > 0",
            "tip_requirement": "finite and >= 0",
            "trip_tip_pct_formula": "100 * tip_amount / fare_amount",
        },
        "fare_amount": fare,
        "trip_tip_pct": tip,
        "trip_tip_pct_exceedance": exceedance,
        "daily_estimand_descriptions": descriptions,
        "daily_estimand_correlations": correlations,
        "largest_absolute_daily_differences": largest_differences,
        "daily_extreme_ratio_influence": daily_influence,
        "prohibited_transformations_applied": [],
        "inference_run": False,
    }


def validate_daily_tables(
    connection: duckdb.DuckDBPyConnection,
    expected_primary_rows: int | None,
    expected_stage1_rows: int | None,
) -> dict[str, Any]:
    primary = rows_as_dicts(
        connection,
        """
        SELECT count(*) AS dates,
               count(DISTINCT date) AS distinct_dates,
               min(date) AS minimum_date,
               max(date) AS maximum_date,
               sum(daily_trips) AS trip_sum
        FROM daily_primary
        """,
    )[0]
    stage1 = rows_as_dicts(
        connection,
        """
        SELECT count(*) AS dates,
               count(DISTINCT date) AS distinct_dates,
               min(date) AS minimum_date,
               max(date) AS maximum_date,
               sum(daily_trips_stage1_strict) AS trip_sum
        FROM daily_stage1_strict
        """,
    )[0]
    if expected_primary_rows is not None and int(primary["trip_sum"]) != expected_primary_rows:
        raise RuntimeError(
            f"Primary daily sum mismatch: expected {expected_primary_rows:,}, "
            f"found {int(primary['trip_sum']):,}"
        )
    if expected_stage1_rows is not None and int(stage1["trip_sum"]) != expected_stage1_rows:
        raise RuntimeError(
            f"Stage-1 daily sum mismatch: expected {expected_stage1_rows:,}, "
            f"found {int(stage1['trip_sum']):,}"
        )
    if expected_primary_rows == EXPECTED_PRIMARY_ROWS:
        expected = {
            "dates": 366,
            "distinct_dates": 366,
            "minimum_date": "2024-01-01",
            "maximum_date": "2024-12-31",
        }
        if int(primary["dates"]) != expected["dates"]:
            raise RuntimeError(f"Expected 366 primary dates; found {primary['dates']}")
        if int(primary["distinct_dates"]) != expected["distinct_dates"]:
            raise RuntimeError("Primary daily table contains duplicate dates")
        if str(primary["minimum_date"]) != expected["minimum_date"]:
            raise RuntimeError("Primary minimum date mismatch")
        if str(primary["maximum_date"]) != expected["maximum_date"]:
            raise RuntimeError("Primary maximum date mismatch")
    return {"primary": primary, "stage1_strict": stage1}


def final_tip_implementation_summary(
    connection: duckdb.DuckDBPyConnection,
    tip_gate: dict[str, Any],
) -> dict[str, Any]:
    daily_rows = rows_as_dicts(
        connection,
        """
        SELECT date,
               tip_pct_card_ratio,
               median_tip_pct_card,
               avg_tip_pct_card_diagnostic
        FROM daily_primary
        ORDER BY date
        """,
    )
    series_columns = {
        "primary_tip_pct_card_ratio": "tip_pct_card_ratio",
        "robustness_median_tip_pct_card": "median_tip_pct_card",
        "diagnostic_avg_tip_pct_card": "avg_tip_pct_card_diagnostic",
    }
    descriptions = {
        name: describe_small_series([float(row[column]) for row in daily_rows])
        for name, column in series_columns.items()
    }
    checks = rows_as_dicts(
        connection,
        """
        SELECT count(*) AS dates,
               count(*) FILTER (
                   WHERE sum_card_fare_amount IS NULL
                      OR NOT isfinite(sum_card_fare_amount)
                      OR sum_card_fare_amount <= 0
               ) AS nonpositive_or_invalid_primary_fare_sum_days,
               max(abs(
                   tip_pct_card_ratio
                   - 100.0 * sum_card_tip_amount / sum_card_fare_amount
               )) AS maximum_primary_formula_absolute_error,
               max(abs(
                   avg_tip_pct_card_candidate
                   - avg_tip_pct_card_diagnostic
               )) AS maximum_deprecated_alias_absolute_error,
               count(*) FILTER (
                   WHERE tip_pct_card_ratio IS NULL
                      OR median_tip_pct_card IS NULL
                      OR avg_tip_pct_card_diagnostic IS NULL
                      OR tip_pct_card_ratio_signed_sensitivity IS NULL
               ) AS missing_tip_estimand_days,
               sum(n_card_tip_eligible) AS primary_eligible_rows,
               sum(n_card_tip_signed_eligible) AS signed_sensitivity_eligible_rows
        FROM daily_primary
        """,
    )[0]
    if int(checks["dates"]) != len(daily_rows):
        raise RuntimeError("Internal daily tip date-count inconsistency")
    if int(checks["nonpositive_or_invalid_primary_fare_sum_days"]) != 0:
        raise RuntimeError("At least one day has a nonpositive primary card fare sum")
    formula_error = float(checks["maximum_primary_formula_absolute_error"] or 0.0)
    alias_error = float(checks["maximum_deprecated_alias_absolute_error"] or 0.0)
    if formula_error > 1e-12:
        raise RuntimeError(f"Primary card-tip ratio formula mismatch: {formula_error}")
    if alias_error != 0.0:
        raise RuntimeError(f"Deprecated candidate alias mismatch: {alias_error}")
    if int(checks["missing_tip_estimand_days"]) != 0:
        raise RuntimeError("At least one day is missing a card-tip estimand")

    gate_mapping = {
        "primary_tip_pct_card_ratio": "ratio_of_sums",
        "robustness_median_tip_pct_card": "median_trip_percentage",
        "diagnostic_avg_tip_pct_card": "arithmetic_mean_trip_percentages",
    }
    gate_comparisons: dict[str, Any] = {}
    comparison_fields = [
        "count",
        "minimum",
        "maximum",
        "mean",
        "median",
        "standard_deviation_sample",
    ]
    for implementation_name, gate_name in gate_mapping.items():
        observed = descriptions[implementation_name]
        expected = tip_gate["daily_estimand_descriptions"][gate_name]
        differences: dict[str, float] = {}
        matches = True
        for field in comparison_fields:
            observed_value = observed[field]
            expected_value = expected[field]
            difference = abs(float(observed_value) - float(expected_value))
            differences[field] = difference
            tolerance = 0.0 if field == "count" else 1e-10
            if difference > tolerance:
                matches = False
        gate_comparisons[implementation_name] = {
            "matches_historical_gate_within_tolerance": matches,
            "absolute_differences": differences,
        }
        if not matches:
            raise RuntimeError(
                f"Final tip series does not reproduce historical gate: "
                f"{implementation_name}"
            )

    return {
        "annual_eligible_counts": {
            "primary_card_tip_eligible": int(checks["primary_eligible_rows"]),
            "signed_sensitivity_card_tip_eligible": int(
                checks["signed_sensitivity_eligible_rows"]
            ),
        },
        "daily_summary_statistics": descriptions,
        "validation_checks": {
            "daily_dates": int(checks["dates"]),
            "all_daily_primary_fare_sums_positive": True,
            "maximum_primary_formula_absolute_error": formula_error,
            "deprecated_candidate_alias_equals_diagnostic_exactly": True,
            "maximum_deprecated_alias_absolute_error": alias_error,
            "missing_tip_estimand_days": int(checks["missing_tip_estimand_days"]),
            "historical_gate_reproduction": gate_comparisons,
        },
    }


def copy_table_atomic(
    connection: duckdb.DuckDBPyConnection,
    table: str,
    output: Path,
    output_format: str,
) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=output.stem + ".", suffix=output.suffix + ".tmp", dir=output.parent
    )
    os.close(descriptor)
    temporary_path = Path(temporary_name)
    temporary_path.unlink()
    escaped = str(temporary_path.resolve()).replace("'", "''")
    try:
        if output_format == "parquet":
            connection.execute(
                f"COPY (SELECT * FROM {table} ORDER BY date) TO '{escaped}' "
                "(FORMAT PARQUET, COMPRESSION ZSTD)"
            )
        elif output_format == "csv":
            connection.execute(
                f"COPY (SELECT * FROM {table} ORDER BY date) TO '{escaped}' "
                "(FORMAT CSV, HEADER TRUE)"
            )
        else:
            raise ValueError(output_format)
        os.replace(temporary_path, output)
    except Exception:
        try:
            temporary_path.unlink()
        except FileNotFoundError:
            pass
        raise


def output_metadata(path: Path) -> dict[str, Any]:
    result = {
        "path": path.as_posix(),
        "file_size_bytes": path.stat().st_size,
        "sha256": sha256_file(path),
    }
    if path.suffix.lower() == ".parquet":
        metadata = pq.ParquetFile(path).metadata
        result["row_count"] = metadata.num_rows
    return result


def run_pipeline(config: PipelineConfig) -> dict[str, Any]:
    started = time.perf_counter()
    integrity_before = verify_input_integrity(config)
    config.processed_dir.mkdir(parents=True, exist_ok=True)
    config.report_dir.mkdir(parents=True, exist_ok=True)
    outputs: dict[str, Path] = {
        "primary_parquet": config.processed_dir / "taxi_daily_primary_2024.parquet",
        "primary_csv": config.processed_dir / "taxi_daily_primary_2024.csv",
        "stage1_parquet": config.processed_dir
        / "taxi_daily_stage1_strict_2024.parquet",
        "stage1_csv": config.processed_dir / "taxi_daily_stage1_strict_2024.csv",
        "attrition": config.report_dir / "final_cleaning_attrition.json",
        "tip_gate": config.report_dir / "tip_influence_gate.json",
        "tip_implementation": config.report_dir
        / "final_tip_estimand_implementation.json",
        "stage1_report": config.report_dir / "stage1_strict_reproduction.json",
    }
    historical_tip_gate_existed = outputs["tip_gate"].is_file()
    historical_tip_gate_sha256 = (
        sha256_file(outputs["tip_gate"]) if historical_tip_gate_existed else None
    )
    historical_tip_gate = (
        json.loads(outputs["tip_gate"].read_text(encoding="utf-8"))
        if historical_tip_gate_existed
        else None
    )
    with tempfile.TemporaryDirectory(
        prefix="nyc_taxi_cleaning_pipeline_", ignore_cleanup_errors=True
    ) as temporary_name:
        temporary_root = Path(temporary_name)
        with PeakDirectorySampler(temporary_root) as sampler:
            connection = duckdb.connect(str(temporary_root / "cleaning.duckdb"))
            try:
                connection.execute(f"SET memory_limit='{config.memory_limit}'")
                connection.execute(f"SET threads={config.threads}")
                connection.execute(
                    f"SET temp_directory='{(temporary_root / 'spill').as_posix()}'"
                )
                connection.execute("SET preserve_insertion_order=false")
                create_source_views(connection, config)
                streamed_raw_rows = int(
                    scalar(connection, "SELECT count(*) FROM annual_raw")
                )
                if streamed_raw_rows != integrity_before["total_raw_rows"]:
                    raise RuntimeError("DuckDB streamed row count differs from metadata")
                general = create_exact_deduplication(connection)
                if (
                    config.expected_primary_rows is not None
                    and general["primary_general_rows"]
                    != config.expected_primary_rows
                ):
                    raise RuntimeError(
                        "Primary general count mismatch: expected "
                        f"{config.expected_primary_rows:,}, found "
                        f"{general['primary_general_rows']:,}"
                    )
                create_enriched_view(connection)
                create_primary_daily(connection)
                stage1_attrition, stage1_monthly = create_stage1_strict(connection)
                stage1_total = int(
                    scalar(connection, "SELECT count(*) FROM stage1_strict_rows")
                )
                if (
                    config.expected_stage1_rows is not None
                    and stage1_total != config.expected_stage1_rows
                ):
                    raise RuntimeError(
                        f"Stage-1 strict count mismatch: expected "
                        f"{config.expected_stage1_rows:,}, found {stage1_total:,}"
                    )
                if config.expected_stage1_monthly is not None:
                    observed = {
                        str(item["source_month"]): int(item["retained_rows"])
                        for item in stage1_monthly
                    }
                    if observed != config.expected_stage1_monthly:
                        raise RuntimeError(
                            "Stage-1 monthly reproduction mismatch: "
                            f"expected {config.expected_stage1_monthly}; found {observed}"
                        )
                outcomes = outcome_attrition(connection)
                overlaps = overlap_and_monthly(connection)
                sensitivities = sensitivity_summary(connection)
                tip_gate = tip_influence_gate(connection)
                tip_implementation = final_tip_implementation_summary(
                    connection, historical_tip_gate or tip_gate
                )
                daily_validation = validate_daily_tables(
                    connection,
                    config.expected_primary_rows,
                    config.expected_stage1_rows,
                )
                copy_table_atomic(
                    connection, "daily_primary", outputs["primary_parquet"], "parquet"
                )
                copy_table_atomic(
                    connection, "daily_primary", outputs["primary_csv"], "csv"
                )
                copy_table_atomic(
                    connection,
                    "daily_stage1_strict",
                    outputs["stage1_parquet"],
                    "parquet",
                )
                copy_table_atomic(
                    connection,
                    "daily_stage1_strict",
                    outputs["stage1_csv"],
                    "csv",
                )
            finally:
                connection.close()
        approximate_peak_temporary_bytes = sampler.peak_bytes

    integrity_after = verify_input_integrity(config)
    if integrity_after != integrity_before:
        raise RuntimeError("Input integrity metadata changed during pipeline execution")
    if sha256_file(config.specification_path) != integrity_before["specification_sha256"]:
        raise RuntimeError("Frozen specification changed during pipeline execution")
    if sha256_file(config.tip_decision_path) != integrity_before["tip_decision_sha256"]:
        raise RuntimeError("Frozen tip decision changed during pipeline execution")

    raw_rows = integrity_before["total_raw_rows"]
    general_report = {
        "raw_rows": raw_rows,
        "out_of_year_pickup_failures": general["out_of_year_pickup_failures"],
        "in_year_pickup_rows": general["in_year_rows"],
        "exact_duplicate_excess_rows": general["exact_duplicate_excess_rows"],
        "remaining_primary_demand_rows": general["primary_general_rows"],
        "pickup_year_stage_retention_percent": 100.0
        * general["in_year_rows"]
        / raw_rows,
        "deduplication_stage_retention_percent": 100.0
        * general["primary_general_rows"]
        / general["in_year_rows"],
        "cumulative_retention_percent": 100.0
        * general["primary_general_rows"]
        / raw_rows,
    }
    runtime = time.perf_counter() - started
    output_file_metadata = {
        name: output_metadata(path)
        for name, path in outputs.items()
        if name
        not in {"attrition", "tip_gate", "tip_implementation", "stage1_report"}
    }
    attrition_report = {
        "pipeline_version": PIPELINE_VERSION,
        "dataset": "NYC TLC Yellow Taxi 2024",
        "input_integrity": integrity_before,
        "general_sample": general_report,
        "outcome_specific": outcomes,
        "overlaps_and_monthly": overlaps,
        "sensitivities": sensitivities,
        "daily_validation": daily_validation,
        "output_files": output_file_metadata,
        "performance": {
            "runtime_seconds": runtime,
            "duckdb_memory_limit": config.memory_limit,
            "duckdb_threads": config.threads,
            "full_annual_pandas_load_used": False,
            "temporary_storage": (
                "Isolated OS temporary DuckDB database/spill directory removed "
                "after successful aggregation"
            ),
            "approximate_peak_temporary_disk_bytes_sampled": (
                approximate_peak_temporary_bytes
            ),
        },
        "safety": {
            "raw_data_modified": False,
            "weather_join_performed": False,
            "inferential_model_run": False,
            "p_value_used_for_cleaning": False,
            "full_trip_level_processed_copy_created": False,
        },
    }
    stage1_report = {
        "pipeline_version": PIPELINE_VERSION,
        "purpose": "Stage-1 strict demand robustness reproduction only",
        "expected_total": config.expected_stage1_rows,
        "observed_total": int(daily_validation["stage1_strict"]["trip_sum"]),
        "sequential_attrition": stage1_attrition,
        "month_by_source_file": stage1_monthly,
        "deduplication_applied": False,
        "original_rule_order_preserved": True,
        "daily_output": output_file_metadata["stage1_parquet"],
    }
    tip_gate.update(
        {
            "pipeline_version": PIPELINE_VERSION,
            "input_specification_sha256": integrity_before[
                "specification_sha256"
            ],
            "daily_candidate_output_column": "avg_tip_pct_card_candidate",
        }
    )
    if historical_tip_gate_existed:
        current_tip_gate_hash = sha256_file(outputs["tip_gate"])
        if current_tip_gate_hash != historical_tip_gate_sha256:
            raise RuntimeError("Historical Tip Influence Gate was modified")
    else:
        write_json_atomic(outputs["tip_gate"], json_safe(tip_gate))
        current_tip_gate_hash = sha256_file(outputs["tip_gate"])

    tip_implementation_report = {
        "implementation_version": TIP_ESTIMAND_IMPLEMENTATION_VERSION,
        "decision_document_sha256": integrity_before["tip_decision_sha256"],
        "cleaning_specification_sha256": integrity_before[
            "specification_sha256"
        ],
        "tip_gate_source_report": {
            "path": outputs["tip_gate"].relative_to(config.project_root).as_posix(),
            "sha256": current_tip_gate_hash,
            "tip_gate_status": (historical_tip_gate or tip_gate)["tip_gate_status"],
            "preserved_without_overwrite": historical_tip_gate_existed,
        },
        "estimands": {
            "primary": {
                "column": "tip_pct_card_ratio",
                "formula": (
                    "100 * SUM(tip_amount) / SUM(fare_amount) over primary "
                    "eligible card trips by pickup date"
                ),
            },
            "robustness": {
                "column": "median_tip_pct_card",
                "formula": (
                    "median(100 * tip_amount / fare_amount) over the same "
                    "primary eligible card trips by pickup date"
                ),
            },
            "diagnostic": {
                "column": "avg_tip_pct_card_diagnostic",
                "formula": (
                    "mean(100 * tip_amount / fare_amount) over the same "
                    "primary eligible card trips by pickup date"
                ),
                "primary_outcome": False,
                "deprecated_compatibility_alias": "avg_tip_pct_card_candidate",
            },
            "signed_sensitivity": {
                "column": "tip_pct_card_ratio_signed_sensitivity",
                "formula": (
                    "100 * SUM(tip_amount) / SUM(fare_amount) over signed "
                    "sensitivity eligible card trips by pickup date"
                ),
            },
        },
        "eligibility_definitions": {
            "primary": [
                "payment_type == 1",
                "fare_amount is finite",
                "fare_amount > 0",
                "tip_amount is finite",
                "tip_amount >= 0",
            ],
            "signed_sensitivity": [
                "payment_type == 1",
                "fare_amount is finite",
                "fare_amount > 0",
                "tip_amount is finite",
            ],
            "prohibited_transformations_applied": [],
        },
        **tip_implementation,
        "test_result": config.external_test_result
        or {
            "status": "not_recorded_by_this_pipeline_invocation",
            "passed": None,
            "failed": None,
            "skipped": None,
        },
        "safety": {
            "inferential_model_run": False,
            "weather_model_run": False,
            "p_values_calculated": False,
            "raw_data_modified": False,
            "historical_tip_gate_overwritten": False,
        },
    }
    write_json_atomic(outputs["attrition"], json_safe(attrition_report))
    write_json_atomic(outputs["stage1_report"], json_safe(stage1_report))
    write_json_atomic(
        outputs["tip_implementation"], json_safe(tip_implementation_report)
    )
    return {
        "general_sample": general_report,
        "outcome_specific": outcomes,
        "stage1_total": stage1_total,
        "stage1_monthly": stage1_monthly,
        "daily_validation": daily_validation,
        "tip_gate_status": tip_gate["tip_gate_status"],
        "tip_implementation": tip_implementation,
        "outputs": {
            name: str(path.relative_to(config.project_root))
            if path.is_relative_to(config.project_root)
            else str(path)
            for name, path in outputs.items()
        },
        "performance": attrition_report["performance"],
    }


def default_config(project_root: Path) -> PipelineConfig:
    paths = tuple(
        project_root / "data" / "raw" / "taxi" / f"yellow_tripdata_2024-{m:02d}.parquet"
        for m in range(1, 13)
    )
    return PipelineConfig(
        project_root=project_root,
        input_paths=paths,
        manifest_path=project_root / "data_manifest.json",
        specification_path=project_root / "docs" / "final_cleaning_specification.md",
        tip_decision_path=project_root / "docs" / "final_tip_estimand_decision.md",
        processed_dir=project_root / "data" / "processed",
        report_dir=project_root / "reports" / "data_validation",
        expected_stage1_monthly=EXPECTED_STAGE1_MONTHLY,
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--project-root",
        type=Path,
        default=Path(__file__).resolve().parents[1],
    )
    parser.add_argument("--verified-tests-passed", type=int)
    parser.add_argument("--verified-tests-failed", type=int)
    parser.add_argument("--verified-tests-skipped", type=int)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    config = default_config(args.project_root.resolve())
    test_values = (
        args.verified_tests_passed,
        args.verified_tests_failed,
        args.verified_tests_skipped,
    )
    if any(value is not None for value in test_values):
        if not all(value is not None for value in test_values):
            raise ValueError(
                "All three verified test-result arguments must be supplied together"
            )
        if any(value < 0 for value in test_values):
            raise ValueError("Verified test-result counts cannot be negative")
        config = replace(
            config,
            external_test_result={
                "status": "passed"
                if args.verified_tests_failed == 0
                and args.verified_tests_skipped == 0
                else "not_passed",
                "passed": args.verified_tests_passed,
                "failed": args.verified_tests_failed,
                "skipped": args.verified_tests_skipped,
                "command": "python -m unittest discover -s tests -p *.py -v",
            },
        )
    result = run_pipeline(config)
    print(json.dumps(json_safe(result), indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
