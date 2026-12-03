"""The modelling chain on a synthetic table. No real data is involved."""

import numpy as np
import pandas as pd
import pytest

from transfer_value import final, modelling
from transfer_value.baseline import frozen_specification, render, run_experiment
from transfer_value.features import DESTINATION, model_matrix


def synthetic(per_window: int = 60, seed: int = 1) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    years = np.repeat(np.arange(2015, 2026), per_window)
    n = len(years)
    apps = rng.integers(0, 300, n).astype(float)
    age = rng.uniform(17, 33, n)
    log_fee = 14 + 0.006 * apps - 0.08 * (age - 24) + rng.normal(0, 0.4, n)
    frame = pd.DataFrame(
        {
            "transfer_id": [f"t{i:05d}" for i in range(n)],
            "player_id": [f"Q{i % (n // 2)}" for i in range(n)],
            "player_name": "Synthetic Player",
            "from_name": "A",
            "to_name": "B",
            "window_year": years,
            "fee_eur": np.exp(log_fee),
            "age_at_reference": age,
            "career_apps": apps,
            "position_group": rng.choice(["GK", "DF", "MF", "FW"], n),
            "origin_country": rng.choice(["X", "Y"], n),
            "dest_country": rng.choice(["X", "Y"], n),
            "origin_big5": rng.integers(0, 2, n).astype(bool),
            "dest_big5": rng.integers(0, 2, n).astype(bool),
            "dest_prior_paid_count": rng.integers(0, 5, n),
            "origin_prior_paid_count": rng.integers(0, 5, n),
            "dest_prior_median_fee": rng.uniform(1e6, 2e7, n),
            "origin_prior_median_fee": rng.uniform(1e6, 2e7, n),
            "destination_linked_in_article": rng.random(n) > 0.9,
            "history_status": "ok",
            "exclusion_reason": np.nan,
            "sensitivity_reason": np.nan,
        }
    )
    others = (
        "career_goals goals_per_app latest_spell_apps latest_spell_goals "
        "senior_spells parent_clubs years_since_debut national_caps"
    )
    for column in others.split():
        frame[column] = rng.random(n)
    return frame


def settings() -> dict:
    out = modelling.load_settings()
    out["grid"]["ridge"] = {"alpha": [1.0]}
    out["grid"]["hist_gradient_boosting"] = {"max_iter": [30], "max_leaf_nodes": [7]}
    out["reporting"]["bootstrap_resamples"] = 50
    return out


def test_model_matrix_exposes_no_forbidden_columns():
    columns = set(model_matrix(synthetic(5)).columns)
    forbidden = {"fee_eur", "transfer_id", "player_name", "destination_linked_in_article"}
    assert not columns & forbidden


def test_player_and_origin_variant_never_sees_the_destination():
    deals = synthetic(5)
    assert set(DESTINATION) <= set(model_matrix(deals).columns)
    assert not set(DESTINATION) & set(model_matrix(deals, destination=False).columns)
    changed = deals.assign(dest_country="Z", dest_big5=True, dest_prior_median_fee=9e8)
    pd.testing.assert_frame_equal(
        model_matrix(deals, destination=False), model_matrix(changed, destination=False)
    )


def test_conditioned_median_falls_back_when_a_group_is_sparse():
    matrix = pd.DataFrame(
        {"age": [20.0] * 12 + [28.0] * 3, "position_group": "FW", "origin_country": "X"}
    )
    matrix.loc[:1, "origin_country"] = "Y"  # too few rows for a three-way group
    values = np.array([1.0] * 12 + [9.0] * 3)
    model = modelling.ConditionedMedian("origin_country", 10).fit(matrix, values)
    probe = pd.DataFrame(
        {"age": [20.0, 28.0], "position_group": "FW", "origin_country": ["Y", "X"]}
    )
    # young: falls back to age and position; old: no group is large enough
    assert model.predict(probe).tolist() == [1.0, 1.0]


def test_splits_are_chronological_and_exclude_the_holdout():
    splits = modelling.development_splits(synthetic(5), settings())
    assert splits["train"]["window_year"].max() < splits["validation"]["window_year"].min()
    assert splits["validation"]["window_year"].max() < splits["calibration"]["window_year"].min()
    used = pd.concat(splits.values())["window_year"]
    assert not used.isin([2024, 2025]).any()


def test_holdout_rows_cannot_be_fitted_or_scored():
    config = settings()
    deals = synthetic(20)
    later = deals[deals["window_year"] == 2024]
    with pytest.raises(modelling.HoldoutLocked):
        modelling.fit(modelling.MEDIAN, {}, later, config)
    model = modelling.fit(modelling.MEDIAN, {}, deals[deals["window_year"] < 2022], config)
    with pytest.raises(modelling.HoldoutLocked):
        modelling.predict(model, later, config)


def test_selection_rules():
    assert modelling.select({"ridge": 0.505, "hist_gradient_boosting": 0.50}, 0.01) == "ridge"
    scores = {"ridge": 0.55, "hist_gradient_boosting": 0.50}
    assert modelling.select(scores, 0.01) == "hist_gradient_boosting"
    small_gain = {modelling.PLAYER_ORIGIN: 0.500, modelling.WITH_DESTINATION: 0.495}
    assert modelling.primary_variant(small_gain, 0.01) == modelling.PLAYER_ORIGIN
    large_gain = {modelling.PLAYER_ORIGIN: 0.60, modelling.WITH_DESTINATION: 0.50}
    assert modelling.primary_variant(large_gain, 0.01) == modelling.WITH_DESTINATION


def test_conformal_quantile_is_the_finite_sample_rank():
    residuals = np.arange(1, 10, dtype=float)
    assert modelling.conformal_quantile(residuals, 0.8) == 8
    assert modelling.conformal_quantile(residuals, 0.9) == 9
    assert modelling.conformal_quantile(residuals, 0.95) == float("inf")


def test_selection_then_frozen_evaluation_runs_end_to_end():
    config = settings()
    deals = synthetic()
    summary, extra = run_experiment(deals, config)
    validation = summary["validation"]
    ridge = validation[modelling.key(modelling.RIDGE, modelling.PLAYER_ORIGIN)]
    assert ridge["log_mae"] < validation[modelling.MEDIAN]["log_mae"]
    assert summary["counts"]["holdout_untouched"] == 120
    assert "holdout was not scored" in render(summary)
    assert len(validation) == len(modelling.candidates()) == 7

    frozen = frozen_specification(summary, extra["params"], config, {})
    result, predictions = final.evaluate(deals, frozen, config)
    assert result["counts"]["holdout"] == len(predictions) == 120
    assert result["counts"]["fitting"] == 60 * 8
    chosen = result["results"][result["primary"]]
    assert [i["level"] for i in chosen["intervals"]] == [0.8, 0.9]
    assert 0.6 < chosen["intervals"][0]["coverage"] <= 1


def test_final_run_is_refused_unless_frozen_committed_and_unrepeated():
    frozen = {"fingerprints": {"a": "1"}}
    final.check(frozen, {"a": "1"}, "", False)
    for arguments in (
        (frozen, {"a": "1"}, "", True),
        (None, {"a": "1"}, "", False),
        (frozen, {"a": "2"}, "", False),
        (frozen, {"a": "1"}, " M src/x.py", False),
    ):
        with pytest.raises(final.FinalRunRefused):
            final.check(*arguments)


def test_feasibility_gate_stops_a_small_cohort():
    with pytest.raises(RuntimeError, match="feasibility gate"):
        run_experiment(synthetic(10), settings())
