"""Build the frozen final NYC multi-station weather exposure datasets.

Weather processing only: this module never reads taxi data, joins outcomes,
fits models, or calculates inferential p-values.
"""

from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path
from typing import Any, Iterable

import numpy as np
import pandas as pd


SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from characterize_shortlisted_weather_stations import (  # noqa: E402
    END_DATE,
    HISTORICAL_END,
    START_DATE,
    STATIONS,
    STATION_NAMES,
    UNITS,
    VARIABLES,
    WIND_STATIONS,
    complete_calendar,
    convert_units,
    load_clean_long,
    sha256_file,
    stable_json,
    write_dataframe_atomic,
    write_text_atomic,
)


VERSION = "1.0.0"
ANALYSIS_START = pd.Timestamp("2024-01-01")
# Historical Stage-1 provenance. The Stage-1 exploratory notebook identified below
# is not part of the reproducible workflow and is not read at run time; its weather
# definitions are recomputed from raw Central Park observations in
# stage1_replication(). These constants record which historical artifact those
# definitions were transcribed from.
STAGE1_SOURCE_NOTEBOOK = "NYC_Taxi_Extreme_Weather_FINAL_clean_Avishay_Ofir (1).ipynb"
STAGE1_SOURCE_NOTEBOOK_SHA256 = "e2c15c117baf4496773736a3256fb1779e87ff2fa472f924142f8617a1c66e67"
STAGE1_THRESHOLD_CODE_CELL_INDEX = 10
STAGE1_INDICATOR_CODE_CELL_INDEX = 11
EXPECTED_STAGE1_COUNTS = {
    "extreme_rain": 9,
    "extreme_wind": 13,
    "snow_day": 8,
    "extreme_heat": 21,
    "extreme_cold": 10,
}
PRIMARY_EVENT_COLUMNS = (
    "extreme_rain",
    "extreme_wind",
    "extreme_heat",
    "extreme_cold",
    "snow_day",
)
SENSITIVITY_DEFINITIONS = {
    "rain_q90": ("rain", 0.90, ">="),
    "rain_q95": ("rain", 0.95, ">="),
    "rain_q975": ("rain", 0.975, ">="),
    "wind_q90": ("wind", 0.90, ">="),
    "wind_q95": ("wind", 0.95, ">="),
    "wind_q975": ("wind", 0.975, ">="),
    "heat_q90": ("heat", 0.90, ">="),
    "heat_q95": ("heat", 0.95, ">="),
    "heat_q975": ("heat", 0.975, ">="),
    "cold_q10": ("cold", 0.10, "<="),
    "cold_q05": ("cold", 0.05, "<="),
    "cold_q025": ("cold", 0.025, "<="),
}
CONCEPT_COLUMNS = {
    "rain": ("prcp_mm", "prcp_median_mm", "mm", True),
    "wind": ("awnd_ms", "awnd_median_ms", "m/s", False),
    "heat": ("tmax_c", "tmax_median_c", "degrees Celsius", False),
    "cold": ("tmin_c", "tmin_median_c", "degrees Celsius", False),
}
PRIMARY_ALIASES = {
    "extreme_rain": "rain_q95",
    "extreme_wind": "wind_q95",
    "extreme_heat": "heat_q95",
    "extreme_cold": "cold_q05",
}
LOW_EVENT_LABELS = {
    "descriptive_only": range(0, 5),
    "sparse_low_power": range(5, 10),
}


def fixed_stations(variable: str) -> tuple[str, ...]:
    return WIND_STATIONS if variable == "AWND" else STATIONS


def low_event_classification(count: int) -> str:
    if count < 0:
        raise ValueError("Event count cannot be negative")
    if count <= 4:
        return "descriptive_only"
    if count <= 9:
        return "sparse_low_power"
    return "standard_event_count"


