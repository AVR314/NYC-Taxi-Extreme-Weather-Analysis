"""Build deterministic final-paper figure candidates from frozen outputs only.

This script is deliberately a reporting layer. It verifies every frozen source
hash before reading data, does not fit models, and does not calculate new
inferential statistics. It writes the five approved PNG/SVG figure pairs and a
deterministic source manifest.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import tempfile
from pathlib import Path

os.environ.setdefault(
    "MPLCONFIGDIR", str(Path(tempfile.gettempdir()) / "nyc_taxi_final_figures_mpl")
)

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.lines import Line2D


ROOT = Path(__file__).resolve().parents[1]
FIGURE_DIR = ROOT / "reports" / "final_paper" / "figure_candidates"
TABLE_DIR = ROOT / "reports" / "final_paper" / "table_candidates"
RESULTS_DIR = ROOT / "reports" / "statistical_analysis"
VALIDATION_DIR = ROOT / "reports" / "data_validation"

FROZEN_RESULTS_COMMIT = "d69bd8d81d79ce0001f03b01fc1829aae14888f0"
CANONICAL_OUTPUT_MANIFEST_SHA256 = (
    "6834474ce9e17294f91198a7d55061d98cf16df01218b4d77b15a94fd286cd6a"
)

SOURCE_HASHES = {
    "reports/statistical_analysis/output_manifest.json": CANONICAL_OUTPUT_MANIFEST_SHA256,
    "reports/statistical_analysis/analysis_daily_joined_2024.csv": "0a135fcef938d398e36996b08f12038612c198c6aa05b730d43e10cc34a25626",
    "reports/statistical_analysis/primary_binary_model_results.csv": "23662c36542a2b00feb5e1e487a60ad6e9510e13232c6fdf56672d251671dade",
    "reports/statistical_analysis/unadjusted_descriptive_benchmark.csv": "06a38f591ac0dedead8493a555a2fbc7c3a21b74122cccb1aa51288c3eadbfe7",
    "reports/statistical_analysis/stage1_decomposition.csv": "c5257537a9e325506bf486a7e40d4cdc6ef290c135973a14acd743e54a45d7a2",
    "reports/statistical_analysis/stage1_decomposition_metadata.json": "e1749cd3c164921cf5d939663e280db92133248ae3671145511a2b5f71e78c19",
    "reports/statistical_analysis/median_weather_robustness.csv": "964c91a3dbee86e040e23ed25114112ba0b82004ee8fabb9bfd804d942a41a07",
    "reports/statistical_analysis/block_bootstrap_results.csv": "86295bfc34e546097e11b3b6f9996442f957bee84b29c848076fd15bcc91a22f",
    "reports/statistical_analysis/block_bootstrap_metadata.json": "5a1218414b6794cdf9be129e238b84fdf08e8ebcc2c58c3dc79846e6572c2035",
    "reports/statistical_analysis/hac_lag_sensitivity.csv": "8da44e95286e0e11e6abb97903a3fd3638372d09a11686276231460ca5d24ef0",
    "reports/statistical_analysis/threshold_robustness.csv": "8dff0222bc8e57db9db8ed735e3167539bb5b90d885f2d9ff303bf9d27a7d9ba",
    "reports/statistical_analysis/behavior_twenty_hypothesis_bh_results.csv": "8f4d65c3eaa2336f8c95304ec1a9a55882955b660b67914d48218fbc3edac64f",
    "reports/statistical_analysis/behavior_model_metadata.json": "27b147f1edd68aee9efc8d8070575bea23f5fe493a74decba6d83d004f4b9c2e",
    "reports/data_validation/final_weather_thresholds.json": "b3e5bc56967d3476df49ca6fa6bfeae0f1d60d66602159b7cebd97596e5a0e95",
    "reports/data_validation/final_cleaning_attrition.json": "7f341fc0e554b81a817620f9291f359bef51a4b0d5537d10c82299b1e5972e6d",
    "docs/final_weather_design_specification.md": "ea80d6f0ba9766851de78fd10ff15bfc4df9b51c1c5590c46289d3e56e6d47ad",
}

WEATHER_ORDER = [
    "extreme_rain",
    "extreme_wind",
    "snow_day",
    "extreme_heat",
    "extreme_cold",
]
WEATHER_LABELS = {
    "extreme_rain": "Rain",
    "extreme_wind": "Wind",
    "snow_day": "Snow",
    "extreme_heat": "Heat",
    "extreme_cold": "Cold",
}
CONCEPT_LABELS = {"rain": "Rain", "wind": "Wind", "snow": "Snow", "heat": "Heat", "cold": "Cold"}
EVENT_COUNTS = {"extreme_rain": 10, "extreme_wind": 16, "snow_day": 9, "extreme_heat": 18, "extreme_cold": 9}

BLUE = "#28618f"
ORANGE = "#d26b27"
GREEN = "#2f7d4f"
PURPLE = "#7b4ea3"
GREY = "#6f7782"
BLACK = "#20242a"
LIGHT_GRID = "#d9dde2"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def relative(path: Path) -> str:
    return path.relative_to(ROOT).as_posix()


def verify_sources() -> None:
    failures = []
    for relpath, expected in SOURCE_HASHES.items():
        path = ROOT / relpath
        if not path.is_file():
            failures.append(f"missing: {relpath}")
            continue
        observed = sha256(path)
        if observed != expected:
            failures.append(f"hash mismatch: {relpath}: {observed} != {expected}")
    if failures:
        raise RuntimeError("Frozen source verification failed:\n" + "\n".join(failures))


def configure_matplotlib() -> None:
    matplotlib.rcParams.update(
        {
            "font.family": "DejaVu Sans",
            "font.size": 9.5,
            "axes.titlesize": 11,
            "axes.labelsize": 10,
            "xtick.labelsize": 9,
            "ytick.labelsize": 9,
            "legend.fontsize": 8.5,
            "figure.titlesize": 13,
            "axes.spines.top": False,
            "axes.spines.right": False,
            "axes.axisbelow": True,
            "grid.color": LIGHT_GRID,
            "grid.linewidth": 0.7,
            "grid.alpha": 0.85,
            "savefig.facecolor": "white",
            "figure.facecolor": "white",
            "svg.fonttype": "none",
            "svg.hashsalt": "nyc-yellow-taxi-final-paper-figures-v1",
        }
    )


def ordered_rows(frame: pd.DataFrame, key: str = "term") -> pd.DataFrame:
    indexed = frame.set_index(key)
    missing = [term for term in WEATHER_ORDER if term not in indexed.index]
    if missing:
        raise RuntimeError(f"Missing frozen weather rows in {key}: {missing}")
    return indexed.loc[WEATHER_ORDER].reset_index()


def save_pair(fig: plt.Figure, stem: str) -> list[Path]:
    FIGURE_DIR.mkdir(parents=True, exist_ok=True)
    png = FIGURE_DIR / f"{stem}.png"
    svg = FIGURE_DIR / f"{stem}.svg"
    fig.savefig(png, dpi=300, facecolor="white")
    fig.savefig(svg, facecolor="white", metadata={"Date": None, "Creator": "Matplotlib"})
    plt.close(fig)
    return [png, svg]


def draw_zero_line(ax: plt.Axes) -> None:
    ax.axvline(0, color=GREY, linewidth=1.0, linestyle="--", zorder=1)


def plot_candidate_a(primary: pd.DataFrame) -> list[Path]:
    data = ordered_rows(primary)
    y = np.arange(len(data))
    fig = plt.figure(figsize=(8.2, 4.35))
    grid = fig.add_gridspec(1, 2, width_ratios=[2.4, 1.25], wspace=0.05)
    ax = fig.add_subplot(grid[0, 0])
    ann = fig.add_subplot(grid[0, 1], sharey=ax)

    draw_zero_line(ax)
    for index, row in data.iterrows():
        significant = bool(row["bh_significant_q05"])
        value = float(row["association"])
        low = float(row["association_ci_low"])
        high = float(row["association_ci_high"])
        ax.errorbar(
            value,
            index,
            xerr=[[value - low], [high - value]],
            fmt="o",
            markersize=7.2,
            markerfacecolor=BLUE if significant else "white",
            markeredgecolor=BLUE,
            markeredgewidth=1.7,
            ecolor=BLUE,
            elinewidth=1.9,
            capsize=3.5,
            zorder=3,
        )

    ax.set_yticks(y, [f"{WEATHER_LABELS[t]}  (n={EVENT_COUNTS[t]})" for t in WEATHER_ORDER])
    ax.set_ylim(len(data) - 0.45, -0.75)
    ax.set_xlim(-20, 17)
    ax.set_xlabel("Association with daily trips (%)")
    ax.grid(axis="x")
    ax.set_title("Adjusted estimates", loc="left", fontweight="bold")

    ann.set_xlim(0, 1)
    ann.set_ylim(ax.get_ylim())
    ann.axis("off")
    ann.text(0.10, -0.52, "BH-adjusted\np", fontweight="bold", va="center", ha="center", linespacing=0.9)
    ann.text(0.65, -0.52, "Estimate\n[95% HAC CI]", fontweight="bold", va="center", ha="center", linespacing=0.9)
    for index, row in data.iterrows():
        ann.text(0.02, index, f"{float(row['bh_adjusted_p']):.3f}", va="center")
        ann.text(
            0.27,
            index,
            f"{float(row['association']):+.2f}%  [{float(row['association_ci_low']):+.2f}, {float(row['association_ci_high']):+.2f}]",
            va="center",
        )

    handles = [
        Line2D([0], [0], marker="o", linestyle="none", markerfacecolor=BLUE, markeredgecolor=BLUE, label="BH significant"),
        Line2D([0], [0], marker="o", linestyle="none", markerfacecolor="white", markeredgecolor=BLUE, label="Not BH significant"),
    ]
    fig.legend(handles=handles, loc="upper right", bbox_to_anchor=(0.985, 0.91), frameon=False, ncol=2)
    fig.suptitle("Primary adjusted weather associations with daily Yellow Taxi demand", x=0.055, y=0.975, ha="left", fontweight="bold")
    fig.subplots_adjust(left=0.17, right=0.985, bottom=0.16, top=0.80)
    return save_pair(fig, "candidate_A_primary_adjusted_weather_effects")


def plot_candidate_b(primary: pd.DataFrame, raw: pd.DataFrame) -> list[Path]:
    adjusted = ordered_rows(primary)
    raw_data = ordered_rows(raw, key="weather_term")
    y = np.arange(len(adjusted))
    fig = plt.figure(figsize=(8.6, 4.35))
    grid = fig.add_gridspec(1, 2, width_ratios=[2.25, 1.45], wspace=0.04)
    ax = fig.add_subplot(grid[0, 0])
    ann = fig.add_subplot(grid[0, 1], sharey=ax)
    draw_zero_line(ax)

    for index in range(len(adjusted)):
        raw_value = float(raw_data.loc[index, "raw_percent_difference_in_means"])
        adjusted_value = float(adjusted.loc[index, "association"])
        low = float(adjusted.loc[index, "association_ci_low"])
        high = float(adjusted.loc[index, "association_ci_high"])
        ax.plot([raw_value, adjusted_value], [index, index], color="#b9bec5", linewidth=1.2, zorder=1)
        ax.scatter(raw_value, index, marker="D", s=45, facecolor=ORANGE, edgecolor=ORANGE, zorder=3)
        ax.errorbar(
            adjusted_value,
            index,
            xerr=[[adjusted_value - low], [high - adjusted_value]],
            fmt="o",
            markersize=6.8,
            markerfacecolor=BLUE,
            markeredgecolor=BLUE,
            ecolor=BLUE,
            elinewidth=1.7,
            capsize=3,
            zorder=3,
        )

    ax.set_yticks(y, [f"{WEATHER_LABELS[t]}  (n={EVENT_COUNTS[t]})" for t in WEATHER_ORDER])
    ax.set_ylim(len(adjusted) - 0.45, -0.75)
    ax.set_xlim(-18, 18)
    ax.set_xlabel("Difference / association with daily trips (%)")
    ax.grid(axis="x")
    ax.set_title("Unadjusted vs adjusted estimates", loc="left", fontweight="bold")

    ann.set_xlim(0, 1)
    ann.set_ylim(ax.get_ylim())
    ann.axis("off")
    ann.text(0.13, -0.52, "Unadjusted", fontweight="bold", va="center", ha="center")
    ann.text(0.65, -0.52, "Adjusted\n[95% HAC CI]", fontweight="bold", va="center", ha="center", linespacing=0.9)
    for index in range(len(adjusted)):
        ann.text(0.03, index, f"{float(raw_data.loc[index, 'raw_percent_difference_in_means']):+.2f}%", va="center", color=ORANGE)
        ann.text(
            0.35,
            index,
            f"{float(adjusted.loc[index, 'association']):+.2f}%  [{float(adjusted.loc[index, 'association_ci_low']):+.2f}, {float(adjusted.loc[index, 'association_ci_high']):+.2f}]",
            va="center",
            color=BLUE,
        )

    handles = [
        Line2D([0], [0], marker="D", linestyle="none", color=ORANGE, label="Unadjusted mean difference"),
        Line2D([0], [0], marker="o", linestyle="none", color=BLUE, label="Calendar-adjusted association"),
    ]
    fig.legend(handles=handles, loc="upper right", bbox_to_anchor=(0.985, 0.91), frameon=False, ncol=2)
    fig.suptitle("Unadjusted event-day contrasts versus calendar-adjusted associations", x=0.055, y=0.975, ha="left", fontweight="bold")
    fig.subplots_adjust(left=0.16, right=0.985, bottom=0.16, top=0.80)
    return save_pair(fig, "candidate_B_raw_vs_adjusted")


def plot_candidate_c(decomposition: pd.DataFrame) -> list[Path]:
    concepts = ["rain", "wind", "snow", "heat", "cold"]
    indexed = decomposition.set_index("weather_concept").loc[concepts]
    columns = ["A_exact_stage1_beta", "B_taxi_layer_update_beta", "C_final_design_beta"]
    series_labels = ["A  Stage 1", "B  Final taxi layer", "C  Final weather design"]
    colors = [GREY, ORANGE, BLUE]
    markers = ["o", "s", "D"]
    x = np.arange(3)
    values = 100 * (np.exp(indexed[columns].astype(float)) - 1)

    fig, ax = plt.subplots(figsize=(7.8, 4.6))
    ax.axhline(0, color=GREY, linewidth=1.0, linestyle="--", zorder=1)
    for concept in concepts:
        ax.plot(x, values.loc[concept].to_numpy(), color="#c4c8cd", linewidth=1.2, zorder=1)
    for col_index, (label, color, marker) in enumerate(zip(series_labels, colors, markers)):
        ax.scatter(
            np.full(len(concepts), col_index),
            values.iloc[:, col_index],
            s=55,
            marker=marker,
            color=color,
            edgecolor="white",
            linewidth=0.7,
            label=label,
            zorder=3,
        )
    for concept, color in zip(concepts, [BLUE, GREEN, PURPLE, ORANGE, "#4d7c8a"]):
        final_value = float(values.loc[concept, "C_final_design_beta"])
        ax.text(2.07, final_value, CONCEPT_LABELS[concept], color=color, va="center", fontsize=8.7)

    margin = max(1.2, (values.to_numpy().max() - values.to_numpy().min()) * 0.10)
    ax.set_ylim(values.to_numpy().min() - margin, values.to_numpy().max() + margin)
    ax.set_xlim(-0.25, 2.45)
    ax.set_xticks(x, ["A\nStage 1", "B\nTaxi update", "C\nWeather update"])
    ax.set_ylabel("OLS association with daily trips (%)")
    ax.grid(axis="y")
    ax.set_title("Point-estimate decomposition", loc="left", fontweight="bold")
    fig.legend(loc="upper center", bbox_to_anchor=(0.52, 0.90), ncol=3, frameon=False)
    fig.suptitle("Stage-1-to-final decomposition of weather point estimates", x=0.07, y=0.98, ha="left", fontweight="bold")
    fig.subplots_adjust(left=0.14, right=0.90, bottom=0.17, top=0.76)
    return save_pair(fig, "candidate_C_stage1_to_final_weather_measurement")


def plot_candidate_d(
    primary: pd.DataFrame,
    median: pd.DataFrame,
    bootstrap: pd.DataFrame,
    hac: pd.DataFrame,
    thresholds: pd.DataFrame,
) -> list[Path]:
    primary_data = ordered_rows(primary)
    concepts = ["rain", "wind", "snow", "heat", "cold"]
    median_data = median.set_index("weather_concept").loc[concepts].reset_index()
    y = np.arange(5)
    fig = plt.figure(figsize=(10.2, 5.0))
    grid = fig.add_gridspec(1, 3, width_ratios=[2.35, 0.52, 1.65], wspace=0.13)
    ax = fig.add_subplot(grid[0, 0])
    hac_ann = fig.add_subplot(grid[0, 1], sharey=ax)
    ax_threshold = fig.add_subplot(grid[0, 2], sharey=ax)
    draw_zero_line(ax)

    series = [
        ("Primary mean composite", primary_data, 0.24, BLACK, "o", 2.2, 7.2),
        ("Median-station exposure", median_data, 0.08, GREEN, "D", 1.35, 5.5),
    ]
    for label, frame, offset, color, marker, width, marker_size in series:
        for index, row in frame.iterrows():
            value = float(row["association"])
            low = float(row["association_ci_low"])
            high = float(row["association_ci_high"])
            ax.errorbar(
                value,
                index + offset,
                xerr=[[value - low], [high - value]],
                fmt=marker,
                markersize=marker_size,
                color=color,
                ecolor=color,
                elinewidth=width,
                capsize=3,
                markerfacecolor=color if label.startswith("Primary") else "white",
                markeredgewidth=1.4,
                zorder=4 if label.startswith("Primary") else 3,
            )

    bootstrap_styles = [(7, -0.08, BLUE, "^"), (14, -0.24, ORANGE, "v")]
    for block, offset, color, marker in bootstrap_styles:
        block_data = bootstrap.loc[bootstrap["block_length_days"].astype(int) == block].set_index("term").loc[WEATHER_ORDER]
        for index, (_, row) in enumerate(block_data.iterrows()):
            value = 100 * math.expm1(float(row["original_beta"]))
            low = 100 * math.expm1(float(row["percentile_ci_low"]))
            high = 100 * math.expm1(float(row["percentile_ci_high"]))
            ax.errorbar(
                value,
                index + offset,
                xerr=[[value - low], [high - value]],
                fmt=marker,
                markersize=5.2,
                markerfacecolor="white",
                markeredgecolor=color,
                markeredgewidth=1.2,
                ecolor=color,
                elinewidth=1.2,
                capsize=2.5,
                zorder=2,
            )

    ax.set_yticks(y, [WEATHER_LABELS[t] for t in WEATHER_ORDER])
    ax.set_ylim(4.6, -1.05)
    ax.set_xlim(-23, 18)
    ax.set_xlabel("Association with daily trips (%)")
    ax.grid(axis="x")
    ax.set_title("A. Exposure and interval robustness", loc="left", fontweight="bold")

    expected_lags = {1, 3, 7, 14, 21}
    if set(hac["hac_lag"].astype(int).unique()) != expected_lags:
        raise RuntimeError("HAC sensitivity does not contain exactly the five frozen lags")
    lag_counts = hac.groupby("term")["bh_significant_q05"].sum().reindex(WEATHER_ORDER)
    hac_ann.set_xlim(0, 1)
    hac_ann.set_ylim(ax.get_ylim())
    hac_ann.axis("off")
    hac_ann.text(0.5, -0.76, "BH significance\nacross HAC lags", ha="center", va="center", fontweight="bold")
    for index, term in enumerate(WEATHER_ORDER):
        hac_ann.text(0.5, index, f"{int(lag_counts.loc[term])}/5 lags", ha="center", va="center", color=BLACK, fontweight="bold")

    draw_zero_line(ax_threshold)
    threshold_concepts = ["rain", "wind", "snow", "heat", "cold"]
    for index, concept in enumerate(threshold_concepts):
        rows = thresholds.loc[thresholds["weather_concept"] == concept].copy()
        rows = rows.sort_values("association")
        values = rows["association"].astype(float).to_numpy()
        if len(values) > 1:
            ax_threshold.plot(values, np.full(len(values), index), color="#bfc4ca", linewidth=1.0, zorder=1)
        for _, row in rows.iterrows():
            primary_role = row["threshold_role"] == "primary"
            ax_threshold.scatter(
                float(row["association"]),
                index,
                s=52 if primary_role else 38,
                marker="s" if primary_role else "o",
                facecolor=BLACK if primary_role else "white",
                edgecolor=BLACK if primary_role else GREY,
                linewidth=1.2,
                zorder=3,
            )
    ax_threshold.tick_params(axis="y", left=False, labelleft=False)
    ax_threshold.set_ylim(ax.get_ylim())
    ax_threshold.set_xlim(-8, 11)
    ax_threshold.set_xlabel("Association with daily trips (%)")
    ax_threshold.grid(axis="x")
    ax_threshold.set_title("B. Threshold grid (point estimates)", loc="left", fontweight="bold")

    handles = [
        Line2D([0], [0], marker="o", color=BLACK, markerfacecolor=BLACK, linewidth=2.2, label="Primary mean + HAC CI"),
        Line2D([0], [0], marker="D", color=GREEN, markerfacecolor="white", linewidth=1.35, label="Median exposure + HAC CI"),
        Line2D([0], [0], marker="^", color=BLUE, markerfacecolor="white", linewidth=1.2, label="7-day bootstrap CI"),
        Line2D([0], [0], marker="v", color=ORANGE, markerfacecolor="white", linewidth=1.2, label="14-day bootstrap CI"),
        Line2D([0], [0], marker="s", color=BLACK, markerfacecolor=BLACK, linestyle="none", label="Primary threshold"),
        Line2D([0], [0], marker="o", color=GREY, markerfacecolor="white", linestyle="none", label="Sensitivity threshold"),
    ]
    fig.legend(handles=handles, loc="upper center", bbox_to_anchor=(0.52, 0.90), ncol=3, frameon=False, columnspacing=1.5)
    fig.suptitle("Robustness of adjusted daily-demand associations", x=0.06, y=0.98, ha="left", fontweight="bold")
    fig.subplots_adjust(left=0.10, right=0.985, bottom=0.14, top=0.74)
    return save_pair(fig, "candidate_D_robustness")


def plot_candidate_e(behavior: pd.DataFrame) -> list[Path]:
    if len(behavior) != 20:
        raise RuntimeError(f"Expected 20 frozen behavior hypotheses, observed {len(behavior)}")
    significant_pairs = set(
        map(tuple, behavior.loc[behavior["bh_significant_q05"], ["outcome", "term"]].to_numpy())
    )
    expected_significant = {
        ("avg_trip_distance", "extreme_rain"),
        ("avg_total_amount", "extreme_rain"),
        ("tip_pct_card_ratio", "extreme_rain"),
        ("tip_pct_card_ratio", "snow_day"),
    }
    if significant_pairs != expected_significant:
        raise RuntimeError(f"Frozen behavior BH decisions changed: {significant_pairs}")

    outcomes = ["avg_duration_min", "avg_trip_distance", "avg_total_amount"]
    outcome_labels = ["Avg. duration", "Avg. distance", "Avg. total amount"]
    matrix = np.empty((3, 5), dtype=float)
    marks = np.zeros((3, 5), dtype=bool)
    for row_index, outcome in enumerate(outcomes):
        indexed = behavior.loc[behavior["outcome"] == outcome].set_index("term").loc[WEATHER_ORDER]
        matrix[row_index] = indexed["association"].astype(float).to_numpy()
        marks[row_index] = indexed["bh_significant_q05"].astype(bool).to_numpy()

    fig = plt.figure(figsize=(10.2, 4.65))
    grid = fig.add_gridspec(2, 2, width_ratios=[2.3, 1.85], height_ratios=[1, 0.055], wspace=0.46, hspace=0.40)
    ax_heat = fig.add_subplot(grid[0, 0])
    cax = fig.add_subplot(grid[1, 0])
    ax_tip = fig.add_subplot(grid[:, 1])

    limit = max(abs(matrix.min()), abs(matrix.max()))
    image = ax_heat.imshow(matrix, cmap="RdBu_r", vmin=-limit, vmax=limit, aspect="auto")
    ax_heat.set_xticks(np.arange(5), [WEATHER_LABELS[t] for t in WEATHER_ORDER])
    ax_heat.set_yticks(np.arange(3), outcome_labels)
    for row_index in range(3):
        for col_index in range(5):
            value = matrix[row_index, col_index]
            text_color = "white" if abs(value) > limit * 0.55 else BLACK
            marker = " *" if marks[row_index, col_index] else ""
            ax_heat.text(col_index, row_index, f"{value:+.2f}%{marker}", ha="center", va="center", color=text_color, fontweight="bold" if marks[row_index, col_index] else "normal")
    ax_heat.set_title("A. Log-scale outcomes (% association; * BH q<0.05)", loc="left", fontweight="bold")
    colorbar = fig.colorbar(image, cax=cax, orientation="horizontal")
    colorbar.set_label("Adjusted association (%)")

    tips = behavior.loc[behavior["outcome"] == "tip_pct_card_ratio"].set_index("term").loc[WEATHER_ORDER].reset_index()
    y = np.arange(5)
    ax_tip.axvline(0, color=GREY, linewidth=1.0, linestyle="--", zorder=1)
    for index, row in tips.iterrows():
        significant = bool(row["bh_significant_q05"])
        value = float(row["association"])
        low = float(row["association_ci_low"])
        high = float(row["association_ci_high"])
        ax_tip.errorbar(
            value,
            index,
            xerr=[[value - low], [high - value]],
            fmt="o",
            markersize=6.5,
            markerfacecolor=PURPLE if significant else "white",
            markeredgecolor=PURPLE,
            markeredgewidth=1.5,
            ecolor=PURPLE,
            elinewidth=1.6,
            capsize=3,
            zorder=3,
        )
    ax_tip.set_yticks(y, [f"{WEATHER_LABELS[t]} (n={EVENT_COUNTS[t]})" for t in WEATHER_ORDER])
    ax_tip.set_ylim(4.45, -0.90)
    low_bound = float(tips["association_ci_low"].min())
    high_bound = float(tips["association_ci_high"].max())
    pad = (high_bound - low_bound) * 0.12
    ax_tip.set_xlim(low_bound - pad, high_bound + pad)
    ax_tip.set_xlabel("Adjusted association (percentage points)")
    ax_tip.grid(axis="x")
    ax_tip.set_title("B. Card-tip ratio (95% HAC CI)", loc="left", fontweight="bold")
    handles = [
        Line2D([0], [0], marker="o", linestyle="none", markerfacecolor=PURPLE, markeredgecolor=PURPLE, label="BH significant"),
        Line2D([0], [0], marker="o", linestyle="none", markerfacecolor="white", markeredgecolor=PURPLE, label="Not BH significant"),
    ]
    ax_tip.legend(handles=handles, loc="upper right", frameon=False, ncol=2, columnspacing=1.0, handletextpad=0.4)

    fig.suptitle("Secondary trip-behavior associations: all 20 prespecified tests", x=0.055, y=0.98, ha="left", fontweight="bold")
    fig.subplots_adjust(left=0.15, right=0.985, bottom=0.16, top=0.78)
    return save_pair(fig, "candidate_E_secondary_trip_behavior")


def artifact_record(path: Path) -> dict[str, object]:
    return {"path": relative(path), "bytes": path.stat().st_size, "sha256": sha256(path)}


def source_record(relpath: str, selected_fields: list[str]) -> dict[str, object]:
    field_key = "columns" if relpath.endswith(".csv") else "fields"
    return {"path": relpath, "sha256": SOURCE_HASHES[relpath], field_key: selected_fields}


def build_manifest(figure_outputs: dict[str, list[Path]]) -> dict[str, object]:
    figure_specs = {
        "candidate_A": {
            "title": "Primary adjusted associations with daily Yellow Taxi demand",
            "sources": [
                source_record("reports/statistical_analysis/primary_binary_model_results.csv", ["term", "association", "association_ci_low", "association_ci_high", "bh_adjusted_p", "bh_significant_q05"]),
                source_record("reports/statistical_analysis/analysis_daily_joined_2024.csv", WEATHER_ORDER),
            ],
            "display_contract": ["five frozen weather rows", "event-day n", "pointwise 95% HAC CI", "BH-adjusted p", "filled/open BH decision", "zero line"],
            "transformations": [
                "Select exactly the five frozen primary weather rows in frozen order.",
                "Plot frozen association-scale estimates, frozen pointwise HAC intervals, and frozen BH decisions.",
                "Sum frozen binary indicators only to reproduce already frozen event-day counts.",
            ],
        },
        "candidate_B": {
            "title": "Unadjusted event-day contrasts versus calendar-adjusted associations",
            "sources": [
                source_record("reports/statistical_analysis/unadjusted_descriptive_benchmark.csv", ["weather_term", "event_n", "raw_percent_difference_in_means"]),
                source_record("reports/statistical_analysis/primary_binary_model_results.csv", ["term", "association", "association_ci_low", "association_ci_high"]),
            ],
            "display_contract": ["unadjusted mean difference", "adjusted association", "pointwise 95% HAC CI", "fixed annotation columns", "different-estimand caveat in caption"],
            "transformations": [
                "Pair each frozen raw mean difference with its corresponding frozen adjusted association.",
                "Plot no interval for the raw descriptive contrast and the frozen pointwise HAC interval for the adjusted association.",
                "Use separate aligned text columns because the two displayed values are different estimands.",
            ],
        },
        "candidate_C": {
            "title": "Stage-1-to-final decomposition of weather point estimates",
            "sources": [
                source_record("reports/statistical_analysis/stage1_decomposition.csv", ["weather_concept", "A_exact_stage1_beta", "B_taxi_layer_update_beta", "C_final_design_beta"]),
                source_record("reports/statistical_analysis/stage1_decomposition_metadata.json", ["point_estimate_attribution", "inferential_attribution"]),
            ],
            "display_contract": ["A, B, and C exact transformed point estimates", "B-to-C point-estimate attribution only", "all five weather concepts"],
            "transformations": [
                "Transform each frozen A, B, and C beta to exact percent association using 100 * (exp(beta) - 1).",
                "Connect frozen point estimates within each weather concept without displaying inferential attribution.",
            ],
        },
        "candidate_D": {
            "title": "Robustness of adjusted demand associations",
            "sources": [
                source_record("reports/statistical_analysis/primary_binary_model_results.csv", ["association", "association_ci_low", "association_ci_high"]),
                source_record("reports/statistical_analysis/median_weather_robustness.csv", ["weather_concept", "association", "association_ci_low", "association_ci_high"]),
                source_record("reports/statistical_analysis/block_bootstrap_results.csv", ["block_length_days", "term", "original_beta", "percentile_ci_low", "percentile_ci_high"]),
                source_record("reports/statistical_analysis/block_bootstrap_metadata.json", ["block_lengths"]),
                source_record("reports/statistical_analysis/hac_lag_sensitivity.csv", ["hac_lag", "term", "bh_significant_q05"]),
                source_record("reports/statistical_analysis/threshold_robustness.csv", ["weather_concept", "threshold_name", "threshold_role", "association"]),
            ],
            "display_contract": ["primary visually emphasized", "median and bootstrap alternatives", "aligned BH-significance-across-HAC-lags column", "frozen threshold grid"],
            "transformations": [
                "Plot frozen primary and median association-scale point estimates and intervals.",
                "Transform frozen bootstrap beta estimates and percentile bounds with 100 * (exp(value) - 1).",
                "Count frozen BH decisions across exactly the five prespecified HAC lags.",
                "Plot the frozen threshold-grid point estimates and roles without threshold selection or new inference.",
            ],
        },
        "candidate_E": {
            "title": "Secondary trip-behavior associations across all 20 prespecified tests",
            "sources": [
                source_record("reports/statistical_analysis/behavior_twenty_hypothesis_bh_results.csv", ["outcome", "term", "association", "association_ci_low", "association_ci_high", "association_units", "bh_significant_q05"]),
                source_record("reports/statistical_analysis/behavior_model_metadata.json", ["bh_family_size", "days_weighted_equally", "models"]),
            ],
            "display_contract": ["all 20 tests", "exactly four frozen BH markers", "percent and percentage-point scales separated", "Snow label n=9"],
            "transformations": [
                "Arrange all 15 frozen duration, distance, and total-amount percent associations in a heatmap.",
                "Plot all five frozen card-tip-ratio percentage-point associations and frozen pointwise HAC intervals.",
                "Mark only the four frozen 20-test BH-significant decisions and label Snow as n=9.",
            ],
        },
    }
    figures = []
    for figure_id in ["candidate_A", "candidate_B", "candidate_C", "candidate_D", "candidate_E"]:
        spec = figure_specs[figure_id]
        figures.append(
            {
                "id": figure_id,
                "title": spec["title"],
                "frozen_results_commit": FROZEN_RESULTS_COMMIT,
                "canonical_statistical_output_manifest_sha256": CANONICAL_OUTPUT_MANIFEST_SHA256,
                "sources": spec["sources"],
                "display_contract": spec["display_contract"],
                "transformations": spec["transformations"],
                "outputs": [artifact_record(path) for path in figure_outputs[figure_id]],
            }
        )

    table_1 = TABLE_DIR / "table_1_weather_exposure_definitions.csv"
    table_2 = TABLE_DIR / "table_2_primary_demand_results.csv"
    tables = [
        {
            "id": "table_1",
            "title": "Data and exposure summary",
            "frozen_results_commit": FROZEN_RESULTS_COMMIT,
            "canonical_statistical_output_manifest_sha256": CANONICAL_OUTPUT_MANIFEST_SHA256,
            "sources": [
                source_record("reports/data_validation/final_cleaning_attrition.json", ["daily_validation.primary.trip_sum", "daily_validation.primary.dates"]),
                source_record("reports/data_validation/final_weather_thresholds.json", ["historical_period", "primary_2024_events", "threshold_records", "snow_definitions.mean"]),
                source_record("docs/final_weather_design_specification.md", ["station membership", "primary aggregation", "availability rules"]),
            ],
            "transformations": ["Transcribe frozen sample size, inferential-unit, weather-design, threshold, and event-count fields into the existing table candidate."],
            "output": artifact_record(table_1),
        },
        {
            "id": "table_2",
            "title": "Primary hypotheses and demand results",
            "frozen_results_commit": FROZEN_RESULTS_COMMIT,
            "canonical_statistical_output_manifest_sha256": CANONICAL_OUTPUT_MANIFEST_SHA256,
            "sources": [
                source_record("reports/statistical_analysis/primary_binary_model_results.csv", ["term", "association", "association_ci_low", "association_ci_high", "hac_se", "raw_p", "bh_adjusted_p", "bh_significant_q05"]),
                source_record("reports/data_validation/final_weather_thresholds.json", ["primary_2024_events"]),
            ],
            "transformations": ["Select the five frozen primary rows and transcribe their frozen event counts, estimates, intervals, p-values, BH decisions, and event-count classifications into the existing table candidate."],
            "output": artifact_record(table_2),
        },
    ]
    captions = [
        artifact_record(FIGURE_DIR / "captions.md"),
        artifact_record(TABLE_DIR / "captions.md"),
    ]
    return {
        "schema_version": "1.1.0",
        "purpose": "Deterministic source traceability for frozen-results final-paper figures and tables.",
        "generator": artifact_record(Path(__file__).resolve()),
        "global_safety": {
            "scientific_models_refit": False,
            "inferential_results_recomputed": False,
            "new_post_hoc_statistics_created": False,
            "course_reference_data_used": False,
            "external_research_used": False,
        },
        "figures": figures,
        "tables": tables,
        "captions": captions,
        "optional_candidate_F": {
            "created": False,
            "decision": "No continuous weather-demand correlation figure was created because no such frozen output exists.",
        },
    }


def write_manifest(manifest: dict[str, object]) -> Path:
    path = FIGURE_DIR / "source_manifest.json"
    serialized = json.dumps(manifest, indent=2, ensure_ascii=False) + "\n"
    temporary = path.with_suffix(".json.tmp")
    temporary.write_text(serialized, encoding="utf-8", newline="\n")
    os.replace(temporary, path)
    return path


def main() -> None:
    verify_sources()
    configure_matplotlib()
    primary = pd.read_csv(RESULTS_DIR / "primary_binary_model_results.csv")
    raw = pd.read_csv(RESULTS_DIR / "unadjusted_descriptive_benchmark.csv")
    decomposition = pd.read_csv(RESULTS_DIR / "stage1_decomposition.csv")
    median = pd.read_csv(RESULTS_DIR / "median_weather_robustness.csv")
    bootstrap = pd.read_csv(RESULTS_DIR / "block_bootstrap_results.csv")
    hac = pd.read_csv(RESULTS_DIR / "hac_lag_sensitivity.csv")
    thresholds = pd.read_csv(RESULTS_DIR / "threshold_robustness.csv")
    behavior = pd.read_csv(RESULTS_DIR / "behavior_twenty_hypothesis_bh_results.csv")

    figure_outputs = {
        "candidate_A": plot_candidate_a(primary),
        "candidate_B": plot_candidate_b(primary, raw),
        "candidate_C": plot_candidate_c(decomposition),
        "candidate_D": plot_candidate_d(primary, median, bootstrap, hac, thresholds),
        "candidate_E": plot_candidate_e(behavior),
    }
    manifest = build_manifest(figure_outputs)
    path = write_manifest(manifest)
    print(f"Verified {len(SOURCE_HASHES)} frozen source hashes.")
    print(f"Wrote {sum(len(paths) for paths in figure_outputs.values())} figure files.")
    print(f"Wrote deterministic manifest: {relative(path)} ({sha256(path)})")


if __name__ == "__main__":
    main()
