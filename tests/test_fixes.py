"""Regression tests for the v0.3 circuit x season fixes.

Covers:
* ``n_circuit_season`` must count ``n_circuit * n_season`` pairs so the circuit x
  season interaction can be built for multi-season fits (it used to compute
  ``max_circuit_index + n_season`` because of operator precedence, which indexed
  ``circuit_season_z`` out of bounds and broke the ``reshape`` in ``build_model``).
* A lap with a matched stint but no tyre age is excluded as ``missing_tyre_life``
  instead of feeding ``wear = NaN`` into the model likelihood.

Run from the repo root:  pytest tests/test_fixes.py -v
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from f1strat.clean import flag_laps
from f1strat.model import build_model, prepare_model_data, simulate_laps


def test_multiseason_circuit_season_shapes():
    """Two seasons at the same circuits: the interaction must have one level per pair."""
    laps, _ = simulate_laps(n_races=4, years=(2023, 2024), seed=0)
    data = prepare_model_data(laps)
    assert data["n_circuit"] == 4
    assert data["n_season"] == 2
    assert data["n_circuit_season"] == data["n_circuit"] * data["n_season"]
    # Every interaction index used by build_model must be inside circuit_season_z,
    # whose shape is (n_circuit_season,).
    assert data["circuit_season_of_race"].max() < data["n_circuit_season"]


def test_single_season_circuit_season_shapes():
    """One season must keep working (it did before the fix, by coincidence)."""
    laps, _ = simulate_laps(n_races=4, seed=0)
    data = prepare_model_data(laps)
    assert data["n_season"] == 1
    assert data["n_circuit_season"] == data["n_circuit"]


def test_build_model_multiseason():
    """build_model must construct the graph for a multi-season fit.

    Without the fix this raised on the circuit_season.reshape(...) because
    n_circuit_season was smaller than n_circuit * n_season. Needs pymc (the
    optional 'bayes' extra); skipped when it is not installed.
    """
    pytest.importorskip("pymc")
    laps, _ = simulate_laps(n_races=3, years=(2023, 2024), seed=1)
    data = prepare_model_data(laps)
    model = build_model(data)
    assert model is not None
    free_names = {rv.name for rv in model.free_RVs}
    assert "tau_circuit_season" in free_names
    assert "circuit_season_z" in free_names


def test_flag_laps_missing_tyre_life():
    """Stint without a tyre age -> excluded; no-stint lap -> still non_dry_compound."""
    base = dict(Year=2024, Round=1, Driver="AAA", LapNumber=5, LapTimeS=90.0,
                TotalLaps=60, TrackStatus="1", InLap=False, OutLap=False)
    df = pd.DataFrame([
        dict(base, Stint=1.0, Compound="SOFT", TyreLife=2.0),        # healthy lap
        dict(base, Stint=1.0, Compound="SOFT", TyreLife=np.nan),     # stint w/o tyre age
        dict(base, Stint=np.nan, Compound=np.nan, TyreLife=np.nan),  # no stint at all
    ])
    out = flag_laps(df)
    reasons = out["exclude_reason"].tolist()
    assert reasons[0] == "ok"
    assert reasons[1] == "missing_tyre_life"
    assert reasons[2] == "non_dry_compound"
    assert not out["is_clean"].iloc[1]
    assert "missing_tyre_life" in exclusion_share(out).index


def test_posterior_sample_deg_with_interaction():
    """Posterior.sample_deg must use the circuit x season interaction and stay finite.

    This is the sampling path recommend_strategy.py uses for every draw, including
    the fallbacks for circuits/seasons that were not part of the fit.
    """
    from f1strat.strategy import Posterior

    rng = np.random.default_rng(0)
    S, n_circuit, n_season = 50, 2, 2
    npz = dict(
        mu_log_deg=rng.normal(np.log([0.08, 0.06, 0.045]), 0.05, (S, 3)),
        tau_circuit=np.abs(rng.normal(0.3, 0.05, S)),
        tau_season=np.abs(rng.normal(0.3, 0.05, S)),
        tau_race=np.abs(rng.normal(0.3, 0.05, S)),
        tau_rc=np.abs(rng.normal(0.15, 0.02, S)),
        circuit_z=rng.normal(0, 1, (S, n_circuit)),
        season_z=rng.normal(0, 1, (S, n_season)),
        tau_circuit_season=np.abs(rng.normal(0.2, 0.05, S)),
        circuit_season_z=rng.normal(0, 1, (S, n_circuit * n_season)),
        circuit_names=np.array(["C1", "C2"]),
        season_labels=np.array([2023, 2024]),
    )
    post = Posterior.load(_tmp_npz(npz))

    deg = post.sample_deg(200, np.random.default_rng(1), circuit="C1", season=2024)
    assert deg.shape == (200, 3)
    assert np.isfinite(deg).all() and (deg > 0).all()

    # Unseen circuit / season: fresh population draws, still finite and positive.
    deg2 = post.sample_deg(200, np.random.default_rng(1), circuit="Monaco", season=2030)
    assert deg2.shape == (200, 3)
    assert np.isfinite(deg2).all() and (deg2 > 0).all()


def _tmp_npz(payload: dict):
    import tempfile
    from pathlib import Path

    path = Path(tempfile.mkdtemp()) / "posterior.npz"
    np.savez_compressed(path, **payload)
    return path


def exclusion_share(df: pd.DataFrame) -> pd.Series:
    from f1strat.clean import exclusion_summary

    return exclusion_summary(df)