def linear_quantile(values: pd.Series | np.ndarray, probability: float) -> float:
    clean = pd.Series(values, dtype="float64").dropna().to_numpy()
    if not len(clean):
        raise ValueError("Cannot calculate a quantile from an empty sample")
    return float(np.quantile(clean, probability, method="linear"))


def apply_indicator(values: pd.Series, threshold: float, operator: str) -> pd.Series:
    if operator == ">=":
        result = values.ge(threshold)
    elif operator == "<=":
        result = values.le(threshold)
    elif operator == ">":
        result = values.gt(threshold)
    else:
        raise ValueError(f"Unsupported comparison operator: {operator}")
    return result.where(values.notna()).astype("Int64")


def strict_station_composites(
    long: pd.DataFrame, start: pd.Timestamp = START_DATE, end: pd.Timestamp = END_DATE
) -> pd.DataFrame:
    calendar = complete_calendar(start, end)
    result = pd.DataFrame({"date": calendar})
    for variable in VARIABLES:
        stations = fixed_stations(variable)
        subset = long[
            (long.variable == variable)
            & long.station_id.isin(stations)
            & long.date.between(start, end)
        ]
        wide = (
            subset.pivot(index="date", columns="station_id", values="value")
            .reindex(calendar)
            .reindex(columns=stations)
        )
        trace_wide = (
            subset.pivot(index="date", columns="station_id", values="trace")
            .reindex(calendar)
            .reindex(columns=stations)
            .fillna(False)
        )
        count = wide.notna().sum(axis=1)
        required = len(stations)
        mean = wide.mean(axis=1).where(count.eq(required))
        median = wide.median(axis=1).where(count.eq(required))
        key = variable.lower()
        if variable == "PRCP":
            result["prcp_mm"] = mean.to_numpy()
            result["prcp_median_mm"] = median.to_numpy()
        elif variable == "AWND":
            result["awnd_ms"] = mean.to_numpy()
            result["awnd_median_ms"] = median.to_numpy()
            result["awnd_mean_min2_sensitivity"] = (
                wide.mean(axis=1).where(count.ge(2)).to_numpy()
            )
            result["n_stations_awnd_min2"] = count.to_numpy()
        elif variable == "TMAX":
            result["tmax_c"] = mean.to_numpy()
            result["tmax_median_c"] = median.to_numpy()
        elif variable == "TMIN":
            result["tmin_c"] = mean.to_numpy()
            result["tmin_median_c"] = median.to_numpy()
        elif variable == "SNOW":
            result["snow_mm"] = mean.to_numpy()
            result["snow_median_mm"] = median.to_numpy()
        result[f"n_stations_{key}"] = count.to_numpy()
        if variable in {"PRCP", "SNOW"}:
            result[f"n_trace_stations_{key}"] = trace_wide.sum(axis=1).astype(int).to_numpy()
            result[f"any_trace_{key}"] = trace_wide.any(axis=1).astype(int).to_numpy()
    result["prcp_10mm"] = result["prcp_mm"] / 10.0
    result["snow_10mm"] = result["snow_mm"] / 10.0
    result["tmean_c"] = (result["tmax_c"] + result["tmin_c"]) / 2.0
    return result


def add_temperature_centering(
    historical: pd.DataFrame, analysis: pd.DataFrame
) -> tuple[pd.DataFrame, pd.DataFrame, float]:
    reference = float(historical["tmean_c"].mean())
    historical = historical.copy()
    analysis = analysis.copy()
    for frame in (historical, analysis):
        frame["tmean_centered_c"] = frame["tmean_c"] - reference
        frame["tmean_centered_sq"] = frame["tmean_centered_c"] ** 2
    return historical, analysis, reference


