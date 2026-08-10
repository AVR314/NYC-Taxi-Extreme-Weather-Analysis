"""Weather-only descriptive characterization of the four NOAA shortlist stations.

This script deliberately does not read taxi data, calculate extreme-weather
thresholds, select a final weather design, run inferential models, or calculate
p-values. Raw GHCN-Daily values are converted only in derived outputs.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import os
import tempfile
from datetime import date
from pathlib import Path
from typing import Any, Iterable, Sequence

import numpy as np
import pandas as pd


SCRIPT_VERSION = "1.0.0"
START_DATE = pd.Timestamp("2015-01-01")
HISTORICAL_END = pd.Timestamp("2023-12-31")
ANALYSIS_START = pd.Timestamp("2024-01-01")
END_DATE = pd.Timestamp("2024-12-31")
VARIABLES = ("PRCP", "TMAX", "TMIN", "SNOW", "AWND")
STATIONS = (
    "USW00094728",
    "USW00014732",
    "USW00014734",
    "USW00094789",
)
WIND_STATIONS = ("USW00014732", "USW00014734", "USW00094789")
STATION_NAMES = {
    "USW00094728": "Central Park",
    "USW00014732": "LaGuardia",
    "USW00014734": "Newark",
    "USW00094789": "JFK",
}
STATION_COORDINATES = {
    "USW00094728": (40.7789, -73.9692),
    "USW00014732": (40.7794, -73.8803),
    "USW00014734": (40.6828, -74.1692),
    "USW00094789": (40.6392, -73.7639),
}
UNIT_FACTORS = {"PRCP": 0.1, "AWND": 0.1, "TMAX": 0.1, "TMIN": 0.1, "SNOW": 1.0}
UNITS = {"PRCP": "mm", "AWND": "m/s", "TMAX": "°C", "TMIN": "°C", "SNOW": "mm"}
PERIODS = {
    "historical_2015_2023": (START_DATE, HISTORICAL_END),
    "analysis_2024": (ANALYSIS_START, END_DATE),
    "full_2015_2024": (START_DATE, END_DATE),
}
STATION_COLORS = {
    "USW00094728": "#0072B2",
    "USW00014732": "#E69F00",
    "USW00014734": "#009E73",
    "USW00094789": "#CC79A7",
}


def eligible_stations(variable: str) -> tuple[str, ...]:
    return WIND_STATIONS if variable == "AWND" else STATIONS


def convert_units(values: pd.Series, variable: str) -> pd.Series:
    if variable not in UNIT_FACTORS:
        raise ValueError(f"Unsupported variable: {variable}")
    return pd.to_numeric(values, errors="coerce") * UNIT_FACTORS[variable]


def parse_attributes(value: Any) -> tuple[str, str, str]:
    parts = str(value or "").split(",")
    parts.extend([""] * (3 - len(parts)))
    return tuple(item.strip() for item in parts[:3])


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def json_ready(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(key): json_ready(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_ready(item) for item in value]
    if isinstance(value, (pd.Timestamp, date)):
        return value.isoformat()[:10]
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating, float)):
        numeric = float(value)
        return None if not math.isfinite(numeric) else float(f"{numeric:.12g}")
    if isinstance(value, (np.bool_,)):
        return bool(value)
    return value


def stable_json(value: Any) -> str:
    return json.dumps(json_ready(value), indent=2, sort_keys=True, ensure_ascii=False, allow_nan=False) + "\n"


def write_text_atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary_name, path)
    except Exception:
        try:
            os.unlink(temporary_name)
        except FileNotFoundError:
            pass
        raise


def write_dataframe_atomic(path: Path, frame: pd.DataFrame) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=path.parent)
    os.close(descriptor)
    try:
        frame.to_csv(temporary_name, index=False, lineterminator="\n", float_format="%.10g")
        os.replace(temporary_name, path)
    except Exception:
        try:
            os.unlink(temporary_name)
        except FileNotFoundError:
            pass
        raise


def complete_calendar(start: pd.Timestamp, end: pd.Timestamp) -> pd.DatetimeIndex:
    return pd.date_range(start, end, freq="D")


def load_clean_long(raw_paths: Sequence[Path]) -> tuple[pd.DataFrame, dict[str, Any]]:
    usecols = ["STATION", "DATE"] + [item for variable in VARIABLES for item in (variable, f"{variable}_ATTRIBUTES")]
    frames: list[pd.DataFrame] = []
    for path in sorted(raw_paths):
        for chunk in pd.read_csv(path, dtype=str, keep_default_na=False, usecols=usecols, chunksize=50_000):
            selected = chunk[chunk["STATION"].isin(STATIONS)].copy()
            if not selected.empty:
                selected["source_file"] = path.name
                frames.append(selected)
    if not frames:
        raise RuntimeError("No shortlisted NOAA observations were found.")
    wide = pd.concat(frames, ignore_index=True)
    wide["DATE"] = pd.to_datetime(wide["DATE"], errors="raise")
    wide = wide[(wide["DATE"] >= START_DATE) & (wide["DATE"] <= END_DATE)].copy()
    duplicate_rows = int(wide.duplicated(["STATION", "DATE"], keep=False).sum())
    if duplicate_rows:
        raise RuntimeError(f"Duplicate station/date rows in NOAA inputs: {duplicate_rows}")
    records: list[pd.DataFrame] = []
    quality_counts: dict[str, dict[str, int]] = {station: {} for station in STATIONS}
    for variable in VARIABLES:
        attributes = wide[f"{variable}_ATTRIBUTES"].map(parse_attributes)
        measurement_flag = attributes.map(lambda item: item[0])
        quality_flag = attributes.map(lambda item: item[1])
        numeric = convert_units(wide[variable].replace("", np.nan), variable)
        clean = numeric.where(quality_flag.eq(""))
        part = pd.DataFrame(
            {
                "date": wide["DATE"],
                "station_id": wide["STATION"],
                "variable": variable,
                "value": clean,
                "trace": measurement_flag.eq("T") & quality_flag.eq("") & numeric.notna(),
                "quality_flagged": quality_flag.ne("") & numeric.notna(),
            }
        )
        records.append(part)
        for station in STATIONS:
            quality_counts[station][variable] = int(part.loc[part["station_id"].eq(station), "quality_flagged"].sum())
    long = pd.concat(records, ignore_index=True).sort_values(["variable", "date", "station_id"], kind="mergesort")
    metadata = {
        "input_file_count": len(raw_paths),
        "input_files": [
            {"path": path.as_posix(), "file_size": path.stat().st_size, "sha256": sha256_file(path)}
            for path in sorted(raw_paths)
        ],
        "duplicate_station_date_rows": duplicate_rows,
        "quality_flagged_counts": quality_counts,
    }
    return long.reset_index(drop=True), metadata


def period_slice(frame: pd.DataFrame, period: str) -> pd.DataFrame:
    start, end = PERIODS[period]
    return frame[frame["date"].between(start, end)]


def descriptive_statistics(values: pd.Series) -> dict[str, Any]:
    clean = values.dropna().astype(float)
    quantiles = clean.quantile([0.05, 0.25, 0.5, 0.75, 0.95]) if len(clean) else pd.Series(dtype=float)
    return {
        "valid_observation_count": int(clean.size),
        "missing_count": None,
        "mean": clean.mean() if len(clean) else None,
        "standard_deviation": clean.std(ddof=1) if len(clean) > 1 else None,
        "minimum": clean.min() if len(clean) else None,
        "p05": quantiles.get(0.05),
        "p25": quantiles.get(0.25),
        "median": quantiles.get(0.5),
        "p75": quantiles.get(0.75),
        "p95": quantiles.get(0.95),
        "maximum": clean.max() if len(clean) else None,
    }


def station_descriptives(long: pd.DataFrame) -> dict[str, Any]:
    output: dict[str, Any] = {}
    for period in ("historical_2015_2023", "analysis_2024"):
        calendar_days = len(complete_calendar(*PERIODS[period]))
        output[period] = {}
        for station in STATIONS:
            output[period][station] = {}
            for variable in VARIABLES:
                subset = period_slice(long[(long.station_id == station) & (long.variable == variable)], period)
                stats = descriptive_statistics(subset["value"])
                stats["missing_count"] = calendar_days - stats["valid_observation_count"]
                stats["unit"] = UNITS[variable]
                if variable in {"PRCP", "SNOW"}:
                    valid = subset[subset.value.notna()]
                    trace_days = int(valid.trace.sum())
                    measurable = int((valid.value > 0).sum())
                    stats.update(
                        {
                            "zero_days_including_trace": int((valid.value == 0).sum()),
                            "positive_measurable_days": measurable,
                            "trace_days": trace_days,
                            "fraction_days_measurable": measurable / calendar_days,
                        }
                    )
                output[period][station][variable] = stats
    return output


def pairwise_agreement(long: pd.DataFrame, periods: Iterable[str] = PERIODS) -> pd.DataFrame:
    rows: list[dict[str, Any]] = []
    for period in periods:
        for variable in VARIABLES:
            subset = period_slice(long[long.variable == variable], period)
            stations = eligible_stations(variable)
            wide = subset.pivot(index="date", columns="station_id", values="value").reindex(columns=stations)
            for index, station_a in enumerate(stations):
                for station_b in stations[index + 1 :]:
                    paired = wide[[station_a, station_b]].dropna()
                    difference = paired[station_a] - paired[station_b]
                    rows.append(
                        {
                            "period": period,
                            "variable": variable,
                            "unit": UNITS[variable],
                            "station_a": station_a,
                            "station_b": station_b,
                            "paired_dates": len(paired),
                            "pearson_correlation": paired[station_a].corr(paired[station_b], method="pearson"),
                            "spearman_correlation": paired[station_a].rank(method="average").corr(
                                paired[station_b].rank(method="average"), method="pearson"
                            ),
                            "mean_signed_difference_a_minus_b": difference.mean(),
                            "median_signed_difference_a_minus_b": difference.median(),
                            "mean_absolute_difference": difference.abs().mean(),
                            "rmse": math.sqrt(float((difference**2).mean())) if len(difference) else None,
                        }
                    )
    return pd.DataFrame(rows)


def daily_summary(long: pd.DataFrame, variable: str, start: pd.Timestamp, end: pd.Timestamp) -> pd.DataFrame:
    stations = eligible_stations(variable)
    subset = long[(long.variable == variable) & long.station_id.isin(stations) & long.date.between(start, end)]
    wide = subset.pivot(index="date", columns="station_id", values="value").reindex(complete_calendar(start, end))
    wide = wide.reindex(columns=stations)
    result = pd.DataFrame(index=wide.index)
    result["n_stations_available"] = wide.notna().sum(axis=1)
    result["minimum"] = wide.min(axis=1)
    result["maximum"] = wide.max(axis=1)
    result["mean"] = wide.mean(axis=1)
    result["median"] = wide.median(axis=1)
    result["range"] = result["maximum"] - result["minimum"]
    result["standard_deviation"] = wide.std(axis=1, ddof=1)
    for station in stations:
        result[f"value_{station}"] = wide[station]
    result.index.name = "date"
    return result.reset_index()


def summarize_ranges(frame: pd.DataFrame) -> dict[str, Any]:
    return descriptive_statistics(frame["range"])


def top_disagreement(frame: pd.DataFrame, variable: str, count: int = 10) -> list[dict[str, Any]]:
    ordered = frame.sort_values(["range", "date"], ascending=[False, True], kind="mergesort").head(count)
    rows = []
    for _, row in ordered.iterrows():
        rows.append(
            {
                "date": row["date"],
                "variable": variable,
                "unit": UNITS[variable],
                "station_values": {
                    station: row.get(f"value_{station}") for station in eligible_stations(variable)
                },
                "range": row["range"],
                "mean": row["mean"],
                "median": row["median"],
            }
        )
    return rows


def relative_bias(long: pd.DataFrame) -> dict[str, Any]:
    output: dict[str, Any] = {}
    for period in PERIODS:
        output[period] = {}
        for variable in VARIABLES:
            stations = eligible_stations(variable)
            subset = period_slice(long[(long.variable == variable) & long.station_id.isin(stations)], period)
            wide = subset.pivot(index="date", columns="station_id", values="value").reindex(columns=stations)
            reference = wide.median(axis=1)
            output[period][variable] = {}
            for station in stations:
                deviation = (wide[station] - reference).dropna()
                output[period][variable][station] = {
                    "paired_dates": len(deviation),
                    "mean_deviation": deviation.mean(),
                    "median_deviation": deviation.median(),
                    "standard_deviation": deviation.std(ddof=1),
                    "p05": deviation.quantile(0.05),
                    "p95": deviation.quantile(0.95),
                    "unit": UNITS[variable],
                }
    return output


def event_concordance(long: pd.DataFrame, periods: Iterable[str] = PERIODS) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for period in periods:
        for variable in ("PRCP", "SNOW"):
            subset = period_slice(long[long.variable == variable], period)
            stations = eligible_stations(variable)
            wide = subset.pivot(index="date", columns="station_id", values="value").reindex(columns=stations)
            for index, station_a in enumerate(stations):
                for station_b in stations[index + 1 :]:
                    paired = wide[[station_a, station_b]].dropna()
                    event_a = paired[station_a] > 0
                    event_b = paired[station_b] > 0
                    both = int((event_a & event_b).sum())
                    neither = int((~event_a & ~event_b).sum())
                    only_a = int((event_a & ~event_b).sum())
                    only_b = int((~event_a & event_b).sum())
                    rows.append(
                        {
                            "period": period,
                            "variable": variable,
                            "station_a": station_a,
                            "station_b": station_b,
                            "paired_dates": len(paired),
                            "both_measurable": both,
                            "neither_measurable": neither,
                            "station_a_only_measurable": only_a,
                            "station_b_only_measurable": only_b,
                            "agreement_percentage": 100 * (both + neither) / len(paired) if len(paired) else None,
                        }
                    )
    return rows


def missingness_overlap(long: pd.DataFrame) -> dict[str, Any]:
    output: dict[str, Any] = {}
    for period in ("historical_2015_2023", "analysis_2024"):
        output[period] = {}
        start, end = PERIODS[period]
        for variable in VARIABLES:
            daily = daily_summary(long, variable, start, end)
            total = len(daily)
            intended = len(eligible_stations(variable))
            counts = {str(value): int((daily.n_stations_available == value).sum()) for value in range(intended + 1)}
            any_missing = int((daily.n_stations_available < intended).sum())
            multiple_missing = int((daily.n_stations_available <= intended - 2).sum())
            if any_missing == 0:
                interpretation = "No clean-observation missingness in the intended station set."
            elif multiple_missing / any_missing >= 0.5:
                interpretation = "Missingness is concentrated across multiple stations on the same dates."
            else:
                interpretation = "Missingness is largely isolated/complementary across stations."
            output[period][variable] = {
                "intended_station_count": intended,
                "calendar_days": total,
                "observed_station_count_distribution": counts,
                "all_stations_observed": counts[str(intended)],
                "none_observed": counts["0"],
                "dates_any_station_missing": any_missing,
                "dates_multiple_stations_missing": multiple_missing,
                "interpretation": interpretation,
            }
    return output


def composite_series(long: pd.DataFrame) -> pd.DataFrame:
    rows: list[pd.DataFrame] = []
    for variable in VARIABLES:
        daily = daily_summary(long, variable, START_DATE, END_DATE)
        frame = daily[["date", "n_stations_available", "mean", "median"]].copy()
        frame.insert(0, "variable", variable)
        frame.insert(2, "unit", UNITS[variable])
        frame["difference_mean_minus_median"] = frame["mean"] - frame["median"]
        frame["absolute_daily_difference"] = frame["difference_mean_minus_median"].abs()
        rows.append(frame)
    return pd.concat(rows, ignore_index=True).sort_values(["variable", "date"], kind="mergesort")


def composite_comparison_summary(composites: pd.DataFrame) -> dict[str, Any]:
    output: dict[str, Any] = {}
    for period in PERIODS:
        output[period] = {}
        for variable in VARIABLES:
            subset = period_slice(composites[composites.variable == variable], period).dropna(subset=["mean", "median"])
            differences = subset["difference_mean_minus_median"]
            output[period][variable] = {
                "days_compared": len(subset),
                "correlation": subset["mean"].corr(subset["median"]),
                "mean_signed_difference": differences.mean(),
                "median_signed_difference": differences.median(),
                "mean_absolute_difference": differences.abs().mean(),
                "p95_absolute_difference": differences.abs().quantile(0.95),
                "maximum_absolute_difference": differences.abs().max(),
                "unit": UNITS[variable],
                "top_10_dates": json_ready(
                    subset.sort_values(["absolute_daily_difference", "date"], ascending=[False, True], kind="mergesort")
                    .head(10)[["date", "n_stations_available", "mean", "median", "difference_mean_minus_median", "absolute_daily_difference"]]
                    .to_dict("records")
                ),
            }
    return output


def availability_options(composites: pd.DataFrame) -> dict[str, Any]:
    output: dict[str, Any] = {}
    for variable in VARIABLES:
        required_options = (2, 3) if variable == "AWND" else (2, 3, 4)
        output[variable] = {}
        for minimum in required_options:
            output[variable][str(minimum)] = {}
            for period in ("historical_2015_2023", "analysis_2024"):
                subset = period_slice(composites[composites.variable == variable], period)
                retained = subset[subset.n_stations_available >= minimum]
                missing = subset[subset.n_stations_available < minimum]
                output[variable][str(minimum)][period] = {
                    "calendar_days": len(subset),
                    "days_retained": len(retained),
                    "coverage_percentage": 100 * len(retained) / len(subset),
                    "missing_dates": [item.strftime("%Y-%m-%d") for item in missing.date] if period == "analysis_2024" else [],
                }
    return output


def annual_stability(long: pd.DataFrame) -> dict[str, Any]:
    floors = {"PRCP": 2.0, "SNOW": 2.0, "TMAX": 2.0, "TMIN": 2.0, "AWND": 1.0}
    output: dict[str, Any] = {}
    for station in STATIONS:
        output[station] = {}
        for variable in VARIABLES:
            subset = long[(long.station_id == station) & (long.variable == variable)].copy()
            grouped = subset.groupby(subset.date.dt.year)["value"]
            annual = pd.DataFrame({"mean": grouped.mean(), "median": grouped.median(), "valid_count": grouped.count()}).reindex(range(2015, 2025))
            changes = annual["mean"].diff().abs().dropna()
            typical = changes.median() if len(changes) else 0.0
            screen_cutoff = max(floors[variable], 3 * float(typical or 0.0))
            flags = []
            for year in range(2016, 2025):
                change = annual.loc[year, "mean"] - annual.loc[year - 1, "mean"]
                if pd.notna(change) and abs(change) > screen_cutoff:
                    flags.append({"year": year, "change_from_prior_year": change, "screen_cutoff": screen_cutoff})
            output[station][variable] = {
                "unit": UNITS[variable],
                "annual": {
                    str(year): {"mean": annual.loc[year, "mean"], "median": annual.loc[year, "median"], "valid_count": annual.loc[year, "valid_count"]}
                    for year in range(2015, 2025)
                },
                "descriptive_discontinuity_screen": {
                    "rule": "Absolute adjacent-year mean change greater than max(variable practical floor, 3 × median absolute adjacent-year change).",
                    "practical_floor": floors[variable],
                    "flags": flags,
                    "automatic_exclusion": False,
                },
            }
    return output


def svg_document(width: int, height: int, title: str, body: str, description: str) -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-labelledby="title desc">\n'
        f'<title id="title">{title}</title><desc id="desc">{description}</desc>\n'
        '<rect width="100%" height="100%" fill="#ffffff"/>\n'
        '<style>text{font-family:Arial,sans-serif;fill:#222} .title{font-size:24px;font-weight:600}.panel{font-size:17px;font-weight:600}.axis{font-size:13px}.small{font-size:12px}.grid{stroke:#d9d9d9;stroke-width:1}.frame{fill:none;stroke:#555;stroke-width:1}</style>\n'
        f'{body}\n</svg>\n'
    )


def scale(value: float, domain_min: float, domain_max: float, range_min: float, range_max: float) -> float:
    if domain_max == domain_min:
        return (range_min + range_max) / 2
    return range_min + (value - domain_min) * (range_max - range_min) / (domain_max - domain_min)


def create_location_figure(path: Path) -> None:
    width, height = 1000, 720
    left, top, plot_w, plot_h = 120, 90, 760, 520
    lats = [item[0] for item in STATION_COORDINATES.values()]
    lons = [item[1] for item in STATION_COORDINATES.values()]
    lon_min, lon_max = min(lons) - 0.04, max(lons) + 0.04
    lat_min, lat_max = min(lats) - 0.04, max(lats) + 0.04
    body = [f'<text x="{width/2}" y="38" text-anchor="middle" class="title">Shortlisted NOAA weather-station locations</text>', f'<rect x="{left}" y="{top}" width="{plot_w}" height="{plot_h}" class="frame"/>']
    for tick in np.linspace(lon_min, lon_max, 6):
        x = scale(tick, lon_min, lon_max, left, left + plot_w)
        body += [f'<line x1="{x:.1f}" y1="{top}" x2="{x:.1f}" y2="{top+plot_h}" class="grid"/>', f'<text x="{x:.1f}" y="{top+plot_h+24}" text-anchor="middle" class="axis">{tick:.2f}</text>']
    for tick in np.linspace(lat_min, lat_max, 6):
        y = scale(tick, lat_min, lat_max, top + plot_h, top)
        body += [f'<line x1="{left}" y1="{y:.1f}" x2="{left+plot_w}" y2="{y:.1f}" class="grid"/>', f'<text x="{left-12}" y="{y+4:.1f}" text-anchor="end" class="axis">{tick:.2f}</text>']
    for station, (lat, lon) in STATION_COORDINATES.items():
        x = scale(lon, lon_min, lon_max, left, left + plot_w)
        y = scale(lat, lat_min, lat_max, top + plot_h, top)
        anchor = "end" if station == "USW00014734" else "start"
        dx = -10 if anchor == "end" else 10
        body += [f'<circle cx="{x:.1f}" cy="{y:.1f}" r="7" fill="{STATION_COLORS[station]}" stroke="#222"/>', f'<text x="{x+dx:.1f}" y="{y-10:.1f}" text-anchor="{anchor}" class="axis">{STATION_NAMES[station]}</text>']
    body += [f'<text x="{left+plot_w/2}" y="{height-30}" text-anchor="middle" class="axis">Longitude (degrees east; negative values indicate west)</text>', f'<text x="28" y="{top+plot_h/2}" text-anchor="middle" class="axis" transform="rotate(-90 28 {top+plot_h/2})">Latitude (degrees north)</text>']
    write_text_atomic(path, svg_document(width, height, "Shortlisted station locations", "".join(body), "Geographic scatter of Central Park, LaGuardia, Newark, and JFK."))


def correlation_matrix(long: pd.DataFrame, variable: str) -> pd.DataFrame:
    stations = eligible_stations(variable)
    subset = long[(long.variable == variable) & long.station_id.isin(stations)]
    return subset.pivot(index="date", columns="station_id", values="value").reindex(columns=stations).corr(method="pearson")


def create_heatmap_figure(path: Path, long: pd.DataFrame) -> None:
    width, height = 1500, 1500
    body = [f'<text x="{width/2}" y="36" text-anchor="middle" class="title">Pairwise station correlations, 2015–2024</text>']
    positions = [(50, 75), (770, 75), (50, 560), (770, 560), (410, 1045)]
    panel_sizes = [(650, 420)] * len(VARIABLES)
    for variable, (x0, y0), (panel_w, panel_h) in zip(VARIABLES, positions, panel_sizes):
        matrix = correlation_matrix(long, variable)
        stations = list(matrix.columns)
        n = len(stations)
        cell = min(72, (panel_w - 170) / n, (panel_h - 100) / n)
        grid_x, grid_y = x0 + 120, y0 + 55
        body.append(f'<text x="{x0+panel_w/2}" y="{y0+20}" text-anchor="middle" class="panel">{variable} ({UNITS[variable]})</text>')
        for row_index, station_a in enumerate(stations):
            body.append(f'<text x="{grid_x-8}" y="{grid_y+(row_index+0.62)*cell:.1f}" text-anchor="end" class="small">{STATION_NAMES[station_a]}</text>')
            for column_index, station_b in enumerate(stations):
                if row_index == 0:
                    body.append(f'<text x="{grid_x+(column_index+0.5)*cell:.1f}" y="{grid_y-8}" text-anchor="middle" class="small">{STATION_NAMES[station_b]}</text>')
                value = float(matrix.loc[station_a, station_b])
                intensity = max(0, min(1, (value - 0.5) / 0.5))
                red = int(240 - 180 * intensity); green = int(245 - 105 * intensity); blue = int(250 - 30 * intensity)
                text_color = "#ffffff" if intensity > 0.65 else "#222222"
                x, y = grid_x + column_index * cell, grid_y + row_index * cell
                body += [f'<rect x="{x:.1f}" y="{y:.1f}" width="{cell:.1f}" height="{cell:.1f}" fill="rgb({red},{green},{blue})" stroke="#ffffff"/>', f'<text x="{x+cell/2:.1f}" y="{y+cell/2+4:.1f}" text-anchor="middle" class="small" fill="{text_color}" style="fill:{text_color}">{value:.3f}</text>']
    write_text_atomic(path, svg_document(width, height, "Pairwise station correlations", "".join(body), "Five Pearson correlation heatmaps; AWND excludes Central Park."))


def create_boxplot_figure(path: Path, long: pd.DataFrame) -> None:
    width, height = 1500, 1150
    body = [f'<text x="{width/2}" y="36" text-anchor="middle" class="title">Station distributions, 2015–2024</text>']
    for panel_index, variable in enumerate(VARIABLES):
        row, column = divmod(panel_index, 2)
        x0, y0 = 70 + column * 720, 70 + row * 350
        panel_w, panel_h = 650, 280
        stations = eligible_stations(variable)
        values_by_station = {station: long[(long.variable == variable) & (long.station_id == station)].value.dropna() for station in stations}
        all_values = pd.concat(values_by_station.values())
        low, high = float(all_values.quantile(0.01)), float(all_values.quantile(0.99))
        if low == high: high = low + 1
        body += [f'<text x="{x0+panel_w/2}" y="{y0+20}" text-anchor="middle" class="panel">{variable}</text>', f'<rect x="{x0+70}" y="{y0+40}" width="{panel_w-90}" height="{panel_h-80}" class="frame"/>', f'<text x="{x0+20}" y="{y0+panel_h/2}" text-anchor="middle" class="axis" transform="rotate(-90 {x0+20} {y0+panel_h/2})">{UNITS[variable]}</text>']
        for station_index, station in enumerate(stations):
            values = values_by_station[station]
            q05, q25, q50, q75, q95 = values.quantile([0.05, 0.25, 0.5, 0.75, 0.95])
            x = x0 + 110 + station_index * ((panel_w - 150) / max(1, len(stations)-1))
            y = lambda item: scale(float(item), low, high, y0+panel_h-40, y0+40)
            body += [f'<line x1="{x:.1f}" y1="{y(q05):.1f}" x2="{x:.1f}" y2="{y(q95):.1f}" stroke="{STATION_COLORS[station]}" stroke-width="3"/>', f'<rect x="{x-18:.1f}" y="{y(q75):.1f}" width="36" height="{max(1,y(q25)-y(q75)):.1f}" fill="{STATION_COLORS[station]}" fill-opacity="0.45" stroke="{STATION_COLORS[station]}"/>', f'<line x1="{x-18:.1f}" y1="{y(q50):.1f}" x2="{x+18:.1f}" y2="{y(q50):.1f}" stroke="#222" stroke-width="2"/>', f'<text x="{x:.1f}" y="{y0+panel_h-20}" text-anchor="middle" class="small">{STATION_NAMES[station]}</text>']
        for tick in np.linspace(low, high, 5):
            body.append(f'<text x="{x0+62}" y="{scale(tick,low,high,y0+panel_h-40,y0+40)+4:.1f}" text-anchor="end" class="small">{tick:.1f}</text>')
    write_text_atomic(path, svg_document(width, height, "Station distribution comparison", "".join(body), "Five station boxplot panels using 5th/25th/median/75th/95th percentiles; AWND excludes Central Park."))


def create_spread_figure(path: Path, spread_2024: pd.DataFrame) -> None:
    width, height = 1500, 1100
    body = [f'<text x="{width/2}" y="36" text-anchor="middle" class="title">Daily cross-station range during 2024</text>']
    for index, variable in enumerate(VARIABLES):
        x0, y0 = 90, 70 + index * 195
        plot_w, plot_h = 1320, 130
        subset = spread_2024[spread_2024.variable == variable].sort_values("date")
        max_value = max(1e-9, float(subset["range"].max()))
        points = []
        for _, row in subset.iterrows():
            day = (pd.Timestamp(row.date) - ANALYSIS_START).days
            x = scale(day, 0, 365, x0, x0+plot_w)
            y = scale(float(row["range"]), 0, max_value, y0+plot_h, y0)
            points.append(f"{x:.1f},{y:.1f}")
        body += [f'<text x="{x0}" y="{y0-10}" class="panel">{variable} range ({UNITS[variable]})</text>', f'<rect x="{x0}" y="{y0}" width="{plot_w}" height="{plot_h}" class="frame"/>', f'<polyline points="{" ".join(points)}" fill="none" stroke="#0072B2" stroke-width="1.5"/>', f'<text x="{x0-10}" y="{y0+5}" text-anchor="end" class="small">{max_value:.1f}</text>', f'<text x="{x0-10}" y="{y0+plot_h+4}" text-anchor="end" class="small">0</text>']
        for month in range(1, 13):
            day = (pd.Timestamp(2024, month, 1) - ANALYSIS_START).days
            x = scale(day, 0, 365, x0, x0+plot_w)
            body.append(f'<text x="{x:.1f}" y="{y0+plot_h+19}" text-anchor="middle" class="small">{pd.Timestamp(2024,month,1).strftime("%b")}</text>')
    write_text_atomic(path, svg_document(width, height, "Daily cross-station spread", "".join(body), "Daily station-value ranges in 2024 for five weather variables."))


def create_composite_figure(path: Path, composites: pd.DataFrame) -> None:
    width, height = 1500, 1100
    body = [f'<text x="{width/2}" y="36" text-anchor="middle" class="title">Arithmetic mean versus station median, 2015–2024</text>']
    for panel_index, variable in enumerate(VARIABLES):
        row, column = divmod(panel_index, 2)
        x0, y0 = 70 + column * 720, 70 + row * 340
        panel_w, panel_h = 620, 270
        subset = composites[composites.variable == variable].dropna(subset=["mean", "median"])
        low = float(min(subset["mean"].min(), subset["median"].min()))
        high = float(max(subset["mean"].max(), subset["median"].max()))
        if low == high: high = low + 1
        body += [f'<text x="{x0+panel_w/2}" y="{y0+20}" text-anchor="middle" class="panel">{variable} ({UNITS[variable]})</text>', f'<rect x="{x0+70}" y="{y0+35}" width="{panel_w-100}" height="{panel_h-80}" class="frame"/>', f'<line x1="{x0+70}" y1="{y0+panel_h-45}" x2="{x0+panel_w-30}" y2="{y0+35}" stroke="#555" stroke-width="1"/>']
        sample = subset.iloc[::max(1, len(subset)//1200)]
        for _, point in sample.iterrows():
            x = scale(float(point["mean"]), low, high, x0+70, x0+panel_w-30)
            y = scale(float(point["median"]), low, high, y0+panel_h-45, y0+35)
            body.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="1.8" fill="#0072B2" fill-opacity="0.45"/>')
        body += [f'<text x="{x0+panel_w/2}" y="{y0+panel_h-15}" text-anchor="middle" class="axis">Arithmetic mean ({UNITS[variable]})</text>', f'<text x="{x0+18}" y="{y0+panel_h/2}" text-anchor="middle" class="axis" transform="rotate(-90 {x0+18} {y0+panel_h/2})">Station median ({UNITS[variable]})</text>']
    write_text_atomic(path, svg_document(width, height, "Mean versus median composites", "".join(body), "Scatterplots of daily candidate arithmetic means against station medians."))


def create_figures(figure_dir: Path, long: pd.DataFrame, spread_2024: pd.DataFrame, composites: pd.DataFrame) -> dict[str, str]:
    figure_dir.mkdir(parents=True, exist_ok=True)
    figures = {
        "station_locations": figure_dir / "noaa_shortlist_station_locations.svg",
        "pairwise_correlation_heatmaps": figure_dir / "noaa_shortlist_pairwise_correlation_heatmaps.svg",
        "station_distribution_boxplots": figure_dir / "noaa_shortlist_station_distributions.svg",
        "daily_spread_2024": figure_dir / "noaa_shortlist_daily_spread_2024.svg",
        "mean_vs_median": figure_dir / "noaa_shortlist_mean_vs_median.svg",
    }
    create_location_figure(figures["station_locations"])
    create_heatmap_figure(figures["pairwise_correlation_heatmaps"], long)
    create_boxplot_figure(figures["station_distribution_boxplots"], long)
    create_spread_figure(figures["daily_spread_2024"], spread_2024)
    create_composite_figure(figures["mean_vs_median"], composites)
    captions = {
        "station_locations": "Geographic scatter of the four shortlisted NOAA stations. Coordinates come from the frozen eligibility inventory.",
        "pairwise_correlation_heatmaps": "Pearson agreement among eligible stations over 2015–2024; Central Park is excluded from AWND.",
        "station_distribution_boxplots": "Station distributions shown with 5th/25th/50th/75th/95th percentiles in converted diagnostic units.",
        "daily_spread_2024": "Daily maximum-minus-minimum spread among eligible stations during 2024.",
        "mean_vs_median": "Daily arithmetic-mean and station-median candidate series; the 45-degree line indicates equality.",
    }
    caption_path = figure_dir / "captions.json"
    write_text_atomic(caption_path, stable_json(captions))
    return {key: value.as_posix() for key, value in figures.items()} | {"captions": caption_path.as_posix()}


def design_assessment() -> dict[str, Any]:
    return {
        "design_1_three_airports_every_variable": {
            "completeness": "Excellent; all three airports are fully eligible, with only two Newark AWND gaps.",
            "spatial_representation": "Covers northern/eastern, southern/eastern, and western metro areas but omits the central non-airport site.",
            "interpretability": "Consistent three-station exposure for every variable.",
            "robustness": "Standardized airport observing environments aid comparability; shared airport context may limit urban representativeness.",
            "consistency_across_variables": "Highest.",
            "airport_environment": "All inputs reflect airport environments, including open exposure and wind siting.",
            "article_simplicity": "Highest.",
            "citywide_daily_demand_suitability": "Strong spatial coverage, though central-city conditions are indirect.",
        },
        "design_2_variable_specific_four_nonwind_three_wind": {
            "completeness": "Complete non-wind coverage and nearly complete three-airport wind coverage.",
            "spatial_representation": "Best balance: central city plus three surrounding airport sectors.",
            "interpretability": "Each variable is citywide, but wind and non-wind use different station memberships.",
            "robustness": "Median/mean sensitivity can reduce dependence on one site; membership must be frozen before inference.",
            "consistency_across_variables": "Moderate because AWND excludes Central Park by prespecified eligibility.",
            "airport_environment": "Central Park offsets the all-airport limitation for non-wind variables.",
            "article_simplicity": "Moderate; requires one clear membership table and missing-station rule.",
            "citywide_daily_demand_suitability": "Strongest spatial representation for a citywide outcome.",
        },
        "design_3_central_nonwind_airport_wind": {
            "completeness": "Central Park is complete for all non-wind variables; airport AWND is nearly complete.",
            "spatial_representation": "Non-wind exposure is single-site central-city; wind is regional.",
            "interpretability": "Simple replication-oriented non-wind measures but mixed spatial constructs across variables.",
            "robustness": "Non-wind results depend on one station and cannot reveal localized precipitation/snow disagreement.",
            "consistency_across_variables": "Lower spatial consistency.",
            "airport_environment": "Airport influence is confined to wind.",
            "article_simplicity": "High.",
            "citywide_daily_demand_suitability": "Reasonable but less spatially representative for intermittent precipitation and snow.",
        },
        "winner_selected": False,
        "selection_based_on_taxi_outcomes": False,
    }


def run(project_root: Path) -> dict[str, Any]:
    raw_paths = sorted((project_root / "data/raw/weather/candidate_audit_api").glob("noaa_daily_summaries_nyc_*_batch_*.csv"))
    if len(raw_paths) != 50:
        raise RuntimeError(f"Expected 50 approved NOAA station-batch files; found {len(raw_paths)}")
    long, input_metadata = load_clean_long(raw_paths)
    pairwise = pairwise_agreement(long)
    spreads = {period: {} for period in PERIODS}
    spread_2024_frames = []
    for period, (start, end) in PERIODS.items():
        for variable in VARIABLES:
            daily = daily_summary(long, variable, start, end)
            spreads[period][variable] = {
                "unit": UNITS[variable],
                "range_distribution": summarize_ranges(daily),
                "top_10_disagreement_dates": top_disagreement(daily, variable),
            }
            if period == "analysis_2024":
                daily.insert(0, "variable", variable)
                daily.insert(2, "unit", UNITS[variable])
                spread_2024_frames.append(daily)
    spread_2024 = pd.concat(spread_2024_frames, ignore_index=True).sort_values(["variable", "date"], kind="mergesort")
    composites = composite_series(long)
    figures = create_figures(project_root / "reports/figures/weather_diagnostics", long, spread_2024, composites)
    report = {
        "script_version": SCRIPT_VERSION,
        "scope": {
            "weather_only": True,
            "taxi_data_read": False,
            "taxi_join_performed": False,
            "weather_demand_correlations": False,
            "inferential_models": False,
            "p_values": False,
            "extreme_weather_thresholds": False,
            "final_composite_selected": False,
        },
        "periods": {key: {"start": value[0], "end": value[1], "calendar_days": len(complete_calendar(*value))} for key, value in PERIODS.items()},
        "units": UNITS,
        "stations": {station: {"name": STATION_NAMES[station], "coordinates": STATION_COORDINATES[station]} for station in STATIONS},
        "variable_station_sets": {variable: eligible_stations(variable) for variable in VARIABLES},
        "central_park_awnd_policy": "Descriptive station-level values only; excluded from clean AWND pairwise, spread, bias-reference, and composite calculations.",
        "input_provenance": input_metadata,
        "station_descriptives": station_descriptives(long),
        "pairwise_agreement_summary": json_ready(pairwise.to_dict("records")),
        "daily_cross_station_spread": spreads,
        "station_relative_bias": relative_bias(long),
        "event_concordance": event_concordance(long),
        "missingness_overlap": missingness_overlap(long),
        "candidate_composite_comparison": composite_comparison_summary(composites),
        "minimum_station_availability": availability_options(composites),
        "temporal_stability": annual_stability(long),
        "diagnostic_figures": figures,
        "design_assessment": design_assessment(),
    }
    output_dir = project_root / "reports/data_validation"
    write_dataframe_atomic(output_dir / "noaa_shortlist_pairwise_agreement.csv", pairwise)
    write_dataframe_atomic(output_dir / "noaa_shortlist_daily_spread_2024.csv", spread_2024)
    write_dataframe_atomic(output_dir / "noaa_candidate_composite_comparison.csv", composites)
    write_text_atomic(output_dir / "noaa_shortlist_weather_characterization.json", stable_json(report))
    return report


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-root", type=Path, default=Path(__file__).resolve().parents[1])
    return parser.parse_args()


def main() -> int:
    report = run(parse_args().project_root.resolve())
    print(stable_json({"scope": report["scope"], "figures": report["diagnostic_figures"]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
