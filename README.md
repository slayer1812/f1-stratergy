# f1-stratergy
<<<<<<< HEAD
# f1strat: a probabilistic pit-strategy simulator for Formula 1

A data pipeline, a hierarchical Bayesian tyre-degradation model and a Monte Carlo strategy
simulator, built on free lap-by-lap data (2023 to 2025) and tested against a **held-out season**.

> Independent project, not affiliated with Formula 1 or Pirelli. Data: [OpenF1](https://openf1.org).

## Headline findings

* **Tyre degradation is estimable; compound pace is not.** Across 18 races (6 circuits x 3 seasons),
  typical degradation is soft 0.058, medium 0.049, hard 0.037 s per lap of wear (90% intervals
  0.039-0.083, 0.034-0.068, 0.026-0.051). Soft minus hard is 0.021 s/lap [0.009, 0.039].
  How much faster a *fresh* soft is than a fresh hard is **not identified by lap times**: on three
  separate real-data fits the model put it at about zero (-0.002, -0.094 and -0.007 s, each with an
  interval spanning zero), which is physically implausible. So the simulator treats it as an explicit
  assumption and sweeps it.
* **Circuits differ more than seasons.** After controlling for circuit, season-level hard degradation is
  0.035 (2023), 0.040 (2024), 0.034 (2025) with overlapping intervals. An apparent "2025 is easier on
  tyres" effect disappeared once circuit mix was accounted for.
* **The simulator reproduces teams' stop windows on a held-out season.** The degradation model was fitted
  on 2023-24 only. For 2025 races at six circuits, the best strategy teams actually ran lands within
  0.5 s of the simulator's optimum at five of them, for some plausible assumption (table below).
* **No single setting explains all six circuits, and Catalunya fails.** The data cannot separate "softs
  are only slightly faster" from "tyres wear faster than predicted", and the circuits disagree on which
  is true. At Catalunya 2025, finishers made 3-5 stops that the model rates poorly under almost every
  assumption.
* **Safety-car rates barely differ between circuits.** Counts per circuit are statistically
  indistinguishable from chance (chi-square 31.9, 23 df, p = 0.10), so rates are shrunk toward the
  overall 0.61 per race by an amount estimated from the data (about 10 races' worth).

## Held-out test: 2025 races, model fitted on 2023-24

Soft advantage = how much faster a fresh soft is than a fresh hard (not identified; swept).
Wear multiplier = degradation relative to the model's prediction. "Compatible" = the best strategy teams
ran is within 0.5 s of the simulator's best, with the 2025 safety-car laps replayed.

| Circuit | Finishers on softs | Compatible assumptions |
|---|---|---|
| Austin | 15 of 16 | advantage >= 0.3-0.4 s, wear <= 1.0x |
| Las Vegas | 0 of 11 | advantage <= 0.4 s at wear up to 2x; or 0.5 s at 1.25-1.5x |
| Baku | 0 of 15 | advantage <= 0.2 s at wear up to 1.5x; 0.3 s at >= 1.0x; 0.4 s at 1.25-2.0x |
| Jeddah | 0 of 13 | advantage <= 0.1 s at any wear; 0.2 s at >= 1.0x; 0.3 s at >= 1.5x |
| Hungaroring | 0 of 9 | weakly informative: most cells with advantage <= 0.3 s fit |
| Catalunya | 17 of 17 | one cell only (0.6 s, 2.0x); a fragile fit |

This is a plausibility check, not proof: nobody can observe what a different strategy would have done in
the same race, and the best-matching assumption was chosen per circuit.

## How it works

```mermaid
flowchart LR
  A[OpenF1 API] --> B[ingest: laps, stints, pit, race control, weather]
  B --> C[clean: flag every lap with an exclusion reason]
  C --> D[Bayesian degradation model, PyMC]
  C --> E[pit loss and safety-car rates per circuit]
  D --> F[Monte Carlo strategy simulator]
  E --> F
  F --> G[ranking, sensitivity sweeps, held-out comparison]
```

**Cleaning** keeps every lap and assigns an exclusion reason: lap 1, in/out laps, non-dry tyres,
any yellow/VSC/safety car/red flag (track status is rebuilt from race-control messages), deleted laps,
and slow laps (above 107% of the race median).

**Model** (`src/f1strat/model.py`). Lap time = race and driver and stint intercepts + a fuel/track-evolution
slope (partially pooled, with a curvature term) + compound pace offset + degradation x tyre wear, with
Student-t noise. Log-degradation = compound mean + circuit effect + season effect + race effect + noise,
so degradation is positive and ordered soft >= medium >= hard.

**Simulator** (`src/f1strat/strategy.py`). Race time = sum over laps of (compound pace + degradation x
wear) + pit loss per stop. Fuel burn and track evolution are identical for every strategy and drop out.
All strategies see the same random draws (degradation, compound pace, pit loss, safety cars), and the
real race's neutralised laps can be replayed. Reports expected regret and the sensitivity of the ranking
to the assumed soft advantage and degradation level.

## Validation

* **Parameter recovery on simulated races** (`scripts/fit_bayes.py --simulate`): truth inside the 90%
  interval for 89-97% of race-compounds. Adding unmodelled nonlinear track evolution made the compound
  pace estimates miss the truth (coverage fell to 75%); the curvature term fixed that in simulation.
* **Sampling health on real data:** 0 divergences, max R-hat 1.004, minimum effective sample size 1,342
  (18-race fit). A prior sensitivity check on six 2024 races (fuel prior moved from -0.04 to -0.06 s/lap)
  barely moved the posterior (about -0.062 to -0.065).
* **Measured inputs:** green-flag pit loss from 1,554 stops (median 22.2 s; 18.2 s at Spa to 28.1 s at
  Imola); 43 safety-car, 30 VSC and 7 red-flag periods across 70 races.

## Limitations

* Compound pace is an assumption, not a result (see above). Strategy rankings that depend on it are
  reported as sensitivity tables, not as recommendations.
* Degradation is linear in wear (no performance cliff); stint lengths are capped at what teams actually ran.
* The residual noise is very heavy-tailed: the Student-t degrees-of-freedom parameter sits at its lower
  prior bound (about 2.3), a sign of unmodelled outliers.
* No traffic, undercut/overcut, driver or car differences; red flags are not simulated (only 7 in 70 races).
* The degradation model is fitted on 6 circuits; pit loss and safety-car rates use all three seasons, so the
  2025 test has a small information leak.
* Race finishing order is not in the data, so strategies are compared against those teams ran, not against
  winners.
* Catalunya 2025 is an unexplained failure. Per-race fits suggest tyre wear there rose between 2023 and
  2024 and stayed high; the model, trained on 2023-24, averages the two years. A circuit-by-season term is
  the obvious next step.

## Reproduce

```bash
pip install -e ".[dev,bayes]"
pytest

python -m f1strat.pipeline --start 2023 --end 2025          # download and clean (free API: slow, cached)
python scripts/measure_race_inputs.py                       # pit loss, safety-car rates
python scripts/fit_bayes.py --years 2023 2024 --max-circuits 6 --centered --target-accept 0.97 --curvature
python scripts/recommend_strategy.py --circuit "Las Vegas" --year 2025 --replay --grid \
    --posterior data/processed/posterior_<name>.npz
```

The OpenF1 free tier allows 30 requests per minute, so the first download takes a while; responses are
cached. Fitting 12 races takes roughly 10-20 minutes on a laptop.

## Layout

```
src/f1strat/   ingest.py, clean.py, pipeline.py, model.py, diagnostics.py, race_inputs.py, strategy.py
scripts/       explore.py, baseline_model.py, fit_all_races.py, fit_bayes.py,
               measure_race_inputs.py, recommend_strategy.py
tests/         unit tests for cleaning, ingestion, model data, diagnostics, race inputs, strategy
```
=======
# f1-stratergy
>>>>>>> 03768c20d86edc0503ead4ad492cc571a754c2e9