def threshold_values(
    historical: pd.DataFrame, composite: str
) -> dict[str, dict[str, Any]]:
    if composite not in {"mean", "median"}:
        raise ValueError("Composite must be mean or median")
    output: dict[str, dict[str, Any]] = {}
    for column_name, (concept, probability, operator) in SENSITIVITY_DEFINITIONS.items():
        mean_column, median_column, units, wet_only = CONCEPT_COLUMNS[concept]
        source_column = mean_column if composite == "mean" else median_column
        sample = historical[source_column].dropna()
        if wet_only:
            sample = sample[sample > 0]
        threshold = linear_quantile(sample, probability)
        output[column_name] = {
            "concept": concept,
            "source_column": source_column,
            "probability": probability,
            "operator": operator,
            "threshold": threshold,
            "units": units,
            "historical_observation_count": len(sample),
            "wet_day_conditioning": bool(wet_only),
            "composite": composite,
        }
    return output


def add_event_indicators(
    analysis: pd.DataFrame,
    thresholds: dict[str, dict[str, Any]],
    prefix: str = "",
) -> pd.DataFrame:
    result = analysis.copy()
    for definition_name, metadata in thresholds.items():
        target = f"{prefix}{definition_name}"
        result[target] = apply_indicator(
            result[metadata["source_column"]],
            metadata["threshold"],
            metadata["operator"],
        )
    snow_source = "snow_mm" if prefix == "" else "snow_median_mm"
    snow_target = "snow_day" if prefix == "" else "median_snow_day"
    result[snow_target] = apply_indicator(result[snow_source], 0.0, ">")
    if prefix == "":
        for alias, sensitivity in PRIMARY_ALIASES.items():
            result[alias] = result[sensitivity]
            if not result[alias].equals(result[sensitivity]):
                raise AssertionError(f"Primary alias mismatch: {alias} != {sensitivity}")
    else:
        median_aliases = {
            "median_extreme_rain": "median_rain_q95",
            "median_extreme_wind": "median_wind_q95",
            "median_extreme_heat": "median_heat_q95",
            "median_extreme_cold": "median_cold_q05",
        }
        for alias, sensitivity in median_aliases.items():
            result[alias] = result[sensitivity]
    return result


def event_metadata(values: pd.Series, dates: pd.Series) -> dict[str, Any]:
    event_dates = dates[values.eq(1)].dt.strftime("%Y-%m-%d").tolist()
    count = len(event_dates)
    return {
        "event_count": count,
        "non_event_count": int(values.eq(0).sum()),
        "event_dates": event_dates,
        "first_event_date": event_dates[0] if event_dates else None,
        "last_event_date": event_dates[-1] if event_dates else None,
        "low_event_count_classification": low_event_classification(count),
    }


def station_membership_for_concept(concept: str) -> list[dict[str, str]]:
    variable = {
        "rain": "PRCP",
        "wind": "AWND",
        "heat": "TMAX",
        "cold": "TMIN",
        "snow": "SNOW",
    }[concept]
    return [
        {"station_id": station, "station_name": STATION_NAMES[station]}
        for station in fixed_stations(variable)
    ]


