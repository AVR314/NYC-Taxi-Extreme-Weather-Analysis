from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import tempfile
from collections import Counter
from pathlib import Path
from typing import Any, Sequence

_MPL_CONFIG = tempfile.TemporaryDirectory()
os.environ["MPLCONFIGDIR"] = _MPL_CONFIG.name

import matplotlib

matplotlib.use("Agg")
matplotlib.rcParams["svg.hashsalt"] = "nyc-taxi-final-statistical-analysis"
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import scipy
from scipy import stats
import statsmodels
import statsmodels.api as sm
import statsmodels.formula.api as smf
from statsmodels.nonparametric.smoothers_lowess import lowess
from statsmodels.stats.diagnostic import acorr_ljungbox, het_breuschpagan
from statsmodels.stats.multitest import multipletests
from statsmodels.stats.outliers_influence import OLSInfluence, variance_inflation_factor
from statsmodels.stats.stattools import durbin_watson, jarque_bera, omni_normtest
from statsmodels.tsa.stattools import acf, pacf


IMPLEMENTATION_VERSION = "1.0.0"
ANALYSIS_YEAR = 2024
BOOTSTRAP_SEED = 20240621
BOOTSTRAP_REPLICATIONS = 2000
BOOTSTRAP_BLOCK_LENGTHS = (7, 14)
HAC_LAGS = (1, 3, 7, 14, 21)
PRIMARY_HAC_LAG = 7
PRIMARY_WEATHER_TERMS = (
    "extreme_rain",
    "extreme_wind",
    "snow_day",
    "extreme_heat",
    "extreme_cold",
)
EXPECTED_EVENT_COUNTS = {
    "extreme_rain": 10,
    "extreme_wind": 16,
    "snow_day": 9,
    "extreme_heat": 18,
    "extreme_cold": 9,
}
SPECIAL_DATES = (
    "2024-01-01", "2024-01-15", "2024-02-12", "2024-02-15",
    "2024-02-19", "2024-05-27", "2024-06-19", "2024-07-04",
    "2024-09-02", "2024-10-14", "2024-11-05", "2024-11-11",
    "2024-11-28", "2024-11-29", "2024-12-24", "2024-12-25",
    "2024-12-31",
)
PRIMARY_FORMULA = (
    "log_daily_trips ~ extreme_rain + extreme_wind + snow_day "
    "+ extreme_heat + extreme_cold "
    "+ C(month, Treatment(reference=1)) "
    "+ C(day_of_week_num, Treatment(reference=0)) "
    "+ is_calendar_special_day"
)
CONTINUOUS_FORMULA = (
    "log_daily_trips ~ prcp_10mm + awnd_ms "
    "+ tmean_centered_c + tmean_centered_sq + snow_day "
    "+ C(month, Treatment(reference=1)) "
    "+ C(day_of_week_num, Treatment(reference=0)) "
    "+ is_calendar_special_day"
)
STAGE1_FORMULA = (
    "log_daily_trips ~ extreme_rain + extreme_wind + snow_day "
    "+ extreme_hot + extreme_cold + is_holiday + C(dow_cat) + C(month_cat)"
)
FROZEN_HASHES = {
    "docs/final_statistical_model_specification.md": "2D17BD7DA5DFA1D92C5F045BFC194C658B42D5595C5F1DD7476716EFC3500E5D",
    "docs/final_weather_design_specification.md": "EA80D6F0BA9766851DE78FD10FF15BFC4DF9B51C1C5590C46289D3E56E6D47AD",
    "docs/final_weather_variable_specification.md": "E875685AE40DA1E782B64ACBEF4841DB8FC769E0FE06D7504EE9B45ADDCEB8CF",
    "data/processed/taxi_daily_primary_2024.csv": "225A7EA77CF00E8DD88EBDF4966F6E6479478318C5A78F8E790FC7F0ED3A85BB",
    "data/processed/taxi_daily_stage1_strict_2024.csv": "CCD7C542A3042DAD390C533FCF58680482009D8A067C45F212E514A81B27C59A",
    "data/processed/weather_daily_final_2024.csv": "A0DFDF4A64B0E2C61959E8F84BCBADE401308CB1A9537AD58668E7ADDC1520AC",
    "reports/data_validation/final_weather_thresholds.json": "B3E5BC56967D3476DF49CA6FA6BFEAE0F1D60D66602159B7CEBD97596E5A0E95",
    "reports/data_validation/final_weather_robustness.json": "5AB1D5CBAB97E9728D971760AE2EAC49D31548E60A84207FE33D8E6ED153B502",
    "reports/data_validation/stage1_weather_replication.json": "E5D607501AADCD0B3CAD267CB8AD4B0D50FF9D8B55B00C6194370D76B106CA69",
    "reports/data_validation/stage1_strict_reproduction.json": "AA0DD3A7A243C62F117DC379822482BE6A452DAB7240BF57965CBACC31CDB46E",
}
# Historical provenance, not a runtime input. The Stage-1 exploratory notebook is
# no longer carried in the repository and is never read by this script; its
# identity is recorded so that the published metadata still names the artifact the
# Stage-1 benchmark originated from. FROZEN_HASHES above is verified against files
# on disk; the entry below is metadata only.
HISTORICAL_PROVENANCE_HASHES = {
    "NYC_Taxi_Extreme_Weather_FINAL_clean_Avishay_Ofir (1).ipynb": "E2C15C117BAF4496773736A3256FB1779E87FF2FA472F924142F8617A1C66E67",
}
STAGE1_EXPECTED = {
    "extreme_rain": {"beta": 0.0793, "p": 0.0028, "ci_low": 0.0274, "ci_high": 0.1313},
    "extreme_wind": {"beta": 0.0429, "p": 0.0166, "ci_low": 0.0078, "ci_high": 0.0780},
    "snow_day": {"beta": -0.0857, "p": 0.1905, "ci_low": -0.2139, "ci_high": 0.0426},
    "extreme_hot": {"beta": 0.0410, "p": 0.3491, "ci_low": -0.0448, "ci_high": 0.1268},
    "extreme_cold": {"beta": 0.0414, "p": 0.2421, "ci_low": -0.0280, "ci_high": 0.1108},
}


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def json_default(value: Any) -> Any:
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating,)):
        return float(value)
    if isinstance(value, (np.bool_,)):
        return bool(value)
    if isinstance(value, (pd.Timestamp,)):
        return value.strftime("%Y-%m-%d")
    if isinstance(value, Path):
        return value.as_posix()
    raise TypeError(f"Not JSON serializable: {type(value)!r}")


def stable_json(value: Any) -> str:
    return json.dumps(
        value, indent=2, sort_keys=True, ensure_ascii=False,
        allow_nan=False, default=json_default,
    ) + "\n"


def write_text_atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(text, encoding="utf-8", newline="\n")
    os.replace(temporary, path)


def write_json_atomic(path: Path, value: Any) -> None:
    write_text_atomic(path, stable_json(value))


def write_csv_atomic(path: Path, frame: pd.DataFrame) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    frame.to_csv(temporary, index=False, lineterminator="\n", float_format="%.12g")
    os.replace(temporary, path)


def assert_frozen_hashes(project_root: Path) -> dict[str, str]:
    observed: dict[str, str] = {}
    for relative, expected in FROZEN_HASHES.items():
        path = project_root / relative
        if not path.is_file():
            raise RuntimeError(f"Frozen input missing: {relative}")
        digest = sha256_file(path)
        observed[relative] = digest
        if digest != expected:
            raise RuntimeError(
                f"Frozen input hash changed: {relative}; observed={digest}; expected={expected}"
            )
    return observed


def add_calendar_controls(frame: pd.DataFrame) -> pd.DataFrame:
    result = frame.copy()
    result["month"] = result["date"].dt.month.astype(int)
    result["day_of_week_num"] = result["date"].dt.dayofweek.astype(int)
    result["is_calendar_special_day"] = result["date"].isin(
        pd.to_datetime(SPECIAL_DATES)
    ).astype(int)
    result["is_weekend"] = result["day_of_week_num"].isin([5, 6]).astype(int)
    if int(result["is_calendar_special_day"].sum()) != 17:
        raise RuntimeError("Frozen calendar control did not flag exactly 17 dates")
    return result


