"""Monte Carlo pit strategy simulator.

Total race time for one car is a sum of terms, and only some of them depend on the strategy:

    time = sum over laps [ compound_offset + degradation * wear ]   (green laps only)
         + sum over stops [ pit_loss * (cheaper if under a safety car / VSC) ]

The fuel burn and track evolution terms are the same for every strategy and drop out, which
is why the model never needs a driver or car pace. Every strategy is evaluated on the SAME
random draws (degradation, compound pace, pit loss, safety cars), so differences between
strategies are not blurred by luck.

Known simplifications (state them in the write-up):
* degradation is linear in wear, so there is no performance cliff. ``max_stint`` limits
  stints to lengths actually seen in races to stop the model extrapolating;
* no traffic, undercuts, tyre warm-up or driver differences;
* red flags (free tyre changes) are not simulated: only 7 occurred in 70 races;
* compound pace (how much faster a fresh soft is than a fresh hard) is NOT identified by
  the data, so it is an explicit assumption drawn from a range, never a fitted number.
"""
from __future__ import annotations

import itertools
from collections import Counter
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from .model import COMP_INDEX, COMPOUNDS

Strategy = tuple  # ((compound, laps), (compound, laps), ...)


@dataclass(frozen=True)
class Assumptions:
    """Things the data cannot pin down. Change them and see whether the ranking survives."""
    soft_adv: tuple[float, float] = (0.3, 0.7)     # s a fresh soft is faster than a fresh hard
    medium_adv: tuple[float, float] = (0.1, 0.4)   # same for a fresh medium
    sc_pit_factor: float = 0.5                     # share of the normal pit loss under a safety car
    vsc_pit_factor: float = 0.65
    sc_wear: float = 0.3                           # tyre wear per lap while neutralised
    vsc_wear: float = 0.5


@dataclass
class Posterior:
    """Degradation posterior draws exported by scripts/fit_bayes.py."""
    mu_log_deg: np.ndarray            # (S, 3) soft, medium, hard
    tau_circuit: np.ndarray
    tau_season: np.ndarray
    tau_race: np.ndarray
    tau_rc: np.ndarray
    circuit_z: np.ndarray             # (S, n_circuit)
    season_z: np.ndarray              # (S, n_season)
    # Circuit x season interaction (optional, added in v0.3+)
    tau_circuit_season: np.ndarray | None = None
    circuit_season_z: np.ndarray | None = None  # (S, n_circuit_season)
    circuit_names: list[str] = field(default_factory=list)
    season_labels: list[int] = field(default_factory=list)

    @classmethod
    def load(cls, path) -> "Posterior":
        d = np.load(path)
        return cls(d["mu_log_deg"], d["tau_circuit"], d["tau_season"], d["tau_race"], d["tau_rc"],
                   d["circuit_z"], d["season_z"],
                   d["tau_circuit_season"] if "tau_circuit_season" in d else None,
                   d["circuit_season_z"] if "circuit_season_z" in d else None,
                   [str(x) for x in d["circuit_names"]],
                   [int(x) for x in d["season_labels"]])

    def sample_deg(self, n: int, rng: np.random.Generator, circuit: str | None = None,
                   season: int | None = None) -> np.ndarray:
        """Degradation draws (n, 3) for a race. A circuit or season that was not in the fit
        (for example a held-out season) gets a fresh draw from the population instead."""
        i = rng.integers(0, len(self.tau_race), n)
        if circuit in self.circuit_names:
            c = self.tau_circuit[i] * self.circuit_z[i, self.circuit_names.index(circuit)]
        else:
            c = self.tau_circuit[i] * rng.normal(size=n)
        if season in self.season_labels:
            s = self.tau_season[i] * self.season_z[i, self.season_labels.index(season)]
        else:
            s = self.tau_season[i] * rng.normal(size=n)
        # Circuit x season interaction
        cs = 0.0
        if self.tau_circuit_season is not None and self.circuit_season_z is not None:
            if circuit in self.circuit_names and season in self.season_labels:
                ci = self.circuit_names.index(circuit)
                si = self.season_labels.index(season)
                cs_idx = ci * len(self.season_labels) + si
                cs = self.tau_circuit_season[i] * self.circuit_season_z[i, cs_idx]
            else:
                cs = self.tau_circuit_season[i] * rng.normal(size=n)
        race = self.tau_race[i] * rng.normal(size=n)
        rc = self.tau_rc[i, None] * rng.normal(size=(n, 3))
        return np.exp(self.mu_log_deg[i] + (c + s + cs + race)[:, None] + rc)