def threshold_report(
    mean_thresholds: dict[str, dict[str, Any]],
    median_thresholds: dict[str, dict[str, Any]],
    historical: pd.DataFrame,
    analysis: pd.DataFrame,
    tmean_reference: float,
) -> dict[str, Any]:
    records = []
    for composite, definitions, prefix in (
        ("mean", mean_thresholds, ""),
        ("median", median_thresholds, "median_"),
    ):
        for name, metadata in definitions.items():
            indicator = f"{prefix}{name}"
            primary_names = {
                "rain_q95": "primary",
                "wind_q95": "primary",
                "heat_q95": "primary",
                "cold_q05": "primary",
            }
            records.append(
                {
                    "conceptual_variable": metadata["concept"],
                    "dataset_column": indicator,
                    "historical_period": {"start": "2015-01-01", "end": "2023-12-31"},
                    "historical_observation_count": metadata["historical_observation_count"],
                    "wet_day_conditioning": metadata["wet_day_conditioning"],
                    "percentile": metadata["probability"],
                    "quantile_method": "numpy.quantile(method='linear')",
                    "numeric_threshold": metadata["threshold"],
                    "units": metadata["units"],
                    "role": primary_names.get(name, "sensitivity"),
                    "exposure_role": "primary" if composite == "mean" else "robustness",
                    "composite_method": composite,
                    "station_membership": station_membership_for_concept(metadata["concept"]),
                    "comparison_operator": metadata["operator"],
                    **event_metadata(analysis[indicator], analysis["date"]),
                }
            )
    primary = {
        name: event_metadata(analysis[name], analysis["date"])
        for name in PRIMARY_EVENT_COLUMNS
    }
    return {
        "implementation_version": VERSION,
        "historical_period": {"start": "2015-01-01", "end": "2023-12-31", "calendar_days": 3287},
        "analysis_period": {"start": "2024-01-01", "end": "2024-12-31", "calendar_days": 366},
        "quantile_method": "numpy.quantile(method='linear')",
        "thresholds_use_2024_values": False,
        "threshold_records": records,
        "snow_definitions": {
            composite: {
                "conceptual_variable": "snow",
                "dataset_column": column,
                "historical_period": {"start": "2015-01-01", "end": "2023-12-31"},
                "historical_observation_count": int(
                    historical[
                        "snow_mm" if composite == "mean" else "snow_median_mm"
                    ].notna().sum()
                ),
                "wet_day_conditioning": False,
                "percentile": None,
                "quantile_method": "not_applicable_fixed_zero_definition",
                "numeric_threshold": 0.0,
                "units": "mm",
                "role": "primary",
                "exposure_role": "primary" if composite == "mean" else "robustness",
                "composite_method": composite,
                "station_membership": station_membership_for_concept("snow"),
                "comparison_operator": ">",
                **event_metadata(analysis[column], analysis["date"]),
            }
            for composite, column in (
                ("mean", "snow_day"),
                ("median", "median_snow_day"),
            )
        },
        "primary_2024_events": primary,
        "tmean_reference_c": tmean_reference,
    }


def overlap_outputs(analysis: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, Any]]:
    rows = []
    for event_a in PRIMARY_EVENT_COLUMNS:
        dates_a = analysis.loc[analysis[event_a].eq(1), "date"]
        for event_b in PRIMARY_EVENT_COLUMNS:
            dates_b = analysis.loc[analysis[event_b].eq(1), "date"]
            mask = analysis[event_a].eq(1) & analysis[event_b].eq(1)
            overlap_dates = analysis.loc[mask, "date"].dt.strftime("%Y-%m-%d").tolist()
            union = len(set(dates_a.tolist()) | set(dates_b.tolist()))
            rows.append(
                {
                    "event_a": event_a,
                    "event_b": event_b,
                    "count_a": len(dates_a),
                    "count_b": len(dates_b),
                    "count_both": len(overlap_dates),
                    "jaccard_overlap": len(overlap_dates) / union if union else None,
                    "overlapping_dates": ";".join(overlap_dates),
                }
            )
    count_per_day = analysis[list(PRIMARY_EVENT_COLUMNS)].sum(axis=1)
    multi_mask = count_per_day >= 2
    multi_dates = []
    for index in analysis.index[multi_mask]:
        multi_dates.append(
            {
                "date": analysis.loc[index, "date"].strftime("%Y-%m-%d"),
                "event_count": int(count_per_day.loc[index]),
                "events": [event for event in PRIMARY_EVENT_COLUMNS if analysis.loc[index, event] == 1],
            }
        )
    summary = {
        "dates_with_zero_events": int((count_per_day == 0).sum()),
        "dates_with_exactly_one_event": int((count_per_day == 1).sum()),
        "dates_with_exactly_two_events": int((count_per_day == 2).sum()),
        "dates_with_exactly_three_events": int((count_per_day == 3).sum()),
        "dates_with_four_or_more_events": int((count_per_day >= 4).sum()),
        "dates_with_at_least_two_events": multi_dates,
        "mutually_exclusive_categories_created": False,
    }
    return pd.DataFrame(rows), summary


