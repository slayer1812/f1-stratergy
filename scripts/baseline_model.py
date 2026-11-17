"""Baseline tyre degradation model for ONE race (linear mixed-effects).

    python scripts/baseline_model.py --event Bahrain
    python scripts/baseline_model.py --event Monaco --year 2024
    python scripts/baseline_model.py --event Bahrain --year 2024 --fixed-fuel -0.05

Without --year the EARLIEST matching race in the data is used (e.g. Bahrain 2023).
--fixed-fuel pins the fuel effect (s per lap) instead of estimating it: a robustness
check, because a badly identified fuel term shifts every compound's degradation.

Needs:  pip install statsmodels matplotlib

    lap_time = intercept[compound]
             + fuel * lap_number            (fuel burn + track evolution)
             + deg[compound] * tyre_age     (the quantity we care about)
             + driver_effect                (random intercept: car/driver pace)
             + noise

Fuel and tyre age are tangled together inside a stint. The model can only pull them
apart because drivers pit on different laps, so the same tyre age occurs at
different race laps. The printed correlation tells you how hard that job is.
"""
from __future__ import annotations

import argparse
import re
from pathlib import Path

import matplotlib
import numpy as np
import pandas as pd

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

COLORS = {"SOFT": "#e8002d", "MEDIUM": "#f5c400", "HARD": "#7a7a7a"}
FORMULA = "LapTimeS ~ LapNumber + C(Compound) + C(Compound):TyreLife"
FORMULA_FIXED = "LapTimeS ~ C(Compound) + C(Compound):TyreLife"


def prepare(laps: pd.DataFrame, event: str, year: int | None = None,
            min_laps: int = 30) -> tuple[pd.DataFrame, str, dict]:
    """Select one race's usable laps and drop compounds with too few laps to fit."""
    d = laps[laps["is_clean"]]
    d = d[d["EventName"].str.contains(event, case=False, na=False)]
    if year is not None:
        d = d[d["Year"] == year]
    if d.empty:
        raise SystemExit(f"No usable laps for an event matching '{event}'")
    key = d.sort_values(["Year", "Round"])[["Year", "Round"]].iloc[0]
    d = d[(d["Year"] == key["Year"]) & (d["Round"] == key["Round"])].copy()
    name = f"{d['EventName'].iloc[0]} {int(key['Year'])}"

    counts = d["Compound"].value_counts()
    dropped = counts[counts < min_laps].to_dict()
    d = d[d["Compound"].isin(counts[counts >= min_laps].index)]
    return d, name, dropped


def fit(d: pd.DataFrame, fixed_fuel: float | None = None):
    import statsmodels.formula.api as smf  # imported here so prepare() is testable without it

    if fixed_fuel is None:
        formula, data = FORMULA, d
    else:  # remove a known fuel effect first, then fit tyre terms only
        formula = FORMULA_FIXED
        data = d.assign(LapTimeS=d["LapTimeS"] - fixed_fuel * d["LapNumber"])
    return smf.mixedlm(formula, data, groups=data["Driver"]).fit(reml=True)


def summarise(res, fixed_fuel: float | None = None) -> dict:
    ci = res.conf_int()
    out = {}
    print(f"\n{'term':<42}{'estimate':>10}{'95% CI':>20}")
    for term, est in res.fe_params.items():
        if term == "LapNumber":
            label = "fuel + track evolution (s/lap)"
        elif ":TyreLife" in term:
            comp = re.search(r"\[(?:T\.)?([A-Za-z]+)\]", term).group(1)
            label = f"degradation {comp} (s per lap of age)"
        else:
            continue
        lo, hi = ci.loc[term]
        out[label] = est
        print(f"{label:<42}{est:>10.3f}{f'[{lo:.3f}, {hi:.3f}]':>20}")
    if fixed_fuel is not None:
        print(f"Fuel effect FIXED at {fixed_fuel:+.3f} s/lap (not estimated)")
    print(f"\nDriver-to-driver SD (random intercept): {np.sqrt(float(res.cov_re.iloc[0, 0])):.2f} s")
    print(f"Residual SD (lap-to-lap noise):         {np.sqrt(res.scale):.2f} s")
    fuel = out.get("fuel + track evolution (s/lap)")
    if fuel is not None:
        # This term mixes fuel burn (about -0.03 to -0.06 s/lap on its own) with track
        # rubbering-in and cooling, so it can legitimately reach about -0.09.
        verdict = "plausible" if -0.09 <= fuel <= -0.02 else "CHECK: outside the plausible range"
        print(f"\nSanity check: fuel alone about -0.03 to -0.06, plus track evolution up to about -0.09 -> {verdict}")
    return out


