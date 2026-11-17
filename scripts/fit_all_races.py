"""Fit the baseline model to every race and collect the estimates.

    python scripts/fit_all_races.py                  # every race in the data
    python scripts/fit_all_races.py --year 2024

Writes plots/all_races.png and data/processed/baseline_by_race.csv.
This is the evidence for the hierarchical model: how much do the fuel term and
tyre degradation vary from track to track, and how noisy is a single-race fit?
Needs:  pip install statsmodels matplotlib
"""
from __future__ import annotations

import argparse
import sys
import warnings
from pathlib import Path

import matplotlib
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
import baseline_model as bm  # noqa: E402

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402


def estimates(res) -> dict:
    """Pull the numbers we care about out of a fitted model, without printing."""
    out = {"fuel": res.fe_params.get("LapNumber", np.nan),
           "resid_sd": float(np.sqrt(res.scale)),
           "driver_sd": float(np.sqrt(float(res.cov_re.iloc[0, 0])))}
    for term, val in res.fe_params.items():
        if ":TyreLife" in term:
            comp = term.split("[")[1].split("]")[0].replace("T.", "")
            out[f"deg_{comp}"] = val
    return out


def fit_race(laps: pd.DataFrame, key: tuple, min_laps: int, fit=bm.fit) -> dict:
    year, rnd = key
    sub = laps[(laps["Year"] == year) & (laps["Round"] == rnd)]
    row = {"Year": year, "Round": rnd, "EventName": sub["EventName"].iloc[0], "status": "ok"}
    d, _, _ = bm.prepare(sub, sub["EventName"].iloc[0], int(year), min_laps)
    row["n_laps"], row["n_compounds"] = len(d), d["Compound"].nunique()
    if len(d) < 300 or d["Driver"].nunique() < 10:
        return {**row, "status": "too little data"}
    row["lap_tyre_corr"] = d["LapNumber"].corr(d["TyreLife"])
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            row.update(estimates(fit(d)))
    except Exception as exc:
        row.update(status=f"fit failed: {str(exc)[:60]}")
    return row


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--year", type=int, default=None)
    p.add_argument("--data-dir", type=Path, default=Path("data"))
    p.add_argument("--plots-dir", type=Path, default=Path("plots"))
    p.add_argument("--min-laps", type=int, default=30)
    args = p.parse_args()

    laps = pd.read_parquet(args.data_dir / "processed" / "laps_flagged.parquet")
    laps = laps[laps["is_clean"]]
    if args.year:
        laps = laps[laps["Year"] == args.year]
    keys = sorted(laps[["Year", "Round"]].drop_duplicates().itertuples(index=False, name=None))
    rows = []
    for i, key in enumerate(keys, 1):
        r = fit_race(laps, key, args.min_laps)
        rows.append(r)
        print(f"[{i}/{len(keys)}] {r['Year']} R{r['Round']:<2} {r['EventName']:<28} {r['status']}")
    res = pd.DataFrame(rows)
    out_csv = args.data_dir / "processed" / "baseline_by_race.csv"
    res.to_csv(out_csv, index=False)

    ok = res[res["status"] == "ok"]
    cols = [c for c in ("fuel", "deg_SOFT", "deg_MEDIUM", "deg_HARD", "resid_sd") if c in ok]
    print(f"\n{len(ok)} of {len(res)} races fitted. Spread across races (s/lap, resid in s):")
    print(ok[cols].describe().loc[["count", "mean", "std", "min", "50%", "max"]].round(3).to_string())

    fig, (a1, a2) = plt.subplots(1, 2, figsize=(12, 4.5))
    a1.hist(ok["fuel"].dropna(), bins=15, color="#4477aa")
    a1.axvspan(-0.06, -0.03, alpha=0.15, color="green", label="fuel-only range")
    a1.set(xlabel="Fuel + track evolution (s/lap)", ylabel="Races", title="Lap-number effect by race")
    a1.legend()
    for i, comp in enumerate(["SOFT", "MEDIUM", "HARD"]):
        v = ok.get(f"deg_{comp}")
        if v is None:
            continue
        v = v.dropna()
        a2.scatter(np.random.default_rng(0).normal(i, 0.05, len(v)), v, s=18,
                   color=bm.COLORS[comp], alpha=0.8)
        a2.hlines(v.median(), i - 0.25, i + 0.25, color="k")
    a2.set_xticks(range(3), ["SOFT", "MEDIUM", "HARD"])
    a2.set(ylabel="Degradation (s per lap of age)", title="Degradation by race (line = median)")
    fig.tight_layout()
    args.plots_dir.mkdir(parents=True, exist_ok=True)
    fig.savefig(args.plots_dir / "all_races.png", dpi=150)
    print(f"\nSaved {out_csv} and {args.plots_dir / 'all_races.png'}")


if __name__ == "__main__":
    main()