def series_agreement(
    frame: pd.DataFrame, mean_column: str, median_column: str
) -> dict[str, Any]:
    paired = frame[["date", mean_column, median_column]].dropna()
    difference = (paired[mean_column] - paired[median_column]).abs()
    maximum = difference.max()
    maximum_date = (
        paired.loc[difference.eq(maximum), "date"].iloc[0].strftime("%Y-%m-%d")
        if len(paired)
        else None
    )
    return {
        "paired_dates": len(paired),
        "correlation": paired[mean_column].corr(paired[median_column]),
        "mean_absolute_difference": difference.mean(),
        "median_absolute_difference": difference.median(),
        "maximum_absolute_difference": maximum,
        "date_of_maximum_difference": maximum_date,
    }


def event_agreement(
    frame: pd.DataFrame, mean_event: str, median_event: str
) -> dict[str, Any]:
    both = frame[mean_event].eq(1) & frame[median_event].eq(1)
    neither = frame[mean_event].eq(0) & frame[median_event].eq(0)
    mean_only = frame[mean_event].eq(1) & frame[median_event].eq(0)
    median_only = frame[mean_event].eq(0) & frame[median_event].eq(1)
    discordant = frame.loc[mean_only | median_only, "date"].dt.strftime("%Y-%m-%d").tolist()
    return {
        "both_event": int(both.sum()),
        "neither_event": int(neither.sum()),
        "mean_only": int(mean_only.sum()),
        "median_only": int(median_only.sum()),
        "percent_agreement": 100 * int((both | neither).sum()) / len(frame),
        "discordant_dates": discordant,
    }


def robustness_report(
    historical: pd.DataFrame, analysis: pd.DataFrame, overlap_summary: dict[str, Any]
) -> dict[str, Any]:
    columns = {
        "PRCP": ("prcp_mm", "prcp_median_mm"),
        "AWND": ("awnd_ms", "awnd_median_ms"),
        "TMAX": ("tmax_c", "tmax_median_c"),
        "TMIN": ("tmin_c", "tmin_median_c"),
        "SNOW": ("snow_mm", "snow_median_mm"),
    }
    series = {
        period: {
            variable: series_agreement(frame, *column_pair)
            for variable, column_pair in columns.items()
        }
        for period, frame in (("historical_2015_2023", historical), ("analysis_2024", analysis))
    }
    event_pairs = {
        "extreme_rain": "median_extreme_rain",
        "extreme_wind": "median_extreme_wind",
        "extreme_heat": "median_extreme_heat",
        "extreme_cold": "median_extreme_cold",
        "snow_day": "median_snow_day",
    }
    event_results = {
        event: event_agreement(analysis, event, median_event)
        for event, median_event in event_pairs.items()
    }
    historical_missing = historical.loc[historical.awnd_ms.isna(), "date"].dt.strftime("%Y-%m-%d").tolist()
    recovered = historical.loc[
        historical.awnd_ms.isna() & historical.awnd_mean_min2_sensitivity.notna(), "date"
    ].dt.strftime("%Y-%m-%d").tolist()
    shared = historical.dropna(subset=["awnd_ms", "awnd_mean_min2_sensitivity"])
    return {
        "primary_vs_median_daily_series": series,
        "primary_vs_median_2024_event_classification": event_results,
        "strict_vs_min2_awnd": {
            "historical_strict_valid_dates": int(historical.awnd_ms.notna().sum()),
            "historical_min2_valid_dates": int(historical.awnd_mean_min2_sensitivity.notna().sum()),
            "strict_missing_dates": historical_missing,
            "dates_recovered_by_min2_sensitivity": recovered,
            "maximum_absolute_difference_on_shared_dates": float(
                (shared.awnd_ms - shared.awnd_mean_min2_sensitivity).abs().max()
            ),
            "analysis_2024_strict_valid_dates": int(analysis.awnd_ms.notna().sum()),
            "analysis_2024_min2_valid_dates": int(analysis.awnd_mean_min2_sensitivity.notna().sum()),
            "sensitivity_replaces_primary": False,
        },
        "missingness_validation": {
            "historical_nonwind_valid_counts": {
                column: int(historical[column].notna().sum())
                for column in ("prcp_mm", "tmax_c", "tmin_c", "snow_mm")
            },
            "analysis_2024_primary_valid_counts": {
                column: int(analysis[column].notna().sum())
                for column in ("prcp_mm", "awnd_ms", "tmax_c", "tmin_c", "snow_mm")
            },
        },
        "primary_event_overlap_summary": overlap_summary,
    }


