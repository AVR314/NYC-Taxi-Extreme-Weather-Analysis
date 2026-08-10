"""Discover and audit official NOAA GHCN-Daily stations near New York City.

This module is intentionally independent of taxi outcomes.  It defines the
candidate universe geographically, preserves raw NOAA files, excludes NOAA
quality-flagged values from clean completeness, and applies the prespecified
90 percent minimum separately to every required variable and year.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import os
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Iterable


AUDIT_VERSION = "1.0.0"
REFERENCE_LATITUDE = 40.77898
REFERENCE_LONGITUDE = -73.96925
RADIUS_KM = 50.0
START_DATE = date(2015, 1, 1)
END_DATE = date(2024, 12, 31)
YEARS = tuple(range(2015, 2025))
REQUIRED_VARIABLES = ("PRCP", "AWND", "TMAX", "TMIN", "SNOW")
SUPPLEMENTAL_VARIABLES = ("SNWD", "WSF2", "WSF5")
MINIMUM_ANNUAL_COMPLETENESS = 0.90
PREFERRED_OVERALL_COMPLETENESS = 0.95
CENTRAL_PARK_ID = "USW00094728"
EXPECTED_CENTRAL_PARK_AWND = {
    2018: 0.7698630136986301,
    2019: 0.810958904109589,
    2020: 0.8989071038251366,
}

BASE_URL = "https://www.ncei.noaa.gov/pub/data/ghcn/daily"
METADATA_SOURCES = {
    "stations": f"{BASE_URL}/ghcnd-stations.txt",
    "inventory": f"{BASE_URL}/ghcnd-inventory.txt",
    "readme": f"{BASE_URL}/readme.txt",
    "version": f"{BASE_URL}/ghcnd-version.txt",
}
STATION_DATA_URL = f"{BASE_URL}/all/{{station_id}}.dly"
DATA_SERVICE_URL = "https://www.ncei.noaa.gov/access/services/data/v1"
BOUNDING_BOX = (41.229, -74.564, 40.329, -73.374)
STATIONS_PER_API_REQUEST = 75
HTTP_TIMEOUT_SECONDS = 600
MAX_DOWNLOAD_ATTEMPTS = 4
RETRYABLE_HTTP_STATUS = {429, 500, 502, 503, 504}

RAW_UNITS = {
    "PRCP": "tenths of millimeters",
    "AWND": "tenths of meters per second",
    "TMAX": "tenths of degrees Celsius",
    "TMIN": "tenths of degrees Celsius",
    "SNOW": "millimeters",
    "SNWD": "millimeters",
    "WSF2": "tenths of meters per second",
    "WSF5": "tenths of meters per second",
}

CSV_COLUMNS = [
    "station_id",
    "station_name",
    "distance_km",
    "latitude",
    "longitude",
    "elevation_m",
    "state",
    "country",
    "first_available_date",
    "last_available_date",
    *[f"{variable}_overall_completeness" for variable in REQUIRED_VARIABLES],
    *[f"{variable}_minimum_annual_completeness" for variable in REQUIRED_VARIABLES],
    "full_period_coverage",
    "eligibility_class",
    "variable_specific_eligible_variables",
    "failure_reason",
    "spatial_role",
    "supplemental_fields_present",
]


@dataclass(frozen=True)
class StationMetadata:
    station_id: str
    latitude: float
    longitude: float
    elevation_m: float | None
    state: str
    name: str
    country: str


@dataclass(frozen=True)
class Observation:
    value: int
    measurement_flag: str
    quality_flag: str
    source_flag: str


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def write_json_atomic(path: Path, value: Any) -> None:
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


def write_csv_atomic(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=path.name + ".", suffix=".tmp", dir=path.parent
    )
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=CSV_COLUMNS, lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary_name, path)
    except Exception:
        try:
            os.unlink(temporary_name)
        except FileNotFoundError:
            pass
        raise


def haversine_km(
    latitude_1: float,
    longitude_1: float,
    latitude_2: float,
    longitude_2: float,
) -> float:
    radius = 6371.0088
    lat1, lon1, lat2, lon2 = map(
        math.radians, (latitude_1, longitude_1, latitude_2, longitude_2)
    )
    delta_latitude = lat2 - lat1
    delta_longitude = lon2 - lon1
    a = (
        math.sin(delta_latitude / 2) ** 2
        + math.cos(lat1) * math.cos(lat2) * math.sin(delta_longitude / 2) ** 2
    )
    return 2 * radius * math.asin(math.sqrt(a))


def parse_station_metadata(text: str) -> list[StationMetadata]:
    stations: list[StationMetadata] = []
    for line in text.splitlines():
        if len(line) < 71:
            continue
        try:
            latitude = float(line[12:20])
            longitude = float(line[21:30])
        except ValueError:
            continue
        elevation_text = line[31:37].strip()
        elevation = None if elevation_text in {"", "-999.9"} else float(elevation_text)
        station_id = line[0:11].strip()
        stations.append(
            StationMetadata(
                station_id=station_id,
                latitude=latitude,
                longitude=longitude,
                elevation_m=elevation,
                state=line[38:40].strip(),
                name=line[41:71].strip(),
                country=station_id[:2],
            )
        )
    return stations


def parse_inventory(text: str) -> dict[str, dict[str, tuple[int, int]]]:
    inventory: dict[str, dict[str, tuple[int, int]]] = {}
    for line in text.splitlines():
        if len(line) < 45:
            continue
        station_id = line[0:11].strip()
        element = line[31:35].strip()
        try:
            first_year = int(line[36:40])
            last_year = int(line[41:45])
        except ValueError:
            continue
        inventory.setdefault(station_id, {})[element] = (first_year, last_year)
    return inventory


def stations_within_radius(stations: Iterable[StationMetadata]) -> list[dict[str, Any]]:
    candidates = []
    for station in stations:
        distance = haversine_km(
            REFERENCE_LATITUDE,
            REFERENCE_LONGITUDE,
            station.latitude,
            station.longitude,
        )
        if distance <= RADIUS_KM + 1e-12:
            candidates.append({"metadata": station, "distance_km": distance})
    return sorted(
        candidates,
        key=lambda item: (item["distance_km"], item["metadata"].station_id),
    )


def complete_calendar(start: date = START_DATE, end: date = END_DATE) -> list[date]:
    ordinal_start = start.toordinal()
    return [date.fromordinal(value) for value in range(ordinal_start, end.toordinal() + 1)]


def parse_dly(
    text: str,
) -> tuple[
    dict[str, dict[date, Observation]],
    set[date],
    date | None,
    date | None,
    set[str],
    set[str],
]:
    observations: dict[str, dict[date, Observation]] = {
        variable: {} for variable in (*REQUIRED_VARIABLES, *SUPPLEMENTAL_VARIABLES)
    }
    dates_with_any_observation: set[date] = set()
    station_ids: set[str] = set()
    elements_present: set[str] = set()
    first_date: date | None = None
    last_date: date | None = None
    for line in text.splitlines():
        if len(line) < 269:
            continue
        station_id = line[0:11]
        station_ids.add(station_id)
        try:
            year = int(line[11:15])
            month = int(line[15:17])
        except ValueError:
            continue
        element = line[17:21]
        for day in range(1, 32):
            offset = 21 + (day - 1) * 8
            value_text = line[offset : offset + 5]
            try:
                value = int(value_text)
                observation_date = date(year, month, day)
            except (ValueError, OverflowError):
                continue
            if value == -9999:
                continue
            dates_with_any_observation.add(observation_date)
            elements_present.add(element)
            first_date = observation_date if first_date is None else min(first_date, observation_date)
            last_date = observation_date if last_date is None else max(last_date, observation_date)
            if element in observations and START_DATE <= observation_date <= END_DATE:
                observations[element][observation_date] = Observation(
                    value=value,
                    measurement_flag=line[offset + 5 : offset + 6].strip(),
                    quality_flag=line[offset + 6 : offset + 7].strip(),
                    source_flag=line[offset + 7 : offset + 8].strip(),
                )
    return (
        observations,
        dates_with_any_observation,
        first_date,
        last_date,
        station_ids,
        elements_present,
    )


def empty_parsed_station_data() -> dict[str, Any]:
    return {
        "observations": {
            variable: {}
            for variable in (*REQUIRED_VARIABLES, *SUPPLEMENTAL_VARIABLES)
        },
        "dates_with_any_observation": set(),
        "first_date": None,
        "last_date": None,
        "station_ids": set(),
        "elements_present": set(),
    }


def parse_attribute(value: str) -> tuple[str, str, str]:
    components = (value or "").split(",")
    components.extend([""] * (3 - len(components)))
    return tuple(component.strip() for component in components[:3])


def parse_api_csv_files(
    paths: Iterable[Path], candidate_ids: set[str]
) -> dict[str, dict[str, Any]]:
    parsed = {station_id: empty_parsed_station_data() for station_id in candidate_ids}
    for path in sorted(paths):
        with path.open("r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            if reader.fieldnames is None or not {"STATION", "DATE"}.issubset(
                reader.fieldnames
            ):
                raise RuntimeError(f"Unexpected NOAA Daily Summaries schema: {path}")
            for row in reader:
                station_id = (row.get("STATION") or "").strip()
                if station_id not in parsed:
                    continue
                try:
                    observation_date = date.fromisoformat((row.get("DATE") or "")[:10])
                except ValueError:
                    continue
                station_data = parsed[station_id]
                station_data["station_ids"].add(station_id)
                row_has_observation = False
                for variable in (*REQUIRED_VARIABLES, *SUPPLEMENTAL_VARIABLES):
                    raw_value = (row.get(variable) or "").strip()
                    if raw_value == "":
                        continue
                    try:
                        numeric_value = int(float(raw_value))
                    except ValueError:
                        continue
                    measurement, quality, source = parse_attribute(
                        row.get(f"{variable}_ATTRIBUTES") or ""
                    )
                    station_data["observations"][variable][observation_date] = Observation(
                        numeric_value, measurement, quality, source
                    )
                    station_data["elements_present"].add(variable)
                    row_has_observation = True
                if row_has_observation:
                    station_data["dates_with_any_observation"].add(observation_date)
                    first = station_data["first_date"]
                    last = station_data["last_date"]
                    station_data["first_date"] = (
                        observation_date if first is None else min(first, observation_date)
                    )
                    station_data["last_date"] = (
                        observation_date if last is None else max(last, observation_date)
                    )
    return parsed


def spatial_role(station: StationMetadata, distance_km: float) -> str:
    if station.station_id == CENTRAL_PARK_ID or distance_km <= 3:
        return "Manhattan / central city"
    if station.longitude < -74.05:
        return "western metro"
    if station.latitude < 40.68:
        return "southern/eastern NYC"
    if station.latitude > 40.87 or station.longitude > -73.92:
        return "northern/eastern NYC"
    return "outer NYC / metro"


def annual_variable_summary(
    variable_observations: dict[date, Observation], year: int
) -> dict[str, Any]:
    calendar_days = 366 if date(year, 12, 31).toordinal() - date(year, 1, 1).toordinal() == 365 else 365
    records = [
        observation
        for observation_date, observation in variable_observations.items()
        if observation_date.year == year
    ]
    quality_flagged = sum(bool(record.quality_flag) for record in records)
    valid = sum(not record.quality_flag for record in records)
    traces = sum(
        not record.quality_flag and record.measurement_flag == "T" for record in records
    )
    return {
        "calendar_days": calendar_days,
        "valid_numeric_observations": valid,
        "missing_observations": calendar_days - valid - quality_flagged,
        "quality_flagged_observations": quality_flagged,
        "trace_observations": traces,
        "completeness": valid / calendar_days,
    }


def station_audit(
    station: StationMetadata,
    distance_km: float,
    dly_text: str,
    inventory: dict[str, dict[str, tuple[int, int]]],
    parsed_data: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if parsed_data is None:
        (
            observations,
            dates_with_any_observation,
            first_date,
            last_date,
            observed_station_ids,
            elements_present,
        ) = parse_dly(dly_text)
    else:
        observations = parsed_data["observations"]
        dates_with_any_observation = parsed_data["dates_with_any_observation"]
        first_date = parsed_data["first_date"]
        last_date = parsed_data["last_date"]
        observed_station_ids = parsed_data["station_ids"]
        elements_present = parsed_data["elements_present"]
    calendar = complete_calendar()
    annual: dict[str, dict[str, Any]] = {}
    for year in YEARS:
        year_dates = [value for value in calendar if value.year == year]
        annual[str(year)] = {
            "calendar_days": len(year_dates),
            "missing_calendar_dates": sum(
                value not in dates_with_any_observation for value in year_dates
            ),
            "variables": {
                variable: annual_variable_summary(observations[variable], year)
                for variable in REQUIRED_VARIABLES
            },
        }

    overall: dict[str, Any] = {}
    minimum_annual: dict[str, float] = {}
    variable_specific: list[str] = []
    failures: list[str] = []
    for variable in REQUIRED_VARIABLES:
        valid = sum(
            annual[str(year)]["variables"][variable]["valid_numeric_observations"]
            for year in YEARS
        )
        flagged = sum(
            annual[str(year)]["variables"][variable]["quality_flagged_observations"]
            for year in YEARS
        )
        traces = sum(
            annual[str(year)]["variables"][variable]["trace_observations"]
            for year in YEARS
        )
        completeness = valid / len(calendar)
        yearly = [
            annual[str(year)]["variables"][variable]["completeness"] for year in YEARS
        ]
        minimum = min(yearly)
        minimum_annual[variable] = minimum
        overall[variable] = {
            "valid_numeric_observations": valid,
            "missing_observations": len(calendar) - valid - flagged,
            "quality_flagged_observations": flagged,
            "trace_observations": traces,
            "completeness": completeness,
            "minimum_annual_completeness": minimum,
        }
        if minimum >= MINIMUM_ANNUAL_COMPLETENESS:
            variable_specific.append(variable)
        for year, yearly_value in zip(YEARS, yearly):
            if yearly_value < MINIMUM_ANNUAL_COMPLETENESS:
                failures.append(
                    f"{variable} {year} {yearly_value:.2%} < 90%"
                )

    inventory_for_station = inventory.get(station.station_id, {})
    inventory_first = min(
        (period[0] for period in inventory_for_station.values()), default=None
    )
    inventory_last = max(
        (period[1] for period in inventory_for_station.values()), default=None
    )
    full_period_coverage = bool(
        inventory_first is not None
        and inventory_first <= START_DATE.year
        and inventory_last is not None
        and inventory_last >= END_DATE.year
        and all(
            annual[str(year)]["missing_calendar_dates"]
            < annual[str(year)]["calendar_days"]
            for year in YEARS
        )
    )
    if not full_period_coverage:
        failures.insert(0, "station does not span the full 2015-2024 period")
    identity_stable = observed_station_ids in ({station.station_id}, set())
    if not identity_stable:
        failures.insert(0, f"station identity mismatch: {sorted(observed_station_ids)}")

    all_required_eligible = all(
        minimum_annual[variable] >= MINIMUM_ANNUAL_COMPLETENESS
        for variable in REQUIRED_VARIABLES
    )
    if full_period_coverage and identity_stable and all_required_eligible:
        if all(
            overall[variable]["completeness"] >= PREFERRED_OVERALL_COMPLETENESS
            for variable in REQUIRED_VARIABLES
        ):
            eligibility_class = "PREFERRED"
        else:
            eligibility_class = "ELIGIBLE"
        failures = []
    elif full_period_coverage and identity_stable and variable_specific:
        eligibility_class = "VARIABLE-SPECIFIC"
    else:
        eligibility_class = "INELIGIBLE"

    return {
        "station_id": station.station_id,
        "station_name": station.name,
        "latitude": station.latitude,
        "longitude": station.longitude,
        "elevation_m": station.elevation_m,
        "distance_km": distance_km,
        "state": station.state,
        "country": station.country,
        "first_available_date": first_date.isoformat() if first_date else None,
        "last_available_date": last_date.isoformat() if last_date else None,
        "inventory_first_year": inventory_first,
        "inventory_last_year": inventory_last,
        "full_period_coverage": full_period_coverage,
        "station_identity_stable": identity_stable,
        "eligibility_class": eligibility_class,
        "variable_specific_eligible_variables": variable_specific,
        "failure_reasons": failures,
        "spatial_role": spatial_role(station, distance_km),
        "supplemental_fields_present": sorted(
            set(SUPPLEMENTAL_VARIABLES) & elements_present
        ),
        "overall": overall,
        "annual": annual,
    }


def csv_row(station: dict[str, Any]) -> dict[str, Any]:
    row: dict[str, Any] = {
        "station_id": station["station_id"],
        "station_name": station["station_name"],
        "distance_km": f"{station['distance_km']:.3f}",
        "latitude": f"{station['latitude']:.5f}",
        "longitude": f"{station['longitude']:.5f}",
        "elevation_m": ""
        if station["elevation_m"] is None
        else f"{station['elevation_m']:.1f}",
        "state": station["state"],
        "country": station["country"],
        "first_available_date": station["first_available_date"] or "",
        "last_available_date": station["last_available_date"] or "",
        "full_period_coverage": str(station["full_period_coverage"]).lower(),
        "eligibility_class": station["eligibility_class"],
        "variable_specific_eligible_variables": ";".join(
            station["variable_specific_eligible_variables"]
        ),
        "failure_reason": "; ".join(station["failure_reasons"]),
        "spatial_role": station["spatial_role"],
        "supplemental_fields_present": ";".join(
            station["supplemental_fields_present"]
        ),
    }
    for variable in REQUIRED_VARIABLES:
        row[f"{variable}_overall_completeness"] = (
            f"{station['overall'][variable]['completeness']:.8f}"
        )
        row[f"{variable}_minimum_annual_completeness"] = (
            f"{station['overall'][variable]['minimum_annual_completeness']:.8f}"
        )
    return row


def shortlist(stations: list[dict[str, Any]]) -> list[dict[str, Any]]:
    selected: list[dict[str, Any]] = []
    central = next(
        (station for station in stations if station["station_id"] == CENTRAL_PARK_ID),
        None,
    )
    if central is not None:
        selected.append(central)
    eligible = [
        station
        for station in stations
        if station["eligibility_class"] in {"PREFERRED", "ELIGIBLE"}
    ]
    eligible.sort(
        key=lambda station: (
            0 if station["eligibility_class"] == "PREFERRED" else 1,
            -min(
                station["overall"][variable]["completeness"]
                for variable in REQUIRED_VARIABLES
            ),
            station["distance_km"],
            station["station_id"],
        )
    )
    used_roles = {station["spatial_role"] for station in selected}
    for station in eligible:
        if station["station_id"] in {item["station_id"] for item in selected}:
            continue
        if station["spatial_role"] not in used_roles:
            selected.append(station)
            used_roles.add(station["spatial_role"])
        if len(selected) >= 4:
            break
    for station in eligible:
        if len(selected) >= 4:
            break
        if station["station_id"] not in {item["station_id"] for item in selected}:
            selected.append(station)
    return [
        {
            "station_id": station["station_id"],
            "station_name": station["station_name"],
            "eligibility_class": station["eligibility_class"],
            "spatial_role": station["spatial_role"],
            "reliable_variables": station["variable_specific_eligible_variables"],
            "remaining_concern": (
                "; ".join(station["failure_reasons"])
                if station["failure_reasons"]
                else "No hard-rule failure; final design choice remains pending."
            ),
        }
        for station in selected
    ]


def design_options() -> dict[str, Any]:
    return {
        "A_single_station_central_park_replication": {
            "interpretation": "Weather measured at Central Park represents citywide daily exposure.",
            "implementation_burden": "low",
            "reproducibility": "high",
            "missingness": "Central Park AWND remains incomplete and cannot be silently imputed.",
            "citywide_suitability": "Simple replication but weak for spatial coverage and historical wind.",
            "deadline_feasibility": "high",
        },
        "B_multi_station_citywide_daily_composite": {
            "interpretation": "A daily citywide exposure is summarized across eligible stations.",
            "implementation_burden": "moderate",
            "reproducibility": "high if station and aggregation rules are prespecified",
            "missingness": "Requires a fixed rule for the number of available stations and missing station-days.",
            "citywide_suitability": "strong for a citywide daily taxi outcome",
            "deadline_feasibility": "moderate to high",
        },
        "C_variable_specific_station_composites": {
            "interpretation": "Each weather variable uses the stations with defensible completeness for that variable.",
            "implementation_burden": "moderate",
            "reproducibility": "high if variable-specific membership is frozen",
            "missingness": "Handled separately by variable; cross-variable station sets differ.",
            "citywide_suitability": "strong when no station is complete for all variables",
            "deadline_feasibility": "moderate",
        },
        "D_spatial_assignment_of_taxi_zones": {
            "interpretation": "Trips or zones receive exposure from a nearby station before citywide aggregation.",
            "implementation_burden": "high",
            "reproducibility": "possible but requires geospatial assignment and weighting rules",
            "missingness": "Requires fallback rules for missing station-days and uncovered zones.",
            "citywide_suitability": "most spatially detailed but exceeds what a single citywide outcome requires",
            "deadline_feasibility": "lowest",
        },
    }


def download_file(
    url: str,
    destination: Path,
    overwrite: bool = False,
    temporary_validator: Any | None = None,
) -> dict[str, Any]:
    if destination.exists() and not overwrite:
        return {
            "requested_url": url,
            "resolved_url": url,
            "retrieval_timestamp_utc": datetime.fromtimestamp(
                destination.stat().st_mtime, timezone.utc
            ).isoformat(),
            "retrieval_timestamp_basis": "local file modification time",
            "byte_origin": "preexisting",
            "local_relative_path": destination.as_posix(),
            "file_size": destination.stat().st_size,
            "sha256": sha256_file(destination),
        }
    destination.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=destination.name + ".", suffix=".part", dir=destination.parent
    )
    os.close(descriptor)
    temporary = Path(temporary_name)
    try:
        request = urllib.request.Request(url, headers={"User-Agent": "NYC-Taxi-Statistical-Theory/1.0"})
        with urllib.request.urlopen(
            request, timeout=HTTP_TIMEOUT_SECONDS
        ) as response, temporary.open("wb") as output:
            if response.status != 200:
                raise RuntimeError(f"HTTP {response.status} for {url}")
            while True:
                block = response.read(1024 * 1024)
                if not block:
                    break
                output.write(block)
            metadata = {
                "requested_url": url,
                "resolved_url": response.geturl(),
                "retrieval_timestamp_utc": datetime.now(timezone.utc).isoformat(),
                "http_status": response.status,
                "content_type": response.headers.get("Content-Type"),
                "etag": response.headers.get("ETag"),
                "last_modified": response.headers.get("Last-Modified"),
            }
        if temporary.stat().st_size == 0:
            raise RuntimeError(f"Empty download for {url}")
        if temporary_validator is not None:
            temporary_validator(temporary)
        os.replace(temporary, destination)
        return {
            **metadata,
            "byte_origin": "downloaded",
            "local_relative_path": destination.as_posix(),
            "file_size": destination.stat().st_size,
            "sha256": sha256_file(destination),
        }
    except Exception:
        try:
            temporary.unlink()
        except FileNotFoundError:
            pass
        raise


def validate_daily_summaries_csv(path: Path) -> None:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        header = next(csv.reader(handle), [])
    if not {"STATION", "DATE"}.issubset(header):
        raise RuntimeError(f"NOAA API response lacks STATION/DATE: {path}")


def station_batches(station_ids: Iterable[str]) -> list[tuple[str, ...]]:
    ordered = sorted(set(station_ids))
    return [
        tuple(ordered[index : index + STATIONS_PER_API_REQUEST])
        for index in range(0, len(ordered), STATIONS_PER_API_REQUEST)
    ]


def project_paths(project_root: Path) -> dict[str, Path]:
    metadata_dir = project_root / "data" / "raw" / "metadata" / "noaa"
    return {
        "metadata_dir": metadata_dir,
        "api_dir": project_root
        / "data"
        / "raw"
        / "weather"
        / "candidate_audit_api",
        "provenance": metadata_dir / "acquisition_provenance.json",
        "csv": project_root
        / "reports"
        / "data_validation"
        / "noaa_station_candidate_inventory.csv",
        "json": project_root
        / "reports"
        / "data_validation"
        / "noaa_station_candidate_inventory.json",
    }


def acquire(project_root: Path, overwrite: bool = False, workers: int = 4) -> None:
    paths = project_paths(project_root)
    provenance: list[dict[str, Any]] = []
    metadata_files = {
        name: paths["metadata_dir"] / Path(url).name
        for name, url in METADATA_SOURCES.items()
    }
    for name, url in METADATA_SOURCES.items():
        print(f"Downloading NOAA metadata: {name}")
        provenance.append(download_file(url, metadata_files[name], overwrite))
    stations = parse_station_metadata(
        metadata_files["stations"].read_text(encoding="latin-1")
    )
    candidates = stations_within_radius(stations)
    print(f"Official station metadata yields {len(candidates)} stations within 50 km.")

    data_types = ",".join((*REQUIRED_VARIABLES, *SUPPLEMENTAL_VARIABLES))
    bbox = ",".join(str(value) for value in BOUNDING_BOX)

    batches = station_batches(
        item["metadata"].station_id for item in candidates
    )

    def acquire_year_batch(year: int, batch_index: int, station_ids: tuple[str, ...]) -> dict[str, Any]:
        parameters = urllib.parse.urlencode(
            {
                "dataset": "daily-summaries",
                "dataTypes": data_types,
                "stations": ",".join(station_ids),
                "bbox": bbox,
                "startDate": f"{year}-01-01",
                "endDate": f"{year}-12-31",
                "format": "csv",
                "includeAttributes": "true",
                "includeStationName": "true",
                "includeStationLocation": "true",
            },
            safe=",",
        )
        url = f"{DATA_SERVICE_URL}?{parameters}"
        destination = (
            paths["api_dir"]
            / f"noaa_daily_summaries_nyc_{year}_batch_{batch_index:02d}.csv"
        )
        for attempt in range(1, MAX_DOWNLOAD_ATTEMPTS + 1):
            try:
                return download_file(
                    url,
                    destination,
                    overwrite,
                    temporary_validator=validate_daily_summaries_csv,
                )
            except urllib.error.HTTPError as error:
                if (
                    error.code not in RETRYABLE_HTTP_STATUS
                    or attempt == MAX_DOWNLOAD_ATTEMPTS
                ):
                    raise
            except (urllib.error.URLError, TimeoutError):
                if attempt == MAX_DOWNLOAD_ATTEMPTS:
                    raise
            delay_seconds = 2 ** (attempt - 1)
            print(
                f"Transient NOAA response for {year} batch {batch_index}; "
                f"retrying in {delay_seconds}s (attempt {attempt + 1}/"
                f"{MAX_DOWNLOAD_ATTEMPTS})."
            )
            time.sleep(delay_seconds)
        raise AssertionError("unreachable")

    requests = [
        (year, batch_index, station_ids)
        for year in YEARS
        for batch_index, station_ids in enumerate(batches, 1)
    ]
    with ThreadPoolExecutor(max_workers=max(1, min(workers, len(requests)))) as executor:
        futures = {
            executor.submit(acquire_year_batch, year, batch_index, station_ids): (
                year,
                batch_index,
            )
            for year, batch_index, station_ids in requests
        }
        for index, future in enumerate(as_completed(futures), 1):
            year, batch_index = futures[future]
            try:
                result = future.result()
            except urllib.error.HTTPError as error:
                raise RuntimeError(
                    "NOAA Daily Summaries API download failed for "
                    f"{year} batch {batch_index}: {error}"
                ) from error
            provenance.append(result)
            print(
                f"Downloaded/verified {index}/{len(requests)} annual station-batch files."
            )

    for item in provenance:
        path = Path(item["local_relative_path"])
        try:
            item["local_relative_path"] = path.resolve().relative_to(
                project_root.resolve()
            ).as_posix()
        except ValueError:
            item["local_relative_path"] = path.as_posix()
    write_json_atomic(
        paths["provenance"],
        {
            "organization": "NOAA National Centers for Environmental Information",
            "dataset": "Global Historical Climatology Network Daily",
            "files": sorted(provenance, key=lambda item: item["local_relative_path"]),
        },
    )


def audit(project_root: Path) -> dict[str, Any]:
    paths = project_paths(project_root)
    metadata_files = {
        name: paths["metadata_dir"] / Path(url).name
        for name, url in METADATA_SOURCES.items()
    }
    for path in metadata_files.values():
        if not path.is_file():
            raise FileNotFoundError(f"Run acquisition first; missing {path}")
    station_metadata = parse_station_metadata(
        metadata_files["stations"].read_text(encoding="latin-1")
    )
    inventory = parse_inventory(
        metadata_files["inventory"].read_text(encoding="ascii")
    )
    candidates = stations_within_radius(station_metadata)
    candidate_ids = {item["metadata"].station_id for item in candidates}
    batches = station_batches(candidate_ids)
    api_files = tuple(
        paths["api_dir"]
        / f"noaa_daily_summaries_nyc_{year}_batch_{batch_index:02d}.csv"
        for year in YEARS
        for batch_index in range(1, len(batches) + 1)
    )
    missing_api_files = [path for path in api_files if not path.is_file()]
    if missing_api_files:
        raise FileNotFoundError(
            "Missing NOAA annual station-batch files: "
            + ", ".join(str(path) for path in missing_api_files)
        )
    parsed_api = parse_api_csv_files(api_files, candidate_ids)
    results = []
    for index, item in enumerate(candidates, 1):
        station = item["metadata"]
        results.append(
            station_audit(
                station,
                item["distance_km"],
                "",
                inventory,
                parsed_data=parsed_api[station.station_id],
            )
        )
        if index % 25 == 0 or index == len(candidates):
            print(f"Audited {index}/{len(candidates)} candidate stations.")

    central = next(
        station for station in results if station["station_id"] == CENTRAL_PARK_ID
    )
    central_values = {
        str(year): central["annual"][str(year)]["variables"]["AWND"]["completeness"]
        for year in EXPECTED_CENTRAL_PARK_AWND
    }
    central_differences = {
        str(year): abs(central_values[str(year)] - expected)
        for year, expected in EXPECTED_CENTRAL_PARK_AWND.items()
    }
    central_matches = all(value <= 5e-5 for value in central_differences.values())
    if not central_matches:
        raise RuntimeError(
            "Central Park AWND completeness does not reproduce committed validation: "
            f"observed={central_values}, differences={central_differences}"
        )

    provenance = json.loads(paths["provenance"].read_text(encoding="utf-8"))
    classes = {
        name: sum(station["eligibility_class"] == name for station in results)
        for name in ("PREFERRED", "ELIGIBLE", "VARIABLE-SPECIFIC", "INELIGIBLE")
    }
    report = {
        "audit_version": AUDIT_VERSION,
        "organization": "NOAA National Centers for Environmental Information",
        "dataset": "Global Historical Climatology Network Daily",
        "official_sources": {
            **METADATA_SOURCES,
            "individual_station_data_pattern": STATION_DATA_URL,
            "daily_summaries_data_service": DATA_SERVICE_URL,
            "acquisition_provenance": provenance,
        },
        "geographic_rule": {
            "reference_station": CENTRAL_PARK_ID,
            "reference_latitude": REFERENCE_LATITUDE,
            "reference_longitude": REFERENCE_LONGITUDE,
            "radius_km": RADIUS_KM,
            "taxi_outcomes_used_for_screening": False,
        },
        "required_period": {
            "start": START_DATE.isoformat(),
            "end": END_DATE.isoformat(),
            "expected_calendar_dates": len(complete_calendar()),
        },
        "required_variables": list(REQUIRED_VARIABLES),
        "supplemental_variables": list(SUPPLEMENTAL_VARIABLES),
        "raw_units": RAW_UNITS,
        "eligibility_rule": {
            "minimum_each_variable_each_year": MINIMUM_ANNUAL_COMPLETENESS,
            "preferred_overall_each_variable": PREFERRED_OVERALL_COMPLETENESS,
            "quality_flagged_values_count_as_clean_valid": False,
            "trace_values_preserved": True,
            "thresholds_or_taxi_results_used": False,
        },
        "summary": {
            "stations_inside_50_km": len(results),
            "stations_with_full_2015_2024_coverage": sum(
                station["full_period_coverage"] for station in results
            ),
            "eligibility_classes": classes,
        },
        "central_park_reproduction": {
            "observed_awnd_completeness": central_values,
            "expected_awnd_completeness": {
                str(year): value
                for year, value in EXPECTED_CENTRAL_PARK_AWND.items()
            },
            "absolute_differences": central_differences,
            "matches_committed_validation": central_matches,
        },
        "shortlist": shortlist(results),
        "design_options_for_later_review": design_options(),
        "stations": results,
        "safety": {
            "weather_thresholds_calculated": False,
            "stations_aggregated": False,
            "taxi_data_joined": False,
            "inferential_model_run": False,
            "p_values_calculated": False,
        },
    }
    write_csv_atomic(paths["csv"], [csv_row(station) for station in results])
    write_json_atomic(paths["json"], report)
    return report


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("acquire", "audit", "all"))
    parser.add_argument(
        "--project-root", type=Path, default=Path(__file__).resolve().parents[1]
    )
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--workers", type=int, default=4)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    project_root = args.project_root.resolve()
    if args.action in {"acquire", "all"}:
        acquire(project_root, overwrite=args.overwrite, workers=args.workers)
    if args.action in {"audit", "all"}:
        report = audit(project_root)
        print(json.dumps(report["summary"], indent=2, sort_keys=True))
        print("Shortlist:")
        for station in report["shortlist"]:
            print(f"  {station['station_id']}: {station['station_name']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
