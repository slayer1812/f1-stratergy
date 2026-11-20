from collections import Counter

import numpy as np
import pandas as pd

from f1strat.strategy import (Assumptions, Neutral, Posterior, actual_strategies, describe,
                              enumerate_strategies, no_neutralisation, rank_strategies,
                              replay_neutralisation, sample_neutralisation, sample_offsets,
                              simulate_times, sweep_degradation_scale, sweep_grid,
                              sweep_soft_advantage)

L = 50


def fixed(n=4, deg=(0.10, 0.05, 0.03), off=(-0.5, -0.2, 0.0), pit=22.0):
    return (np.tile(deg, (n, 1)), np.tile(off, (n, 1)), np.full(n, pit), no_neutralisation(n, L))


def test_strategies_respect_the_rules():
    strats = enumerate_strategies(L, max_stops=2, min_stint=8, step=3, max_stint={"SOFT": 15})
    assert strats
    for s in strats:
        assert sum(n for _, n in s) == L
        assert len({c for c, _ in s}) >= 2                     # two different dry compounds
        assert all(n >= 8 for _, n in s)
        assert all(n <= 15 for c, n in s if c == "SOFT")
        assert 1 <= len(s) - 1 <= 2


def test_time_matches_the_closed_form_without_safety_cars():
    deg, off, pit, neutral = fixed()
    strat = (("SOFT", 20), ("HARD", 30))
    t = simulate_times([strat], L, deg, off, pit, neutral)[0, 0]
    expected = (-0.5 * 20 + 0.10 * 20 * 19 / 2) + (0.0 * 30 + 0.03 * 30 * 29 / 2) + 22.0
    assert abs(t - expected) < 1e-9


def test_a_stop_under_a_safety_car_is_cheaper():
    deg, off, pit, neutral = fixed()
    strat = (("MEDIUM", 20), ("HARD", 30))
    base = simulate_times([strat], L, deg, off, pit, neutral)[0, 0]
    neutral.pit_factor[:, 19] = 0.5                            # the in-lap is lap 20
    assert abs(simulate_times([strat], L, deg, off, pit, neutral)[0, 0] - (base - 11.0)) < 1e-9


def test_wear_stops_accruing_under_neutralisation_and_resets_at_a_stop():
    deg, off, pit, neutral = fixed(deg=(0.0, 0.1, 0.0), off=(0, 0, 0), pit=0.0)
    strat = (("MEDIUM", 10), ("HARD", 40))
    plain = simulate_times([strat], L, deg, off, pit, neutral)[0, 0]
    assert abs(plain - 0.1 * 10 * 9 / 2) < 1e-9                # medium wear 0..9, hard has none
    neutral.neutral[:, 4:6] = True                             # laps 5-6 neutralised
    neutral.wear[:, 4:6] = 0.0
    slow = simulate_times([strat], L, deg, off, pit, neutral)[0, 0]
    assert slow < plain                                        # fewer wear units and two laps not counted


def test_optimiser_finds_the_obvious_best_strategy():
    # Hard does not degrade at all, medium degrades a little, soft a lot, nobody is faster fresh:
    # the best plan is the shortest allowed medium stint, then hard to the flag.
    deg, off, pit, neutral = fixed(deg=(0.2, 0.05, 0.0), off=(0, 0, 0), pit=22.0)
    strats = enumerate_strategies(L, max_stops=2, min_stint=8, step=1)
    times = simulate_times(strats, L, deg, off, pit, neutral)
    best = strats[int(times.mean(axis=1).argmin())]
    assert dict(best).get("HARD") == L - 8 and dict(best).get("MEDIUM") == 8, describe(best)


def test_rank_table_is_consistent():
    deg, off, pit, neutral = fixed(n=200)
    rng = np.random.default_rng(0)
    deg = deg * np.exp(rng.normal(0, 0.3, deg.shape))
    strats = enumerate_strategies(L, step=5)
    r = rank_strategies(simulate_times(strats, L, deg, off, pit, neutral), strats, Counter({strats[0]: 3}))
    assert abs(r["prob_best"].sum() - 1.0) < 1e-9
    assert r["regret_mean_s"].min() >= 0 and r["regret_mean_s"].is_monotonic_increasing
    assert r["used_by"].sum() == 3