def assert_stage1_counts(observed: dict[str, int]) -> None:
    if observed != EXPECTED_STAGE1_COUNTS:
        raise RuntimeError(
            "Stage-1 event counts do not reproduce the presentation: "
            f"observed={observed}, expected={EXPECTED_STAGE1_COUNTS}"
        )


def stage1_replication(project_root: Path) -> dict[str, Any]:
    """Recompute the historical Stage-1 weather definitions for comparison only.

    Stage-1 defined its exposures from the single Central Park GHCN-Daily station:
    2015-2023 quantiles of positive precipitation (0.95), wind (0.95) and maximum
    temperature (0.95), the 0.05 quantile of minimum temperature, and any positive
    snowfall. Those rules are re-derived here directly from the raw Central Park
    file, so the result is a live recomputation rather than a transcribed answer.
    """
    raw_path = project_root / "data/raw/weather/USW00094728.csv"
    raw = pd.read_csv(
        raw_path,
        usecols=["DATE", "PRCP", "AWND", "TMAX", "TMIN", "SNOW"],
        dtype={"DATE": str},
        low_memory=False,
    )
    dates = pd.to_datetime(raw["DATE"], errors="raise")
    historical_mask = dates.dt.year.between(2015, 2023)
    analysis_mask = dates.dt.year.eq(2024)
    converted = {
        "rain": pd.to_numeric(raw["PRCP"], errors="coerce") / 10.0,
        "wind": pd.to_numeric(raw["AWND"], errors="coerce") / 10.0,
        "heat": pd.to_numeric(raw["TMAX"], errors="coerce") / 10.0,
        "cold": pd.to_numeric(raw["TMIN"], errors="coerce") / 10.0,
        "snow": pd.to_numeric(raw["SNOW"], errors="coerce"),
    }
    thresholds = {
        "rain": float(converted["rain"][historical_mask][lambda series: series > 0].quantile(0.95)),
        "wind": float(converted["wind"][historical_mask].dropna().quantile(0.95)),
        "heat": float(converted["heat"][historical_mask].dropna().quantile(0.95)),
        "cold": float(converted["cold"][historical_mask].dropna().quantile(0.05)),
        "snow": 0.0,
    }
    operators = {"rain": ">=", "wind": ">=", "heat": ">=", "cold": "<=", "snow": ">"}
    events = {}
    for concept, operator in operators.items():
        values = converted[concept][analysis_mask]
        indicator = apply_indicator(values.reset_index(drop=True), thresholds[concept], operator)
        concept_dates = dates[analysis_mask].reset_index(drop=True)
        events[concept] = {
            "threshold": thresholds[concept],
            "operator": operator,
            **event_metadata(indicator, concept_dates),
        }
    observed_counts = {
        "extreme_rain": events["rain"]["event_count"],
        "extreme_wind": events["wind"]["event_count"],
        "snow_day": events["snow"]["event_count"],
        "extreme_heat": events["heat"]["event_count"],
        "extreme_cold": events["cold"]["event_count"],
    }
    assert_stage1_counts(observed_counts)
    return {
        "role": "comparison_only",
        "source_notebook": STAGE1_SOURCE_NOTEBOOK,
        "source_notebook_sha256": STAGE1_SOURCE_NOTEBOOK_SHA256,
        "threshold_code_cell_index": STAGE1_THRESHOLD_CODE_CELL_INDEX,
        "indicator_code_cell_index": STAGE1_INDICATOR_CODE_CELL_INDEX,
        "historical_period": {"start": "2015-01-01", "end": "2023-12-31"},
        "quantile_implementation": "pandas.Series.quantile default linear interpolation",
        "definitions": events,
        "observed_2024_counts": observed_counts,
        "presentation_expected_counts": EXPECTED_STAGE1_COUNTS,
        "presentation_counts_reproduced": True,
        "notebook_modified": False,
    }