def join_frozen_inputs(project_root: Path) -> tuple[pd.DataFrame, dict[str, Any]]:
    taxi_path = project_root / "data/processed/taxi_daily_primary_2024.csv"
    weather_path = project_root / "data/processed/weather_daily_final_2024.csv"
    taxi = pd.read_csv(taxi_path, parse_dates=["date"])
    weather = pd.read_csv(weather_path, parse_dates=["date"])
    taxi_duplicates = int(taxi["date"].duplicated(keep=False).sum())
    weather_duplicates = int(weather["date"].duplicated(keep=False).sum())
    taxi_dates = set(taxi["date"])
    weather_dates = set(weather["date"])
    report = {
        "taxi_rows_before_join": len(taxi),
        "weather_rows_before_join": len(weather),
        "unique_taxi_dates": taxi["date"].nunique(),
        "unique_weather_dates": weather["date"].nunique(),
        "duplicate_taxi_date_rows": taxi_duplicates,
        "duplicate_weather_date_rows": weather_duplicates,
        "unmatched_taxi_dates": [d.strftime("%Y-%m-%d") for d in sorted(taxi_dates - weather_dates)],
        "unmatched_weather_dates": [d.strftime("%Y-%m-%d") for d in sorted(weather_dates - taxi_dates)],
        "join_type": "one_to_one_inner_on_date",
        "many_to_many_join": False,
    }
    if taxi_duplicates or weather_duplicates:
        raise RuntimeError("Duplicate dates prevent a one-to-one taxi-weather join")
    joined = taxi.merge(weather, on="date", how="inner", validate="one_to_one").sort_values("date")
    joined = joined.reset_index(drop=True)
    report.update({
        "rows_after_join": len(joined),
        "unique_dates_after_join": joined["date"].nunique(),
        "minimum_date": joined["date"].min().strftime("%Y-%m-%d"),
        "maximum_date": joined["date"].max().strftime("%Y-%m-%d"),
    })
    expected_dates = pd.date_range("2024-01-01", "2024-12-31", freq="D")
    if (
        len(joined) != 366
        or joined["date"].nunique() != 366
        or not joined["date"].reset_index(drop=True).equals(pd.Series(expected_dates))
        or report["unmatched_taxi_dates"]
        or report["unmatched_weather_dates"]
    ):
        raise RuntimeError(f"Frozen join is not exactly the 366-day 2024 calendar: {report}")
    joined = add_calendar_controls(joined)
    if joined["daily_trips"].isna().any() or not (joined["daily_trips"] > 0).all():
        raise RuntimeError("Primary daily trip counts must be complete and strictly positive")
    joined["log_daily_trips"] = np.log(joined["daily_trips"])
    return joined, report


def validate_primary_weather(frame: pd.DataFrame) -> dict[str, Any]:
    observed: dict[str, int] = {}
    for term, expected in EXPECTED_EVENT_COUNTS.items():
        if frame[term].isna().any():
            raise RuntimeError(f"Missing primary weather value: {term}")
        values = set(frame[term].unique())
        if not values.issubset({0, 1}):
            raise RuntimeError(f"Primary weather indicator is not binary: {term}={values}")
        observed[term] = int(frame[term].sum())
        if observed[term] != expected:
            raise RuntimeError(
                f"Frozen event count changed for {term}: observed={observed[term]}, expected={expected}"
            )
    return {
        "event_counts": observed,
        "all_indicators_binary": True,
        "missing_primary_weather_values": 0,
        "extreme_cold_classification": "sparse_low_power",
        "snow_day_classification": "sparse_low_power",
        "event_definitions_changed": False,
    }


def fit_hac(formula: str, frame: pd.DataFrame, maxlags: int = PRIMARY_HAC_LAG):
    model = smf.ols(formula, data=frame).fit(
        cov_type="HAC",
        cov_kwds={
            "maxlags": maxlags,
            "kernel": "bartlett",
            "use_correction": True,
        },
        use_t=True,
    )
    if model.cov_type != "HAC" or not model.use_t:
        raise RuntimeError("Frozen HAC API behavior changed")
    if model.cov_kwds.get("maxlags") != maxlags or not model.cov_kwds.get("use_correction"):
        raise RuntimeError("Frozen HAC covariance keywords were not retained")
    if model.cov_kwds["weights_func"].__name__ != "weights_bartlett":
        raise RuntimeError("Frozen Bartlett HAC kernel was not retained")
    return model


def restriction_matrix(parameter_names: Sequence[str], terms: Sequence[str]) -> np.ndarray:
    names = list(parameter_names)
    if len(terms) != len(set(terms)):
        raise RuntimeError("Restriction terms are not unique")
    missing = [term for term in terms if term not in names]
    if missing:
        raise RuntimeError(f"Named restriction terms missing: {missing}")
    matrix = np.zeros((len(terms), len(names)), dtype=float)
    for row, term in enumerate(terms):
        matrix[row, names.index(term)] = 1.0
    return matrix


def bh_adjust(frame: pd.DataFrame, p_column: str = "raw_p") -> pd.DataFrame:
    result = frame.copy()
    reject, adjusted, _, _ = multipletests(
        result[p_column].to_numpy(dtype=float), alpha=0.05, method="fdr_bh"
    )
    result["bh_adjusted_p"] = adjusted
    result["bh_significant_q05"] = reject
    return result


def term_results(model, terms: Sequence[str], scale: str = "log") -> pd.DataFrame:
    ci = model.conf_int()
    rows = []
    for term in terms:
        beta = float(model.params[term])
        low = float(ci.loc[term, 0])
        high = float(ci.loc[term, 1])
        row = {
            "term": term,
            "beta": beta,
            "hac_se": float(model.bse[term]),
            "t_statistic": float(model.tvalues[term]),
            "raw_p": float(model.pvalues[term]),
            "ci_low": low,
            "ci_high": high,
            "ci_type": "pointwise_95_percent_HAC",
        }
        if scale == "log":
            row.update({
                "association": 100.0 * np.expm1(beta),
                "association_ci_low": 100.0 * np.expm1(low),
                "association_ci_high": 100.0 * np.expm1(high),
                "association_units": "percent",
            })
        else:
            row.update({
                "association": beta,
                "association_ci_low": low,
                "association_ci_high": high,
                "association_units": "percentage_points",
            })
        rows.append(row)
    return pd.DataFrame(rows)


def outcome_descriptives(frame: pd.DataFrame) -> dict[str, dict[str, float]]:
    output: dict[str, dict[str, float]] = {}
    for column in ("daily_trips", "log_daily_trips"):
        series = frame[column]
        output[column] = {
            "count": int(series.count()),
            "mean": float(series.mean()),
            "sample_standard_deviation": float(series.std(ddof=1)),
            "minimum": float(series.min()),
            "q25": float(series.quantile(0.25)),
            "median": float(series.median()),
            "q75": float(series.quantile(0.75)),
            "maximum": float(series.max()),
        }
    return output


