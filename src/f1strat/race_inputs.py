"""Race-level inputs for the strategy simulator, measured from the cleaned laps.

* pit_stop_losses / pit_loss_by_circuit: time lost by a green-flag stop (in-lap + out-lap)
  compared with the driver's own pace on the surrounding clean laps.
* neutralisation_periods / neutralisation_rates: how often, and for how many laps, a race
  runs under the safety car, a virtual safety car or a red flag, per circuit.

Both take the table written by the pipeline (laps_flagged.parquet).
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def pit_stop_losses(laps: pd.DataFrame, window: int = 4, min_side: int = 2) -> pd.DataFrame:
    """One row per green-flag stop: loss = (in-lap + out-lap) - 2 * reference lap time.

    The reference is the median of the driver's clean laps in the ``window`` laps before
    the in-lap and after the out-lap, so a steady fuel burn and tyre change roughly cancel.
    At least ``min_side`` clean laps are required on EACH side; with laps from one side only
    the fuel effect would no longer cancel.
    Stops under any yellow, virtual safety car or safety car are skipped (they are cheaper).
    """
    rows = []
    for (year, rnd, driver), g in laps.groupby(["Year", "Round", "Driver"]):
        g = g.sort_values("LapNumber").set_index("LapNumber")
        t, clean = g["LapTimeS"], g["is_clean"]
        green = ~g["non_green"].astype(bool)
        loc = g["Location"].iloc[0] if "Location" in g else ""
        for n in g.index[g["InLap"].to_numpy(bool)]:
            m = n + 1
            if m not in g.index or not bool(g.loc[m, "OutLap"]):
                continue
            if not (green[n] and green[m]) or np.isnan(t[n]) or np.isnan(t[m]):
                continue
            before = [lap for lap in range(n - window, n) if lap in g.index and bool(clean[lap])]
            after = [lap for lap in range(m + 1, m + 1 + window) if lap in g.index and bool(clean[lap])]
            if len(before) < min_side or len(after) < min_side:
                continue
            ref = float(np.median([t[lap] for lap in before + after]))
            rows.append({"Year": year, "Round": rnd, "Location": loc, "Driver": driver,
                         "Lap": int(n), "loss": float(t[n] + t[m] - 2 * ref)})
    return pd.DataFrame(rows, columns=["Year", "Round", "Location", "Driver", "Lap", "loss"])


def pit_loss_by_circuit(stops: pd.DataFrame, clip: float = 10.0) -> pd.DataFrame:
    """Median pit loss per circuit; stops further than ``clip`` s from the median are dropped
    as slow stops, penalties or measurement errors. ``sd`` is a robust (MAD-based) spread."""
    out = []
    for loc, g in stops.groupby("Location"):
        med = g["loss"].median()
        kept = g[(g["loss"] - med).abs() <= clip]["loss"]
        mad = (kept - kept.median()).abs().median()
        out.append({"Location": loc, "n_stops": len(kept), "dropped": len(g) - len(kept),
                    "median_loss": kept.median(), "sd": 1.4826 * mad})
    return pd.DataFrame(out).sort_values("median_loss").reset_index(drop=True)


def neutralisation_periods(laps: pd.DataFrame) -> pd.DataFrame:
    """Runs of consecutive lap numbers under SC / VSC / red flag, per race.

    ``n_laps`` counts laps AFFECTED: the safety car window already includes one extra lap
    for the in-lap and restart, and lapped cars add up to about a lap at each end.
    """
    rows = []
    for (year, rnd), g in laps.groupby(["Year", "Round"]):
        total = int(g["TotalLaps"].iloc[0])
        loc = g["Location"].iloc[0] if "Location" in g else ""
        for kind, col in (("SC", "is_sc"), ("VSC", "is_vsc"), ("RED", "is_red")):
            start = prev = None
            for lap in [*np.sort(g.loc[g[col].astype(bool), "LapNumber"].unique()), None]:
                if start is not None and (lap is None or lap != prev + 1):
                    rows.append({"Year": year, "Round": rnd, "Location": loc, "kind": kind,
                                 "start_lap": int(start), "n_laps": int(prev - start + 1),
                                 "total_laps": total})
                    start = None
                if lap is not None:
                    start, prev = (lap, lap) if start is None else (start, lap)
    return pd.DataFrame(rows, columns=["Year", "Round", "Location", "kind", "start_lap",
                                       "n_laps", "total_laps"])


def estimate_prior_strength(counts: np.ndarray, races: np.ndarray,
                            floor: float = 0.5, cap: float = 50.0) -> float:
    """How many 'extra races at the overall rate' the data justify (Poisson-gamma, method of moments).

    If circuits differ no more than chance allows, the answer is large (rates are shrunk
    hard toward the overall rate); if they differ a lot, it is small.
    """
    counts, races = np.asarray(counts, float), np.asarray(races, float)
    lam = counts.sum() / races.sum()
    tau2 = np.mean((counts / races - lam) ** 2 - lam / races)
    if lam <= 0 or tau2 <= 1e-9:
        return cap
    return float(np.clip(lam / tau2, floor, cap))


def neutralisation_rates(laps: pd.DataFrame, periods: pd.DataFrame,
                         prior_races: float | None = None) -> pd.DataFrame:
    """Periods per race by circuit and kind, shrunk toward the all-circuit rate.

    With only three seasons per circuit, raw rates are very noisy (one extra safety car
    moves a circuit from 0.33 to 0.67 per race). The shrunk rate behaves like adding
    ``prior_races`` extra races at the global rate; by default that strength is estimated
    from how much the circuits really differ (see ``estimate_prior_strength``).
    """
    races = laps.groupby(["Year", "Round"])["Location"].first().reset_index()
    n_races = races.groupby("Location").size()
    rows = []
    for kind in ("SC", "VSC", "RED"):
        p = periods[periods["kind"] == kind]
        counts = p.groupby("Location").size().reindex(n_races.index, fill_value=0)
        global_rate = counts.sum() / n_races.sum()
        mean_laps = p["n_laps"].mean() if len(p) else float("nan")
        strength = (estimate_prior_strength(counts.to_numpy(float), n_races.to_numpy(float))
                    if prior_races is None else prior_races)
        for loc in n_races.index:
            rows.append({"Location": loc, "kind": kind, "races": int(n_races[loc]),
                         "periods": int(counts[loc]), "raw_rate": counts[loc] / n_races[loc],
                         "shrunk_rate": (counts[loc] + strength * global_rate) / (n_races[loc] + strength),
                         "global_rate": global_rate, "mean_laps": mean_laps, "prior_races": strength})
    return pd.DataFrame(rows)