def plot(res, d: pd.DataFrame, name: str, out_dir: Path,
         fixed_fuel: float | None = None) -> Path:
    fe = res.fe_params
    lap_coef = fe["LapNumber"] if "LapNumber" in fe.index else fixed_fuel
    re_map = {k: float(v.iloc[0]) for k, v in res.random_effects.items()}
    d = d.copy()
    # Strip fuel and driver effects, leaving intercept + tyre effect + noise.
    d["adj"] = d["LapTimeS"] - lap_coef * d["LapNumber"] - d["Driver"].map(re_map)

    fig, ax = plt.subplots(figsize=(8, 5))
    for comp, g in d.groupby("Compound"):
        c = COLORS.get(comp, "k")
        ax.scatter(g["TyreLife"], g["adj"], s=7, alpha=0.3, color=c)
        offset = fe.get(f"C(Compound)[T.{comp}]", 0.0)
        slope = next(v for k, v in fe.items() if ":TyreLife" in k and f"[{comp}]" in k.replace("T.", ""))
        x = np.linspace(g["TyreLife"].min(), g["TyreLife"].max(), 50)
        ax.plot(x, fe["Intercept"] + offset + slope * x, color=c, lw=2.5,
                label=f"{comp}: {slope:+.3f} s/lap")
    ax.set(xlabel="Tyre life (laps)", ylabel="Lap time with fuel and driver effects removed (s)",
           title=f"{name}: fitted tyre degradation"
                 + (f" (fuel fixed at {fixed_fuel:+.2f} s/lap)" if fixed_fuel is not None else ""))
    ax.legend()
    fig.tight_layout()
    out_dir.mkdir(parents=True, exist_ok=True)
    tag = "" if fixed_fuel is None else "_fixedfuel"
    path = out_dir / f"baseline_{''.join(ch if ch.isalnum() else '_' for ch in name)}{tag}.png"
    fig.savefig(path, dpi=150)
    return path


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--event", required=True)
    p.add_argument("--year", type=int, default=None)
    p.add_argument("--data-dir", type=Path, default=Path("data"))
    p.add_argument("--plots-dir", type=Path, default=Path("plots"))
    p.add_argument("--fixed-fuel", type=float, default=None,
                   help="fix the fuel effect in s per lap (e.g. -0.05) instead of estimating it")
    p.add_argument("--min-laps", type=int, default=30, help="drop compounds with fewer laps")
    args = p.parse_args()

    laps = pd.read_parquet(args.data_dir / "processed" / "laps_flagged.parquet")
    d, name, dropped = prepare(laps, args.event, args.year, args.min_laps)
    print(f"{name}: {len(d)} laps, {d['Driver'].nunique()} drivers, "
          f"compounds {d['Compound'].value_counts().to_dict()}")
    if dropped:
        print(f"Dropped compounds with < {args.min_laps} laps: {dropped}")
    print(f"Correlation of lap number and tyre age: {d['LapNumber'].corr(d['TyreLife']):.2f} "
          "(closer to 1 = fuel and tyre wear harder to separate)")

    res = fit(d, args.fixed_fuel)
    summarise(res, args.fixed_fuel)
    print(f"\nSaved {plot(res, d, name, args.plots_dir, args.fixed_fuel)}")


if __name__ == "__main__":
    main()