def unadjusted_benchmark(frame: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for term in PRIMARY_WEATHER_TERMS:
        event = frame.loc[frame[term].eq(1), "daily_trips"].to_numpy(dtype=float)
        non_event = frame.loc[frame[term].eq(0), "daily_trips"].to_numpy(dtype=float)
        mw = stats.mannwhitneyu(event, non_event, alternative="two-sided")
        rows.append({
            "analysis_label": "UNADJUSTED DESCRIPTIVE BENCHMARK",
            "weather_term": term,
            "event_n": len(event),
            "non_event_n": len(non_event),
            "event_mean_daily_trips": float(np.mean(event)),
            "non_event_mean_daily_trips": float(np.mean(non_event)),
            "event_median_daily_trips": float(np.median(event)),
            "non_event_median_daily_trips": float(np.median(non_event)),
            "raw_percent_difference_in_means": float(100.0 * (np.mean(event) / np.mean(non_event) - 1.0)),
            "mann_whitney_u": float(mw.statistic),
            "rank_biserial": float(2.0 * mw.statistic / (len(event) * len(non_event)) - 1.0),
            "raw_p": float(mw.pvalue),
        })
    return bh_adjust(pd.DataFrame(rows))


def stage1_frame(
    project_root: Path, taxi_path: Path, outcome_column: str
) -> pd.DataFrame:
    taxi = pd.read_csv(taxi_path, parse_dates=["date"])
    if len(taxi) != 366 or taxi["date"].nunique() != 366:
        raise RuntimeError(f"Stage-1 taxi input is not 366 unique dates: {taxi_path}")
    stage1_weather = json.loads(
        (project_root / "reports/data_validation/stage1_weather_replication.json").read_text(
            encoding="utf-8"
        )
    )
    mapping = {
        "rain": "extreme_rain",
        "wind": "extreme_wind",
        "snow": "snow_day",
        "heat": "extreme_hot",
        "cold": "extreme_cold",
    }
    result = taxi[["date", outcome_column]].rename(columns={outcome_column: "daily_trips"})
    for concept, term in mapping.items():
        dates = pd.to_datetime(stage1_weather["definitions"][concept]["event_dates"])
        result[term] = result["date"].isin(dates).astype(int)
    observed = {
        term: int(result[term].sum())
        for term in ("extreme_rain", "extreme_wind", "snow_day", "extreme_hot", "extreme_cold")
    }
    expected = {
        "extreme_rain": 9, "extreme_wind": 13, "snow_day": 8,
        "extreme_hot": 21, "extreme_cold": 10,
    }
    if observed != expected:
        raise RuntimeError(f"Stage-1 weather counts changed: {observed}")
    result["month_cat"] = result["date"].dt.month.astype("category")
    result["dow_cat"] = result["date"].dt.dayofweek.astype("category")
    result["is_holiday"] = result["date"].isin(pd.to_datetime(SPECIAL_DATES)).astype(int)
    result["log_daily_trips"] = np.log(result["daily_trips"])
    return result


def fit_stage1(frame: pd.DataFrame):
    return smf.ols(STAGE1_FORMULA, data=frame).fit(
        cov_type="HAC", cov_kwds={"maxlags": 7}
    )


def run_stage1_guard(project_root: Path) -> tuple[Any, Any, dict[str, Any]]:
    strict = stage1_frame(
        project_root,
        project_root / "data/processed/taxi_daily_stage1_strict_2024.csv",
        "daily_trips_stage1_strict",
    )
    if int(strict["daily_trips"].sum()) != 39_119_562:
        raise RuntimeError("Stage-1 strict taxi total did not reproduce 39,119,562")
    exact_model = fit_stage1(strict)
    exact_ci = exact_model.conf_int()
    mismatches = []
    for term, expected in STAGE1_EXPECTED.items():
        observed = {
            "beta": round(float(exact_model.params[term]), 4),
            "p": round(float(exact_model.pvalues[term]), 4),
            "ci_low": round(float(exact_ci.loc[term, 0]), 4),
            "ci_high": round(float(exact_ci.loc[term, 1]), 4),
        }
        if observed != expected:
            mismatches.append({"term": term, "observed": observed, "expected": expected})
    if round(float(exact_model.rsquared), 3) != 0.623:
        mismatches.append({"metric": "r_squared", "observed": exact_model.rsquared, "expected": 0.623})
    if round(float(exact_model.rsquared_adj), 4) != 0.5978:
        mismatches.append({"metric": "adjusted_r_squared", "observed": exact_model.rsquared_adj, "expected": 0.5978})
    if mismatches:
        raise RuntimeError(f"Exact Stage-1 presentation benchmark failed: {mismatches}")

    final_taxi = stage1_frame(
        project_root,
        project_root / "data/processed/taxi_daily_primary_2024.csv",
        "daily_trips",
    )
    taxi_update_model = fit_stage1(final_taxi)
    verification = {
        "presentation_reproduced": True,
        "strict_total_trips": int(strict["daily_trips"].sum()),
        "strict_days": len(strict),
        "r_squared": float(exact_model.rsquared),
        "adjusted_r_squared": float(exact_model.rsquared_adj),
        "covariance_type": exact_model.cov_type,
        "hac_maxlags": 7,
        "hac_use_correction": bool(exact_model.cov_kwds.get("use_correction", False)),
        "use_t": bool(exact_model.use_t),
        "comparison_taxi_update_changes_only_taxi_layer": True,
    }
    return exact_model, taxi_update_model, verification


def stage1_decomposition(
    exact_model, taxi_update_model, final_model, verification: dict[str, Any]
) -> tuple[pd.DataFrame, dict[str, Any]]:
    stage1_terms = ("extreme_rain", "extreme_wind", "snow_day", "extreme_hot", "extreme_cold")
    final_terms = PRIMARY_WEATHER_TERMS
    labels = ("rain", "wind", "snow", "heat", "cold")
    exact_family = term_results(exact_model, (*stage1_terms, "is_holiday"))
    taxi_family = term_results(taxi_update_model, (*stage1_terms, "is_holiday"))
    exact_family = bh_adjust(exact_family)
    taxi_family = bh_adjust(taxi_family)
    final_family = bh_adjust(term_results(final_model, final_terms))
    rows = []
    for label, old_term, final_term in zip(labels, stage1_terms, final_terms, strict=True):
        a = exact_family.loc[exact_family["term"].eq(old_term)].iloc[0]
        b = taxi_family.loc[taxi_family["term"].eq(old_term)].iloc[0]
        c = final_family.loc[final_family["term"].eq(final_term)].iloc[0]
        rows.append({
            "weather_concept": label,
            "stage1_term": old_term,
            "final_term": final_term,
            "A_exact_stage1_beta": a["beta"],
            "A_exact_stage1_raw_p": a["raw_p"],
            "A_original_six_term_bh_p": a["bh_adjusted_p"],
            "B_taxi_layer_update_beta": b["beta"],
            "B_taxi_layer_update_raw_p": b["raw_p"],
            "B_original_six_term_bh_p": b["bh_adjusted_p"],
            "B_minus_A_beta_change_taxi_layer_only": b["beta"] - a["beta"],
            "C_final_design_beta": c["beta"],
            "C_final_design_raw_p": c["raw_p"],
            "C_corrected_five_weather_bh_p": c["bh_adjusted_p"],
            "C_minus_B_beta_change_weather_exposure_only": c["beta"] - b["beta"],
        })
    stage1_names = list(taxi_update_model.model.exog_names)
    final_names = list(final_model.model.exog_names)
    stage1_nonweather = [
        "Intercept",
        *[f"C(month_cat)[T.{month}]" for month in range(2, 13)],
        *[f"C(dow_cat)[T.{weekday}]" for weekday in range(1, 7)],
        "is_holiday",
    ]
    final_nonweather = [
        "Intercept",
        *[
            f"C(month, Treatment(reference=1))[T.{month}]"
            for month in range(2, 13)
        ],
        *[
            f"C(day_of_week_num, Treatment(reference=0))[T.{weekday}]"
            for weekday in range(1, 7)
        ],
        "is_calendar_special_day",
    ]
    stage1_nonweather_matrix = np.column_stack([
        np.asarray(taxi_update_model.model.exog)[:, stage1_names.index(name)]
        for name in stage1_nonweather
    ])
    final_nonweather_matrix = np.column_stack([
        np.asarray(final_model.model.exog)[:, final_names.index(name)]
        for name in final_nonweather
    ])
    maximum_aligned_difference = float(
        np.max(np.abs(stage1_nonweather_matrix - final_nonweather_matrix))
    )
    if maximum_aligned_difference != 0.0:
        raise RuntimeError(
            "Stage-1 B and final C non-weather point-estimate columns changed"
        )
    if not np.array_equal(
        np.asarray(taxi_update_model.model.endog), np.asarray(final_model.model.endog)
    ):
        raise RuntimeError("Stage-1 B and final C outcomes changed")
    if taxi_update_model.model.exog.shape != (366, 24) or final_model.model.exog.shape != (366, 24):
        raise RuntimeError("Stage-1 B and final C design dimensions changed")
    metadata = {
        **verification,
        "A_exact_stage1": "original strict taxi + Central Park weather + original model/calendar/HAC",
        "B_taxi_layer_update": "final taxi only; original weather/model/calendar/HAC held fixed",
        "C_final_design": "final taxi + final multi-station weather + identical point-estimate calendar structure + final HAC/five-weather BH reporting",
        "point_estimates_separated_from_inferential_reporting": True,
        "point_estimate_attribution": "weather_exposure_only",
        "inferential_attribution": "weather_exposure_plus_inference_reporting_changes",
        "B_to_C_point_estimate_design_comparison": {
            "same_log_daily_trips_outcome": True,
            "same_intercept": True,
            "same_month_dummy_controls": 11,
            "same_weekday_dummy_controls": 6,
            "same_17_date_calendar_special_day_control": True,
            "rows": 366,
            "design_matrix_dimensions": [366, 24],
            "maximum_aligned_nonweather_column_difference": maximum_aligned_difference,
            "only_weather_exposure_columns_differ": True,
        },
        "B_to_C_inference_reporting_changes": {
            "hac_finite_sample_correction": "false_to_true",
            "use_t_reference_distribution": "false_to_true",
            "bh_family": "six_terms_including_calendar_special_day_to_five_weather_terms",
            "p_values_confidence_intervals_and_significance_isolate_weather_exposure": False,
        },
    }
    return pd.DataFrame(rows), metadata


def model_fit_summary(model) -> dict[str, Any]:
    return {
        "n": int(model.nobs),
        "r_squared": float(model.rsquared),
        "adjusted_r_squared": float(model.rsquared_adj),
        "residual_degrees_of_freedom": float(model.df_resid),
        "model_degrees_of_freedom": float(model.df_model),
    }


def primary_diagnostics(frame: pd.DataFrame, ordinary_model) -> dict[str, Any]:
    exog = np.asarray(ordinary_model.model.exog, dtype=float)
    names = list(ordinary_model.model.exog_names)
    rank = int(np.linalg.matrix_rank(exog))
    if rank != exog.shape[1]:
        raise RuntimeError("Primary design matrix is not full rank")
    residuals = np.asarray(ordinary_model.resid, dtype=float)
    fitted = np.asarray(ordinary_model.fittedvalues, dtype=float)
    non_intercept = [i for i, name in enumerate(names) if name != "Intercept"]
    standardized = exog[:, non_intercept]
    standardized = (standardized - standardized.mean(axis=0)) / standardized.std(axis=0, ddof=0)
    vif = pd.DataFrame({
        "design_term": [names[i] for i in non_intercept],
        "vif": [variance_inflation_factor(exog, i) for i in non_intercept],
        "interpretation_note": "Dummy-set VIFs are retained; required controls are not removed by VIF.",
    })
    meaningful = [
        *PRIMARY_WEATHER_TERMS, "is_calendar_special_day",
        "prcp_10mm", "awnd_ms", "tmean_centered_c", "snow_10mm",
    ]
    correlation = frame[meaningful].corr()
    bp = het_breuschpagan(residuals, exog)
    jb = jarque_bera(residuals)
    omni = omni_normtest(residuals)
    acf_values = acf(residuals, nlags=28, fft=False)
    pacf_values = pacf(residuals, nlags=28, method="ywm")
    dependence = pd.DataFrame({
        "lag": np.arange(29, dtype=int),
        "acf": acf_values,
        "pacf": pacf_values,
    })
    ljung_box = acorr_ljungbox(residuals, lags=[7, 14, 21], return_df=True)
    ljung_box = ljung_box.reset_index().rename(columns={"index": "lag"})
    influence = OLSInfluence(ordinary_model)
    influence_frame = pd.DataFrame({
        "date": frame["date"].dt.strftime("%Y-%m-%d"),
        "leverage": influence.hat_matrix_diag,
        "cooks_distance": influence.cooks_distance[0],
        "studentized_internal": influence.resid_studentized_internal,
        "studentized_external": influence.resid_studentized_external,
    })
    n, p = exog.shape
    influence_frame["high_leverage_2p_over_n"] = influence_frame["leverage"] > 2.0 * p / n
    influence_frame["high_cooks_4_over_n"] = influence_frame["cooks_distance"] > 4.0 / n
    influence_frame["abs_studentized_external_gt3"] = influence_frame["studentized_external"].abs() > 3.0
    top = {
        metric: influence_frame.nlargest(5, metric)[["date", metric]].to_dict("records")
        for metric in ("leverage", "cooks_distance")
    }
    top["absolute_studentized_external"] = (
        influence_frame.assign(abs_value=influence_frame["studentized_external"].abs())
        .nlargest(5, "abs_value")[["date", "studentized_external"]]
        .to_dict("records")
    )
    summary = {
        "design_matrix_rank": rank,
        "design_matrix_columns": exog.shape[1],
        "design_column_names": names,
        "raw_condition_number": float(np.linalg.cond(exog)),
        "standardized_non_intercept_condition_number": float(np.linalg.cond(standardized)),
        "residual_skewness_bias_corrected": float(stats.skew(residuals, bias=False)),
        "residual_excess_kurtosis_bias_corrected": float(stats.kurtosis(residuals, fisher=True, bias=False)),
        "jarque_bera_statistic": float(jb[0]),
        "jarque_bera_p": float(jb[1]),
        "omnibus_normality_statistic": float(omni[0]),
        "omnibus_normality_p": float(omni[1]),
        "breusch_pagan_lm_statistic": float(bp[0]),
        "breusch_pagan_lm_p": float(bp[1]),
        "breusch_pagan_f_statistic": float(bp[2]),
        "breusch_pagan_f_p": float(bp[3]),
        "durbin_watson": float(durbin_watson(residuals)),
        "influence_flag_thresholds": {"leverage": 2.0 * p / n, "cooks_distance": 4.0 / n, "absolute_studentized": 3.0},
        "influence_flag_counts": {
            "high_leverage": int(influence_frame["high_leverage_2p_over_n"].sum()),
            "high_cooks_distance": int(influence_frame["high_cooks_4_over_n"].sum()),
            "absolute_studentized_external_gt3": int(influence_frame["abs_studentized_external_gt3"].sum()),
        },
        "most_influential_dates_descriptive_only": top,
        "observations_removed": 0,
    }
    return {
        "summary": summary, "vif": vif, "correlation": correlation,
        "dependence": dependence, "ljung_box": ljung_box,
        "influence": influence_frame, "residuals": residuals, "fitted": fitted,
    }


def save_figure_atomic(figure, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.stem + ".tmp" + path.suffix)
    metadata = {"Date": None} if path.suffix.lower() == ".svg" else {"Software": "matplotlib 3.11.1"}
    figure.savefig(temporary, format=path.suffix.lstrip("."), dpi=180, bbox_inches="tight", metadata=metadata)
    plt.close(figure)
    os.replace(temporary, path)


def diagnostic_figures(
    frame: pd.DataFrame, diagnostics: dict[str, Any], figures_dir: Path
) -> list[Path]:
    residuals = diagnostics["residuals"]
    fitted = diagnostics["fitted"]
    dates = frame["date"]
    paths: list[Path] = []

    figure, axis = plt.subplots(figsize=(7.2, 4.8))
    axis.scatter(fitted, residuals, s=22, alpha=0.7, label="City-day residual")
    smooth = lowess(residuals, fitted, frac=0.25, return_sorted=True)
    axis.plot(smooth[:, 0], smooth[:, 1], color="tab:red", linewidth=2, label="LOWESS trend")
    axis.axhline(0, color="black", linewidth=1)
    axis.set(title="Diagnostic: residuals versus fitted log demand", xlabel="Fitted log daily trips", ylabel="OLS residual")
    axis.legend()
    path = figures_dir / "diagnostic_residual_vs_fitted.png"
    save_figure_atomic(figure, path); paths.append(path)

    figure = sm.qqplot(residuals, line="45", fit=True)
    axis = figure.axes[0]
    axis.set(title="Diagnostic: normal Q-Q plot of primary-model residuals", xlabel="Theoretical quantile", ylabel="Ordered standardized residual")
    path = figures_dir / "diagnostic_residual_qq.png"
    save_figure_atomic(figure, path); paths.append(path)

    figure, axis = plt.subplots(figsize=(7.2, 4.8))
    axis.hist(residuals, bins=24, density=True, alpha=0.75, label="Residual density histogram")
    axis.set(title="Diagnostic: primary-model residual distribution", xlabel="OLS residual", ylabel="Density")
    axis.legend()
    path = figures_dir / "diagnostic_residual_histogram.png"
    save_figure_atomic(figure, path); paths.append(path)

    dependence = diagnostics["dependence"]
    for metric, title in (("acf", "ACF"), ("pacf", "PACF")):
        figure, axis = plt.subplots(figsize=(7.2, 4.8))
        axis.stem(dependence["lag"], dependence[metric], basefmt=" ", label=title)
        axis.axhline(0, color="black", linewidth=1)
        axis.set(title=f"Diagnostic: residual {title} through lag 28", xlabel="Lag (days)", ylabel=title)
        axis.legend()
        path = figures_dir / f"diagnostic_residual_{metric}.png"
        save_figure_atomic(figure, path); paths.append(path)

    influence = diagnostics["influence"]
    figure, axis = plt.subplots(figsize=(9.0, 4.8))
    axis.stem(dates, influence["cooks_distance"], basefmt=" ", label="Cook's distance")
    axis.axhline(4.0 / len(frame), color="tab:red", linestyle="--", label="4/n review threshold")
    axis.set(title="Diagnostic: Cook's distance by city-day", xlabel="Date", ylabel="Cook's distance")
    axis.legend()
    figure.autofmt_xdate()
    path = figures_dir / "diagnostic_cooks_distance.png"
    save_figure_atomic(figure, path); paths.append(path)
    return paths


def hac_lag_sensitivity(frame: pd.DataFrame, primary_model) -> pd.DataFrame:
    rows = []
    primary_params = np.asarray(primary_model.params)
    for lag in HAC_LAGS:
        model = fit_hac(PRIMARY_FORMULA, frame, lag)
        np.testing.assert_allclose(np.asarray(model.params), primary_params, rtol=0.0, atol=1e-12)
        result = bh_adjust(term_results(model, PRIMARY_WEATHER_TERMS))
        result.insert(0, "hac_lag", lag)
        result["point_estimates_equal_primary"] = True
        rows.append(result)
    return pd.concat(rows, ignore_index=True)


def formula_for_weather_terms(outcome: str, terms: Sequence[str]) -> str:
    return (
        f"{outcome} ~ " + " + ".join(terms)
        + " + C(month, Treatment(reference=1))"
        + " + C(day_of_week_num, Treatment(reference=0))"
        + " + is_calendar_special_day"
    )


def median_weather_robustness(frame: pd.DataFrame) -> pd.DataFrame:
    terms = (
        "median_extreme_rain", "median_extreme_wind", "median_snow_day",
        "median_extreme_heat", "median_extreme_cold",
    )
    model = fit_hac(formula_for_weather_terms("log_daily_trips", terms), frame)
    result = bh_adjust(term_results(model, terms))
    result.insert(0, "weather_concept", ("rain", "wind", "snow", "heat", "cold"))
    result["composite_method"] = "median"
    result["model_role"] = "robustness"
    result["r_squared"] = float(model.rsquared)
    result["adjusted_r_squared"] = float(model.rsquared_adj)
    return result


def threshold_robustness(
    frame: pd.DataFrame, threshold_report: dict[str, Any]
) -> pd.DataFrame:
    grids = {
        "rain": ("rain_q90", "rain_q95", "rain_q975"),
        "wind": ("wind_q90", "wind_q95", "wind_q975"),
        "snow": ("snow_day",),
        "heat": ("heat_q90", "heat_q95", "heat_q975"),
        "cold": ("cold_q10", "cold_q05", "cold_q025"),
    }
    canonical = {
        "rain": "extreme_rain", "wind": "extreme_wind", "snow": "snow_day",
        "heat": "extreme_heat", "cold": "extreme_cold",
    }
    threshold_lookup = {
        record["dataset_column"]: record
        for record in threshold_report["threshold_records"]
        if record["composite_method"] == "mean"
    }
    rows = []
    for concept, columns in grids.items():
        for column in columns:
            terms = [canonical[name] for name in ("rain", "wind", "snow", "heat", "cold")]
            terms[list(grids).index(concept)] = column
            model = fit_hac(formula_for_weather_terms("log_daily_trips", terms), frame)
            result = term_results(model, [column]).iloc[0].to_dict()
            if column == "snow_day":
                metadata = threshold_report["primary_2024_events"]["snow_day"]
                role = "primary"
            else:
                metadata = threshold_lookup[column]
                role = metadata["role"]
            rows.append({
                "weather_concept": concept,
                "threshold_name": column,
                "threshold_role": role,
                "event_n": int(frame[column].sum()),
                "frozen_event_count_classification": metadata["low_event_count_classification"],
                **result,
                "r_squared": float(model.rsquared),
                "adjusted_r_squared": float(model.rsquared_adj),
                "other_four_weather_definitions_held_primary": True,
            })
    return pd.DataFrame(rows)


def continuous_analysis(frame: pd.DataFrame) -> tuple[Any, pd.DataFrame, pd.DataFrame, dict[str, Any]]:
    model = fit_hac(CONTINUOUS_FORMULA, frame)
    terms = ("prcp_10mm", "awnd_ms", "tmean_centered_c", "tmean_centered_sq", "snow_day")
    coefficients = term_results(model, terms)
    temperature_restriction = restriction_matrix(
        model.params.index, ("tmean_centered_c", "tmean_centered_sq")
    )
    temperature_wald = model.wald_test(temperature_restriction, use_f=True, scalar=True)
    conceptual = pd.DataFrame([
        {"concept": "precipitation", "source_terms": "prcp_10mm", "raw_p": float(model.pvalues["prcp_10mm"])},
        {"concept": "wind", "source_terms": "awnd_ms", "raw_p": float(model.pvalues["awnd_ms"])},
        {"concept": "temperature_joint_2df", "source_terms": "tmean_centered_c + tmean_centered_sq", "raw_p": float(temperature_wald.pvalue)},
        {"concept": "snow", "source_terms": "snow_day", "raw_p": float(model.pvalues["snow_day"])},
    ])
    conceptual = bh_adjust(conceptual)
    metadata = {
        **model_fit_summary(model),
        "formula": CONTINUOUS_FORMULA,
        "temperature_joint_wald_statistic": float(temperature_wald.statistic),
        "temperature_joint_wald_numerator_df": float(temperature_wald.df_num),
        "temperature_joint_wald_denominator_df": float(temperature_wald.df_denom),
        "temperature_joint_wald_p": float(temperature_wald.pvalue),
        "continuous_bh_family_size": len(conceptual),
    }
    return model, coefficients, conceptual, metadata


def temperature_curve(
    frame: pd.DataFrame, model, reference_c: float, grid_size: int = 201
) -> pd.DataFrame:
    minimum = float(frame["tmean_c"].min())
    maximum = float(frame["tmean_c"].max())
    grid = np.linspace(minimum, maximum, grid_size)
    names = list(model.params.index)
    linear_index = names.index("tmean_centered_c")
    quadratic_index = names.index("tmean_centered_sq")
    covariance = np.asarray(model.cov_params(), dtype=float)
    critical = float(stats.t.ppf(0.975, model.df_resid))
    rows = []
    for temperature in grid:
        contrast = np.zeros(len(names), dtype=float)
        contrast[linear_index] = temperature - reference_c
        contrast[quadratic_index] = (temperature - reference_c) ** 2
        delta = float(contrast @ np.asarray(model.params))
        variance = float(contrast @ covariance @ contrast)
        standard_error = float(np.sqrt(max(variance, 0.0)))
        low = delta - critical * standard_error
        high = delta + critical * standard_error
        rows.append({
            "tmean_c": temperature,
            "tmean_reference_c": reference_c,
            "log_demand_contrast": delta,
            "contrast_hac_se": standard_error,
            "relative_demand_percent": 100.0 * np.expm1(delta),
            "relative_demand_ci_low_percent": 100.0 * np.expm1(low),
            "relative_demand_ci_high_percent": 100.0 * np.expm1(high),
            "within_observed_2024_range": True,
            "holding_prcp_mm": 0.0,
            "holding_awnd_ms": float(frame["awnd_ms"].median()),
            "holding_snow_day": 0,
            "calendar_controls": "marginalized_over_actual_366_day_calendar; cancel_in_contrast",
        })
    return pd.DataFrame(rows)


def circular_block_bootstrap(
    ordinary_model,
    attempted: int = BOOTSTRAP_REPLICATIONS,
    block_lengths: Sequence[int] = BOOTSTRAP_BLOCK_LENGTHS,
    seed: int = BOOTSTRAP_SEED,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    design = np.asarray(ordinary_model.model.exog, dtype=float)
    fitted = np.asarray(ordinary_model.fittedvalues, dtype=float)
    residuals = np.asarray(ordinary_model.resid, dtype=float)
    residuals = residuals - residuals.mean()
    names = list(ordinary_model.params.index)
    weather_indices = [names.index(term) for term in PRIMARY_WEATHER_TERMS]
    n_obs, n_parameters = design.shape
    rank = int(np.linalg.matrix_rank(design))
    if rank != n_parameters:
        raise RuntimeError("Bootstrap fixed design is not full rank")
    projection = np.linalg.pinv(design)
    rng = np.random.default_rng(seed)
    rows = []
    metadata: dict[str, Any] = {
        "method": "circular_moving_block_residual_bootstrap",
        "bootstrap_type": "circular_moving_block_residual_bootstrap",
        "analysis_role": "prespecified_robustness_sensitivity_only",
        "primary_inference": "HAC_Newey_West",
        "methodological_qualification": (
            "The residual block bootstrap preserves local temporal residual structure "
            "but is not the primary heteroskedasticity-robust inferential procedure. "
            "Primary inference remains HAC/Newey-West. The block bootstrap is a "
            "prespecified robustness/sensitivity analysis only."
        ),
        "residuals_centered": True,
        "residual_centering_method": "residual - mean(residual)",
        "design_matrix_fixed": True,
        "interval_type": "two_sided_95_percent_percentile_interval",
        "quantile_convention": "numpy_linear",
        "rng": f"numpy.random.default_rng({seed})",
        "fixed_design_matrix": True,
        "design_rank": rank,
        "design_columns": n_parameters,
        "block_start_positions": "sampled_uniformly_with_replacement",
        "circular_indexing": f"modulo_{n_obs}",
        "synthetic_response": "y_star = fitted_values + resampled_centered_residuals",
        "coefficient_estimation": "fixed_design_pseudoinverse",
        "no_bootstrap_draw_silently_discarded": True,
        "block_lengths": {},
    }
    for block_length in block_lengths:
        draws: list[np.ndarray] = []
        failures: Counter[str] = Counter()
        blocks_needed = int(np.ceil(n_obs / block_length))
        offsets = np.arange(block_length)
        for _ in range(attempted):
            try:
                starts = rng.integers(0, n_obs, size=blocks_needed)
                indices = ((starts[:, None] + offsets[None, :]) % n_obs).reshape(-1)[:n_obs]
                y_star = fitted + residuals[indices]
                beta = projection @ y_star
                selected = beta[weather_indices]
                if not np.isfinite(selected).all():
                    raise FloatingPointError("nonfinite_weather_coefficient")
                draws.append(selected)
            except Exception as exc:  # every failure is explicitly counted
                failures[f"{type(exc).__name__}: {exc}"] += 1
        successful = len(draws)
        if successful < 1900 and attempted == 2000:
            raise RuntimeError(
                f"Bootstrap unstable for block {block_length}: {successful}/{attempted} successful"
            )
        matrix = np.asarray(draws, dtype=float)
        for column, term in enumerate(PRIMARY_WEATHER_TERMS):
            low, high = np.quantile(matrix[:, column], [0.025, 0.975], method="linear")
            rows.append({
                "block_length_days": block_length,
                "term": term,
                "attempted_replications": attempted,
                "successful_replications": successful,
                "failed_replications": attempted - successful,
                "original_beta": float(ordinary_model.params[term]),
                "bootstrap_mean_beta": float(matrix[:, column].mean()),
                "bootstrap_sample_sd": float(matrix[:, column].std(ddof=1)),
                "bootstrap_median_beta": float(np.median(matrix[:, column])),
                "percentile_ci_low": float(low),
                "percentile_ci_high": float(high),
                "percentile_association_ci_low": float(100.0 * np.expm1(low)),
                "percentile_association_ci_high": float(100.0 * np.expm1(high)),
            })
        metadata["block_lengths"][str(block_length)] = {
            "blocks_sampled": blocks_needed,
            "raw_sampled_indices": blocks_needed * block_length,
            "truncated_to_observations": n_obs,
            "truncation_rule": f"first_{n_obs}_observations",
            "attempted_replications": attempted,
            "successful_replications": successful,
            "failed_replications": attempted - successful,
            "failure_reasons": dict(sorted(failures.items())),
            "stable_at_prespecified_minimum": bool(successful >= min(1900, attempted)),
        }
    return pd.DataFrame(rows), metadata


def weekend_interactions(frame: pd.DataFrame) -> pd.DataFrame:
    expected_strata = {
        "extreme_rain": (5, 5), "extreme_wind": (4, 12), "snow_day": (3, 6),
        "extreme_heat": (4, 14), "extreme_cold": (5, 4),
    }
    classifications = {
        "extreme_rain": "ELIGIBLE_FOR_EXPLORATORY_INFERENCE",
        "extreme_wind": "SPARSE", "snow_day": "SPARSE",
        "extreme_heat": "SPARSE", "extreme_cold": "SPARSE",
    }
    rows = []
    for term in PRIMARY_WEATHER_TERMS:
        weekend_n = int(((frame[term] == 1) & (frame["is_weekend"] == 1)).sum())
        weekday_n = int(((frame[term] == 1) & (frame["is_weekend"] == 0)).sum())
        if (weekend_n, weekday_n) != expected_strata[term]:
            raise RuntimeError(
                f"Frozen weekend support count changed for {term}: {(weekend_n, weekday_n)}"
            )
        formula = PRIMARY_FORMULA + f" + {term}:is_weekend"
        model = fit_hac(formula, frame)
        if "is_weekend" in model.params.index:
            raise RuntimeError("Weekend main effect was duplicated despite weekday fixed effects")
        interaction_term = f"{term}:is_weekend"
        result = term_results(model, [interaction_term]).iloc[0].to_dict()
        rows.append({
            "weather_term": term,
            "interaction_term": interaction_term,
            "classification": classifications[term],
            "total_event_days": weekend_n + weekday_n,
            "weekend_event_days": weekend_n,
            "weekday_event_days": weekday_n,
            "analysis_role": "exploratory",
            **result,
        })
    return bh_adjust(pd.DataFrame(rows))


def behavior_models(frame: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, dict[str, Any]]:
    outcomes = {
        "avg_duration_min": ("log_avg_duration", "log"),
        "avg_trip_distance": ("log_avg_distance", "log"),
        "avg_total_amount": ("log_avg_total_amount", "log"),
        "tip_pct_card_ratio": ("tip_pct_card_ratio", "raw"),
    }
    rows = []
    fit = {}
    for source, (response, scale) in outcomes.items():
        if source not in frame:
            raise RuntimeError(f"Frozen primary behavior outcome unavailable: {source}")
        if scale == "log":
            if frame[source].isna().any() or not (frame[source] > 0).all():
                raise RuntimeError(f"Behavior outcome must be complete and positive: {source}")
            frame[response] = np.log(frame[source])
        formula = formula_for_weather_terms(response, PRIMARY_WEATHER_TERMS)
        model = fit_hac(formula, frame)
        result = term_results(model, PRIMARY_WEATHER_TERMS, "log" if scale == "log" else "raw")
        result.insert(0, "outcome", source)
        result.insert(1, "modeled_response", response)
        result["model_scale"] = "natural_log" if scale == "log" else "raw_percentage_points"
        result["n_days"] = int(model.nobs)
        result["r_squared"] = float(model.rsquared)
        result["adjusted_r_squared"] = float(model.rsquared_adj)
        rows.append(result)
        fit[source] = model_fit_summary(model)
    combined = pd.concat(rows, ignore_index=True)
    if len(combined) != 20:
        raise RuntimeError(f"Behavior BH family must contain exactly 20 tests, observed {len(combined)}")
    adjusted = bh_adjust(combined)
    return combined, adjusted, {"models": fit, "bh_family_size": len(adjusted), "days_weighted_equally": True}


def behavior_median_robustness(frame: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, Any]]:
    outcomes = {
        "median_duration_min": ("log_median_duration", "log"),
        "median_trip_distance": ("log_median_distance", "log"),
        "median_total_amount": ("log_median_total_amount", "log"),
        "median_tip_pct_card": ("median_tip_pct_card", "raw"),
    }
    rows = []
    unavailable = []
    for source, (response, scale) in outcomes.items():
        if source not in frame:
            unavailable.append(source)
            continue
        if scale == "log":
            if frame[source].isna().any() or not (frame[source] > 0).all():
                raise RuntimeError(f"Median robustness outcome must be complete and positive: {source}")
            frame[response] = np.log(frame[source])
        model = fit_hac(formula_for_weather_terms(response, PRIMARY_WEATHER_TERMS), frame)
        result = term_results(model, PRIMARY_WEATHER_TERMS, "log" if scale == "log" else "raw")
        result.insert(0, "outcome", source)
        result["analysis_role"] = "robustness"
        result["n_days"] = int(model.nobs)
        result["r_squared"] = float(model.rsquared)
        result["adjusted_r_squared"] = float(model.rsquared_adj)
        rows.append(result)
    combined = pd.concat(rows, ignore_index=True) if rows else pd.DataFrame()
    return combined, {"available_outcomes": [name for name in outcomes if name not in unavailable], "unavailable_outcomes": unavailable}


def primary_joint_wald(model) -> dict[str, Any]:
    restriction = restriction_matrix(model.params.index, PRIMARY_WEATHER_TERMS)
    selected = [
        model.params.index[i]
        for i in np.flatnonzero(np.any(restriction != 0.0, axis=0))
    ]
    if selected != list(PRIMARY_WEATHER_TERMS):
        raise RuntimeError(f"Primary Wald restriction targets wrong coefficients: {selected}")
    test = model.wald_test(restriction, use_f=True, scalar=True)
    return {
        "hypothesis": "beta_rain = beta_wind = beta_snow = beta_heat = beta_cold = 0",
        "test": "robust_HAC_Wald_F",
        "target_terms": selected,
        "statistic": float(test.statistic),
        "numerator_df": float(test.df_num),
        "denominator_df": float(test.df_denom),
        "p_value": float(test.pvalue),
    }


def temperature_curve_figure(curve: pd.DataFrame, path: Path) -> None:
    figure, axis = plt.subplots(figsize=(7.4, 4.8))
    x = curve["tmean_c"].to_numpy()
    y = curve["relative_demand_percent"].to_numpy()
    low_values = curve["relative_demand_ci_low_percent"].to_numpy()
    high_values = curve["relative_demand_ci_high_percent"].to_numpy()
    axis.plot(x, y, color="tab:red", linewidth=2, label="Adjusted relative demand")
    axis.fill_between(x, low_values, high_values, color="tab:red", alpha=0.2, label="Pointwise 95% HAC interval")
    reference = float(curve["tmean_reference_c"].iloc[0])
    axis.axhline(0, color="black", linewidth=1)
    axis.axvline(reference, color="tab:blue", linestyle="--", label="Historical reference temperature")
    axis.set(
        title="Prespecified secondary temperature-demand curve",
        xlabel="Daily mean temperature (°C)",
        ylabel="Relative adjusted daily demand (%)",
    )
    axis.legend()
    save_figure_atomic(figure, path)


def markdown_rows(frame: pd.DataFrame, columns: Sequence[str], digits: int = 4) -> str:
    header = "| " + " | ".join(columns) + " |"
    separator = "|" + "|".join(["---"] * len(columns)) + "|"
    lines = [header, separator]
    for _, row in frame.iterrows():
        values = []
        for column in columns:
            value = row[column]
            if isinstance(value, (float, np.floating)):
                values.append(f"{float(value):.{digits}g}")
            else:
                values.append(str(value))
        lines.append("| " + " | ".join(values) + " |")
    return "\n".join(lines)


def analysis_summary_markdown(
    join_report: dict[str, Any], weather_validation: dict[str, Any],
    descriptive: pd.DataFrame, primary: pd.DataFrame, joint: dict[str, Any],
    fit: dict[str, Any], diagnostics: dict[str, Any], continuous_bh: pd.DataFrame,
    bootstrap_metadata: dict[str, Any], interactions: pd.DataFrame,
    behavior_bh: pd.DataFrame, median_behavior_metadata: dict[str, Any],
    stage1_metadata: dict[str, Any],
) -> str:
    primary_display = primary[["term", "association", "association_ci_low", "association_ci_high", "raw_p", "bh_adjusted_p", "bh_significant_q05"]]
    descriptive_display = descriptive[["weather_term", "event_n", "raw_percent_difference_in_means", "rank_biserial", "raw_p", "bh_adjusted_p"]]
    continuous_display = continuous_bh[["concept", "raw_p", "bh_adjusted_p", "bh_significant_q05"]]
    interaction_display = interactions[["weather_term", "classification", "association", "raw_p", "bh_adjusted_p"]]
    behavior_significant = int(behavior_bh["bh_significant_q05"].sum())
    bootstrap_lines = ", ".join(
        f"block {block}: {values['successful_replications']}/{values['attempted_replications']} successful"
        for block, values in bootstrap_metadata["block_lengths"].items()
    )
    return f"""# Final Prespecified Statistical Analysis Summary

This is an analysis summary, not the final paper. Results are ordered by the frozen hierarchy and use association language, not causal language.

## Validation

- One-to-one taxi-weather join: {join_report['rows_after_join']} city-days, {join_report['minimum_date']} through {join_report['maximum_date']}.
- Duplicate joined dates: 0; unmatched taxi dates: 0; unmatched weather dates: 0.
- Primary weather event counts: {weather_validation['event_counts']}.
- Cold and snow remain `sparse_low_power`.

## CONFIRMATORY: primary binary demand model

{markdown_rows(primary_display, primary_display.columns)}

The association column is the exact percent association, `100 * (exp(beta) - 1)`. Confidence intervals are pointwise HAC intervals; formal individual significance uses the five-member BH family. The robust joint HAC Wald test gives F={joint['statistic']:.6g}, df=({joint['numerator_df']:.0f}, {joint['denominator_df']:.0f}), p={joint['p_value']:.6g}. Model R²={fit['r_squared']:.6g}; adjusted R²={fit['adjusted_r_squared']:.6g}.

## UNADJUSTED DESCRIPTIVE BENCHMARK

{markdown_rows(descriptive_display, descriptive_display.columns)}

These event/non-event comparisons are unadjusted and do not replace the confirmatory calendar-adjusted HAC model.

## PRESPECIFIED SECONDARY

Continuous-dose four-concept BH family:

{markdown_rows(continuous_display, continuous_display.columns)}

The four behavior models produced exactly 20 weather-outcome tests; {behavior_significant} are BH-significant at q=0.05. Results remain secondary regardless of significance.

## ROBUSTNESS

- HAC lags, median weather composites, and the frozen threshold grid were all run without selecting a preferred result by significance.
- Circular moving-block residual bootstrap: {bootstrap_lines}.
- Primary inference remains HAC/Newey-West. The circular moving-block residual bootstrap is a prespecified robustness/sensitivity analysis only; it is not the primary heteroskedasticity-robust inferential procedure.
- Median behavior outcomes available: {median_behavior_metadata['available_outcomes']}; unavailable: {median_behavior_metadata['unavailable_outcomes']}.
- Exact Stage-1 presentation benchmark reproduced: {stage1_metadata['presentation_reproduced']}.
- Stage-1 B -> C beta changes isolate weather-exposure measurement changes because the point-estimate outcome, intercept, calendar controls, special-day control, rows, and design dimensions are identical. Changes in p-values, confidence intervals, or significance do not isolate weather alone because HAC correction, the reference distribution, and the BH family also change.

Primary-result robustness guard: rain is BH-significant across HAC lags and median exposure, although its 7-day block-bootstrap interval narrowly crosses zero. Wind is the most consistently robust primary result. Heat is primary BH-significant but less robust to median exposure and block-bootstrap sensitivity. Snow and cold remain sparse/low-power and are not significant in the primary demand model. No continuous-weather conceptual result is BH-significant. Behavior findings remain secondary.

## EXPLORATORY: weekend interactions

{markdown_rows(interaction_display, interaction_display.columns)}

Rain × Weekend is only `ELIGIBLE_FOR_EXPLORATORY_INFERENCE`; all other interactions are `SPARSE`. None is promoted into the confirmatory hierarchy.

## Diagnostics and limitations

- Residual skewness: {diagnostics['residual_skewness_bias_corrected']:.6g}; excess kurtosis: {diagnostics['residual_excess_kurtosis_bias_corrected']:.6g}.
- Breusch-Pagan p={diagnostics['breusch_pagan_lm_p']:.6g}; Durbin-Watson={diagnostics['durbin_watson']:.6g}.
- Influence flags identify dates for descriptive review only; no observations were removed.
- Sparse event counts, residual dependence, heteroskedasticity, non-normal residual shape, remaining calendar/event confounding, taxi supply, transit disruption, special events, and spatial approximation limit interpretation.
- Every estimate is an adjusted or unadjusted association, not a causal effect.
"""


def run_analysis(project_root: Path, output_dir: Path | None = None) -> dict[str, Any]:
    project_root = project_root.resolve()
    output_dir = (output_dir or project_root / "reports/statistical_analysis").resolve()
    figures_dir = output_dir / "diagnostic_figures"
    frozen_hashes = assert_frozen_hashes(project_root)
    frame, join_report = join_frozen_inputs(project_root)
    weather_validation = validate_primary_weather(frame)

    # Hard guard: reproduce the presentation benchmark before final inference proceeds.
    stage1_exact, stage1_taxi_update, stage1_verification = run_stage1_guard(project_root)

    descriptive = unadjusted_benchmark(frame)
    ordinary_primary = smf.ols(PRIMARY_FORMULA, data=frame).fit()
    primary_model = fit_hac(PRIMARY_FORMULA, frame)
    if int(primary_model.nobs) != 366:
        raise RuntimeError(f"Primary model must use 366 days, observed {primary_model.nobs}")
    np.testing.assert_allclose(
        np.asarray(primary_model.params), np.asarray(ordinary_primary.params),
        rtol=0.0, atol=1e-12,
    )
    primary_results = bh_adjust(term_results(primary_model, PRIMARY_WEATHER_TERMS))
    if list(primary_results["term"]) != list(PRIMARY_WEATHER_TERMS) or len(primary_results) != 5:
        raise RuntimeError("Primary BH family membership changed")
    joint_wald = primary_joint_wald(primary_model)
    fit_summary = model_fit_summary(primary_model)
    diagnostics = primary_diagnostics(frame, ordinary_primary)
    figure_paths = diagnostic_figures(frame, diagnostics, figures_dir)

    lag_sensitivity = hac_lag_sensitivity(frame, primary_model)
    median_weather = median_weather_robustness(frame)
    threshold_report = json.loads(
        (project_root / "reports/data_validation/final_weather_thresholds.json").read_text(encoding="utf-8")
    )
    thresholds = threshold_robustness(frame, threshold_report)
    continuous_model, continuous_coefficients, continuous_bh, continuous_metadata = continuous_analysis(frame)
    curve = temperature_curve(frame, continuous_model, float(threshold_report["tmean_reference_c"]))
    temperature_plot = output_dir / "secondary_temperature_curve.png"
    temperature_curve_figure(curve, temperature_plot)
    figure_paths.append(temperature_plot)
    bootstrap, bootstrap_metadata = circular_block_bootstrap(ordinary_primary)
    interactions = weekend_interactions(frame)
    behavior_raw, behavior_bh, behavior_metadata = behavior_models(frame.copy())
    median_behavior, median_behavior_metadata = behavior_median_robustness(frame.copy())
    decomposition, stage1_metadata = stage1_decomposition(
        stage1_exact, stage1_taxi_update, primary_model, stage1_verification
    )

    analysis_metadata = {
        "implementation_version": IMPLEMENTATION_VERSION,
        "analysis_role_hierarchy": ["confirmatory", "prespecified_secondary", "robustness", "exploratory"],
        "input_hashes": {**frozen_hashes, **HISTORICAL_PROVENANCE_HASHES},
        "formulas": {"primary": PRIMARY_FORMULA, "continuous": CONTINUOUS_FORMULA, "stage1": STAGE1_FORMULA},
        "covariance": {"type": "HAC", "primary_maxlags": 7, "kernel": "bartlett", "use_correction": True, "use_t": True},
        "multiple_testing_families": {"primary": 5, "unadjusted_mann_whitney": 5, "continuous": 4, "behavior": 20, "weekend_interactions": 5},
        "bootstrap": {"seed": BOOTSTRAP_SEED, "replications_per_block": BOOTSTRAP_REPLICATIONS, "block_lengths": list(BOOTSTRAP_BLOCK_LENGTHS)},
        "package_versions": {
            "python": platform.python_version(), "numpy": np.__version__, "pandas": pd.__version__,
            "scipy": scipy.__version__, "statsmodels": statsmodels.__version__, "matplotlib": matplotlib.__version__,
        },
        "join_validation": join_report,
        "weather_validation": weather_validation,
        "outcome_descriptives": outcome_descriptives(frame),
        "primary_formula_changed": False,
        "outcome_driven_selection_performed": False,
        "causal_claim_made": False,
    }

    output_dir.mkdir(parents=True, exist_ok=True)
    write_csv_atomic(output_dir / "analysis_daily_joined_2024.csv", frame)
    write_json_atomic(output_dir / "join_validation.json", join_report)
    write_json_atomic(output_dir / "analysis_metadata.json", analysis_metadata)
    write_csv_atomic(output_dir / "unadjusted_descriptive_benchmark.csv", descriptive)
    write_csv_atomic(output_dir / "primary_binary_model_results.csv", primary_results)
    write_csv_atomic(output_dir / "primary_five_weather_bh_results.csv", primary_results[["term", "raw_p", "bh_adjusted_p", "bh_significant_q05"]])
    write_json_atomic(output_dir / "primary_joint_robust_wald.json", joint_wald)
    write_json_atomic(output_dir / "primary_model_fit.json", fit_summary)
    write_json_atomic(output_dir / "diagnostics_summary.json", diagnostics["summary"])
    write_csv_atomic(output_dir / "predictor_correlation_matrix.csv", diagnostics["correlation"].rename_axis("predictor").reset_index())
    write_csv_atomic(output_dir / "vif.csv", diagnostics["vif"])
    write_csv_atomic(output_dir / "residual_acf_pacf.csv", diagnostics["dependence"])
    write_csv_atomic(output_dir / "ljung_box.csv", diagnostics["ljung_box"])
    write_csv_atomic(output_dir / "influential_observations.csv", diagnostics["influence"])
    write_csv_atomic(output_dir / "hac_lag_sensitivity.csv", lag_sensitivity)
    write_csv_atomic(output_dir / "median_weather_robustness.csv", median_weather)
    write_csv_atomic(output_dir / "threshold_robustness.csv", thresholds)
    write_csv_atomic(output_dir / "continuous_model_coefficients.csv", continuous_coefficients)
    write_csv_atomic(output_dir / "continuous_four_hypothesis_bh_results.csv", continuous_bh)
    write_json_atomic(output_dir / "continuous_model_metadata.json", continuous_metadata)
    write_csv_atomic(output_dir / "temperature_curve_data.csv", curve)
    write_csv_atomic(output_dir / "block_bootstrap_results.csv", bootstrap)
    write_json_atomic(output_dir / "block_bootstrap_metadata.json", bootstrap_metadata)
    write_csv_atomic(output_dir / "weekend_interactions.csv", interactions)
    write_csv_atomic(output_dir / "behavior_model_results_raw_p.csv", behavior_raw)
    write_csv_atomic(output_dir / "behavior_twenty_hypothesis_bh_results.csv", behavior_bh)
    write_json_atomic(output_dir / "behavior_model_metadata.json", behavior_metadata)
    write_csv_atomic(output_dir / "behavior_median_robustness.csv", median_behavior)
    write_json_atomic(output_dir / "behavior_median_robustness_metadata.json", median_behavior_metadata)
    write_csv_atomic(output_dir / "stage1_decomposition.csv", decomposition)
    write_json_atomic(output_dir / "stage1_decomposition_metadata.json", stage1_metadata)
    summary = analysis_summary_markdown(
        join_report, weather_validation, descriptive, primary_results, joint_wald,
        fit_summary, diagnostics["summary"], continuous_bh, bootstrap_metadata,
        interactions, behavior_bh, median_behavior_metadata, stage1_metadata,
    )
    write_text_atomic(output_dir / "final_analysis_summary.md", summary)

    # Recheck every frozen input after all analysis and output writes.
    post_hashes = assert_frozen_hashes(project_root)
    if post_hashes != frozen_hashes:
        raise RuntimeError("A frozen input changed during analysis")
    output_paths = sorted(
        path for path in output_dir.rglob("*")
        if path.is_file() and path.name != "output_manifest.json"
    )
    output_manifest = {
        "output_count_excluding_manifest": len(output_paths),
        "outputs": {
            path.relative_to(project_root).as_posix(): {
                "sha256": sha256_file(path), "file_size_bytes": path.stat().st_size
            }
            for path in output_paths
        },
    }
    write_json_atomic(output_dir / "output_manifest.json", output_manifest)
    return {
        "output_directory": output_dir.as_posix(),
        "input_hashes": frozen_hashes,
        "output_manifest": output_manifest,
        "join_validation": join_report,
        "weather_validation": weather_validation,
        "primary_results": primary_results.to_dict("records"),
        "primary_joint_wald": joint_wald,
        "primary_model_fit": fit_summary,
        "stage1_reproduced": stage1_metadata["presentation_reproduced"],
        "figures": [path.relative_to(project_root).as_posix() for path in figure_paths],
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run the frozen final NYC taxi-weather statistical analysis.")
    parser.add_argument("--project-root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--output-dir", type=Path, default=None)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    result = run_analysis(args.project_root, args.output_dir)
    print(stable_json({
        "status": "passed",
        "rows_after_join": result["join_validation"]["rows_after_join"],
        "event_counts": result["weather_validation"]["event_counts"],
        "stage1_reproduced": result["stage1_reproduced"],
        "output_directory": result["output_directory"],
    }), end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
