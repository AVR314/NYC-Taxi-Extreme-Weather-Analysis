"""Validate original NYC taxi project inputs with auditable, bounded-memory checks.

Examples (never run automatically):
    python scripts/validate_raw_data.py zone
    python scripts/validate_raw_data.py weather
    python scripts/validate_raw_data.py taxi --year 2024 --month 1
    python scripts/validate_raw_data.py taxi-year --year 2024

Monthly taxi statistics stream through PyArrow batches. Exact duplicate checks use
DuckDB out-of-core grouping with an explicit memory limit and temporary directory.
The annual command is intentionally separate because it can be disk- and time-heavy.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import os
import sys
import tempfile
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

try:
    import duckdb
    import pandas as pd
    import pyarrow as pa
    import pyarrow.compute as pc
    import pyarrow.parquet as pq
except ImportError as exc:  # pragma: no cover - depends on local installation
    raise SystemExit(
        "Validation requires the pinned packages in requirements.txt. "
        f"Missing dependency: {exc.name}"
    ) from exc


VALIDATOR_VERSION = "2.1.0"
PROJECT_ROOT = Path(__file__).resolve().parents[1]
MANIFEST_PATH = PROJECT_ROOT / "data_manifest.json"
REPORT_DIRECTORY = PROJECT_ROOT / "reports" / "data_validation"

ZONE_LOOKUP_PATH = PROJECT_ROOT / "data" / "raw" / "metadata" / "taxi_zone_lookup.csv"
WEATHER_STATION_ID = "USW00094728"
WEATHER_PATH = PROJECT_ROOT / "data" / "raw" / "weather" / f"{WEATHER_STATION_ID}.csv"
TAXI_DIRECTORY = PROJECT_ROOT / "data" / "raw" / "taxi"

ZONE_REQUIRED_COLUMNS = {"LocationID", "Borough", "Zone", "service_zone"}
WEATHER_VARIABLES = ["PRCP", "AWND", "TMAX", "TMIN", "SNOW"]
WEATHER_REQUIRED_COLUMNS = {"DATE", *WEATHER_VARIABLES}
TAXI_REQUIRED_COLUMNS = {
    "tpep_pickup_datetime",
    "tpep_dropoff_datetime",
    "passenger_count",
    "trip_distance",
    "PULocationID",
    "DOLocationID",
    "fare_amount",
    "tip_amount",
    "total_amount",
    "payment_type",
}
TAXI_COMPOSITE_KEY = [
    "tpep_pickup_datetime",
    "tpep_dropoff_datetime",
    "PULocationID",
    "DOLocationID",
    "trip_distance",
    "fare_amount",
    "total_amount",
]
TAXI_NUMERIC_COLUMNS = [
    "passenger_count",
    "trip_distance",
    "PULocationID",
    "DOLocationID",
    "fare_amount",
    "tip_amount",
    "total_amount",
    "payment_type",
]

ZONE_SOURCE_URL = "https://d37ci6vzurychx.cloudfront.net/misc/taxi_zone_lookup.csv"
WEATHER_SOURCE_URL = (
    "https://www.ncei.noaa.gov/data/"
    "global-historical-climatology-network-daily/access/USW00094728.csv"
)
TAXI_SOURCE_TEMPLATE = (
    "https://d37ci6vzurychx.cloudfront.net/trip-data/"
    "yellow_tripdata_{year}-{month:02d}.parquet"
)

GHCND_RAW_UNITS = {
    "TMAX": "tenths of degrees Celsius",
    "TMIN": "tenths of degrees Celsius",
    "PRCP": "tenths of millimetres",
    "AWND": "tenths of metres per second",
    "SNOW": "millimetres",
}
WEATHER_OVERALL_PREFERRED = {
    "TMAX": 0.98,
    "TMIN": 0.98,
    "PRCP": 0.98,
    "AWND": 0.95,
    "SNOW": 0.95,
}
WEATHER_MINIMUM_ANNUAL = 0.90
WEATHER_START = pd.Timestamp("2015-01-01")
WEATHER_END = pd.Timestamp("2024-12-31")

TAXI_BATCH_SIZE = 200_000
DUCKDB_MEMORY_LIMIT = "1GB"
DUCKDB_THREADS = 2
TAXI_DISTANCE_DIAGNOSTIC_MILES = 100.0
TAXI_MONETARY_DIAGNOSTIC_ABS = 1_000.0
TLC_PAYMENT_TYPE_CODES = {
    1: "Credit card",
    2: "Cash",
    3: "No charge",
    4: "Dispute",
    5: "Unknown",
    6: "Voided trip",
}


@dataclass(frozen=True)
class ValidationSpec:
    dataset: str
    label: str
    organization: str
    requested_url: str
    path: Path
    source_format: str
    unit_convention: dict[str, str] | str
    dataset_version: str
    kind: str
    year: int | None = None
    month: int | None = None


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def portable_path(path: Path) -> str:
    return path.resolve().relative_to(PROJECT_ROOT.resolve()).as_posix()


def safe_unlink(path: Path | None, context: str) -> None:
    if path is None or not path.exists():
        return
    try:
        path.unlink()
    except OSError as cleanup_error:
        print(
            f"WARNING: cleanup failed for {path} while {context}: {cleanup_error}",
            file=sys.stderr,
        )


def iso_date(value: Any) -> str | None:
    if value is None or pd.isna(value):
        return None
    return pd.Timestamp(value).isoformat()


def dependency_versions() -> dict[str, str]:
    versions: dict[str, str] = {"python": sys.version.split()[0]}
    for package in ("pandas", "pyarrow", "duckdb"):
        try:
            versions[package] = importlib.metadata.version(package)
        except importlib.metadata.PackageNotFoundError:
            versions[package] = "not installed"
    return versions


def load_manifest() -> dict[str, Any]:
    if not MANIFEST_PATH.exists():
        return {"manifest_version": 2, "files": []}
    with MANIFEST_PATH.open("r", encoding="utf-8") as handle:
        manifest = json.load(handle)
    if not isinstance(manifest, dict) or not isinstance(manifest.get("files"), list):
        raise ValueError(f"Invalid manifest structure: {MANIFEST_PATH}")
    return manifest


def manifest_entry(manifest: dict[str, Any], dataset: str) -> dict[str, Any] | None:
    return next(
        (entry for entry in manifest["files"] if entry.get("dataset") == dataset),
        None,
    )


def write_json_atomic(path: Path, content: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            newline="\n",
            prefix=f"{path.name}.",
            suffix=".tmp",
            dir=path.parent,
            delete=False,
        ) as handle:
            temporary_path = Path(handle.name)
            json.dump(content, handle, indent=2, ensure_ascii=False, sort_keys=True)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary_path, path)
        temporary_path = None
    finally:
        safe_unlink(temporary_path, f"cleaning an incomplete JSON write for {path.name}")


def calculate_sha256(path: Path) -> tuple[str, int]:
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(4 * 1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
            size += len(chunk)
    return digest.hexdigest(), size


def ensure_file(path: Path) -> None:
    if not path.is_file():
        raise FileNotFoundError(f"Required raw file is not present: {path}")
    if path.stat().st_size == 0:
        raise ValueError(f"Raw file is empty: {path}")


def new_result() -> dict[str, Any]:
    return {
        "errors": [],
        "warnings": [],
        "checks": {},
        "row_count": None,
        "schema": None,
        "columns": None,
        "minimum_date": None,
        "maximum_date": None,
        "current_sha256": None,
        "current_file_size": None,
        "file_identity_status": "not_checked",
        "source_metadata": {},
        "validation_status": "validation_incomplete",
    }


def add_check(
    result: dict[str, Any], name: str, status: str, details: Any
) -> None:
    result["checks"][name] = {"status": status, "details": details}


def finish_result(result: dict[str, Any]) -> dict[str, Any]:
    if result["errors"]:
        result["validation_status"] = "failed"
    elif result["warnings"]:
        result["validation_status"] = "passed_with_warnings"
    else:
        result["validation_status"] = "passed"
    return result


def assess_file_identity(
    path: Path,
    entry: dict[str, Any] | None,
    result: dict[str, Any],
) -> bool:
    current_sha256, current_size = calculate_sha256(path)
    result["current_sha256"] = current_sha256
    result["current_file_size"] = current_size

    recorded_sha = None if entry is None else (
        entry.get("acquisition_sha256") or entry.get("sha256")
    )
    recorded_size = None if entry is None else (
        entry.get("acquisition_file_size")
        if entry.get("acquisition_file_size") is not None
        else entry.get("file_size")
    )
    origin = None if entry is None else entry.get("byte_origin")

    identity_details = {
        "byte_origin": origin,
        "recorded_sha256": recorded_sha,
        "recorded_file_size": recorded_size,
        "current_sha256": current_sha256,
        "current_file_size": current_size,
    }

    if recorded_sha is None and recorded_size is None:
        result["file_identity_status"] = "manually_supplied_unrecorded"
        result["warnings"].append(
            "No acquisition hash/size exists; treating this as a manually supplied file."
        )
        add_check(result, "file_identity", "warning", identity_details)
        return True

    if recorded_sha is None or recorded_size is None:
        result["file_identity_status"] = "incomplete_acquisition_metadata"
        result["errors"].append(
            "Acquisition identity is incomplete: both SHA-256 and file size are required."
        )
        add_check(result, "file_identity", "failed", identity_details)
        return False

    if recorded_sha != current_sha256 or int(recorded_size) != current_size:
        if origin == "downloaded" or (entry and entry.get("retrieval_timestamp")):
            identity = "modified_after_download"
        else:
            identity = "modified_after_recording"
        result["file_identity_status"] = identity
        result["errors"].append(
            "Current bytes disagree with recorded acquisition bytes; validation cannot pass."
        )
        add_check(result, "file_identity", "failed", identity_details)
        return False

    if origin == "downloaded" or (entry and entry.get("retrieval_timestamp")):
        identity = "downloaded_and_unchanged"
    else:
        identity = "manually_supplied_unchanged"
    result["file_identity_status"] = identity
    add_check(result, "file_identity", "passed", identity_details)
    return True


def report_path_for(dataset: str) -> Path:
    safe_name = "".join(character if character.isalnum() or character in "-_" else "_" for character in dataset)
    return REPORT_DIRECTORY / f"{safe_name}.validation.json"


def persist_validation(
    spec: ValidationSpec,
    result: dict[str, Any],
    manifest: dict[str, Any],
) -> Path:
    validation_timestamp = utc_now()
    finish_result(result)
    report_path = report_path_for(spec.dataset)
    existing_entry = manifest_entry(manifest, spec.dataset)
    acquisition_metadata = {
        key: None if existing_entry is None else existing_entry.get(key)
        for key in (
            "byte_origin",
            "requested_url",
            "resolved_url",
            "retrieval_timestamp",
            "http_status",
            "http_etag",
            "http_last_modified",
            "content_type",
            "acquisition_file_size",
            "acquisition_sha256",
            "downloader_version",
            "documentation_url",
        )
    }
    report = {
        "dataset": spec.dataset,
        "label": spec.label,
        "organization": spec.organization,
        "requested_url": spec.requested_url,
        "local_relative_path": portable_path(spec.path),
        "source_format": spec.source_format,
        "unit_convention": spec.unit_convention,
        "dataset_version": spec.dataset_version,
        "validation_timestamp": validation_timestamp,
        "validator_version": VALIDATOR_VERSION,
        "dependency_versions": dependency_versions(),
        "acquisition_metadata": acquisition_metadata,
        **result,
    }
    write_json_atomic(report_path, report)

    manifest["manifest_version"] = 2
    entry = existing_entry
    if entry is None:
        entry = {"dataset": spec.dataset}
        manifest["files"].append(entry)

    entry.update(
        {
            "dataset": spec.dataset,
            "organization": spec.organization,
            "source_url": spec.requested_url,
            "requested_url": entry.get("requested_url") or spec.requested_url,
            "local_relative_path": portable_path(spec.path),
            "dataset_version": entry.get("dataset_version") or spec.dataset_version,
            "source_format": entry.get("source_format") or spec.source_format,
            "unit_convention": entry.get("unit_convention") or spec.unit_convention,
            "row_count": result.get("row_count"),
            "schema": result.get("schema"),
            "columns": result.get("columns"),
            "minimum_date": result.get("minimum_date"),
            "maximum_date": result.get("maximum_date"),
            "validated_file_size": result.get("current_file_size"),
            "validated_sha256": result.get("current_sha256"),
            "file_identity_status": result.get("file_identity_status"),
            "source_metadata": result.get("source_metadata"),
            "validation_timestamp": validation_timestamp,
            "validator_version": VALIDATOR_VERSION,
            "validation_report": portable_path(report_path),
            "validation_status": result["validation_status"],
        }
    )

    if result.get("file_identity_status") == "manually_supplied_unrecorded":
        entry.update(
            {
                "byte_origin": "manually_supplied",
                "file_size": result.get("current_file_size"),
                "sha256": result.get("current_sha256"),
                "retrieval_timestamp": None,
            }
        )

    manifest["files"].sort(key=lambda item: str(item.get("dataset", "")))
    manifest["last_updated"] = validation_timestamp
    write_json_atomic(MANIFEST_PATH, manifest)
    return report_path


def build_spec(dataset: str, year: int | None, month: int | None) -> ValidationSpec:
    if dataset in {"zone", "weather"} and (year is not None or month is not None):
        raise ValueError(f"--year/--month are not valid for the {dataset} dataset.")
    if dataset == "zone":
        return ValidationSpec(
            dataset="nyc_tlc_taxi_zone_lookup",
            label="NYC TLC Taxi Zone Lookup",
            organization="New York City Taxi and Limousine Commission",
            requested_url=ZONE_SOURCE_URL,
            path=ZONE_LOOKUP_PATH,
            source_format="NYC TLC Taxi Zone Lookup CSV",
            unit_convention="not applicable",
            dataset_version="current TLC lookup published at retrieval time",
            kind="zone",
        )
    if dataset == "weather":
        return ValidationSpec(
            dataset=f"noaa_ghcnd_{WEATHER_STATION_ID}",
            label=f"NOAA GHCN-Daily {WEATHER_STATION_ID}",
            organization="NOAA National Centers for Environmental Information",
            requested_url=WEATHER_SOURCE_URL,
            path=WEATHER_PATH,
            source_format="raw GHCN-Daily period-of-record station CSV",
            unit_convention=GHCND_RAW_UNITS,
            dataset_version="GHCN-Daily Version 3 mutable daily archive",
            kind="weather",
        )
    if dataset == "taxi":
        if year is None or month is None:
            raise ValueError("Taxi validation requires both --year and --month.")
        if year < 2009 or year > datetime.now(timezone.utc).year:
            raise ValueError("--year must be between 2009 and the current year.")
        if not 1 <= month <= 12:
            raise ValueError("--month must be between 1 and 12.")
        filename = f"yellow_tripdata_{year}-{month:02d}.parquet"
        return ValidationSpec(
            dataset=f"nyc_tlc_yellow_taxi_{year}_{month:02d}",
            label=f"NYC TLC Yellow Taxi {year}-{month:02d}",
            organization="New York City Taxi and Limousine Commission",
            requested_url=TAXI_SOURCE_TEMPLATE.format(year=year, month=month),
            path=TAXI_DIRECTORY / filename,
            source_format="NYC TLC monthly Yellow Taxi Apache Parquet",
            unit_convention=(
                "TLC data-dictionary units: trip distance in miles, monetary fields in "
                "US dollars, and NYC local wall-clock pickup/dropoff timestamps"
            ),
            dataset_version=f"TLC Yellow Taxi monthly release {year}-{month:02d}",
            kind="taxi",
            year=year,
            month=month,
        )
    raise ValueError(f"Unsupported dataset: {dataset}")


def read_zone_lookup_csv(path: Path) -> pd.DataFrame:
    """Read TLC zone categories while treating only empty CSV fields as missing."""
    return pd.read_csv(path, keep_default_na=False, na_values=[""])


def validate_zone_lookup(path: Path, result: dict[str, Any]) -> None:
    frame = read_zone_lookup_csv(path)
    result["row_count"] = int(len(frame))
    result["columns"] = frame.columns.tolist()
    result["schema"] = {column: str(dtype) for column, dtype in frame.dtypes.items()}

    missing_columns = sorted(ZONE_REQUIRED_COLUMNS - set(frame.columns))
    add_check(
        result,
        "required_columns",
        "failed" if missing_columns else "passed",
        {"missing": missing_columns},
    )
    if missing_columns:
        result["errors"].append(f"Missing required columns: {missing_columns}")

    duplicate_rows = int(frame.duplicated(keep="first").sum())
    add_check(result, "duplicate_full_rows", "warning" if duplicate_rows else "passed", duplicate_rows)
    if duplicate_rows:
        result["warnings"].append(f"Zone lookup has {duplicate_rows} excess duplicate rows.")

    missingness = {column: int(count) for column, count in frame.isna().sum().items()}
    add_check(result, "missing_values", "passed", missingness)

    if "LocationID" not in frame.columns:
        return
    numeric = pd.to_numeric(frame["LocationID"], errors="coerce")
    non_numeric_or_missing = int(numeric.isna().sum())
    non_finite_mask = numeric.isin([float("inf"), float("-inf")])
    non_finite = int(non_finite_mask.sum())
    finite = numeric.notna() & ~non_finite_mask
    non_integer = int((finite & ((numeric % 1).abs() > 1e-12)).sum())
    non_positive = int((finite & (numeric <= 0)).sum())
    valid = numeric.loc[finite & (numeric > 0) & ((numeric % 1).abs().le(1e-12))]
    duplicate_id_rows = int(valid.duplicated(keep=False).sum())
    id_details = {
        "missing_or_non_numeric": non_numeric_or_missing,
        "non_finite": non_finite,
        "non_integer": non_integer,
        "non_positive": non_positive,
        "duplicate_rows_participating": duplicate_id_rows,
        "unique_valid_ids": int(valid.nunique()),
    }
    id_failed = any(
        id_details[key]
        for key in (
            "missing_or_non_numeric",
            "non_finite",
            "non_integer",
            "non_positive",
            "duplicate_rows_participating",
        )
    )
    add_check(result, "LocationID_integrity", "failed" if id_failed else "passed", id_details)
    if id_failed:
        result["errors"].append("LocationID must be positive, finite, integer-valued, and unique.")


def expected_days(year: int) -> int:
    return (date(year + 1, 1, 1) - date(year, 1, 1)).days


def flag_counts(series: pd.Series) -> dict[str, int]:
    normalized = series.fillna("").astype(str).str.strip()
    normalized = normalized.loc[normalized != ""]
    return {str(key): int(value) for key, value in normalized.value_counts().sort_index().items()}


def weather_attribute_components(
    frame: pd.DataFrame, variable: str
) -> dict[str, pd.Series]:
    blank = pd.Series("", index=frame.index, dtype="string")
    components = {
        "measurement": blank.copy(),
        "quality": blank.copy(),
        "source": blank.copy(),
        "observation_time": blank.copy(),
    }
    combined = f"{variable}_ATTRIBUTES"
    if combined in frame.columns:
        split = frame[combined].fillna("").astype(str).str.split(",", expand=True)
        for position, name in enumerate(components):
            if position in split.columns:
                components[name] = split[position].fillna("").astype("string").str.strip()

    aliases = {
        "measurement": [f"{variable}_MFLAG", f"{variable}_MEASUREMENT_FLAG"],
        "quality": [f"{variable}_QFLAG", f"{variable}_QUALITY_FLAG"],
        "source": [f"{variable}_SFLAG", f"{variable}_SOURCE_FLAG"],
        "observation_time": [f"{variable}_OBS_TIME", f"{variable}_TIME"],
    }
    for name, candidates in aliases.items():
        for candidate in candidates:
            if candidate in frame.columns:
                components[name] = frame[candidate].fillna("").astype("string").str.strip()
                break
    return components


def meteorological_season(month: int) -> str:
    if month in (12, 1, 2):
        return "winter"
    if month in (3, 4, 5):
        return "spring"
    if month in (6, 7, 8):
        return "summer"
    return "autumn"


def validate_weather_units(
    target_numeric: pd.DataFrame,
    result: dict[str, Any],
) -> None:
    converted_bounds = {
        "TMAX": (-40.0, 55.0),
        "TMIN": (-50.0, 45.0),
        "PRCP": (0.0, 400.0),
        "AWND": (0.0, 70.0),
        "SNOW": (0.0, 1200.0),
    }
    divisors = {"TMAX": 10.0, "TMIN": 10.0, "PRCP": 10.0, "AWND": 10.0, "SNOW": 1.0}
    unit_details: dict[str, Any] = {
        "documented_source_units": GHCND_RAW_UNITS,
        "conversion_to_metric": {
            "TMAX": "divide by 10 to degrees Celsius",
            "TMIN": "divide by 10 to degrees Celsius",
            "PRCP": "divide by 10 to millimetres",
            "AWND": "divide by 10 to metres per second",
            "SNOW": "already millimetres; do not divide",
        },
    }
    ambiguous = False
    implausible = False

    for variable in WEATHER_VARIABLES:
        raw = target_numeric[variable].dropna()
        fractional_count = int((((raw - raw.round()).abs()) > 1e-9).sum())
        converted = raw / divisors[variable]
        lower, upper = converted_bounds[variable]
        outside = int(((converted < lower) | (converted > upper)).sum())
        quantiles = (
            None
            if raw.empty
            else {
                "q01": float(raw.quantile(0.01)),
                "median": float(raw.median()),
                "q99": float(raw.quantile(0.99)),
            }
        )
        unit_details[variable] = {
            "non_missing_count": int(raw.size),
            "fractional_raw_values": fractional_count,
            "raw_quantiles": quantiles,
            "converted_minimum": None if converted.empty else float(converted.min()),
            "converted_maximum": None if converted.empty else float(converted.max()),
            "converted_values_outside_plausible_bounds": outside,
            "converted_plausible_bounds": [lower, upper],
        }
        if variable != "SNOW" and fractional_count:
            ambiguous = True
        if outside:
            implausible = True

    tmax = target_numeric["TMAX"].dropna()
    tmin = target_numeric["TMIN"].dropna()
    awnd = target_numeric["AWND"].dropna()
    magnitude_flags = {
        "TMAX_median_too_small_for_tenths": bool(not tmax.empty and abs(float(tmax.median())) < 50),
        "TMIN_median_too_small_for_tenths": bool(not tmin.empty and abs(float(tmin.median())) < 20),
        "AWND_positive_median_too_small_for_tenths": bool(
            not awnd.loc[awnd > 0].empty and float(awnd.loc[awnd > 0].median()) < 10
        ),
    }
    unit_details["representation_magnitude_flags"] = magnitude_flags
    ambiguous = ambiguous or any(magnitude_flags.values())

    if ambiguous:
        result["errors"].append(
            "Weather representation appears already converted or ambiguous; explicit unit review is required."
        )
    if implausible:
        result["errors"].append(
            "Converted weather values exceed prespecified plausible metric bounds."
        )
    status = "failed" if ambiguous or implausible else "passed"
    add_check(result, "weather_unit_representation", status, unit_details)


def validate_weather(path: Path, result: dict[str, Any]) -> None:
    frame = pd.read_csv(path, low_memory=False)
    result["row_count"] = int(len(frame))
    result["columns"] = frame.columns.tolist()
    result["schema"] = {column: str(dtype) for column, dtype in frame.dtypes.items()}

    missing_columns = sorted(WEATHER_REQUIRED_COLUMNS - set(frame.columns))
    add_check(result, "required_columns", "failed" if missing_columns else "passed", {"missing": missing_columns})
    if missing_columns:
        result["errors"].append(f"Missing required columns: {missing_columns}")
        return

    parsed_dates = pd.to_datetime(frame["DATE"], format="%Y-%m-%d", errors="coerce")
    invalid_dates = int(parsed_dates.isna().sum())
    valid_dates = parsed_dates.dropna()
    add_check(result, "DATE_parsing", "failed" if invalid_dates else "passed", {"invalid_rows": invalid_dates})
    if invalid_dates:
        result["errors"].append(f"DATE has {invalid_dates} values outside YYYY-MM-DD format.")
    if valid_dates.empty:
        result["errors"].append("No valid weather dates were found.")
        return

    result["minimum_date"] = iso_date(valid_dates.min())
    result["maximum_date"] = iso_date(valid_dates.max())
    duplicate_mask = parsed_dates.notna() & parsed_dates.duplicated(keep=False)
    duplicate_dates = int(duplicate_mask.sum())
    add_check(result, "DATE_uniqueness", "failed" if duplicate_dates else "passed", {"rows_participating": duplicate_dates})
    if duplicate_dates:
        result["errors"].append(f"DATE is not unique ({duplicate_dates} rows involved).")

    frame = frame.assign(_DATE=parsed_dates)
    station_metadata: dict[str, Any] = {}
    if "STATION" in frame.columns:
        stations = sorted(frame["STATION"].dropna().astype(str).str.strip().unique().tolist())
        station_metadata["station_ids"] = stations
        station_ok = stations == [WEATHER_STATION_ID]
        add_check(result, "station_identity", "passed" if station_ok else "failed", {"expected": WEATHER_STATION_ID, "observed": stations})
        if not station_ok:
            result["errors"].append(
                f"STATION must contain only {WEATHER_STATION_ID}; observed {stations}."
            )
    else:
        add_check(result, "station_identity", "warning", {"STATION_column": "absent"})
        result["warnings"].append("STATION column is absent; identity relies on source URL and filename.")

    for column in ("NAME", "LATITUDE", "LONGITUDE", "ELEVATION"):
        if column in frame.columns:
            values = frame[column].dropna().drop_duplicates().tolist()
            station_metadata[column.lower()] = values
            if len(values) > 1:
                result["warnings"].append(f"Weather metadata column {column} is not constant.")
    result["source_metadata"] = station_metadata

    target = frame.loc[frame["_DATE"].between(WEATHER_START, WEATHER_END, inclusive="both")].copy()
    quality_summaries: dict[str, Any] = {}
    quality_bad_masks: dict[str, pd.Series] = {}
    for variable in WEATHER_VARIABLES:
        components = weather_attribute_components(target, variable)
        quality_bad = components["quality"].fillna("").astype(str).str.strip().ne("")
        quality_bad_masks[variable] = quality_bad
        trace_mask = components["measurement"].fillna("").astype(str).str.strip().eq("T")
        quality_summaries[variable] = {
            "attribute_columns_present": sorted(
                column for column in frame.columns if column.startswith(f"{variable}_")
            ),
            "measurement_flags": flag_counts(components["measurement"]),
            "quality_flags": flag_counts(components["quality"]),
            "source_flags": flag_counts(components["source"]),
            "observation_times": flag_counts(components["observation_time"]),
            "quality_flagged_rows": int(quality_bad.sum()),
            "trace_rows": int(trace_mask.sum()) if variable in {"PRCP", "SNOW"} else 0,
            "trace_dates": [
                item.strftime("%Y-%m-%d")
                for item in target.loc[trace_mask, "_DATE"].dropna().drop_duplicates().sort_values()
            ] if variable in {"PRCP", "SNOW"} else [],
        }
        if quality_bad.any():
            result["warnings"].append(
                f"{variable} has {int(quality_bad.sum())} NOAA quality-flagged rows; they are excluded from usability counts."
            )
    add_check(result, "NOAA_quality_attributes", "warning" if any(mask.any() for mask in quality_bad_masks.values()) else "passed", quality_summaries)

    target_numeric = pd.DataFrame(index=target.index)
    for variable in WEATHER_VARIABLES:
        original = target[variable]
        numeric = pd.to_numeric(original, errors="coerce")
        malformed = int((original.notna() & numeric.isna()).sum())
        non_finite_mask = numeric.isin([float("inf"), float("-inf")])
        non_finite = int(non_finite_mask.sum())
        if malformed:
            result["errors"].append(f"{variable} has {malformed} non-numeric values.")
        if non_finite:
            result["errors"].append(f"{variable} has {non_finite} non-finite values.")
        numeric = numeric.mask(non_finite_mask | quality_bad_masks[variable])
        target_numeric[variable] = numeric
    target_numeric["_DATE"] = target["_DATE"]

    reversed_temperature = int(
        (
            target_numeric["TMIN"].notna()
            & target_numeric["TMAX"].notna()
            & (target_numeric["TMIN"] > target_numeric["TMAX"])
        ).sum()
    )
    add_check(result, "TMIN_not_above_TMAX", "failed" if reversed_temperature else "passed", {"violations": reversed_temperature})
    if reversed_temperature:
        result["errors"].append(f"TMIN exceeds TMAX in {reversed_temperature} rows.")

    negative_counts = {
        variable: int((target_numeric[variable] < 0).sum())
        for variable in ("PRCP", "AWND", "SNOW")
    }
    add_check(result, "nonnegative_weather_values", "failed" if any(negative_counts.values()) else "passed", negative_counts)
    if any(negative_counts.values()):
        result["errors"].append(f"Negative PRCP/AWND/SNOW values found: {negative_counts}")

    validate_weather_units(target_numeric, result)

    calendar = pd.date_range(WEATHER_START, WEATHER_END, freq="D")
    duplicate_values = target_numeric["_DATE"].duplicated(keep=False)
    unique_target = target_numeric.loc[target_numeric["_DATE"].notna() & ~duplicate_values].copy()
    unique_target = unique_target.set_index("_DATE").sort_index()
    aligned = unique_target[WEATHER_VARIABLES].reindex(calendar)
    dates_present = pd.Index(target["_DATE"].dropna().drop_duplicates())
    missing_calendar_dates = calendar.difference(dates_present)

    unique_dates_by_year = target.groupby(target["_DATE"].dt.year)["_DATE"].nunique().to_dict()
    coverage_by_year: dict[str, Any] = {}
    for year in range(2015, 2025):
        observed = int(unique_dates_by_year.get(year, 0))
        expected = expected_days(year)
        coverage_by_year[str(year)] = {
            "unique_dates": observed,
            "expected_calendar_dates": expected,
            "missing_calendar_dates": expected - observed,
        }
        if observed == 0:
            result["errors"].append(f"Weather file has no observations for {year}.")
    dates_2024 = coverage_by_year["2024"]["unique_dates"]
    if dates_2024 != 366:
        result["errors"].append(f"2024 has {dates_2024} unique dates; exactly 366 are required.")
    if len(missing_calendar_dates):
        result["warnings"].append(
            f"The 2015-2024 calendar has {len(missing_calendar_dates)} absent station-date rows."
        )
    add_check(
        result,
        "calendar_coverage_2015_2024",
        "failed" if dates_2024 != 366 or any(item["unique_dates"] == 0 for item in coverage_by_year.values()) else ("warning" if len(missing_calendar_dates) else "passed"),
        {
            "expected_total_dates": int(len(calendar)),
            "missing_calendar_date_count": int(len(missing_calendar_dates)),
            "missing_calendar_dates": [item.strftime("%Y-%m-%d") for item in missing_calendar_dates],
            "by_year": coverage_by_year,
        },
    )

    overall: dict[str, Any] = {}
    by_year: dict[str, Any] = {}
    for variable in WEATHER_VARIABLES:
        observed = int(aligned[variable].notna().sum())
        proportion = observed / len(calendar)
        preferred = WEATHER_OVERALL_PREFERRED[variable]
        overall[variable] = {
            "observed_days": observed,
            "missing_days": int(len(calendar) - observed),
            "completeness": proportion,
            "preferred_minimum": preferred,
        }
        if proportion < preferred:
            result["warnings"].append(
                f"{variable} overall completeness {proportion:.2%} is below preferred {preferred:.0%}."
            )

    for year in range(2015, 2025):
        year_rows = aligned.loc[aligned.index.year == year]
        by_year[str(year)] = {}
        for variable in WEATHER_VARIABLES:
            observed = int(year_rows[variable].notna().sum())
            proportion = observed / len(year_rows)
            by_year[str(year)][variable] = {
                "observed_days": observed,
                "missing_days": int(len(year_rows) - observed),
                "completeness": proportion,
                "required_minimum": WEATHER_MINIMUM_ANNUAL,
            }
            if proportion < WEATHER_MINIMUM_ANNUAL:
                result["errors"].append(
                    f"{variable} completeness in {year} is {proportion:.2%}, below required 90%."
                )

    season_frame = pd.DataFrame(
        {
            "year": calendar.year,
            "season": [meteorological_season(month) for month in calendar.month],
        },
        index=calendar,
    )
    completely_missing_seasons: list[dict[str, Any]] = []
    for (year, season), dates in season_frame.groupby(["year", "season"]).groups.items():
        for variable in WEATHER_VARIABLES:
            if int(aligned.loc[dates, variable].notna().sum()) == 0:
                completely_missing_seasons.append(
                    {"year": int(year), "season": str(season), "variable": variable}
                )
    if completely_missing_seasons:
        result["errors"].append(
            "At least one required weather variable is completely missing for a year-season."
        )

    completeness_failed = any(
        details[variable]["completeness"] < WEATHER_MINIMUM_ANNUAL
        for details in by_year.values()
        for variable in WEATHER_VARIABLES
    ) or bool(completely_missing_seasons)
    completeness_warning = any(
        overall[variable]["completeness"] < WEATHER_OVERALL_PREFERRED[variable]
        for variable in WEATHER_VARIABLES
    )
    add_check(
        result,
        "weather_completeness",
        "failed" if completeness_failed else ("warning" if completeness_warning else "passed"),
        {
            "overall": overall,
            "by_year": by_year,
            "completely_missing_year_seasons": completely_missing_seasons,
            "SNOW_missing_values_were_not_replaced_with_zero": True,
        },
    )

    awnd_missing = aligned.index[aligned["AWND"].isna()]
    add_check(
        result,
        "AWND_missing_days",
        "warning" if len(awnd_missing) else "passed",
        {
            "count": int(len(awnd_missing)),
            "dates": [item.strftime("%Y-%m-%d") for item in awnd_missing],
            "includes_absent_calendar_rows": True,
        },
    )
    if len(awnd_missing):
        result["warnings"].append(f"AWND is unavailable for {len(awnd_missing)} calendar days.")


def quote_identifier(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def duckdb_duplicate_counts(
    paths: list[Path],
    all_columns: list[str],
    composite_columns: list[str],
    cross_file_only: bool,
) -> dict[str, Any]:
    path_argument: str | list[str] = str(paths[0]) if len(paths) == 1 else [str(path) for path in paths]
    with tempfile.TemporaryDirectory(prefix="nyc_taxi_duckdb_") as temporary_directory:
        connection = duckdb.connect(
            database=":memory:",
            config={
                "memory_limit": DUCKDB_MEMORY_LIMIT,
                "temp_directory": temporary_directory,
                "threads": str(DUCKDB_THREADS),
                "preserve_insertion_order": "false",
            },
        )
        try:
            def run_group(columns: list[str]) -> dict[str, int]:
                group_columns = ", ".join(quote_identifier(column) for column in columns)
                if cross_file_only:
                    source = "read_parquet(?, union_by_name=true, filename=true)"
                    query = f"""
                        WITH duplicate_groups AS (
                            SELECT COUNT(*) AS n, COUNT(DISTINCT filename) AS file_n
                            FROM {source}
                            GROUP BY {group_columns}
                            HAVING COUNT(DISTINCT filename) > 1
                        )
                        SELECT COALESCE(SUM(n), 0),
                               COALESCE(SUM(n - 1), 0),
                               COUNT(*)
                        FROM duplicate_groups
                    """
                else:
                    source = "read_parquet(?)"
                    query = f"""
                        WITH duplicate_groups AS (
                            SELECT COUNT(*) AS n
                            FROM {source}
                            GROUP BY {group_columns}
                            HAVING COUNT(*) > 1
                        )
                        SELECT COALESCE(SUM(n), 0),
                               COALESCE(SUM(n - 1), 0),
                               COUNT(*)
                        FROM duplicate_groups
                    """
                participating, excess, groups = connection.execute(query, [path_argument]).fetchone()
                return {
                    "rows_participating": int(participating),
                    "excess_rows": int(excess),
                    "duplicate_groups": int(groups),
                }

            return {
                "engine": "DuckDB exact out-of-core GROUP BY",
                "memory_limit": DUCKDB_MEMORY_LIMIT,
                "threads": DUCKDB_THREADS,
                "cross_file_only": cross_file_only,
                "full_row": run_group(all_columns),
                "composite_key_columns": composite_columns,
                "composite_key": run_group(composite_columns),
            }
        finally:
            connection.close()


def validated_zone_ids(manifest: dict[str, Any]) -> tuple[set[int] | None, str]:
    entry = manifest_entry(manifest, "nyc_tlc_taxi_zone_lookup")
    if entry is None or entry.get("validation_status") not in {"passed", "passed_with_warnings"}:
        return None, "zone lookup has not passed validation"
    if not ZONE_LOOKUP_PATH.is_file():
        return None, "validated zone lookup file is absent"
    current_hash, current_size = calculate_sha256(ZONE_LOOKUP_PATH)
    if (
        current_hash != entry.get("validated_sha256")
        or current_size != entry.get("validated_file_size")
    ):
        return None, "zone lookup bytes changed after validation"

    frame = pd.read_csv(ZONE_LOOKUP_PATH, usecols=["LocationID"])
    numeric = pd.to_numeric(frame["LocationID"], errors="coerce")
    finite = numeric.notna() & ~numeric.isin([float("inf"), float("-inf")])
    integral = (numeric % 1).abs().le(1e-12)
    valid = numeric.loc[finite & integral & (numeric > 0)]
    if len(valid) != len(frame) or valid.duplicated().any():
        return None, "zone lookup no longer satisfies LocationID integrity"
    return {int(value) for value in valid}, "validated and byte-identical"


def arrow_missing_count(array: pa.Array) -> int:
    count = int(array.null_count)
    if pa.types.is_floating(array.type):
        nan_mask = pc.fill_null(pc.is_nan(array), False)
        nan_count = pc.sum(nan_mask).as_py()
        count += int(nan_count or 0)
    return count


def update_minimum(current: pd.Timestamp | None, candidate: Any) -> pd.Timestamp | None:
    if candidate is None or pd.isna(candidate):
        return current
    value = pd.Timestamp(candidate)
    return value if current is None or value < current else current


def update_maximum(current: pd.Timestamp | None, candidate: Any) -> pd.Timestamp | None:
    if candidate is None or pd.isna(candidate):
        return current
    value = pd.Timestamp(candidate)
    return value if current is None or value > current else current


def update_numeric_extrema(
    current_minimum: float | None,
    current_maximum: float | None,
    values: pd.Series,
) -> tuple[float | None, float | None]:
    observed = values.dropna()
    if observed.empty:
        return current_minimum, current_maximum
    candidate_minimum = float(observed.min())
    candidate_maximum = float(observed.max())
    if current_minimum is None or candidate_minimum < current_minimum:
        current_minimum = candidate_minimum
    if current_maximum is None or candidate_maximum > current_maximum:
        current_maximum = candidate_maximum
    return current_minimum, current_maximum


def diagnostic_number(value: float | None) -> int | float | None:
    if value is None:
        return None
    return int(value) if float(value).is_integer() else float(value)


def numeric_distribution_key(value: Any) -> str:
    numeric = float(value)
    return str(int(numeric)) if numeric.is_integer() else format(numeric, ".15g")


def update_numeric_distribution(counter: Counter[str], values: pd.Series) -> None:
    for value, count in values.dropna().value_counts().items():
        counter[numeric_distribution_key(value)] += int(count)


def update_date_distribution(counter: Counter[str], values: pd.Series) -> None:
    for value, count in values.dropna().dt.strftime("%Y-%m-%d").value_counts().items():
        counter[str(value)] += int(count)


def sorted_counter(counter: Counter[str]) -> dict[str, int]:
    return {key: int(counter[key]) for key in sorted(counter)}


def validate_taxi(
    spec: ValidationSpec,
    result: dict[str, Any],
    manifest: dict[str, Any],
) -> None:
    parquet = pq.ParquetFile(spec.path)
    schema = parquet.schema_arrow
    result["row_count"] = int(parquet.metadata.num_rows)
    result["columns"] = schema.names
    result["schema"] = {field.name: str(field.type) for field in schema}
    add_check(
        result,
        "parquet_metadata",
        "passed",
        {"row_groups": int(parquet.metadata.num_row_groups), "rows": result["row_count"]},
    )

    missing_columns = sorted(TAXI_REQUIRED_COLUMNS - set(schema.names))
    add_check(result, "required_columns", "failed" if missing_columns else "passed", {"missing": missing_columns})
    if missing_columns:
        result["errors"].append(f"Missing required taxi columns: {missing_columns}")
        return

    schema_errors: list[str] = []
    for column in ("tpep_pickup_datetime", "tpep_dropoff_datetime"):
        if not pa.types.is_timestamp(schema.field(column).type):
            schema_errors.append(f"{column} is {schema.field(column).type}, expected timestamp")
    for column in TAXI_NUMERIC_COLUMNS:
        field_type = schema.field(column).type
        if not (
            pa.types.is_integer(field_type)
            or pa.types.is_floating(field_type)
            or pa.types.is_decimal(field_type)
        ):
            schema_errors.append(f"{column} is {field_type}, expected numeric")
    add_check(result, "required_dtypes", "failed" if schema_errors else "passed", schema_errors)
    if schema_errors:
        result["errors"].extend(schema_errors)
        return

    zone_ids, zone_reason = validated_zone_ids(manifest)
    if zone_ids is None:
        result["warnings"].append(f"LocationID compatibility not checked: {zone_reason}.")

    missingness = {column: 0 for column in schema.names}
    invalid = {
        "non_numeric_or_missing_type_conversion": {column: 0 for column in TAXI_NUMERIC_COLUMNS},
        "non_finite": {column: 0 for column in TAXI_NUMERIC_COLUMNS},
        "negative_passenger_count": 0,
        "nonpositive_trip_distance": 0,
        "negative_fare_amount": 0,
        "negative_tip_amount": 0,
        "negative_total_amount": 0,
        "nonpositive_trip_duration": 0,
        "trip_duration_over_24_hours": 0,
        "invalid_PULocationID_format": 0,
        "invalid_DOLocationID_format": 0,
    }
    zone_incompatible = {"PULocationID": 0, "DOLocationID": 0}
    zone_incompatible_values = {"PULocationID": set(), "DOLocationID": set()}
    pickup_min: pd.Timestamp | None = None
    pickup_max: pd.Timestamp | None = None
    dropoff_min: pd.Timestamp | None = None
    dropoff_max: pd.Timestamp | None = None
    invalid_pickup = 0
    invalid_dropoff = 0
    pickup_outside = 0
    dropoff_before_month = 0
    dropoff_in_next_month = 0
    dropoff_after_next_month = 0
    pickup_inside_month = 0
    pickup_other_month_same_year = 0
    pickup_before_analysis_year = 0
    pickup_after_analysis_year = 0
    pickup_out_of_month_dates: Counter[str] = Counter()
    dropoff_inside_month = 0
    dropoff_next_month_boundary = 0
    legitimate_cross_boundary_dropoffs = 0
    dropoff_before_analysis_year = 0
    dropoff_beyond_immediate_boundary = 0
    dropoff_anomalous_dates: Counter[str] = Counter()
    duration_minimum_seconds: float | None = None
    duration_maximum_seconds: float | None = None
    distance_details = {
        "negative_count": 0,
        "zero_count": 0,
        "over_100_miles_count": 0,
        "minimum": None,
        "maximum": None,
    }
    monetary_details = {
        column: {
            "negative_count": 0,
            "zero_count": 0,
            "absolute_value_over_1000_count": 0,
            "minimum": None,
            "maximum": None,
        }
        for column in ("fare_amount", "tip_amount", "total_amount")
    }
    passenger_distribution: Counter[str] = Counter()
    passenger_unexpected_distribution: Counter[str] = Counter()
    passenger_outside_range = 0
    payment_distribution: Counter[str] = Counter()
    payment_unexpected_distribution: Counter[str] = Counter()
    payment_zero_count = 0
    payment_unexpected_count = 0
    processed_rows = 0
    batch_count = 0

    nominal_start = pd.Timestamp(year=spec.year, month=spec.month, day=1)
    nominal_end = nominal_start + pd.offsets.MonthBegin(1)
    following_month_end = nominal_end + pd.offsets.MonthBegin(1)
    immediate_boundary_end = nominal_end + pd.Timedelta(days=1)
    analysis_year_start = pd.Timestamp(year=spec.year, month=1, day=1)
    analysis_year_end = pd.Timestamp(year=spec.year + 1, month=1, day=1)

    print(
        f"Streaming {result['row_count']:,} rows in batches of at most {TAXI_BATCH_SIZE:,}..."
    )
    for batch in parquet.iter_batches(batch_size=TAXI_BATCH_SIZE, columns=schema.names):
        batch_count += 1
        batch_rows = batch.num_rows
        processed_rows += batch_rows
        for index, column in enumerate(batch.schema.names):
            missingness[column] += arrow_missing_count(batch.column(index))

        values = {
            column: batch.column(batch.schema.get_field_index(column)).to_pandas()
            for column in TAXI_REQUIRED_COLUMNS
        }
        pickup = pd.to_datetime(values["tpep_pickup_datetime"], errors="coerce")
        dropoff = pd.to_datetime(values["tpep_dropoff_datetime"], errors="coerce")
        invalid_pickup += int(pickup.isna().sum())
        invalid_dropoff += int(dropoff.isna().sum())
        pickup_min = update_minimum(pickup_min, pickup.min())
        pickup_max = update_maximum(pickup_max, pickup.max())
        dropoff_min = update_minimum(dropoff_min, dropoff.min())
        dropoff_max = update_maximum(dropoff_max, dropoff.max())

        pickup_valid = pickup.notna()
        pickup_inside_mask = pickup_valid & pickup.between(
            nominal_start, nominal_end, inclusive="left"
        )
        pickup_other_month_mask = (
            pickup_valid
            & pickup.between(analysis_year_start, analysis_year_end, inclusive="left")
            & ~pickup_inside_mask
        )
        pickup_before_year_mask = pickup_valid & (pickup < analysis_year_start)
        pickup_after_year_mask = pickup_valid & (pickup >= analysis_year_end)
        pickup_outside_mask = pickup_valid & ~pickup_inside_mask
        pickup_inside_month += int(pickup_inside_mask.sum())
        pickup_other_month_same_year += int(pickup_other_month_mask.sum())
        pickup_before_analysis_year += int(pickup_before_year_mask.sum())
        pickup_after_analysis_year += int(pickup_after_year_mask.sum())
        pickup_outside += int(pickup_outside_mask.sum())
        update_date_distribution(
            pickup_out_of_month_dates, pickup.loc[pickup_outside_mask]
        )

        dropoff_valid = dropoff.notna()
        dropoff_inside_mask = dropoff_valid & dropoff.between(
            nominal_start, nominal_end, inclusive="left"
        )
        dropoff_boundary_mask = dropoff_valid & dropoff.between(
            nominal_end, immediate_boundary_end, inclusive="left"
        )
        legitimate_boundary_mask = pickup_inside_mask & dropoff_boundary_mask
        dropoff_before_year_mask = dropoff_valid & (dropoff < analysis_year_start)
        dropoff_before_month_mask = dropoff_valid & (dropoff < nominal_start)
        dropoff_in_next_month_mask = dropoff_valid & dropoff.between(
            nominal_end, following_month_end, inclusive="left"
        )
        dropoff_beyond_boundary_mask = dropoff_valid & (
            dropoff >= immediate_boundary_end
        )
        dropoff_after_next_month_mask = dropoff_valid & (
            dropoff >= following_month_end
        )
        dropoff_anomalous_mask = dropoff_before_month_mask | dropoff_beyond_boundary_mask
        dropoff_inside_month += int(dropoff_inside_mask.sum())
        dropoff_next_month_boundary += int(dropoff_boundary_mask.sum())
        legitimate_cross_boundary_dropoffs += int(legitimate_boundary_mask.sum())
        dropoff_before_analysis_year += int(dropoff_before_year_mask.sum())
        dropoff_before_month += int(dropoff_before_month_mask.sum())
        dropoff_in_next_month += int(dropoff_in_next_month_mask.sum())
        dropoff_beyond_immediate_boundary += int(dropoff_beyond_boundary_mask.sum())
        dropoff_after_next_month += int(dropoff_after_next_month_mask.sum())
        update_date_distribution(
            dropoff_anomalous_dates, dropoff.loc[dropoff_anomalous_mask]
        )

        duration = dropoff - pickup
        duration_seconds = duration.dt.total_seconds()
        duration_minimum_seconds, duration_maximum_seconds = update_numeric_extrema(
            duration_minimum_seconds, duration_maximum_seconds, duration_seconds
        )
        invalid["nonpositive_trip_duration"] += int((duration <= pd.Timedelta(0)).sum())
        invalid["trip_duration_over_24_hours"] += int((duration > pd.Timedelta(hours=24)).sum())

        numeric_values: dict[str, pd.Series] = {}
        for column in TAXI_NUMERIC_COLUMNS:
            original = values[column]
            numeric = pd.to_numeric(original, errors="coerce")
            invalid["non_numeric_or_missing_type_conversion"][column] += int(
                (original.notna() & numeric.isna()).sum()
            )
            non_finite = numeric.isin([float("inf"), float("-inf")])
            invalid["non_finite"][column] += int(non_finite.sum())
            numeric_values[column] = numeric.mask(non_finite)

        distance = numeric_values["trip_distance"]
        distance_details["negative_count"] += int((distance < 0).sum())
        distance_details["zero_count"] += int((distance == 0).sum())
        distance_details["over_100_miles_count"] += int(
            (distance > TAXI_DISTANCE_DIAGNOSTIC_MILES).sum()
        )
        distance_details["minimum"], distance_details["maximum"] = (
            update_numeric_extrema(
                distance_details["minimum"], distance_details["maximum"], distance
            )
        )

        for column in ("fare_amount", "tip_amount", "total_amount"):
            monetary = numeric_values[column]
            details = monetary_details[column]
            details["negative_count"] += int((monetary < 0).sum())
            details["zero_count"] += int((monetary == 0).sum())
            details["absolute_value_over_1000_count"] += int(
                (monetary.abs() > TAXI_MONETARY_DIAGNOSTIC_ABS).sum()
            )
            details["minimum"], details["maximum"] = update_numeric_extrema(
                details["minimum"], details["maximum"], monetary
            )

        passenger = numeric_values["passenger_count"]
        update_numeric_distribution(passenger_distribution, passenger)
        passenger_unexpected_mask = passenger.notna() & (
            (passenger < 0) | (passenger > 6)
        )
        passenger_outside_range += int(passenger_unexpected_mask.sum())
        update_numeric_distribution(
            passenger_unexpected_distribution,
            passenger.loc[passenger_unexpected_mask],
        )

        payment = numeric_values["payment_type"]
        update_numeric_distribution(payment_distribution, payment)
        payment_zero_count += int((payment == 0).sum())
        payment_unexpected_mask = payment.notna() & ~payment.isin(
            TLC_PAYMENT_TYPE_CODES
        )
        payment_unexpected_count += int(payment_unexpected_mask.sum())
        update_numeric_distribution(
            payment_unexpected_distribution,
            payment.loc[payment_unexpected_mask],
        )

        invalid["negative_passenger_count"] += int((numeric_values["passenger_count"] < 0).sum())
        invalid["nonpositive_trip_distance"] += int((numeric_values["trip_distance"] <= 0).sum())
        invalid["negative_fare_amount"] += int((numeric_values["fare_amount"] < 0).sum())
        invalid["negative_tip_amount"] += int((numeric_values["tip_amount"] < 0).sum())
        invalid["negative_total_amount"] += int((numeric_values["total_amount"] < 0).sum())

        for column in ("PULocationID", "DOLocationID"):
            location = numeric_values[column]
            valid_format = location.notna() & (location > 0) & ((location % 1).abs() <= 1e-12)
            invalid[f"invalid_{column}_format"] += int((location.notna() & ~valid_format).sum())
            if zone_ids is not None:
                incompatible = valid_format & ~location.isin(zone_ids)
                zone_incompatible[column] += int(incompatible.sum())
                zone_incompatible_values[column].update(
                    int(value) for value in location.loc[incompatible].unique()
                )

    add_check(
        result,
        "streamed_row_count",
        "passed" if processed_rows == result["row_count"] else "failed",
        {
            "metadata_rows": result["row_count"],
            "processed_rows": processed_rows,
            "batch_size": TAXI_BATCH_SIZE,
            "number_of_batches": batch_count,
        },
    )
    if processed_rows != result["row_count"]:
        result["errors"].append("Streamed row count disagrees with Parquet metadata.")

    result["minimum_date"] = iso_date(pickup_min)
    result["maximum_date"] = iso_date(pickup_max)
    add_check(result, "missing_values", "passed", missingness)
    add_check(
        result,
        "datetime_ranges",
        "failed" if invalid_pickup or invalid_dropoff else "passed",
        {
            "invalid_pickup": invalid_pickup,
            "invalid_dropoff": invalid_dropoff,
            "pickup_minimum": iso_date(pickup_min),
            "pickup_maximum": iso_date(pickup_max),
            "dropoff_minimum": iso_date(dropoff_min),
            "dropoff_maximum": iso_date(dropoff_max),
        },
    )
    if invalid_pickup or invalid_dropoff:
        result["errors"].append("Pickup/dropoff columns contain unparseable timestamps.")

    month_details = {
        "nominal_interval": f"[{nominal_start.isoformat()}, {nominal_end.isoformat()})",
        "pickup_records_outside_nominal_month": pickup_outside,
        "dropoffs_before_nominal_month": dropoff_before_month,
        "dropoffs_in_immediately_following_month_cross_boundary_diagnostic": dropoff_in_next_month,
        "dropoffs_after_immediately_following_month": dropoff_after_next_month,
        "pickup": {
            "inside_nominal_month": pickup_inside_month,
            "in_another_month_of_analysis_year": pickup_other_month_same_year,
            "before_analysis_year": pickup_before_analysis_year,
            "after_analysis_year": pickup_after_analysis_year,
            "outside_nominal_month_total": pickup_outside,
            "exact_out_of_month_dates": sorted_counter(pickup_out_of_month_dates),
        },
        "dropoff": {
            "inside_nominal_month": dropoff_inside_month,
            "next_month_boundary_dropoffs": dropoff_next_month_boundary,
            "nominal_month_pickups_dropping_off_just_after_month_end": (
                legitimate_cross_boundary_dropoffs
            ),
            "before_nominal_month": dropoff_before_month,
            "before_analysis_year": dropoff_before_analysis_year,
            "beyond_expected_immediate_boundary": dropoff_beyond_immediate_boundary,
            "exact_anomalous_dates": sorted_counter(dropoff_anomalous_dates),
        },
        "interpretation": (
            "Dropoffs on the first day after nominal month-end are separated from "
            "suspicious dates. All boundary counts are diagnostic and no records are "
            "automatically removed."
        ),
    }
    add_check(
        result,
        "nominal_month_boundaries",
        "warning"
        if pickup_outside or dropoff_before_month or dropoff_beyond_immediate_boundary
        else "passed",
        month_details,
    )
    if pickup_outside:
        result["warnings"].append(f"{pickup_outside} pickups fall outside the nominal month.")
    if dropoff_before_month or dropoff_beyond_immediate_boundary:
        result["warnings"].append("Some dropoffs fall well outside the expected cross-boundary window.")

    duration_details = {
        "minimum_seconds": diagnostic_number(duration_minimum_seconds),
        "maximum_seconds": diagnostic_number(duration_maximum_seconds),
        "nonpositive_count": invalid["nonpositive_trip_duration"],
        "over_24_hours_count": invalid["trip_duration_over_24_hours"],
        "interpretation": "Diagnostics only; no duration cleaning rule is applied.",
    }
    add_check(
        result,
        "duration_diagnostics",
        "warning"
        if duration_details["nonpositive_count"]
        or duration_details["over_24_hours_count"]
        else "passed",
        duration_details,
    )

    distance_details["minimum"] = diagnostic_number(distance_details["minimum"])
    distance_details["maximum"] = diagnostic_number(distance_details["maximum"])
    distance_details["diagnostic_threshold_miles"] = TAXI_DISTANCE_DIAGNOSTIC_MILES
    distance_details["interpretation"] = (
        "The >100-mile threshold is diagnostic only and is not a cleaning rule."
    )
    add_check(
        result,
        "distance_diagnostics",
        "warning"
        if distance_details["negative_count"]
        or distance_details["zero_count"]
        or distance_details["over_100_miles_count"]
        else "passed",
        distance_details,
    )

    for details in monetary_details.values():
        details["minimum"] = diagnostic_number(details["minimum"])
        details["maximum"] = diagnostic_number(details["maximum"])
        details["diagnostic_absolute_threshold"] = TAXI_MONETARY_DIAGNOSTIC_ABS
    monetary_check_warning = any(
        details["negative_count"]
        or details["zero_count"]
        or details["absolute_value_over_1000_count"]
        for details in monetary_details.values()
    )
    add_check(
        result,
        "monetary_diagnostics",
        "warning" if monetary_check_warning else "passed",
        {
            **monetary_details,
            "interpretation": (
                "Diagnostics only; negative charges may represent reversals or "
                "corrections and are not automatically errors."
            ),
        },
    )

    passenger_details = {
        "missing_count": missingness["passenger_count"],
        "observed_value_distribution": sorted_counter(passenger_distribution),
        "diagnostic_expected_range": [0, 6],
        "outside_0_6_count": passenger_outside_range,
        "unexpected_values": sorted_counter(passenger_unexpected_distribution),
        "interpretation": "Diagnostics only; no passenger-count cleaning cutoff is applied.",
    }
    add_check(
        result,
        "passenger_count_diagnostics",
        "warning"
        if passenger_details["missing_count"] or passenger_outside_range
        else "passed",
        passenger_details,
    )
    if passenger_outside_range:
        result["warnings"].append(
            f"{passenger_outside_range} passenger_count values fall outside 0-6."
        )

    payment_details = {
        "missing_count": missingness["payment_type"],
        "observed_value_distribution": sorted_counter(payment_distribution),
        "payment_type_zero_count": payment_zero_count,
        "official_tlc_codes": {
            str(code): label for code, label in TLC_PAYMENT_TYPE_CODES.items()
        },
        "unexpected_code_count": payment_unexpected_count,
        "unexpected_codes": sorted_counter(payment_unexpected_distribution),
        "interpretation": (
            "Code 0 is an observed value, not a missing Parquet value; unexpected "
            "codes are diagnostic and are not automatically removed."
        ),
    }
    add_check(
        result,
        "payment_type_diagnostics",
        "warning" if payment_unexpected_count else "passed",
        payment_details,
    )
    if payment_unexpected_count:
        result["warnings"].append(
            f"{payment_unexpected_count} payment_type values are outside official TLC codes 1-6."
        )

    invalid_total = sum(value for value in invalid.values() if isinstance(value, int)) + sum(invalid["non_finite"].values()) + sum(invalid["non_numeric_or_missing_type_conversion"].values())
    add_check(result, "invalid_numerical_values", "warning" if invalid_total else "passed", invalid)
    if invalid_total:
        result["warnings"].append(
            "Taxi numerical/date diagnostics found suspect records; monetary negatives are reported as warnings because corrections/refunds can occur."
        )

    zone_details = {
        "lookup_status": zone_reason,
        "incompatible_row_counts": zone_incompatible,
        "incompatible_unique_ids": {
            column: sorted(values) for column, values in zone_incompatible_values.items()
        },
        "invalid_format_counts": {
            "PULocationID": invalid["invalid_PULocationID_format"],
            "DOLocationID": invalid["invalid_DOLocationID_format"],
        },
        "unmatched_pickup_row_count": zone_incompatible["PULocationID"],
        "unmatched_pickup_distinct_ids": sorted(
            zone_incompatible_values["PULocationID"]
        ),
        "unmatched_dropoff_row_count": zone_incompatible["DOLocationID"],
        "unmatched_dropoff_distinct_ids": sorted(
            zone_incompatible_values["DOLocationID"]
        ),
    }
    add_check(result, "zone_lookup_compatibility", "warning" if zone_ids is None or any(zone_incompatible.values()) else "passed", zone_details)
    if any(zone_incompatible.values()):
        result["warnings"].append("Taxi LocationIDs absent from the validated zone lookup were found.")

    print("Running exact out-of-core duplicate grouping with DuckDB...")
    duplicates = duckdb_duplicate_counts(
        [spec.path], schema.names, TAXI_COMPOSITE_KEY, cross_file_only=False
    )
    add_check(
        result,
        "duplicate_detection",
        "warning" if duplicates["full_row"]["excess_rows"] else "passed",
        duplicates,
    )
    if duplicates["full_row"]["excess_rows"]:
        result["warnings"].append(
            f"Found {duplicates['full_row']['excess_rows']} excess exact duplicate full rows."
        )

    add_check(
        result,
        "performance_metadata",
        "passed",
        {
            "parquet_metadata_row_count": result["row_count"],
            "streamed_row_count": processed_rows,
            "row_group_count": int(parquet.metadata.num_row_groups),
            "batch_size": TAXI_BATCH_SIZE,
            "number_of_batches": batch_count,
            "duckdb_memory_limit": duplicates["memory_limit"],
            "duckdb_threads": duplicates["threads"],
            "full_file_pandas_load_used": False,
            "duplicate_engine": duplicates["engine"],
        },
    )


def validate_annual_taxi(year: int) -> tuple[ValidationSpec, dict[str, Any], dict[str, Any]]:
    manifest = load_manifest()
    result = new_result()
    paths = [TAXI_DIRECTORY / f"yellow_tripdata_{year}-{month:02d}.parquet" for month in range(1, 13)]
    missing = [portable_path(path) for path in paths if not path.is_file()]
    if missing:
        result["errors"].append(f"Annual duplicate validation requires all 12 files; missing: {missing}")
        add_check(result, "annual_file_set", "failed", {"missing": missing})
    else:
        add_check(result, "annual_file_set", "passed", {"file_count": 12})

    component_files: list[dict[str, Any]] = []
    schemas: list[pa.Schema] = []
    all_identity_ok = not missing
    if not missing:
        for month, path in enumerate(paths, start=1):
            dataset = f"nyc_tlc_yellow_taxi_{year}_{month:02d}"
            component_result = new_result()
            entry = manifest_entry(manifest, dataset)
            monthly_validated = entry is not None and entry.get("validation_status") in {
                "passed",
                "passed_with_warnings",
            }
            if not monthly_validated:
                component_result["errors"].append(
                    "Monthly file must pass individual validation before annual grouping."
                )
            ok = assess_file_identity(path, entry, component_result) and monthly_validated
            if ok and (
                component_result["current_sha256"] != entry.get("validated_sha256")
                or component_result["current_file_size"] != entry.get("validated_file_size")
            ):
                component_result["errors"].append(
                    "Current monthly bytes disagree with the bytes from individual validation."
                )
                ok = False
            all_identity_ok = all_identity_ok and ok
            schema = pq.ParquetFile(path).schema_arrow
            schemas.append(schema)
            component_files.append(
                {
                    "dataset": dataset,
                    "local_relative_path": portable_path(path),
                    "current_sha256": component_result["current_sha256"],
                    "current_file_size": component_result["current_file_size"],
                    "file_identity_status": component_result["file_identity_status"],
                    "monthly_validation_status": None if entry is None else entry.get("validation_status"),
                }
            )
            result["warnings"].extend(component_result["warnings"])
            result["errors"].extend(component_result["errors"])

    if all_identity_ok:
        first_names = schemas[0].names
        schema_match = all(schema.equals(schemas[0]) for schema in schemas[1:])
        add_check(result, "annual_schema_consistency", "passed" if schema_match else "failed", {"identical_schemas": schema_match})
        if not schema_match:
            result["errors"].append("Monthly Parquet schemas are not identical for annual exact grouping.")
        else:
            print("Running annual cross-file exact duplicate grouping with DuckDB...")
            duplicates = duckdb_duplicate_counts(
                paths, first_names, TAXI_COMPOSITE_KEY, cross_file_only=True
            )
            add_check(
                result,
                "annual_cross_file_duplicates",
                "warning" if duplicates["full_row"]["excess_rows"] else "passed",
                duplicates,
            )
            if duplicates["full_row"]["excess_rows"]:
                result["warnings"].append(
                    "Exact full-row records appearing across multiple monthly files were found."
                )

    result["checks"]["component_file_identities"] = {
        "status": "passed" if all_identity_ok else "failed",
        "details": component_files,
    }
    result["source_metadata"] = {"component_files": component_files}
    result["row_count"] = None
    spec = ValidationSpec(
        dataset=f"nyc_tlc_yellow_taxi_{year}_annual_cross_file",
        label=f"NYC TLC Yellow Taxi {year} annual cross-file duplicates",
        organization="New York City Taxi and Limousine Commission",
        requested_url="12 monthly official TLC Parquet URLs recorded in component entries",
        path=TAXI_DIRECTORY,
        source_format="12 monthly NYC TLC Yellow Taxi Apache Parquet files",
        unit_convention="inherited from monthly TLC data dictionaries",
        dataset_version=f"TLC Yellow Taxi annual validation architecture {year}",
        kind="taxi-year",
        year=year,
    )
    return spec, result, manifest


def persist_annual_validation(
    spec: ValidationSpec, result: dict[str, Any], manifest: dict[str, Any]
) -> Path:
    validation_timestamp = utc_now()
    finish_result(result)
    report_path = report_path_for(spec.dataset)
    report = {
        "dataset": spec.dataset,
        "label": spec.label,
        "organization": spec.organization,
        "local_relative_path": portable_path(spec.path),
        "source_format": spec.source_format,
        "validation_timestamp": validation_timestamp,
        "validator_version": VALIDATOR_VERSION,
        "dependency_versions": dependency_versions(),
        **result,
    }
    write_json_atomic(report_path, report)
    entry = manifest_entry(manifest, spec.dataset)
    if entry is None:
        entry = {"dataset": spec.dataset}
        manifest["files"].append(entry)
    entry.update(
        {
            "organization": spec.organization,
            "source_url": spec.requested_url,
            "local_relative_path": portable_path(spec.path),
            "source_format": spec.source_format,
            "byte_origin": "composite_validation_record",
            "component_files": result["source_metadata"].get("component_files", []),
            "validation_timestamp": validation_timestamp,
            "validator_version": VALIDATOR_VERSION,
            "validation_report": portable_path(report_path),
            "validation_status": result["validation_status"],
        }
    )
    manifest["manifest_version"] = 2
    manifest["files"].sort(key=lambda item: str(item.get("dataset", "")))
    manifest["last_updated"] = validation_timestamp
    write_json_atomic(MANIFEST_PATH, manifest)
    return report_path


def print_result(label: str, result: dict[str, Any], report_path: Path) -> None:
    print(f"\n=== {label} ===")
    print(f"Status: {result['validation_status']}")
    print(f"Report: {report_path}")
    print(json.dumps(result, indent=2, ensure_ascii=False, sort_keys=True, default=str))


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", choices=("zone", "weather", "taxi", "taxi-year"))
    parser.add_argument("--year", type=int, help="Taxi year.")
    parser.add_argument("--month", type=int, help="Taxi month 1-12 (monthly taxi only).")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        if args.dataset == "taxi-year":
            if args.year is None:
                raise ValueError("taxi-year requires --year.")
            if args.year < 2009 or args.year > datetime.now(timezone.utc).year:
                raise ValueError("--year must be between 2009 and the current year.")
            if args.month is not None:
                raise ValueError("--month is not valid for taxi-year.")
            try:
                spec, result, manifest = validate_annual_taxi(args.year)
            except Exception as validation_error:
                manifest = load_manifest()
                result = new_result()
                result["errors"].append(
                    f"Annual validation stopped with {type(validation_error).__name__}: {validation_error}"
                )
                add_check(
                    result,
                    "validation_exception",
                    "failed",
                    {
                        "exception_type": type(validation_error).__name__,
                        "message": str(validation_error),
                    },
                )
                spec = ValidationSpec(
                    dataset=f"nyc_tlc_yellow_taxi_{args.year}_annual_cross_file",
                    label=f"NYC TLC Yellow Taxi {args.year} annual cross-file duplicates",
                    organization="New York City Taxi and Limousine Commission",
                    requested_url="12 monthly official TLC Parquet URLs recorded in component entries",
                    path=TAXI_DIRECTORY,
                    source_format="12 monthly NYC TLC Yellow Taxi Apache Parquet files",
                    unit_convention="inherited from monthly TLC data dictionaries",
                    dataset_version=f"TLC Yellow Taxi annual validation architecture {args.year}",
                    kind="taxi-year",
                    year=args.year,
                )
            report_path = persist_annual_validation(spec, result, manifest)
            print_result(spec.label, result, report_path)
            return 0 if result["validation_status"] != "failed" else 1

        spec = build_spec(args.dataset, args.year, args.month)
        manifest = load_manifest()
        result = new_result()
        try:
            ensure_file(spec.path)
            identity_ok = assess_file_identity(
                spec.path, manifest_entry(manifest, spec.dataset), result
            )
            if identity_ok:
                if spec.kind == "zone":
                    validate_zone_lookup(spec.path, result)
                elif spec.kind == "weather":
                    validate_weather(spec.path, result)
                else:
                    validate_taxi(spec, result, manifest)
            else:
                add_check(
                    result,
                    "content_validation",
                    "not_run",
                    "Skipped because file identity did not match acquisition metadata.",
                )
        except Exception as validation_error:
            result["errors"].append(
                f"Validation stopped with {type(validation_error).__name__}: {validation_error}"
            )
            add_check(
                result,
                "validation_exception",
                "failed",
                {
                    "exception_type": type(validation_error).__name__,
                    "message": str(validation_error),
                },
            )
        report_path = persist_validation(spec, result, manifest)
        print_result(spec.label, result, report_path)
        return 0 if result["validation_status"] != "failed" else 1
    except Exception as exc:
        print(f"ERROR ({type(exc).__name__}): {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