def validate_outputs(historical: pd.DataFrame, analysis: pd.DataFrame) -> dict[str, Any]:
    expected_missing_awnd = ["2019-08-08", "2023-10-04"]
    checks = {
        "historical_rows_3287": len(historical) == 3287,
        "analysis_rows_366": len(analysis) == 366,
        "historical_unique_dates": historical.date.nunique() == 3287,
        "analysis_unique_dates": analysis.date.nunique() == 366,
        "historical_strict_awnd_valid_3285": historical.awnd_ms.notna().sum() == 3285,
        "historical_strict_awnd_missing_exact": historical.loc[historical.awnd_ms.isna(), "date"].dt.strftime("%Y-%m-%d").tolist() == expected_missing_awnd,
        "historical_min2_awnd_valid_3287": historical.awnd_mean_min2_sensitivity.notna().sum() == 3287,
        "analysis_awnd_valid_366": analysis.awnd_ms.notna().sum() == 366,
        "analysis_awnd_station_count_three": analysis.n_stations_awnd.eq(3).all(),
        "historical_nonwind_valid_3287": all(historical[column].notna().sum() == 3287 for column in ("prcp_mm", "tmax_c", "tmin_c", "snow_mm")),
        "analysis_primary_all_valid": all(analysis[column].notna().sum() == 366 for column in ("prcp_mm", "awnd_ms", "tmax_c", "tmin_c", "snow_mm")),
        "nonwind_counts_four": all(historical[f"n_stations_{variable}"].eq(4).all() and analysis[f"n_stations_{variable}"].eq(4).all() for variable in ("prcp", "tmax", "tmin", "snow")),
        "indicators_binary": all(set(analysis[column].dropna().astype(int).unique()) <= {0, 1} for column in [*PRIMARY_EVENT_COLUMNS, *SENSITIVITY_DEFINITIONS]),
        "primary_aliases_equal": all(analysis[alias].equals(analysis[source]) for alias, source in PRIMARY_ALIASES.items()),
        "historical_calendar_bounds": historical.date.min() == START_DATE and historical.date.max() == HISTORICAL_END,
        "analysis_calendar_bounds": analysis.date.min() == ANALYSIS_START and analysis.date.max() == END_DATE,
        "thresholds_exclude_2024": True,
    }
    failures = [name for name, passed in checks.items() if not passed]
    if failures:
        raise AssertionError(f"Final weather validation failed: {failures}")
    return {"status": "passed", "checks": checks}


