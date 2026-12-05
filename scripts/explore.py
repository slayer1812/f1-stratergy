"""Diagnostics + first plots for the cleaned lap data.

    python scripts/explore.py                  # first race in the data
    python scripts/explore.py --event Monaco   # pick a race by name

Needs matplotlib:  pip install matplotlib
Writes a PNG to ./plots and prints a data-quality report.
"""
from __future__ import annotations

import argparse
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

COLORS = {"SOFT": "#e8002d", "MEDIUM": "#f5c400", "HARD": "#7a7a7a"}
RACE = ["Year", "Round", "EventName"]


def diagnostics(laps: pd.DataFrame, manifest_path: Path) -> None:
    print(f"Races in data: {laps.groupby(['Year', 'Round']).ngroups}")
    if manifest_path.exists():
        m = pd.read_csv(manifest_path)
        failed = m[m["status"] == "failed"]
        print(f"Manifest: {len(m)} races, {len(failed)} failed")
        if len(failed):
            print(failed[["year", "round", "event", "error"]].to_string(index=False))

    print("\nWhat sits inside 'non_dry_compound':")
    nd = laps[laps["exclude_reason"] == "non_dry_compound"]
    print(nd["Compound"].fillna("MISSING").value_counts().to_string())

    print(f"\nLaps with unknown track status: {(laps['TrackStatus'].fillna('') == '').mean():.1%}")
    print(f"Laps with no weather:           {laps['TrackTemp'].isna().mean():.1%}")

    shares = pd.crosstab([laps[c] for c in RACE], laps["exclude_reason"], normalize="index").round(2)
    print("\nRaces with the lowest share of usable laps:")
    print(shares.sort_values("ok").head(6).to_string())
    for reason in ("non_green", "slow", "non_dry_compound"):
        if reason in shares:
            top = shares[reason].sort_values(ascending=False).head(3)
            print(f"\nHighest '{reason}' share:\n{top.to_string()}")

    print("\nUsable laps per compound:")
    print(laps[laps["is_clean"]]["Compound"].value_counts().to_string())


def plot_race(laps: pd.DataFrame, event: str | None, out_dir: Path) -> Path:
    clean = laps[laps["is_clean"]]
    if event:
        clean = clean[clean["EventName"].str.contains(event, case=False, na=False)]
        if clean.empty:
            raise SystemExit(f"No usable laps for an event matching '{event}'")
    key = clean.sort_values(["Year", "Round"])[["Year", "Round"]].iloc[0]
    race = clean[(clean["Year"] == key["Year"]) & (clean["Round"] == key["Round"])].copy()
    name = f"{race['EventName'].iloc[0]} {int(key['Year'])}"
    print(f"\nPlotting: {name} ({len(race)} usable laps)")

    # Remove fuel burn + track evolution crudely: subtract the field median of each lap.
    counts = race.groupby("LapNumber")["LapTimeS"].transform("count")
    race["delta"] = race["LapTimeS"] - race.groupby("LapNumber")["LapTimeS"].transform("median")
    race.loc[counts < 5, "delta"] = float("nan")

    fig, (a1, a2) = plt.subplots(1, 2, figsize=(14, 5))
    for (_, _), g in race.groupby(["Driver", "Stint"]):
        a1.plot(g["LapNumber"], g["LapTimeS"], color=COLORS.get(g["Compound"].iloc[0], "k"),
                lw=0.9, alpha=0.7)
    lo, hi = race["LapTimeS"].quantile([0.01, 0.99])
    a1.set_ylim(lo - 0.5, hi + 0.5)
    a1.set(xlabel="Lap number", ylabel="Lap time (s)", title="Raw pace: one line per driver stint")

    for comp, g in race.dropna(subset=["delta"]).groupby("Compound"):
        c = COLORS.get(comp, "k")
        a2.scatter(g["TyreLife"], g["delta"], s=6, alpha=0.25, color=c)
        med = g.groupby("TyreLife")["delta"].median()
        a2.plot(med.index, med.values, color=c, lw=2, label=comp)
    a2.axhline(0, color="k", lw=0.5)
    a2.set(xlabel="Tyre life (laps)", ylabel="Lap time minus field median for that lap (s)",
           title="Tyre effect, fuel/track evolution removed")
    a2.legend()
    fig.suptitle(name)
    fig.tight_layout()

    out_dir.mkdir(parents=True, exist_ok=True)
    safe = "".join(ch if ch.isalnum() else "_" for ch in name)
    path = out_dir / f"race_pace_{safe}.png"
    fig.savefig(path, dpi=150)
    return path


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--data-dir", type=Path, default=Path("data"))
    p.add_argument("--plots-dir", type=Path, default=Path("plots"))
    p.add_argument("--event", default=None, help="substring of the race name, e.g. Monaco")
    args = p.parse_args()

    laps = pd.read_parquet(args.data_dir / "processed" / "laps_flagged.parquet")
    diagnostics(laps, args.data_dir / "raw" / "manifest.csv")
    print(f"Saved {plot_race(laps, args.event, args.plots_dir)}")


if __name__ == "__main__":
    main()