def make_posterior(tau=0.0, n=300):
    rng = np.random.default_rng(1)
    return Posterior(np.tile(np.log([0.08, 0.06, 0.04]), (n, 1)), np.full(n, tau), np.full(n, tau),
                     np.full(n, tau), np.full(n, tau), rng.normal(size=(n, 2)), rng.normal(size=(n, 2)),
                     np.full(n, tau), rng.normal(size=(n, 4)),  # tau_circuit_season, circuit_season_z (2 circuits x 2 seasons)
                     ["Baku", "Jeddah"], [2023, 2024])


def test_posterior_sampling_uses_known_circuits_and_draws_new_ones():
    flat_post = make_posterior(tau=0.0)
    d = flat_post.sample_deg(50, np.random.default_rng(0), circuit="Baku", season=2023)
    assert np.allclose(d, np.exp(np.log([0.08, 0.06, 0.04])))   # no spread when every tau is zero
    post = make_posterior(tau=0.5)
    known = post.sample_deg(4000, np.random.default_rng(0), circuit="Baku", season=2023)
    unknown = post.sample_deg(4000, np.random.default_rng(0), circuit="Nowhere", season=2025)
    assert unknown.std() > 0 and known.shape == unknown.shape == (4000, 3)


def test_posterior_round_trips_through_npz(tmp_path):
    post = make_posterior(tau=0.2)
    path = tmp_path / "p.npz"
    np.savez_compressed(path, mu_log_deg=post.mu_log_deg, tau_circuit=post.tau_circuit,
                        tau_season=post.tau_season, tau_race=post.tau_race, tau_rc=post.tau_rc,
                        circuit_z=post.circuit_z, season_z=post.season_z,
                        tau_circuit_season=post.tau_circuit_season, circuit_season_z=post.circuit_season_z,
                        circuit_names=np.array(post.circuit_names), season_labels=np.array(post.season_labels))
    back = Posterior.load(path)
    assert back.circuit_names == ["Baku", "Jeddah"] and back.season_labels == [2023, 2024]
    assert np.allclose(back.circuit_z, post.circuit_z)
    assert np.allclose(back.tau_circuit_season, post.tau_circuit_season)
    assert np.allclose(back.circuit_season_z, post.circuit_season_z)


def test_offsets_never_make_a_medium_faster_than_a_soft():
    off = sample_offsets(5000, np.random.default_rng(0), Assumptions(soft_adv=(0.1, 0.3), medium_adv=(0.2, 0.5)))
    assert (off[:, 1] >= off[:, 0]).all() and (off[:, 2] == 0).all()


def test_neutralisation_sampling():
    none = sample_neutralisation(200, L, {"SC": (0.0, 5.0)}, np.random.default_rng(0), Assumptions())
    assert not none.neutral.any()
    many = sample_neutralisation(200, L, {"SC": (3.0, 5.0)}, np.random.default_rng(0), Assumptions())
    assert many.neutral.any()
    assert many.pit_factor.min() == 0.5 and many.pit_factor.max() == 1.0
    assert (many.wear[many.neutral] <= 0.3 + 1e-12).all()


def test_actual_strategies_reconstructed_from_laps():
    rows = []
    for driver, plan in (("VER", [("MEDIUM", 20), ("HARD", 30)]), ("HAM", [("MEDIUM", 20), ("HARD", 30)]),
                         ("LEC", [("SOFT", 15), ("HARD", 20), ("MEDIUM", 15)]), ("SAI", [("MEDIUM", 20), ("HARD", 10)])):
        lap = 0
        for stint, (comp, n) in enumerate(plan, 1):
            for _ in range(n):
                lap += 1
                rows.append(dict(Driver=driver, LapNumber=lap, Stint=stint, Compound=comp))
    used = actual_strategies(pd.DataFrame(rows), L)
    assert used[(("MEDIUM", 20), ("HARD", 30))] == 2
    assert used[(("SOFT", 15), ("HARD", 20), ("MEDIUM", 15))] == 1
    assert sum(used.values()) == 3                             # SAI did not finish the race


