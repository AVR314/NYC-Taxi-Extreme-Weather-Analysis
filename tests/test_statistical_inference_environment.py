from __future__ import annotations

import os
import sys
import tempfile
import unittest
from collections.abc import Sequence
from pathlib import Path

_MATPLOTLIB_CONFIG_DIRECTORY = tempfile.TemporaryDirectory()
os.environ["MPLCONFIGDIR"] = _MATPLOTLIB_CONFIG_DIRECTORY.name

import matplotlib  # noqa: E402
import numpy as np
import pandas as pd
import statsmodels
import statsmodels.formula.api as smf
from statsmodels.stats.diagnostic import acorr_ljungbox, het_breuschpagan
from statsmodels.stats.multitest import multipletests
from statsmodels.stats.outliers_influence import OLSInfluence, variance_inflation_factor
from statsmodels.stats.stattools import durbin_watson, jarque_bera, omni_normtest
from statsmodels.tsa.stattools import acf, pacf


matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402


SEED = 20240810
PRIMARY_WEATHER_TERMS = (
    "extreme_rain",
    "extreme_wind",
    "snow_day",
    "extreme_heat",
    "extreme_cold",
)
PRIMARY_FORMULA = (
    "log_daily_trips ~ extreme_rain + extreme_wind + snow_day "
    "+ extreme_heat + extreme_cold "
    "+ C(month, Treatment(reference=1)) "
    "+ C(day_of_week_num, Treatment(reference=0)) "
    "+ is_calendar_special_day"
)
TEMPERATURE_FORMULA = (
    "log_daily_trips ~ tmean_centered_c + tmean_centered_sq "
    "+ C(month, Treatment(reference=1)) "
    "+ C(day_of_week_num, Treatment(reference=0)) "
    "+ is_calendar_special_day"
)
HAC_KWDS = {
    "maxlags": 7,
    "kernel": "bartlett",
    "use_correction": True,
}


def synthetic_daily_data() -> pd.DataFrame:
    """Return deterministic synthetic city-day data with no project inputs."""
    rng = np.random.default_rng(SEED)
    n_obs = 336
    index = np.arange(n_obs)
    month = (index % 12) + 1
    day_of_week_num = index % 7
    tmean_centered_c = 11.0 * np.sin(2.0 * np.pi * index / 84.0)

    frame = pd.DataFrame(
        {
            "month": month,
            "day_of_week_num": day_of_week_num,
            "is_calendar_special_day": (index % 29 == 0).astype(int),
            "extreme_rain": rng.binomial(1, 0.12, n_obs),
            "extreme_wind": rng.binomial(1, 0.14, n_obs),
            "snow_day": rng.binomial(1, 0.08, n_obs),
            "extreme_heat": rng.binomial(1, 0.13, n_obs),
            "extreme_cold": rng.binomial(1, 0.09, n_obs),
            "tmean_centered_c": tmean_centered_c,
            "tmean_centered_sq": tmean_centered_c**2,
        }
    )

    innovations = rng.normal(0.0, 0.025, n_obs)
    serial_error = np.empty(n_obs)
    serial_error[0] = innovations[0]
    for position in range(1, n_obs):
        serial_error[position] = 0.35 * serial_error[position - 1] + innovations[position]

    frame["log_daily_trips"] = (
        10.4
        - 0.06 * frame["extreme_rain"]
        - 0.04 * frame["extreme_wind"]
        - 0.08 * frame["snow_day"]
        + 0.02 * frame["extreme_heat"]
        + 0.01 * frame["extreme_cold"]
        + 0.002 * frame["tmean_centered_c"]
        - 0.0003 * frame["tmean_centered_sq"]
        + 0.01 * (frame["day_of_week_num"] == 4)
        + serial_error
    )
    return frame


def restriction_matrix_from_named_terms(
    parameter_names: Sequence[str], terms: Sequence[str]
) -> np.ndarray:
    """Construct coefficient restrictions from exact names, never positions."""
    names = list(parameter_names)
    if len(set(terms)) != len(terms):
        raise ValueError("Restriction terms must be unique")
    missing = [term for term in terms if term not in names]
    if missing:
        raise ValueError(f"Restriction terms missing from design: {missing}")

    matrix = np.zeros((len(terms), len(names)), dtype=float)
    for row, term in enumerate(terms):
        matrix[row, names.index(term)] = 1.0
    return matrix