def sample_offsets(n: int, rng: np.random.Generator, a: Assumptions) -> np.ndarray:
    """Compound pace at zero wear relative to HARD, (n, 3) seconds, from the assumed ranges."""
    soft = rng.uniform(*a.soft_adv, n)
    medium = np.minimum(rng.uniform(*a.medium_adv, n), soft)    # a medium is never faster than a soft
    return np.column_stack([-soft, -medium, np.zeros(n)])


@dataclass
class Neutral:
    """Per draw and lap: is the race neutralised, pit cost multiplier, tyre wear per lap."""
    neutral: np.ndarray    # (N, L) bool
    pit_factor: np.ndarray  # (N, L)
    wear: np.ndarray       # (N, L)


def no_neutralisation(n: int, total_laps: int) -> Neutral:
    return Neutral(np.zeros((n, total_laps), bool), np.ones((n, total_laps)), np.ones((n, total_laps)))


def sample_neutralisation(n: int, total_laps: int, rates: dict, rng: np.random.Generator,
                          a: Assumptions) -> Neutral:
    """Safety car and VSC periods. ``rates`` maps 'SC' / 'VSC' to (periods per race, mean laps)."""
    out = no_neutralisation(n, total_laps)
    for kind, pit_f, wear_f in (("SC", a.sc_pit_factor, a.sc_wear), ("VSC", a.vsc_pit_factor, a.vsc_wear)):
        rate, mean_laps = rates.get(kind, (0.0, 1.0))
        counts = rng.poisson(rate, n)
        for j in range(int(counts.max()) if n else 0):
            rows = np.where(counts > j)[0]
            starts = rng.integers(2, max(3, total_laps - 2), len(rows))       # 1-indexed lap
            lengths = 1 + rng.poisson(max(mean_laps - 1.0, 0.0), len(rows))
            for row, st, ln in zip(rows, starts, lengths):
                lo, hi = int(st) - 1, min(total_laps, int(st) - 1 + int(ln))
                out.neutral[row, lo:hi] = True
                out.pit_factor[row, lo:hi] = np.minimum(out.pit_factor[row, lo:hi], pit_f)
                out.wear[row, lo:hi] = np.minimum(out.wear[row, lo:hi], wear_f)
    return out


def replay_neutralisation(n: int, total_laps: int, race_laps: pd.DataFrame, a: Assumptions,
                          min_share: float = 0.3) -> Neutral:
    """The safety car / VSC laps of the race that ACTUALLY happened, identical in every draw.

    A lap number counts as neutralised when at least ``min_share`` of the cars that completed it
    were flagged, which ignores the extra lap or two that lapped cars add at each end.
    Use this to ask 'given what really happened, which strategy would have been best?'.
    """
    out = no_neutralisation(n, total_laps)
    share = lambda col: race_laps.groupby("LapNumber")[col].mean()          # noqa: E731
    sc, vsc = share("is_sc"), share("is_vsc")
    for lap in range(1, total_laps + 1):
        is_sc = lap in sc.index and sc[lap] >= min_share
        is_vsc = lap in vsc.index and vsc[lap] >= min_share
        if is_sc or is_vsc:
            pit_f, wear_f = (a.sc_pit_factor, a.sc_wear) if is_sc else (a.vsc_pit_factor, a.vsc_wear)
            out.neutral[:, lap - 1] = True
            out.pit_factor[:, lap - 1] = pit_f
            out.wear[:, lap - 1] = wear_f
    return out