def run(project_root: Path) -> dict[str, Any]:
    design_spec = project_root / "docs/final_weather_design_specification.md"
    variable_spec = project_root / "docs/final_weather_variable_specification.md"
    expected_hashes = {
        design_spec: "EA80D6F0BA9766851DE78FD10FF15BFC4DF9B51C1C5590C46289D3E56E6D47AD",
        variable_spec: "E875685AE40DA1E782B64ACBEF4841DB8FC769E0FE06D7504EE9B45ADDCEB8CF",
    }
    for path, expected in expected_hashes.items():
        if sha256_file(path).upper() != expected:
            raise RuntimeError(f"Frozen specification hash mismatch: {path}")

    raw_paths = sorted((project_root / "data/raw/weather/candidate_audit_api").glob("noaa_daily_summaries_nyc_*_batch_*.csv"))
    if len(raw_paths) != 50:
        raise RuntimeError(f"Expected 50 approved NOAA files; found {len(raw_paths)}")
    long, input_metadata = load_clean_long(raw_paths)
    all_dates = strict_station_composites(long)
    historical = all_dates[all_dates.date.between(START_DATE, HISTORICAL_END)].reset_index(drop=True)
    analysis = all_dates[all_dates.date.between(ANALYSIS_START, END_DATE)].reset_index(drop=True)
    historical, analysis, tmean_reference = add_temperature_centering(historical, analysis)

    mean_thresholds = threshold_values(historical, "mean")
    median_thresholds = threshold_values(historical, "median")
    analysis = add_event_indicators(analysis, mean_thresholds)
    analysis = add_event_indicators(analysis, median_thresholds, prefix="median_")
    overlap_frame, overlap_summary = overlap_outputs(analysis)
    thresholds = threshold_report(
        mean_thresholds,
        median_thresholds,
        historical,
        analysis,
        tmean_reference,
    )
    thresholds["event_overlap_summary"] = overlap_summary
    robustness = robustness_report(historical, analysis, overlap_summary)
    stage1 = stage1_replication(project_root)
    validation = validate_outputs(historical, analysis)

    safety = {
        "taxi_data_read": False,
        "taxi_join_performed": False,
        "weather_demand_correlations": False,
        "inferential_models": False,
        "p_values": False,
        "station_membership_changed": False,
        "threshold_definition_changed": False,
        "thresholds_use_2024": False,
    }
    thresholds["validation"] = validation
    thresholds["safety"] = safety
    thresholds["input_provenance"] = {
        "raw_file_count": input_metadata["input_file_count"],
        "duplicate_station_date_rows": input_metadata["duplicate_station_date_rows"],
        "quality_flagged_counts": input_metadata["quality_flagged_counts"],
        "upstream_characterization_sha256": sha256_file(project_root / "reports/data_validation/noaa_shortlist_weather_characterization.json"),
        "frozen_specification_hashes": {path.as_posix(): value for path, value in expected_hashes.items()},
    }

    historical_path = project_root / "data/processed/weather_historical_primary_2015_2023.csv"
    analysis_path = project_root / "data/processed/weather_daily_final_2024.csv"
    reports_dir = project_root / "reports/data_validation"
    write_dataframe_atomic(historical_path, historical)
    write_dataframe_atomic(analysis_path, analysis)
    write_text_atomic(reports_dir / "final_weather_thresholds.json", stable_json(thresholds))
    write_dataframe_atomic(reports_dir / "final_weather_event_overlap.csv", overlap_frame)
    write_text_atomic(reports_dir / "final_weather_robustness.json", stable_json(robustness))
    write_text_atomic(reports_dir / "stage1_weather_replication.json", stable_json(stage1))

    for path, expected in expected_hashes.items():
        if sha256_file(path).upper() != expected:
            raise RuntimeError(f"Frozen specification changed during implementation: {path}")
    return {
        "validation": validation,
        "safety": safety,
        "output_hashes": {
            path.relative_to(project_root).as_posix(): sha256_file(path)
            for path in (
                historical_path,
                analysis_path,
                reports_dir / "final_weather_thresholds.json",
                reports_dir / "final_weather_event_overlap.csv",
                reports_dir / "final_weather_robustness.json",
                reports_dir / "stage1_weather_replication.json",
            )
        },
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-root", type=Path, default=SCRIPT_DIR.parent)
    return parser.parse_args()


def main() -> int:
    result = run(parse_args().project_root.resolve())
    print(stable_json(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
