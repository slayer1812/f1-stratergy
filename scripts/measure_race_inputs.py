"""Measure pit-stop loss and safety-car rates per circuit (inputs for the strategy simulator).

    python scripts/measure_race_inputs.py

Writes data/processed/pit_loss_by_circuit.csv and data/processed/neutralisation_rates.csv
and saves everything it prints to plots/report_race_inputs.txt.
"""
from __future__ import annotations

import argparse
import io
import sys
from pathlib import Path

import pandas as pd

from f1strat.race_inputs import (neutralisation_periods, neutralisation_rates,
                                 pit_loss_by_circuit, pit_stop_losses)


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--data-dir", type=Path, default=Path("data"))
    p.add_argument("--plots-dir", type=Path, default=Path("plots"))
    args = p.parse_args()

    laps = pd.read_parquet(args.data_dir / "processed" / "laps_flagged.parquet")
    buf = io.StringIO()

    def say(text: str = "") -> None:
        print(text)
        buf.write(text + "\n")

    stops = pit_stop_losses(laps)
    by_circuit = pit_loss_by_circuit(stops)
    say(f"Green-flag pit stops measured: {len(stops)} across {stops['Location'].nunique()} circuits")
    say(f"Overall: median {stops['loss'].median():.1f} s, 10th-90th percentile "
        f"{stops['loss'].quantile(0.1):.1f}-{stops['loss'].quantile(0.9):.1f} s")
    say("\nPit loss by circuit (seconds; sd is a robust spread):")
    say(by_circuit.round(1).to_string(index=False))

    periods = neutralisation_periods(laps)
    rates = neutralisation_rates(laps, periods)
    n_races = laps.groupby(["Year", "Round"]).ngroups
    say(f"\nNeutralised periods across {n_races} races:")
    for kind in ("SC", "VSC", "RED"):
        k = periods[periods["kind"] == kind]
        say(f"  {kind:<4}{len(k):>4} periods, {len(k) / n_races:.2f} per race, "
            f"mean {k['n_laps'].mean():.1f} laps affected" if len(k) else f"  {kind:<4}   0 periods")
    strength = rates.groupby("kind")["prior_races"].first()
    say("\nShrinkage strength estimated from the data (extra races at the overall rate; large = "
        "circuits differ little more than chance):")
    say("  " + ", ".join(f"{k} {strength[k]:.1f}" for k in strength.index))
    say("\nSafety car rate per race by circuit (raw vs shrunk toward the overall rate):")
    say(rates[rates["kind"] == "SC"][["Location", "races", "periods", "raw_rate", "shrunk_rate"]]
        .round(2).sort_values("shrunk_rate", ascending=False).to_string(index=False))

    out = args.data_dir / "processed"
    by_circuit.to_csv(out / "pit_loss_by_circuit.csv", index=False)
    rates.to_csv(out / "neutralisation_rates.csv", index=False)
    args.plots_dir.mkdir(parents=True, exist_ok=True)
    (args.plots_dir / "report_race_inputs.txt").write_text(buf.getvalue(), encoding="utf-8")
    say(f"\nSaved {out / 'pit_loss_by_circuit.csv'}, {out / 'neutralisation_rates.csv'} "
        f"and {args.plots_dir / 'report_race_inputs.txt'}")


if __name__ == "__main__":
    main()
