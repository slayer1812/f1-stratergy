"""Hierarchical Bayesian tyre degradation model (PyMC) plus a data simulator.

Per lap i, in race r (at circuit k, in season y), on compound c, in driver-stint s:

    lap_time = base[r] + driver[d(i)] + stint[s(i)]
             + fuel[r] * lap_centred                 fuel burn + track evolution
             + offset[r, c]                          compound pace at zero wear
             + deg[r, c] * wear                      wear = tyre life - 1
             + Student-t noise

    log deg[r, c] = mu[c] + circuit[k] + season[y] + circuit_season[k, y] + race[r] + race_compound[r, c]

Design choices (state them in the write-up):
* deg > 0 by construction (log scale). Compound means are ordered soft >= medium >= hard.
* The same circuit recurs every season, so a circuit effect (shared across seasons), a
  season effect (shared across circuits), and a circuit×season interaction can be told
  apart. Without the interaction, a change in tyre wear at one circuit between seasons
  is forced into the main season effect, biasing other circuits (the Catalunya 2025 failure).
* fuel[r] is partially pooled around an informative prior; on real data the posterior
  barely moved when the prior mean changed from -0.04 to -0.06 (prior sensitivity check).
* Stint intercepts absorb traffic and engine-mode effects shared by all laps in a stint.
* Student-t errors down-weight traffic spikes instead of deleting laps.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

COMPOUNDS = ("SOFT", "MEDIUM", "HARD")
COMP_INDEX = {c: i for i, c in enumerate(COMPOUNDS)}


# --------------------------------------------------------------------------- #
# Simulator: lets us check the model recovers known parameters
# --------------------------------------------------------------------------- #
def simulate_laps(n_races: int = 6, n_drivers: int = 14, seed: int = 0,
                  years: tuple[int, ...] | list[int] | None = None, evolution: float = 0.0):
    """Fake races with KNOWN parameters, in the same format as the cleaned laps.

    ``n_races`` is the number of races (= circuits) per season. With several ``years``
    the same circuits recur every season, each season with its own degradation level.
    ``evolution`` (seconds) adds nonlinear track evolution, -A * (1 - exp(-lap / 15)): a big
    gain early in the race that flattens out. Soft stints happen early in the race, so this
    can be mistaken for a compound pace difference unless the model has a curvature term.
    """
    rng = np.random.default_rng(seed)
    years = tuple(years) if years else (2024,)
    n_circuits = n_races
    deg_global = np.array([0.08, 0.06, 0.045])      # SOFT, MEDIUM, HARD (s per lap of wear)
    offsets = np.array([-0.5, -0.25, 0.0])          # pace at zero wear relative to HARD

    specs = [(y, k) for y in years for k in range(n_circuits)]    # sorted by (year, round)
    n_total = len(specs)
    circuit_eff = rng.normal(0.0, 0.35, n_circuits)
    season_eff = rng.normal(0.0, 0.3, len(years)) if len(years) > 1 else np.zeros(1)
    # Circuit x season interaction
    cs_eff = rng.normal(0.0, 0.2, (n_circuits, len(years))) if len(years) > 1 else np.zeros((n_circuits, 1))
    circ_of = np.array([k for _, k in specs])
    seas_of = np.array([years.index(y) for y, _ in specs])
    fuel = rng.normal(-0.05, 0.015, n_total)
    race_eff = rng.normal(0.0, 0.15, n_total)
    deg = np.exp(np.log(deg_global)[None, :] + circuit_eff[circ_of][:, None]
                 + season_eff[seas_of][:, None]
                 + cs_eff[circ_of, seas_of][:, None]
                 + race_eff[:, None]
                 + rng.normal(0, 0.2, (n_total, 3)))
    off_rc = offsets[None, :] + rng.normal(0, 0.15, (n_total, 3))   # race-level pace differences
    off_rc[:, 2] = 0.0                                              # HARD is the reference
    strategies = [("SOFT", "HARD"), ("MEDIUM", "HARD"), ("HARD", "MEDIUM"),
                  ("SOFT", "MEDIUM", "HARD"), ("MEDIUM", "HARD", "MEDIUM")]
    # separate stream, so adding evolution leaves every other random draw unchanged
    evo_amp = evolution * (1 + 0.3 * np.random.default_rng(seed + 12345).normal(size=n_total))

    rows = []
    for r, (year, k) in enumerate(specs):
        total = int(rng.integers(50, 70))
        for d in range(n_drivers):
            strat = strategies[int(rng.integers(len(strategies)))]
            n_st = len(strat)
            cuts = np.sort(rng.choice(np.arange(12, total - 12), n_st - 1, replace=False))
            bounds = [0, *[int(c) for c in cuts], total]
            drv = rng.normal(0, 0.5)
            for s, comp in enumerate(strat):
                c = COMP_INDEX[comp]
                stint_eff = rng.normal(0, 0.25)
                start, end = bounds[s], bounds[s + 1]
                for lap in range(start + 1, end + 1):
                    in_stint = lap - start                       # 1 on the first lap of a stint
                    is_in_lap = s < n_st - 1 and lap == end
                    if lap == 1 or in_stint == 1 or is_in_lap:   # mimic the cleaning rules
                        continue
                    mean = (90 + drv + stint_eff + fuel[r] * (lap - total / 2)
                            + off_rc[r, c] + deg[r, c] * (in_stint - 1)
                            - evo_amp[r] * (1 - np.exp(-lap / 15.0)))
                    rows.append(dict(Year=year, Round=k + 1, EventName=f"Sim GP {k + 1}",
                                     Location=f"C{k + 1}", Driver=f"D{d:02d}", Stint=s + 1,
                                     Compound=comp, TyreLife=float(in_stint), LapNumber=lap,
                                     LapTimeS=mean + 0.35 * rng.standard_t(6),
                                     TotalLaps=total, is_clean=True))
    truth = {"fuel": fuel, "deg": deg, "deg_global": deg_global, "offsets": offsets,
             "off_rc": off_rc, "circuit_eff": circuit_eff, "season_eff": season_eff,
             "circuit_season_eff": cs_eff,
             "race_keys": [(y, k + 1) for y, k in specs], "years": years, "evo_amp": evo_amp}
    return pd.DataFrame(rows), truth


# --------------------------------------------------------------------------- #
# Data preparation
# --------------------------------------------------------------------------- #
def prepare_model_data(laps: pd.DataFrame, years: list[int] | None = None,
                       max_races: int | None = None, max_circuits: int | None = None,
                       min_laps: int = 300, min_drivers: int = 10) -> dict:
    """Turn the cleaned lap table into the index arrays the model needs.

    ``max_circuits`` keeps every selected season of the circuits seen in the most seasons
    (what the circuit and season effects need). ``max_races`` instead spreads a fixed number
    of races across the calendar.
    """
    d = laps[laps["is_clean"]] if "is_clean" in laps else laps
    d = d[d["Compound"].isin(COMP_INDEX)]
    if years:
        d = d[d["Year"].isin(years)]
    g = d.groupby(["Year", "Round"])
    ok = g.size().ge(min_laps) & g["Driver"].nunique().ge(min_drivers)
    keys = [tuple(k) for k in ok[ok].index]
    if not keys:
        raise ValueError("No race has enough usable laps for the model")

    has_loc = "Location" in d
    loc_of = d.groupby(["Year", "Round"])["Location"].first() if has_loc else None
    if max_circuits:
        if not has_loc:
            raise ValueError("max_circuits needs a Location column")
        kd = pd.DataFrame({"Location": [loc_of.loc[k] for k in keys], "Year": [k[0] for k in keys]})
        counts = kd.groupby("Location")["Year"].nunique().sort_values(ascending=False, kind="stable")
        chosen = set(counts.index[:max_circuits])
        keys = [k for k, loc in zip(keys, kd["Location"]) if loc in chosen]
    elif max_races and len(keys) > max_races:   # spread the picks across the calendar
        pick = np.linspace(0, len(keys) - 1, max_races).round().astype(int)
        keys = [keys[i] for i in pick]
    d = d.merge(pd.DataFrame(keys, columns=["Year", "Round"]), on=["Year", "Round"]).copy()

    pos = {k: i for i, k in enumerate(keys)}
    race_idx = np.array([pos[(y, r)] for y, r in zip(d["Year"], d["Round"])])
    comp_idx = d["Compound"].map(COMP_INDEX).to_numpy()
    race_key = d["Year"].astype(str) + "|" + d["Round"].astype(str)
    driver_idx = pd.factorize(race_key + "|" + d["Driver"].astype(str))[0]
    stint_idx = pd.factorize(race_key + "|" + d["Driver"].astype(str) + "|" + d["Stint"].astype(str))[0]

    by_race = d.groupby(["Year", "Round"])
    y = (d["LapTimeS"] - by_race["LapTimeS"].transform("mean")).to_numpy(float)
    lapc = (d["LapNumber"] - by_race["LapNumber"].transform("mean")).to_numpy(float)
    wear = (d["TyreLife"] - 1).to_numpy(float)

    present = np.zeros((len(keys), 3), dtype=bool)
    present[race_idx, comp_idx] = True
    names = by_race["EventName"].first() if "EventName" in d else None
    labels = [f"{y_} {names.loc[(y_, r_)]}" if names is not None else f"{y_} R{r_}" for y_, r_ in keys]

    circuit_names = [loc_of.loc[k] if has_loc else f"{k[0]}-{k[1]}" for k in keys]
    circuit_of_race = pd.factorize(pd.Series(circuit_names))[0]
    season_labels = sorted({k[0] for k in keys})
    season_of_race = np.array([season_labels.index(k[0]) for k in keys])
    # Circuit x season interaction index for each race
    circuit_season_of_race = circuit_of_race * len(season_labels) + season_of_race
    # n_circuit * n_season: every (circuit, season) pair gets its own interaction level.
    # Must be the full product, or circuit_season_z is indexed out of bounds and the
    # reshape in build_model fails on every multi-season fit.
    n_circuit_season = (int(circuit_of_race.max()) + 1) * len(season_labels)
    return {"y": y, "lapc": lapc, "lapc2": lapc ** 2, "wear": wear, "race_idx": race_idx,
            "comp_idx": comp_idx,
            "driver_idx": driver_idx, "stint_idx": stint_idx, "n_race": len(keys),
            "n_driver": int(driver_idx.max()) + 1, "n_stint": int(stint_idx.max()) + 1,
            "present": present, "race_labels": labels, "race_keys": keys,
            "circuit_of_race": circuit_of_race, "n_circuit": int(circuit_of_race.max()) + 1,
            "circuit_names": circuit_names, "season_of_race": season_of_race,
            "n_season": len(season_labels), "season_labels": season_labels,
            "circuit_season_of_race": circuit_season_of_race, "n_circuit_season": n_circuit_season}


# --------------------------------------------------------------------------- #
# The PyMC model
# --------------------------------------------------------------------------- #
def build_model(data: dict, fuel_mean: float = -0.05, fuel_sd: float = 0.015,
                centered_groups: bool = False, curvature: bool = False):
    """``centered_groups=True`` uses the centred parameterisation for driver and stint
    effects. Non-centred (the default) suits groups with little data each; centred often
    samples better when every group has many laps, as stints and drivers do here.

    ``curvature=True`` adds a per-race quadratic lap term. Track evolution is strongest early
    in a race, and soft stints are early, so a purely linear lap term can leak track evolution
    into the compound pace offsets (real data put the soft offset near zero, which is
    physically implausible)."""
    import pymc as pm
    import pytensor.tensor as pt

    nr, ri, ci = data["n_race"], data["race_idx"], data["comp_idx"]
    with pm.Model() as model:
        # Fuel burn + track evolution (s per lap), partially pooled across races.
        mu_fuel = pm.Normal("mu_fuel", fuel_mean, fuel_sd)
        sd_fuel = pm.HalfNormal("sd_fuel", 0.02)
        fuel = mu_fuel + sd_fuel * pm.Normal("fuel_z", 0, 1, shape=nr)

        base = pm.Normal("base", 0, 1.5, shape=nr)

        # Compound pace at zero wear, relative to HARD (soft/medium expected faster).
        off_soft_mu = pm.Normal("off_soft_mu", -0.5, 0.4)
        off_med_mu = pm.Normal("off_med_mu", -0.25, 0.3)
        sd_off = pm.HalfNormal("sd_off", 0.3)
        off_z = pm.Normal("off_z", 0, 1, shape=(nr, 2))
        off_rc = pt.concatenate(
            [pt.stack([off_soft_mu, off_med_mu])[None, :] + sd_off * off_z, pt.zeros((nr, 1))], axis=1)

        # Degradation (s per lap of wear): positive, ordered soft >= medium >= hard.
        log_hard = pm.Normal("log_deg_hard", np.log(0.045), 0.6)
        inc_med = pm.HalfNormal("inc_med", 0.5)
        inc_soft = pm.HalfNormal("inc_soft", 0.5)
        mu_log_deg = pt.stack([log_hard + inc_med + inc_soft, log_hard + inc_med, log_hard])
        pm.Deterministic("deg_global", pt.exp(mu_log_deg))

        tau_circuit = pm.HalfNormal("tau_circuit", 0.4)     # circuit effect, shared across seasons
        circuit = pm.Normal("circuit_z", 0, 1, shape=data["n_circuit"])
        tau_season = pm.HalfNormal("tau_season", 0.3)       # season effect, shared across circuits
        season = pm.Normal("season_z", 0, 1, shape=data["n_season"])
        # Circuit x season interaction: allows each circuit to have its own season trend
        tau_circuit_season = pm.HalfNormal("tau_circuit_season", 0.25)
        circuit_season = pm.Normal("circuit_season_z", 0, 1, shape=data["n_circuit_season"])
        tau_race = pm.HalfNormal("tau_race", 0.3)           # what is left for this particular race
        race_z = pm.Normal("race_z", 0, 1, shape=nr)
        tau_rc = pm.HalfNormal("tau_rc", 0.3)
        rc_z = pm.Normal("rc_z", 0, 1, shape=(nr, 3))
        shift = (tau_circuit * circuit[data["circuit_of_race"]]
                 + tau_season * season[data["season_of_race"]]
                 + tau_circuit_season * circuit_season[data["circuit_season_of_race"]]
                 + tau_race * race_z)
        deg = pm.Deterministic("deg", pt.exp(mu_log_deg[None, :] + shift[:, None] + tau_rc * rc_z))
        pm.Deterministic("deg_season", pt.exp(mu_log_deg[None, :] + (tau_season * season)[:, None]))
        # Circuit x season degradation for inspection
        cs_shift = (tau_circuit * circuit[:, None]
                    + tau_season * season[None, :]
                    # pytensor's reshape takes the shape as ONE tuple argument,
                    # not one argument per dimension.
                    + tau_circuit_season * circuit_season.reshape((data["n_circuit"], data["n_season"])))
        pm.Deterministic("deg_circuit_season", pt.exp(mu_log_deg[None, :] + cs_shift[:, :, None]))

        # Driver-in-race and driver-stint intercepts.
        sd_driver = pm.HalfNormal("sd_driver", 0.7)
        sd_stint = pm.HalfNormal("sd_stint", 0.3)
        if centered_groups:
            driver = pm.Normal("driver", 0, sd_driver, shape=data["n_driver"])
            stint = pm.Normal("stint", 0, sd_stint, shape=data["n_stint"])
        else:
            driver = sd_driver * pm.Normal("driver_z", 0, 1, shape=data["n_driver"])
            stint = sd_stint * pm.Normal("stint_z", 0, 1, shape=data["n_stint"])

        mu = (base[ri] + driver[data["driver_idx"]] + stint[data["stint_idx"]]
              + fuel[ri] * data["lapc"] + off_rc[ri, ci] + deg[ri, ci] * data["wear"])
        if curvature:
            curv_mu = pm.Normal("curv_mu", 0, 0.002)
            sd_curv = pm.HalfNormal("sd_curv", 0.002)
            curv = curv_mu + sd_curv * pm.Normal("curv_z", 0, 1, shape=nr)
            mu = mu + curv[ri] * data["lapc2"]

        sigma = pm.HalfNormal("sigma", 0.5)
        nu = pm.Deterministic("nu", pm.Exponential("nu_m2", 1 / 10) + 2)
        pm.StudentT("lap_time", nu=nu, mu=mu, sigma=sigma, observed=data["y"])
    return model