def test_incident_strategies_with_tiny_stints_are_ignored():
    rows = []
    for driver, plan in (("VER", [("MEDIUM", 20), ("HARD", 30)]), ("HAM", [("SOFT", 2), ("HARD", 48)])):
        lap = 0
        for stint, (comp, n) in enumerate(plan, 1):
            for _ in range(n):
                lap += 1
                rows.append(dict(Driver=driver, LapNumber=lap, Stint=stint, Compound=comp))
    laps = pd.DataFrame(rows)
    assert sum(actual_strategies(laps, L).values()) == 1                  # HAM's 2-lap stint dropped
    assert sum(actual_strategies(laps, L, min_stint=0).values()) == 2


def test_sweep_flips_to_soft_plans_when_the_assumed_advantage_is_large():
    n = 40
    deg = np.tile([0.10, 0.05, 0.03], (n, 1))
    strats = enumerate_strategies(L, max_stops=1, min_stint=8, step=2)
    sw = sweep_soft_advantage(strats, L, deg, np.full(n, 22.0), no_neutralisation(n, L),
                              Counter({strats[0]: 1}), [0.0, 2.0])
    assert not sw.loc[0, "best_uses_soft"] and sw.loc[1, "best_uses_soft"]
    assert sw.loc[0, "p_best_is_a_soft_plan"] < 0.5 < sw.loc[1, "p_best_is_a_soft_plan"]
    assert sw["real_gap_s"].ge(0).all()


def test_replay_uses_the_laps_most_cars_were_neutralised_on():
    rows = []
    for d in range(10):
        for lap in range(1, L + 1):
            rows.append(dict(Driver=f"D{d}", LapNumber=lap,
                             is_sc=lap in (5, 6, 7) or (lap == 20 and d == 0),    # one lapped car on lap 20
                             is_vsc=lap == 30))
    nz = replay_neutralisation(7, L, pd.DataFrame(rows), Assumptions())
    assert np.where(nz.neutral[0])[0].tolist() == [4, 5, 6, 29]                   # 0-indexed laps 5, 6, 7, 30
    assert (nz.neutral == nz.neutral[0]).all()                                   # same in every draw
    assert nz.pit_factor[0, 4] == 0.5 and nz.pit_factor[0, 29] == 0.65 and nz.pit_factor[0, 0] == 1.0
    assert nz.wear[0, 4] == 0.3 and nz.wear[0, 29] == 0.5


def test_faster_tyre_wear_moves_the_optimum_toward_more_stops():
    n = 30
    deg = np.tile([0.2, 0.2, 0.2], (n, 1))
    off = np.zeros((n, 3))
    strats = enumerate_strategies(L, max_stops=2, min_stint=8, step=2)
    sw = sweep_degradation_scale(strats, L, deg, off, np.full(n, 22.0), no_neutralisation(n, L),
                                 Counter({strats[0]: 1}), [0.05, 1.0])
    assert sw.loc[0, "best_stops"] == 1 and sw.loc[1, "best_stops"] == 2
    assert list(sw.columns) == ["deg_scale", "best", "best_stops", "best_real", "real_stops", "real_gap_s"]


def test_grid_gap_is_zero_where_the_real_plan_is_optimal():
    n = 20
    deg = np.tile([0.2, 0.2, 0.2], (n, 1))
    strats = enumerate_strategies(L, max_stops=2, min_stint=8, step=1)
    real = (("MEDIUM", 25), ("HARD", 25))
    g = sweep_grid(strats, L, deg, np.full(n, 22.0), no_neutralisation(n, L), Counter({real: 1}),
                   [0.0], [0.05, 1.0])
    gap = dict(zip(g["deg_scale"], g["real_gap_s"]))
    assert gap[0.05] < 1e-9          # nearly no wear: an even one-stop is the best plan
    assert gap[1.0] > 10             # real wear: two stops are far better than the real one-stop
    assert set(g.columns) == {"soft_adv_s", "deg_scale", "best", "best_stops", "real_gap_s"}
