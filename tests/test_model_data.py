import numpy as np
import pytest

from f1strat.model import COMPOUNDS, prepare_model_data, simulate_laps


def test_simulation_is_reproducible_and_well_formed():
    a, truth = simulate_laps(n_races=3, seed=1)
    b, _ = simulate_laps(n_races=3, seed=1)
    assert a.equals(b)
    assert truth["deg"].shape == (3, 3) and (truth["deg"] > 0).all()
    assert set(a["Compound"]) <= set(COMPOUNDS)
    assert (a["TyreLife"] >= 2).all()          # out-laps removed, like the real cleaning
    assert (a["LapNumber"] >= 2).all()


def test_prepare_builds_consistent_indices():
    laps, _ = simulate_laps(n_races=4, seed=2)
    d = prepare_model_data(laps)
    n = len(d["y"])
    for k in ("lapc", "wear", "race_idx", "comp_idx", "driver_idx", "stint_idx"):
        assert len(d[k]) == n
    assert d["race_idx"].max() == d["n_race"] - 1 == 3
    assert d["driver_idx"].max() == d["n_driver"] - 1
    assert d["stint_idx"].max() == d["n_stint"] - 1
    assert set(np.unique(d["comp_idx"])) <= {0, 1, 2}
    assert d["wear"].min() >= 1                # TyreLife >= 2 -> wear >= 1
    for r in range(d["n_race"]):               # laps and times are centred within each race
        assert abs(d["y"][d["race_idx"] == r].mean()) < 1e-9
        assert abs(d["lapc"][d["race_idx"] == r].mean()) < 1e-9


def test_present_mask_matches_data():
    laps, _ = simulate_laps(n_races=3, seed=3)
    d = prepare_model_data(laps)
    for r in range(d["n_race"]):
        seen = set(d["comp_idx"][d["race_idx"] == r])
        assert {i for i in range(3) if d["present"][r, i]} == seen


def test_stint_ids_are_unique_per_driver_and_stint():
    laps, _ = simulate_laps(n_races=2, seed=4)
    d = prepare_model_data(laps)
    n_expected = laps.groupby(["Round", "Driver", "Stint"]).ngroups
    assert d["n_stint"] == n_expected


def test_max_races_and_small_races_are_handled():
    laps, _ = simulate_laps(n_races=5, seed=5)
    assert prepare_model_data(laps, max_races=2)["n_race"] == 2
    with pytest.raises(ValueError):
        prepare_model_data(laps, min_laps=10**6)


def test_simulated_within_stint_slope_is_fuel_plus_degradation():
    # Sanity check on the simulator: inside a stint the lap-time slope is fuel + deg.
    laps, truth = simulate_laps(n_races=1, n_drivers=30, seed=6)
    g = laps[(laps["Stint"] == 1) & (laps["Compound"] == "HARD")]
    slopes = [np.polyfit(x["LapNumber"], x["LapTimeS"], 1)[0] for _, x in g.groupby("Driver") if len(x) > 15]
    expected = truth["fuel"][0] + truth["deg"][0, 2]
    assert abs(np.mean(slopes) - expected) < 0.03


def test_multi_season_simulation_reuses_circuits():
    laps, truth = simulate_laps(n_races=3, years=(2023, 2024, 2025), seed=7)
    assert truth["deg"].shape == (9, 3)
    assert set(laps["Year"]) == {2023, 2024, 2025}
    for k in (1, 2, 3):                               # each circuit appears in all three seasons
        assert set(laps[laps["Round"] == k]["Year"]) == {2023, 2024, 2025}
        assert laps[laps["Round"] == k]["Location"].nunique() == 1
    assert truth["season_eff"].shape == (3,)


def test_prepare_assigns_circuits_and_seasons_consistently():
    laps, truth = simulate_laps(n_races=3, years=(2023, 2024, 2025), seed=8)
    d = prepare_model_data(laps)
    assert d["n_circuit"] == 3 and d["n_season"] == 3 and d["n_race"] == 9
    assert d["race_keys"] == truth["race_keys"]       # truth rows line up with model rows
    for r, (year, rnd) in enumerate(d["race_keys"]):
        assert d["season_labels"][d["season_of_race"][r]] == year
    by_circuit = {}
    for r, (_, rnd) in enumerate(d["race_keys"]):
        by_circuit.setdefault(rnd, set()).add(int(d["circuit_of_race"][r]))
    assert all(len(v) == 1 for v in by_circuit.values())   # same circuit -> same index


def test_max_circuits_keeps_every_season_of_chosen_circuits():
    laps, _ = simulate_laps(n_races=4, years=(2023, 2024), seed=9)
    d = prepare_model_data(laps, max_circuits=2)
    assert d["n_circuit"] == 2 and d["n_season"] == 2 and d["n_race"] == 4


def test_evolution_adds_a_nonlinear_early_gain_and_changes_nothing_else():
    base, _ = simulate_laps(n_races=2, seed=11)
    evo, truth = simulate_laps(n_races=2, seed=11, evolution=1.0)
    key = ["Year", "Round", "Driver", "LapNumber"]
    m = base.merge(evo, on=key, suffixes=("_0", "_1"))
    assert len(m) == len(base) == len(evo)                 # same laps, same noise draws
    m["diff"] = m["LapTimeS_1"] - m["LapTimeS_0"]
    first = m[m["Round"] == 1]
    early = first[first["LapNumber"] <= 6]["diff"].mean()
    late = first[first["LapNumber"] >= 40]["diff"].mean()
    assert early > late and late < 0                       # late laps gain most in total
    expected = -truth["evo_amp"][0] * (1 - np.exp(-first["LapNumber"] / 15.0))
    assert np.allclose(first["diff"], expected)


def test_prepare_provides_squared_centred_lap():
    laps, _ = simulate_laps(n_races=3, seed=12)
    d = prepare_model_data(laps)
    assert np.allclose(d["lapc2"], d["lapc"] ** 2)