def fit_hac(formula: str, frame: pd.DataFrame):
    return smf.ols(formula, data=frame).fit(
        cov_type="HAC",
        cov_kwds=HAC_KWDS,
        use_t=True,
    )


class StatisticalInferenceEnvironmentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.frame = synthetic_daily_data()
        cls.ordinary = smf.ols(PRIMARY_FORMULA, data=cls.frame).fit()
        cls.hac = fit_hac(PRIMARY_FORMULA, cls.frame)

    def test_runtime_and_statsmodels_version(self):
        self.assertEqual(sys.version_info[:2], (3, 12))
        self.assertEqual(statsmodels.__version__, "0.14.6")

    def test_matplotlib_noninteractive_png_and_svg_smoke(self):
        self.assertEqual(matplotlib.__version__, "3.11.1")
        self.assertEqual(matplotlib.get_backend().lower(), "agg")

        x_values = np.arange(5, dtype=float)
        y_values = 1.0 + 2.0 * x_values
        with tempfile.TemporaryDirectory() as temporary_directory:
            output_directory = Path(temporary_directory)
            png_path = output_directory / "synthetic_smoke.png"
            svg_path = output_directory / "synthetic_smoke.svg"

            figure, axis = plt.subplots(figsize=(4.0, 3.0))
            axis.plot(x_values, y_values, marker="o", label="deterministic series")
            axis.set_title("Synthetic plotting smoke test")
            axis.set_xlabel("Synthetic x")
            axis.set_ylabel("Synthetic y")
            axis.legend()
            figure.tight_layout()
            figure.savefig(png_path)
            figure.savefig(svg_path)
            plt.close(figure)

            self.assertGreater(png_path.stat().st_size, 0)
            self.assertGreater(svg_path.stat().st_size, 0)

    def test_frozen_hac_call_and_finite_inference(self):
        self.assertEqual(self.hac.cov_type, "HAC")
        self.assertEqual(self.hac.cov_kwds["maxlags"], 7)
        self.assertTrue(self.hac.cov_kwds["use_correction"])
        self.assertEqual(self.hac.cov_kwds["weights_func"].__name__, "weights_bartlett")
        self.assertTrue(self.hac.use_t)
        self.assertTrue(np.isfinite(np.asarray(self.hac.params)).all())
        self.assertTrue(np.isfinite(np.asarray(self.hac.bse)).all())
        self.assertTrue(np.isfinite(np.asarray(self.hac.pvalues)).all())
        self.assertTrue(np.isfinite(np.asarray(self.hac.conf_int())).all())

    def test_hac_changes_covariance_not_point_estimates(self):
        np.testing.assert_allclose(
            np.asarray(self.ordinary.params),
            np.asarray(self.hac.params),
            rtol=0.0,
            atol=1e-12,
        )

    def test_named_five_coefficient_robust_wald(self):
        parameter_names = list(self.hac.params.index)
        restriction = restriction_matrix_from_named_terms(
            parameter_names, PRIMARY_WEATHER_TERMS
        )
        selected_columns = np.flatnonzero(np.any(restriction != 0.0, axis=0))
        selected_names = [parameter_names[position] for position in selected_columns]
        self.assertEqual(selected_names, list(PRIMARY_WEATHER_TERMS))
        self.assertEqual(int(np.linalg.matrix_rank(restriction)), 5)

        result = self.hac.wald_test(restriction, use_f=True, scalar=True)
        self.assertTrue(np.isfinite(float(result.statistic)))
        self.assertTrue(np.isfinite(float(result.pvalue)))
        self.assertEqual(float(result.df_num), 5.0)
        self.assertTrue(np.isfinite(float(result.df_denom)))

    def test_two_df_temperature_joint_wald(self):
        model = fit_hac(TEMPERATURE_FORMULA, self.frame)
        temperature_terms = ("tmean_centered_c", "tmean_centered_sq")
        restriction = restriction_matrix_from_named_terms(
            model.params.index, temperature_terms
        )
        result = model.wald_test(restriction, use_f=True, scalar=True)

        self.assertEqual(int(np.linalg.matrix_rank(restriction)), 2)
        self.assertTrue(np.isfinite(float(result.statistic)))
        self.assertTrue(np.isfinite(float(result.pvalue)))
        self.assertEqual(float(result.df_num), 2.0)
        self.assertTrue(np.isfinite(float(result.df_denom)))

    def test_bh_named_family_is_deterministic_and_excludes_controls(self):
        named_weather_pvalues = {
            "extreme_rain": 0.001,
            "extreme_wind": 0.04,
            "snow_day": 0.20,
            "extreme_heat": 0.03,
            "extreme_cold": 0.80,
        }
        control_pvalues = {
            "is_calendar_special_day": 0.00001,
            "C(month, Treatment(reference=1))[T.2]": 0.00002,
        }
        names = list(named_weather_pvalues)
        raw = np.asarray(list(named_weather_pvalues.values()), dtype=float)
        reject_1, adjusted_1, _, _ = multipletests(raw, alpha=0.05, method="fdr_bh")
        reject_2, adjusted_2, _, _ = multipletests(raw, alpha=0.05, method="fdr_bh")
        mapped = dict(zip(names, adjusted_1, strict=True))

        self.assertEqual(names, list(PRIMARY_WEATHER_TERMS))
        self.assertTrue(set(mapped).isdisjoint(control_pvalues))
        np.testing.assert_array_equal(reject_1, reject_2)
        np.testing.assert_allclose(adjusted_1, adjusted_2, rtol=0.0, atol=0.0)
        self.assertTrue(((adjusted_1 >= 0.0) & (adjusted_1 <= 1.0)).all())
        np.testing.assert_allclose(
            adjusted_1,
            np.asarray([0.005, 1.0 / 15.0, 0.25, 1.0 / 15.0, 0.8]),
            rtol=0.0,
            atol=1e-15,
        )

    def test_categorical_references_and_full_rank_design(self):
        names = list(self.ordinary.model.exog_names)
        month_names = [name for name in names if name.startswith("C(month,")]
        weekday_names = [
            name for name in names if name.startswith("C(day_of_week_num,")
        ]

        self.assertEqual(len(month_names), 11)
        self.assertEqual(len(weekday_names), 6)
        self.assertFalse(any(name.endswith("[T.1]") for name in month_names))
        self.assertFalse(any(name.endswith("[T.0]") for name in weekday_names))
        self.assertIn("C(month, Treatment(reference=1))[T.2]", month_names)
        self.assertIn(
            "C(day_of_week_num, Treatment(reference=0))[T.1]", weekday_names
        )
        self.assertEqual(
            int(np.linalg.matrix_rank(self.ordinary.model.exog)),
            self.ordinary.model.exog.shape[1],
        )

    def test_planned_diagnostic_apis_execute(self):
        residuals = np.asarray(self.ordinary.resid)
        exog = np.asarray(self.ordinary.model.exog)

        vif_values = [
            variance_inflation_factor(exog, column)
            for column in range(exog.shape[1])
        ]
        bp_result = het_breuschpagan(residuals, exog)
        dw_result = durbin_watson(residuals)
        acf_result = acf(residuals, nlags=7, fft=True)
        pacf_result = pacf(residuals, nlags=7, method="ywm")
        ljung_box_result = acorr_ljungbox(residuals, lags=[7], return_df=True)
        jb_result = jarque_bera(residuals)
        omni_result = omni_normtest(residuals)
        influence_frame = OLSInfluence(self.ordinary).summary_frame()

        self.assertTrue(np.isfinite(vif_values).all())
        self.assertTrue(np.isfinite(bp_result).all())
        self.assertTrue(np.isfinite(dw_result))
        self.assertTrue(np.isfinite(acf_result).all())
        self.assertTrue(np.isfinite(pacf_result).all())
        self.assertTrue(np.isfinite(ljung_box_result.to_numpy()).all())
        self.assertTrue(np.isfinite(jb_result).all())
        self.assertTrue(np.isfinite(omni_result).all())
        self.assertEqual(len(influence_frame), len(self.frame))
        self.assertTrue(np.isfinite(influence_frame.to_numpy()).all())


if __name__ == "__main__":
    unittest.main()
