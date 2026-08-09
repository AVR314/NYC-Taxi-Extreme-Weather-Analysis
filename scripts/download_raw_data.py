"""Safely download original NYC taxi project inputs from official sources.

Examples (never run automatically):
    python scripts/download_raw_data.py zone
    python scripts/download_raw_data.py weather
    python scripts/download_raw_data.py taxi --year 2024 --month 1

Every transfer is streamed to a temporary file, structurally inspected, hashed,
and promoted together with its provenance manifest entry as one recoverable
transaction. Existing raw files are never replaced without ``--overwrite``.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import sys
import tempfile
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen


DOWNLOADER_VERSION = "2.0.0"
PROJECT_ROOT = Path(__file__).resolve().parents[1]
MANIFEST_PATH = PROJECT_ROOT / "data_manifest.json"

ZONE_LOOKUP_URL = "https://d37ci6vzurychx.cloudfront.net/misc/taxi_zone_lookup.csv"
CENTRAL_PARK_STATION_ID = "USW00094728"
CENTRAL_PARK_GHCND_URL = (
    "https://www.ncei.noaa.gov/data/"
    "global-historical-climatology-network-daily/access/USW00094728.csv"
)
YELLOW_TAXI_URL_TEMPLATE = (
    "https://d37ci6vzurychx.cloudfront.net/trip-data/"
    "yellow_tripdata_{year}-{month:02d}.parquet"
)

ZONE_LOOKUP_PATH = PROJECT_ROOT / "data" / "raw" / "metadata" / "taxi_zone_lookup.csv"
CENTRAL_PARK_WEATHER_PATH = (
    PROJECT_ROOT / "data" / "raw" / "weather" / f"{CENTRAL_PARK_STATION_ID}.csv"
)
YELLOW_TAXI_DIRECTORY = PROJECT_ROOT / "data" / "raw" / "taxi"

ZONE_REQUIRED_COLUMNS = {"LocationID", "Borough", "Zone", "service_zone"}
WEATHER_REQUIRED_COLUMNS = {"DATE", "PRCP", "AWND", "TMAX", "TMIN", "SNOW"}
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

GHCND_RAW_UNITS = {
    "TMAX": "tenths of degrees Celsius",
    "TMIN": "tenths of degrees Celsius",
    "PRCP": "tenths of millimetres",
    "AWND": "tenths of metres per second",
    "SNOW": "millimetres",
}

HTTP_TIMEOUT_SECONDS = 120
DOWNLOAD_CHUNK_BYTES = 1024 * 1024
PROGRESS_INTERVAL_BYTES = 25 * 1024 * 1024
CSV_INSPECTION_BYTES = 256 * 1024
USER_AGENT = "NYC-Taxi-Weather-Statistical-Theory/2.0 (academic reproducibility)"


@dataclass(frozen=True)
class DownloadSpec:
    dataset: str
    organization: str
    requested_url: str
    destination: Path
    file_format: str
    expected_columns: frozenset[str]
    source_format: str
    unit_convention: dict[str, str] | str
    dataset_version: str
    documentation_url: str
    allowed_hosts: frozenset[str]


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def relative_to_project(path: Path) -> str:
    return path.resolve().relative_to(PROJECT_ROOT.resolve()).as_posix()


def safe_unlink(path: Path | None, context: str) -> bool:
    """Best-effort cleanup that never hides the original exception."""
    if path is None or not path.exists():
        return True
    try:
        path.unlink()
        return True
    except OSError as cleanup_error:
        print(
            f"WARNING: cleanup failed for {path} while {context}: {cleanup_error}",
            file=sys.stderr,
        )
        return False


def build_spec(dataset: str, year: int | None, month: int | None) -> DownloadSpec:
    if dataset in {"zone", "weather"} and (year is not None or month is not None):
        raise ValueError(f"--year/--month are not valid for the {dataset} dataset.")

    if dataset == "zone":
        return DownloadSpec(
            dataset="nyc_tlc_taxi_zone_lookup",
            organization="New York City Taxi and Limousine Commission",
            requested_url=ZONE_LOOKUP_URL,
            destination=ZONE_LOOKUP_PATH,
            file_format="csv",
            expected_columns=frozenset(ZONE_REQUIRED_COLUMNS),
            source_format="NYC TLC Taxi Zone Lookup CSV",
            unit_convention="not applicable",
            dataset_version="current TLC lookup published at retrieval time",
            documentation_url="https://www.nyc.gov/site/tlc/about/tlc-trip-record-data.page",
            allowed_hosts=frozenset({"d37ci6vzurychx.cloudfront.net"}),
        )

    if dataset == "weather":
        return DownloadSpec(
            dataset=f"noaa_ghcnd_{CENTRAL_PARK_STATION_ID}",
            organization="NOAA National Centers for Environmental Information",
            requested_url=CENTRAL_PARK_GHCND_URL,
            destination=CENTRAL_PARK_WEATHER_PATH,
            file_format="csv",
            expected_columns=frozenset(WEATHER_REQUIRED_COLUMNS),
            source_format="raw GHCN-Daily period-of-record station CSV",
            unit_convention=GHCND_RAW_UNITS,
            dataset_version="GHCN-Daily Version 3 mutable daily archive",
            documentation_url="https://www.ncei.noaa.gov/pub/data/ghcn/daily/readme.txt",
            allowed_hosts=frozenset({"www.ncei.noaa.gov"}),
        )

    if year is None or month is None:
        raise ValueError("Taxi downloads require both --year and --month.")
    if year < 2009 or year > datetime.now(timezone.utc).year:
        raise ValueError("--year must be between 2009 and the current year.")
    if not 1 <= month <= 12:
        raise ValueError("--month must be between 1 and 12.")

    filename = f"yellow_tripdata_{year}-{month:02d}.parquet"
    return DownloadSpec(
        dataset=f"nyc_tlc_yellow_taxi_{year}_{month:02d}",
        organization="New York City Taxi and Limousine Commission",
        requested_url=YELLOW_TAXI_URL_TEMPLATE.format(year=year, month=month),
        destination=YELLOW_TAXI_DIRECTORY / filename,
        file_format="parquet",
        expected_columns=frozenset(TAXI_REQUIRED_COLUMNS),
        source_format="NYC TLC monthly Yellow Taxi Apache Parquet",
        unit_convention=(
            "TLC data-dictionary units: trip distance in miles, monetary fields in "
            "US dollars, and NYC local wall-clock pickup/dropoff timestamps"
        ),
        dataset_version=f"TLC Yellow Taxi monthly release {year}-{month:02d}",
        documentation_url="https://www.nyc.gov/assets/tlc/downloads/pdf/data_dictionary_trip_records_yellow.pdf",
        allowed_hosts=frozenset({"d37ci6vzurychx.cloudfront.net"}),
    )


def load_manifest() -> dict[str, Any]:
    if not MANIFEST_PATH.exists():
        return {"manifest_version": 2, "files": []}
    with MANIFEST_PATH.open("r", encoding="utf-8") as handle:
        manifest = json.load(handle)
    if not isinstance(manifest, dict) or not isinstance(manifest.get("files"), list):
        raise ValueError(f"Invalid manifest structure: {MANIFEST_PATH}")
    return manifest


def write_manifest_atomic(manifest: dict[str, Any]) -> None:
    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            newline="\n",
            prefix="data_manifest.",
            suffix=".tmp",
            dir=MANIFEST_PATH.parent,
            delete=False,
        ) as handle:
            temporary_path = Path(handle.name)
            json.dump(manifest, handle, indent=2, ensure_ascii=False, sort_keys=True)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary_path, MANIFEST_PATH)
        temporary_path = None
    finally:
        safe_unlink(temporary_path, "cleaning an incomplete manifest write")


def prepare_manifest_update(
    spec: DownloadSpec,
    acquisition: dict[str, Any],
    structural: dict[str, Any],
) -> dict[str, Any]:
    manifest = load_manifest()
    manifest["manifest_version"] = 2
    files = manifest["files"]
    entry = next((item for item in files if item.get("dataset") == spec.dataset), None)
    if entry is None:
        entry = {"dataset": spec.dataset}
        files.append(entry)

    entry.update(
        {
            "dataset": spec.dataset,
            "organization": spec.organization,
            "source_url": spec.requested_url,
            "requested_url": spec.requested_url,
            "resolved_url": acquisition["resolved_url"],
            "local_relative_path": relative_to_project(spec.destination),
            "retrieval_timestamp": acquisition["retrieval_timestamp"],
            "http_etag": acquisition.get("http_etag"),
            "http_last_modified": acquisition.get("http_last_modified"),
            "http_status": acquisition.get("http_status"),
            "content_type": acquisition.get("content_type"),
            "file_size": acquisition["file_size"],
            "sha256": acquisition["sha256"],
            "acquisition_file_size": acquisition["file_size"],
            "acquisition_sha256": acquisition["sha256"],
            "byte_origin": "downloaded",
            "downloader_version": DOWNLOADER_VERSION,
            "dataset_version": spec.dataset_version,
            "documentation_url": spec.documentation_url,
            "source_format": spec.source_format,
            "unit_convention": spec.unit_convention,
            "row_count": structural.get("row_count"),
            "schema": structural.get("schema"),
            "columns": structural.get("columns"),
            "minimum_date": None,
            "maximum_date": None,
            "validated_file_size": None,
            "validated_sha256": None,
            "file_identity_status": "downloaded_not_yet_revalidated",
            "validation_timestamp": None,
            "validator_version": None,
            "validation_report": None,
            "validation_status": "downloaded_unchanged_not_validated",
        }
    )
    files.sort(key=lambda item: str(item.get("dataset", "")))
    manifest["last_updated"] = utc_now()
    return manifest


def reject_error_payload(content_type: str, first_bytes: bytes) -> None:
    media_type = content_type.split(";", 1)[0].strip().lower()
    if media_type in {
        "text/html",
        "application/xhtml+xml",
        "application/xml",
        "text/xml",
        "application/json",
        "application/problem+json",
    }:
        raise RuntimeError(f"Server returned error-like Content-Type: {content_type}")

    prefix = first_bytes.lstrip().lower()[:2048]
    if prefix.startswith(
        (
            b"<!doctype html",
            b"<html",
            b"<?xml",
            b"<error",
            b"<errors",
            b"{",
            b"[",
        )
    ):
        raise RuntimeError("Response begins with HTML, XML, or JSON instead of raw data.")

    first_line = prefix.splitlines()[0] if prefix else b""
    error_phrases = (
        b"error",
        b"not found",
        b"access denied",
        b"forbidden",
        b"bad request",
        b"service unavailable",
        b"internal server error",
    )
    if any(phrase in first_line for phrase in error_phrases):
        raise RuntimeError("Response appears to be a plain-text server error.")


def validate_content_type(file_format: str, content_type: str) -> None:
    if not content_type:
        return
    media_type = content_type.split(";", 1)[0].strip().lower()
    sensible = {
        "csv": {
            "text/csv",
            "application/csv",
            "application/vnd.ms-excel",
            "application/octet-stream",
            "binary/octet-stream",
            "text/plain",
        },
        "parquet": {
            "application/octet-stream",
            "binary/octet-stream",
            "application/vnd.apache.parquet",
            "application/x-parquet",
        },
    }
    if media_type not in sensible[file_format]:
        raise RuntimeError(
            f"Unexpected Content-Type {content_type!r} for expected {file_format} data."
        )


def validate_csv_structure(path: Path, expected_columns: frozenset[str]) -> dict[str, Any]:
    with path.open("rb") as handle:
        sample = handle.read(CSV_INSPECTION_BYTES)
    if b"\x00" in sample:
        raise RuntimeError("CSV candidate contains NUL bytes and is not readable text.")
    try:
        sample.decode("utf-8-sig", errors="strict")
    except UnicodeDecodeError as exc:
        raise RuntimeError("CSV candidate is not valid UTF-8 text.") from exc

    try:
        with path.open("r", encoding="utf-8-sig", errors="strict", newline="") as handle:
            rows = csv.reader(handle)
            header = [column.strip() for column in next(rows)]
            row_count = 0
            for row_number, row in enumerate(rows, start=2):
                if len(row) != len(header):
                    raise RuntimeError(
                        f"CSV row {row_number} has {len(row)} fields; expected {len(header)}."
                    )
                row_count += 1
    except (StopIteration, csv.Error, UnicodeDecodeError) as exc:
        raise RuntimeError("CSV candidate has no readable header row.") from exc
    missing = sorted(expected_columns - set(header))
    if missing:
        raise RuntimeError(f"CSV header is missing expected columns: {missing}")
    if row_count == 0:
        raise RuntimeError("CSV candidate contains a header but no data rows.")
    return {"columns": header, "schema": None, "row_count": row_count}


def validate_parquet_structure(
    path: Path, expected_columns: frozenset[str]
) -> dict[str, Any]:
    if path.stat().st_size < 12:
        raise RuntimeError("Parquet candidate is too small to be valid.")
    with path.open("rb") as handle:
        header = handle.read(4)
        handle.seek(-4, os.SEEK_END)
        footer = handle.read(4)
    if header != b"PAR1" or footer != b"PAR1":
        raise RuntimeError("Parquet candidate does not have PAR1 header and footer markers.")

    try:
        import pyarrow.parquet as pq
    except ImportError as exc:
        raise RuntimeError(
            "PyArrow is required to inspect Parquet metadata before promotion."
        ) from exc

    try:
        parquet = pq.ParquetFile(path)
        schema = parquet.schema_arrow
        row_count = int(parquet.metadata.num_rows)
    except Exception as exc:
        raise RuntimeError(f"Parquet metadata is unreadable: {exc}") from exc
    missing = sorted(expected_columns - set(schema.names))
    if missing:
        raise RuntimeError(f"Parquet schema is missing expected columns: {missing}")
    if row_count <= 0:
        raise RuntimeError("Parquet candidate contains no rows.")
    return {
        "columns": schema.names,
        "schema": {field.name: str(field.type) for field in schema},
        "row_count": row_count,
    }


def structural_validation(spec: DownloadSpec, path: Path) -> dict[str, Any]:
    if spec.file_format == "csv":
        return validate_csv_structure(path, spec.expected_columns)
    return validate_parquet_structure(path, spec.expected_columns)


def promote_with_manifest_transaction(
    temporary_path: Path,
    destination: Path,
    manifest: dict[str, Any],
    overwrite: bool,
) -> None:
    """Promote data and manifest, restoring the prior file if metadata writing fails."""
    backup_path: Path | None = None
    promoted = False
    try:
        if destination.exists():
            if not overwrite:
                raise FileExistsError(f"Refusing to overwrite existing file: {destination}")
            backup_path = destination.with_name(
                f".{destination.name}.{uuid.uuid4().hex}.rollback"
            )
            os.replace(destination, backup_path)

        try:
            if overwrite or backup_path is not None:
                os.replace(temporary_path, destination)
            else:
                # A hard-link provides atomic no-clobber promotion on the same filesystem.
                os.link(temporary_path, destination)
                try:
                    temporary_path.unlink()
                except OSError:
                    safe_unlink(destination, "rolling back a failed hard-link promotion")
                    raise
            promoted = True
        except Exception:
            if backup_path is not None and backup_path.exists() and not destination.exists():
                os.replace(backup_path, destination)
                backup_path = None
            raise

        try:
            write_manifest_atomic(manifest)
        except Exception:
            safe_unlink(destination, "rolling back a failed manifest transaction")
            if backup_path is not None and backup_path.exists():
                os.replace(backup_path, destination)
                backup_path = None
            raise

        if safe_unlink(backup_path, "removing a successful rollback backup"):
            backup_path = None
    finally:
        if not promoted and backup_path is not None and backup_path.exists():
            if not destination.exists():
                try:
                    os.replace(backup_path, destination)
                    backup_path = None
                except OSError as restore_error:
                    print(
                        f"CRITICAL: could not restore {destination}: {restore_error}",
                        file=sys.stderr,
                    )
        safe_unlink(backup_path, "cleaning an unused rollback backup")


def download(spec: DownloadSpec, overwrite: bool, timeout: int) -> dict[str, Any]:
    if timeout <= 0:
        raise ValueError("--timeout must be a positive number of seconds.")
    if spec.destination.exists() and not overwrite:
        raise FileExistsError(
            f"Refusing to overwrite existing file: {spec.destination}. "
            "Use --overwrite only after confirming replacement is intended."
        )

    spec.destination.parent.mkdir(parents=True, exist_ok=True)
    temporary_path: Path | None = None
    request = Request(
        spec.requested_url,
        headers={"User-Agent": USER_AGENT, "Accept": "*/*"},
        method="GET",
    )

    print(f"Dataset: {spec.dataset}")
    print(f"Official requested URL: {spec.requested_url}")
    print(f"Destination: {spec.destination}")
    print("Starting download to a temporary file...")

    try:
        with tempfile.NamedTemporaryFile(
            mode="wb",
            prefix=f"{spec.destination.name}.",
            suffix=".part",
            dir=spec.destination.parent,
            delete=False,
        ) as temporary_handle:
            temporary_path = Path(temporary_handle.name)
            digest = hashlib.sha256()
            downloaded_bytes = 0
            next_progress = PROGRESS_INTERVAL_BYTES

            with urlopen(request, timeout=timeout) as response:
                status = getattr(response, "status", response.getcode())
                if status != 200:
                    raise RuntimeError(
                        f"Unexpected HTTP status {status} for {spec.requested_url}"
                    )
                content_type = response.headers.get("Content-Type", "")
                validate_content_type(spec.file_format, content_type)
                content_length_header = response.headers.get("Content-Length")
                expected_bytes = (
                    int(content_length_header) if content_length_header else None
                )
                resolved_url = response.geturl()
                resolved_parts = urlparse(resolved_url)
                if (
                    resolved_parts.scheme.lower() != "https"
                    or (resolved_parts.hostname or "").lower() not in spec.allowed_hosts
                ):
                    raise RuntimeError(
                        f"Redirect left the approved official HTTPS host set: {resolved_url}"
                    )
                http_etag = response.headers.get("ETag")
                http_last_modified = response.headers.get("Last-Modified")

                print(f"HTTP status: {status}")
                print(f"Resolved URL: {resolved_url}")
                print(f"Content-Type: {content_type or 'not supplied'}")

                first_chunk = response.read(DOWNLOAD_CHUNK_BYTES)
                if not first_chunk:
                    raise RuntimeError("The server returned an empty response body.")
                reject_error_payload(content_type, first_chunk)

                temporary_handle.write(first_chunk)
                digest.update(first_chunk)
                downloaded_bytes += len(first_chunk)

                while True:
                    chunk = response.read(DOWNLOAD_CHUNK_BYTES)
                    if not chunk:
                        break
                    temporary_handle.write(chunk)
                    digest.update(chunk)
                    downloaded_bytes += len(chunk)
                    if downloaded_bytes >= next_progress:
                        print(f"Downloaded {downloaded_bytes / (1024 ** 2):,.1f} MiB...")
                        next_progress += PROGRESS_INTERVAL_BYTES

            temporary_handle.flush()
            os.fsync(temporary_handle.fileno())

        if expected_bytes is not None and downloaded_bytes != expected_bytes:
            raise RuntimeError(
                f"Content-Length mismatch: expected {expected_bytes:,} bytes, "
                f"received {downloaded_bytes:,} bytes."
            )

        print("Transfer complete; performing pre-promotion structural validation...")
        structural = structural_validation(spec, temporary_path)
        acquisition = {
            "requested_url": spec.requested_url,
            "resolved_url": resolved_url,
            "retrieval_timestamp": utc_now(),
            "http_status": status,
            "http_etag": http_etag,
            "http_last_modified": http_last_modified,
            "content_type": content_type or None,
            "file_size": downloaded_bytes,
            "sha256": digest.hexdigest(),
        }
        manifest = prepare_manifest_update(spec, acquisition, structural)
        promote_with_manifest_transaction(
            temporary_path, spec.destination, manifest, overwrite=overwrite
        )
        temporary_path = None

        print(f"Download safely promoted: {downloaded_bytes:,} bytes")
        print(f"SHA-256: {digest.hexdigest()}")
        print(f"Manifest updated: {MANIFEST_PATH}")
        return acquisition
    except (HTTPError, URLError) as exc:
        raise RuntimeError(f"HTTP download failed for {spec.requested_url}: {exc}") from exc
    finally:
        safe_unlink(temporary_path, "cleaning an incomplete download")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", choices=("zone", "weather", "taxi"))
    parser.add_argument("--year", type=int, help="Taxi data year (taxi only).")
    parser.add_argument("--month", type=int, help="Taxi data month 1-12 (taxi only).")
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Explicitly allow replacement of an existing destination file.",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=HTTP_TIMEOUT_SECONDS,
        help=f"Positive HTTP timeout in seconds (default: {HTTP_TIMEOUT_SECONDS}).",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        spec = build_spec(args.dataset, args.year, args.month)
        download(spec, overwrite=args.overwrite, timeout=args.timeout)
    except Exception as exc:
        print(f"ERROR ({type(exc).__name__}): {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