# --------------------------------------------------------------------------- #
# Strategies
# --------------------------------------------------------------------------- #
def enumerate_strategies(total_laps: int, max_stops: int = 2, min_stint: int = 8, step: int = 3,
                         compounds=COMPOUNDS, max_stint: dict | None = None) -> list[Strategy]:
    """All 1..max_stops stop strategies on a grid of pit laps, using at least two different
    compounds (the dry-race rule) and keeping each stint within [min_stint, max_stint[compound]]."""
    out = []
    grid = range(min_stint, total_laps - min_stint + 1, step)
    for stops in range(1, max_stops + 1):
        for pits in itertools.combinations(grid, stops):
            if any(b - a < min_stint for a, b in zip(pits, pits[1:])):
                continue
            lengths = [int(x) for x in np.diff([0, *pits, total_laps])]
            for seq in itertools.product(compounds, repeat=stops + 1):
                if len(set(seq)) < 2:
                    continue
                if max_stint and any(n > max_stint.get(c, 10 ** 9) for c, n in zip(seq, lengths)):
                    continue
                out.append(tuple(zip(seq, lengths)))
    return out


def describe(strategy: Strategy) -> str:
    return " | ".join(f"{c[0]}{n}" for c, n in strategy)


def _arrays(strategy: Strategy, total_laps: int):
    comp = np.empty(total_laps, int)
    start = np.empty(total_laps, int)
    pits, pos = [], 0
    for compound, n in strategy:
        comp[pos:pos + n] = COMP_INDEX[compound]
        start[pos:pos + n] = pos
        pos += n
        pits.append(pos)               # the stop happens at the end of this lap (the in-lap)
    if pos != total_laps:
        raise ValueError(f"strategy {describe(strategy)} covers {pos} laps, race has {total_laps}")
    return comp, start, pits[:-1]


def simulate_times(strategies: list[Strategy], total_laps: int, deg: np.ndarray, off: np.ndarray,
                   pit_loss: np.ndarray, neutral: Neutral) -> np.ndarray:
    """Relative race time, shape (n_strategies, n_draws). Only strategy-dependent terms are summed."""
    n = deg.shape[0]
    cum = np.cumsum(neutral.wear, axis=1) - neutral.wear      # wear accrued before each lap
    green = ~neutral.neutral
    out = np.empty((len(strategies), n))
    for si, strat in enumerate(strategies):
        comp, start, pits = _arrays(strat, total_laps)
        wear = cum - cum[:, start]                            # resets at every stop
        t = ((off[:, comp] + deg[:, comp] * wear) * green).sum(axis=1)
        for p in pits:
            t = t + pit_loss * neutral.pit_factor[:, p - 1]
        out[si] = t
    return out


def rank_strategies(times: np.ndarray, strategies: list[Strategy], used: Counter | None = None) -> pd.DataFrame:
    """Expected time and regret (vs the best strategy on the same draw) for each strategy."""
    best = times.min(axis=0)
    regret = times - best
    mean = times.mean(axis=1)
    df = pd.DataFrame({
        "strategy": [describe(s) for s in strategies],
        "stops": [len(s) - 1 for s in strategies],
        "mean_vs_best_s": mean - mean.min(),
        "regret_mean_s": regret.mean(axis=1),
        "regret_p90_s": np.percentile(regret, 90, axis=1),
        "prob_best": np.bincount(times.argmin(axis=0), minlength=len(strategies)) / times.shape[1],
        "used_by": [(used or {}).get(s, 0) for s in strategies],
    })
    return df.sort_values("regret_mean_s").reset_index(drop=True)


def actual_strategies(race_laps: pd.DataFrame, total_laps: int, min_stint: int = 5) -> Counter:
    """Dry strategies of the drivers who completed every lap, from the raw lap table.

    Strategies with a stint shorter than ``min_stint`` laps are skipped: a 1-2 lap stint is
    almost always an incident (lap-1 damage, a penalty), not a strategic choice.
    """
    used = Counter()
    for _, g in race_laps.groupby("Driver"):
        if g["LapNumber"].max() < total_laps:
            continue
        stints = (g.sort_values("LapNumber").groupby("Stint")
                  .agg(first=("LapNumber", "min"), last=("LapNumber", "max"),
                       compound=("Compound", lambda s: s.dropna().mode().iloc[0] if s.notna().any() else None)))
        if stints["compound"].isna().any() or not stints["compound"].isin(COMP_INDEX).all():
            continue                                         # wet tyres or missing data
        lengths = (stints["last"] - stints["first"] + 1).astype(int)
        if int(lengths.sum()) != total_laps or len(stints) < 2 or lengths.min() < min_stint:
            continue
        used[tuple(zip(stints["compound"], (int(x) for x in lengths)))] += 1
    return used


