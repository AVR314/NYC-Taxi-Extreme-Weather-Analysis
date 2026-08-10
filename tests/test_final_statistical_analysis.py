from __future__ import annotations

import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd
import statsmodels.formula.api as smf


PROJECT_ROOT = Path(__file__).resolve().parents[1]
MODULE_PATH = PROJECT_ROOT / "scripts" / "run_final_statistical_analysis.py"


def load_module():
    spec = importlib.util.spec_from_file_location("final_statistical_analysis_under_test", MODULE_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError(MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


ANALYSIS = load_module()


class FinalStatisticalAnalysisTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.frame, cls.join_report = ANALYSIS.join_frozen_inputs(PROJECT_ROOT)
        cls.primary = ANALYSIS.fit_hac(ANALYSIS.PRIMARY_FORMULA, cls.frame)
        cls.ordinary = smf.ols(ANALYSIS.PRIMARY_FORMULA, data=cls.frame).fit()

    def test_frozen_input_hash_guards(self):
        observed = ANALYSIS.assert_frozen_hashes(PROJECT_ROOT)
        self.assertEqual(observed, ANALYSIS.FROZEN_HASHES)

    def test_exact_366_row_one_to_one_join(self):
        self.assertEqual(len(self.frame), 366)
        self.assertEqual(self.frame["date"].nunique(), 366)
        self.assertEqual(self.join_report["rows_after_join"], 366)
        self.assertEqual(self.join_report["minimum_date"], "2024-01-01")
        self.assertEqual(self.join_report["maximum_date"], "2024-12-31")

    def test_no_duplicate_or_unmatched_dates(self):
        self.assertFalse(self.frame["date"].duplicated().any())
        self.assertEqual(self.join_report["duplicate_taxi_date_rows"], 0)
        self.assertEqual(self.join_report["duplicate_weather_date_rows"], 0)
        self.assertEqual(self.join_report["unmatched_taxi_dates"], [])
        self.assertEqual(self.join_report["unmatched_weather_dates"], [])

    def test_exact_primary_event_counts_and_binary_values(self):
        validation = ANALYSIS.validate_primary_weather(self.frame)
        self.assertEqual(validation["event_counts"], ANALYSIS.EXPECTED_EVENT_COUNTS)
        for term in ANALYSIS.PRIMARY_WEATHER_TERMS:
            self.assertTrue(set(self.frame[term].unique()).issubset({0, 1}))

    def test_exact_special_day_count_and_weekend_definition(self):
        self.assertEqual(int(self.frame["is_calendar_special_day"].sum()), 17)
        expected_weekend = self.frame["date"].dt.dayofweek.isin([5, 6]).astype(int)
        pd.testing.assert_series_equal(
            self.frame["is_weekend"].reset_index(drop=True),
            expected_weekend.reset_index(drop=True), check_names=False,
        )

    def test_primary_outcome_is_positive_natural_log(self):
        self.assertTrue((self.frame["daily_trips"] > 0).all())
        np.testing.assert_allclose(
            self.frame["log_daily_trips"], np.log(self.frame["daily_trips"]),
            rtol=0.0, atol=0.0,
        )

    def test_primary_formula_is_frozen_and_has_no_weekend_main_effect(self):
        expected = (
            "log_daily_trips ~ extreme_rain + extreme_wind + snow_day "
            "+ extreme_heat + extreme_cold "
            "+ C(month, Treatment(reference=1)) "
            "+ C(day_of_week_num, Treatment(reference=0)) "
            "+ is_calendar_special_day"
        )
        self.assertEqual(ANALYSIS.PRIMARY_FORMULA, expected)
        self.assertNotIn("is_weekend", ANALYSIS.PRIMARY_FORMULA)

    def test_primary_hac_lag_and_point_estimate_invariance(self):
        self.assertEqual(self.primary.cov_kwds["maxlags"], 7)
        self.assertEqual(self.primary.cov_kwds["weights_func"].__name__, "weights_bartlett")
        self.assertTrue(self.primary.cov_kwds["use_correction"])
        self.assertTrue(self.primary.use_t)
        for lag in ANALYSIS.HAC_LAGS:
            model = ANALYSIS.fit_hac(ANALYSIS.PRIMARY_FORMULA, self.frame, lag)
            np.testing.assert_allclose(model.params, self.primary.params, rtol=0.0, atol=1e-12)

    def test_primary_bh_family_has_five_weather_terms_only(self):
        result = ANALYSIS.bh_adjust(
            ANALYSIS.term_results(self.primary, ANALYSIS.PRIMARY_WEATHER_TERMS)
        )
        self.assertEqual(len(result), 5)
        self.assertEqual(list(result["term"]), list(ANALYSIS.PRIMARY_WEATHER_TERMS))
        self.assertNotIn("is_calendar_special_day", set(result["term"]))
        self.assertFalse(any(term.startswith("C(") for term in result["term"]))

    def test_robust_wald_targets_only_five_weather_coefficients(self):
        result = ANALYSIS.primary_joint_wald(self.primary)
        self.assertEqual(result["target_terms"], list(ANALYSIS.PRIMARY_WEATHER_TERMS))
        self.assertEqual(result["numerator_df"], 5.0)
        self.assertTrue(np.isfinite(result["statistic"]))
        self.assertTrue(np.isfinite(result["p_value"]))

    def test_continuous_joint_temperature_and_four_member_bh(self):
        _, coefficients, conceptual, metadata = ANALYSIS.continuous_analysis(self.frame)
        self.assertEqual(len(conceptual), 4)
        self.assertEqual(
            list(conceptual["concept"]),
            ["precipitation", "wind", "temperature_joint_2df", "snow"],
        )
        self.assertEqual(metadata["temperature_joint_wald_numerator_df"], 2.0)
        self.assertEqual(
            set(coefficients["term"]),
            {"prcp_10mm", "awnd_ms", "tmean_centered_c", "tmean_centered_sq", "snow_day"},
        )

    def test_behavior_family_has_exactly_twenty_tests(self):
        raw, adjusted, metadata = ANALYSIS.behavior_models(self.frame.copy())
        self.assertEqual(len(raw), 20)
        self.assertEqual(len(adjusted), 20)
        self.assertEqual(metadata["bh_family_size"], 20)
        self.assertEqual(adjusted["outcome"].nunique(), 4)
        self.assertEqual(adjusted["term"].nunique(), 5)

    def test_interaction_family_has_five_and_no_weekend_main_effect(self):
        interactions = ANALYSIS.weekend_interactions(self.frame)
        self.assertEqual(len(interactions), 5)
        self.assertEqual(
            interactions.loc[interactions["weather_term"].eq("extreme_rain"), "classification"].iat[0],
            "ELIGIBLE_FOR_EXPLORATORY_INFERENCE",
        )
        self.assertTrue(
            interactions.loc[~interactions["weather_term"].eq("extreme_rain"), "classification"].eq("SPARSE").all()
        )

    def test_stage1_exact_presentation_guard(self):
        exact, _, verification = ANALYSIS.run_stage1_guard(PROJECT_ROOT)
        self.assertTrue(verification["presentation_reproduced"])
        self.assertEqual(verification["strict_total_trips"], 39_119_562)
        self.assertEqual(int(exact.nobs), 366)

    def test_stage1_decomposition_separates_point_estimate_and_inferential_attribution(self):
        exact, taxi_update, verification = ANALYSIS.run_stage1_guard(PROJECT_ROOT)
        decomposition, metadata = ANALYSIS.stage1_decomposition(
            exact, taxi_update, self.primary, verification
        )
        self.assertEqual(metadata["point_estimate_attribution"], "weather_exposure_only")
        self.assertEqual(
            metadata["inferential_attribution"],
            "weather_exposure_plus_inference_reporting_changes",
        )
        comparison = metadata["B_to_C_point_estimate_design_comparison"]
        self.assertEqual(comparison["design_matrix_dimensions"], [366, 24])
        self.assertEqual(comparison["maximum_aligned_nonweather_column_difference"], 0.0)
        self.assertTrue(comparison["only_weather_exposure_columns_differ"])
        inference = metadata["B_to_C_inference_reporting_changes"]
        self.assertFalse(
            inference["p_values_confidence_intervals_and_significance_isolate_weather_exposure"]
        )
        self.assertIn(
            "C_minus_B_beta_change_weather_exposure_only", decomposition.columns
        )
        self.assertNotIn(
            "C_minus_B_beta_change_weather_and_analysis_design", decomposition.columns
        )

    def test_bootstrap_and_serialization_are_deterministic(self):
        first, first_meta = ANALYSIS.circular_block_bootstrap(
            self.ordinary, attempted=20, block_lengths=(7,), seed=ANALYSIS.BOOTSTRAP_SEED
        )
        second, second_meta = ANALYSIS.circular_block_bootstrap(
            self.ordinary, attempted=20, block_lengths=(7,), seed=ANALYSIS.BOOTSTRAP_SEED
        )
        pd.testing.assert_frame_equal(first, second)
        self.assertEqual(ANALYSIS.stable_json(first_meta), ANALYSIS.stable_json(second_meta))
        self.assertTrue(first_meta["residuals_centered"])
        self.assertEqual(first_meta["residual_centering_method"], "residual - mean(residual)")
        self.assertTrue(first_meta["design_matrix_fixed"])
        self.assertEqual(first_meta["analysis_role"], "prespecified_robustness_sensitivity_only")
        self.assertEqual(first_meta["primary_inference"], "HAC_Newey_West")
        block = first_meta["block_lengths"]["7"]
        self.assertEqual(block["blocks_sampled"], 53)
        self.assertEqual(block["raw_sampled_indices"], 371)
        self.assertEqual(block["truncated_to_observations"], 366)
        self.assertTrue(first_meta["no_bootstrap_draw_silently_discarded"])
        with tempfile.TemporaryDirectory() as directory:
            first_path = Path(directory) / "first.csv"
            second_path = Path(directory) / "second.csv"
            ANALYSIS.write_csv_atomic(first_path, first)
            ANALYSIS.write_csv_atomic(second_path, second)
            self.assertEqual(ANALYSIS.sha256_file(first_path), ANALYSIS.sha256_file(second_path))


if __name__ == "__main__":
    unittest.main()