def sweep_soft_advantage(strategies: list[Strategy], total_laps: int, deg: np.ndarray, pit_loss: np.ndarray,
                         neutral: Neutral, used: Counter, advantages, medium_ratio: float = 0.5) -> pd.DataFrame:
    """Re-rank on the SAME draws for a range of fixed soft advantages (s a fresh soft is faster than a
    fresh hard; the medium gets ``medium_ratio`` of it). Shows where the recommendation flips."""
    n = deg.shape[0]
    has_soft = np.array([any(c == "SOFT" for c, _ in st) for st in strategies])
    rows = []
    for adv in advantages:
        off = np.tile([-adv, -adv * medium_ratio, 0.0], (n, 1))
        times = simulate_times(strategies, total_laps, deg, off, pit_loss, neutral)
        table = rank_strategies(times, strategies, used)
        best = table.iloc[0]
        real = table[table["used_by"] > 0]
        prob = np.bincount(times.argmin(axis=0), minlength=len(strategies)) / n
        rows.append({
            "soft_adv_s": adv, "best": best["strategy"], "best_uses_soft": bool("S" in best["strategy"]),
            "p_best_is_a_soft_plan": float(prob[has_soft].sum()),
            "best_real": real.iloc[0]["strategy"] if len(real) else "",
            "real_gap_s": float(real["regret_mean_s"].iloc[0] - best["regret_mean_s"]) if len(real) else np.nan})
    return pd.DataFrame(rows)


def sweep_degradation_scale(strategies: list[Strategy], total_laps: int, deg: np.ndarray, off: np.ndarray,
                            pit_loss: np.ndarray, neutral: Neutral, used: Counter, scales) -> pd.DataFrame:
    """Multiply every degradation draw by a factor and re-rank on the SAME draws.

    Answers 'how much faster would tyres have to wear for the strategies teams really ran to be
    optimal?'. Higher wear favours more stops, so a 3-4 stop race pushes the implied factor up."""
    rows = []
    for k in scales:
        table = rank_strategies(simulate_times(strategies, total_laps, deg * k, off, pit_loss, neutral),
                                strategies, used)
        best = table.iloc[0]
        real = table[table["used_by"] > 0]
        rows.append({"deg_scale": k, "best": best["strategy"], "best_stops": int(best["stops"]),
                     "best_real": real.iloc[0]["strategy"] if len(real) else "",
                     "real_stops": int(real.iloc[0]["stops"]) if len(real) else -1,
                     "real_gap_s": float(real["regret_mean_s"].iloc[0] - best["regret_mean_s"]) if len(real) else np.nan})
    return pd.DataFrame(rows)


def sweep_grid(strategies: list[Strategy], total_laps: int, deg: np.ndarray, pit_loss: np.ndarray,
               neutral: Neutral, used: Counter, advantages, scales, medium_ratio: float = 0.5) -> pd.DataFrame:
    """Both unknowns at once: the soft advantage and the degradation multiplier.

    A higher soft advantage and a lower degradation both make softs more attractive, so a
    one-at-a-time sweep cannot tell them apart. ``real_gap_s`` is the mean regret of the best
    strategy teams actually ran minus that of the model's best, in each (advantage, scale) cell."""
    n = deg.shape[0]
    real_idx = [i for i, s in enumerate(strategies) if used.get(s, 0) > 0]
    rows = []
    for adv in advantages:
        off = np.tile([-adv, -adv * medium_ratio, 0.0], (n, 1))
        for k in scales:
            times = simulate_times(strategies, total_laps, deg * k, off, pit_loss, neutral)
            regret = (times - times.min(axis=0)).mean(axis=1)
            b = int(regret.argmin())
            rows.append({"soft_adv_s": adv, "deg_scale": k, "best": describe(strategies[b]),
                         "best_stops": len(strategies[b]) - 1,
                         "real_gap_s": float(regret[real_idx].min() - regret[b]) if real_idx else np.nan})
    return pd.DataFrame(rows)
