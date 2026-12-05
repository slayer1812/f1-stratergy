"""Rank pit strategies for one race with the fitted degradation model.

    python scripts/recommend_strategy.py --circuit "Las Vegas" --year 2025 --posterior data/processed/posterior_XXX.npz

The posterior comes from scripts/fit_bayes.py (real-data runs save it automatically). Pit loss and
safety-car rates come from scripts/measure_race_inputs.py. Compound pace is an ASSUMPTION
(--soft-adv / --medium-adv, in seconds): re-run with different ranges to see whether the ranking holds.
The race's real strategies are scored on the same draws, so you can see where teams' choices rank.
Saves everything printed to plots/report_strategy_<circuit>_<year>.txt.
"""
from __future__ import annotations

import argparse
import io
from pathlib import Path

import numpy as np
import pandas as pd

from f1strat.strategy import (Assumptions, Posterior, actual_strategies, enumerate_strategies,
                              rank_strategies, sample_neutralisation, sample_offsets,
                              replay_neutralisation, simulate_times, sweep_degradation_scale,
                              sweep_grid, sweep_soft_advantage)


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--circuit", required=True, help="circuit name as in the data, e.g. 'Las Vegas'")
    p.add_argument("--year", type=int, required=True, help="race whose lap count and real strategies to use")
    p.add_argument("--posterior", type=Path, required=True)
    p.add_argument("--n-draws", type=int, default=1000)
    p.add_argument("--soft-adv", type=float, nargs=2, default=[0.3, 0.7])
    p.add_argument("--medium-adv", type=float, nargs=2, default=[0.1, 0.4])
    p.add_argument("--max-stops", type=int, default=2)
    p.add_argument("--min-stint", type=int, default=8)
    p.add_argument("--step", type=int, default=3)
    p.add_argument("--deg-scales", type=float, nargs="*", default=[0.75, 1.0, 1.25, 1.5, 2.0],
                   help="degradation multipliers for the second sensitivity table; pass none to skip")
    p.add_argument("--grid", action="store_true",
                   help="2-D sweep of soft advantage x degradation multiplier (slower: ~50 re-rankings)")
    p.add_argument("--grid-adv", type=float, nargs="*", default=[0.0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6])
    p.add_argument("--grid-scales", type=float, nargs="*", default=[0.75, 1.0, 1.25, 1.5, 2.0, 2.5])
    p.add_argument("--replay", action="store_true",
                   help="use the safety car / VSC laps that really happened instead of random ones")
    p.add_argument("--top", type=int, default=8)
    p.add_argument("--cap-quantile", type=float, default=0.99,
                   help="longest stint allowed = this quantile of stints actually run (default 0.99)")
    p.add_argument("--sweep", type=float, nargs="*", default=[0.0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.8],
                   help="fixed soft advantages (s) for the sensitivity table; pass none to skip")
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--data-dir", type=Path, default=Path("data"))
    p.add_argument("--plots-dir", type=Path, default=Path("plots"))
    args = p.parse_args()

    buf = io.StringIO()

    def say(text: str = "") -> None:
        print(text)
        buf.write(text + "\n")

    proc = args.data_dir / "processed"
    laps = pd.read_parquet(proc / "laps_flagged.parquet")
    if args.circuit not in set(laps["Location"]):
        raise SystemExit(f"Unknown circuit '{args.circuit}'. Options: {sorted(set(laps['Location']))}")
    race = laps[(laps["Location"] == args.circuit) & (laps["Year"] == args.year)]
    if race.empty:
        raise SystemExit(f"No {args.year} race at {args.circuit}")
    total = int(race["TotalLaps"].iloc[0])
    used = actual_strategies(race, total)
    n_incident = sum(actual_strategies(race, total, min_stint=0).values()) - sum(used.values())

    # Longest stints really run per compound (guards against extrapolating a linear model that has no
    # tyre cliff). Use this circuit when it has 10+ stints on a compound, otherwise all circuits.
    stints = (laps.groupby(["Year", "Round", "Driver", "Stint"])
              .agg(n=("LapNumber", "size"), c=("Compound", "first"), loc=("Location", "first"))
              .dropna(subset=["c"]))
    max_stint = {c: int(g["n"].quantile(args.cap_quantile)) for c, g in stints.groupby("c") if len(g) >= 10}
    for c, g in stints[stints["loc"] == args.circuit].groupby("c"):
        if len(g) >= 10:
            max_stint[c] = int(g["n"].quantile(args.cap_quantile))
    uncapped = [c for c in ("SOFT", "MEDIUM", "HARD") if c not in max_stint]

    pit = pd.read_csv(proc / "pit_loss_by_circuit.csv")
    row = pit[pit["Location"] == args.circuit]
    pit_med, pit_sd = ((float(row["median_loss"].iloc[0]), max(float(row["sd"].iloc[0]), 0.5)) if len(row)
                       else (float(pit["median_loss"].median()), 2.0))
    rates_df = pd.read_csv(proc / "neutralisation_rates.csv")
    rates = {}
    for kind in ("SC", "VSC"):
        r = rates_df[(rates_df["Location"] == args.circuit) & (rates_df["kind"] == kind)]
        if len(r):
            rates[kind] = (float(r["shrunk_rate"].iloc[0]), float(r["mean_laps"].iloc[0]))
    missing_rates = [k for k in ("SC", "VSC") if k not in rates]
    if missing_rates and not args.replay:
        say(f"WARNING: no {'/'.join(missing_rates)} rate measured for {args.circuit} in "
            "neutralisation_rates.csv; the simulation treats it as always green (rate 0).")

    a = Assumptions(soft_adv=tuple(args.soft_adv), medium_adv=tuple(args.medium_adv))
    post = Posterior.load(args.posterior)
    rng = np.random.default_rng(args.seed)
    n = args.n_draws
    in_fit = args.circuit in post.circuit_names
    deg = post.sample_deg(n, rng, circuit=args.circuit if in_fit else None, season=args.year)
    off = sample_offsets(n, rng, a)
    pit_loss = np.maximum(rng.normal(pit_med, pit_sd, n), 5.0)
    neutral = (replay_neutralisation(n, total, race, a) if args.replay
               else sample_neutralisation(n, total, rates, rng, a))
    replayed = np.where(neutral.neutral[0])[0] + 1 if args.replay else None

    grid = enumerate_strategies(total, args.max_stops, args.min_stint, args.step, max_stint=max_stint)
    extra = [s for s in used if s not in set(grid)]
    strategies = grid + extra
    times = simulate_times(strategies, total, deg, off, pit_loss, neutral)
    table = rank_strategies(times, strategies, used)

    say(f"{args.circuit} {args.year}: {total} laps | {len(strategies)} strategies ({len(extra)} real ones off the grid) "
        f"| {n} draws")
    say(f"Circuit in the fitted model: {'yes' if in_fit else 'NO, using population-level uncertainty'}; "
        f"season {args.year} in the fit: {'yes' if args.year in post.season_labels else 'no, fresh draw'}")
    if args.replay:
        say(f"Pit loss {pit_med:.1f} +/- {pit_sd:.1f} s | REPLAY: neutralised laps of the real race = "
            f"{replayed.tolist() if len(replayed) else 'none'}")
    else:
        say(f"Pit loss {pit_med:.1f} +/- {pit_sd:.1f} s | safety car rate "
            f"{rates.get('SC', (0, 0))[0]:.2f}/race, VSC {rates.get('VSC', (0, 0))[0]:.2f}/race")
    say(f"Assumed fresh-tyre advantage over hard: soft {a.soft_adv[0]}-{a.soft_adv[1]} s, "
        f"medium {a.medium_adv[0]}-{a.medium_adv[1]} s   <- NOT identified by the data")
    dry_caps = {c: v for c, v in max_stint.items() if c in ("SOFT", "MEDIUM", "HARD")}
    say(f"Longest stints allowed ({args.cap_quantile:.0%} quantile of stints actually run): {dry_caps}")
    if uncapped:
        say(f"WARNING: no stint-length cap for {uncapped} (too few stints in the data); "
            "the model may recommend unrealistically long stints on them.")
    say("\nBest strategies by expected regret. Regret is measured against the best strategy ON EACH DRAW "
        "(hindsight about safety cars), so even the best strategy shows a large mean regret: "
        "compare strategies with each other, not with zero.")
    cols = ["strategy", "mean_vs_best_s", "regret_mean_s", "regret_p90_s", "prob_best", "used_by"]
    say(table.head(args.top)[cols].round(2).to_string(index=False))
    say(f"\nStrategies actually run by finishers ({sum(used.values())} drivers; {n_incident} more ignored for a "
        f"stint under 5 laps, which points to an incident), with their model rank:")
    real = table[table["used_by"] > 0].copy()
    real["rank"] = real.index + 1
    say(real.sort_values("used_by", ascending=False)
        [["strategy", "used_by", "rank", "regret_mean_s", "regret_p90_s"]].round(2).to_string(index=False))
    if len(real):
        best_real = real.sort_values("regret_mean_s").iloc[0]
        say(f"\nBest real strategy ({best_real['strategy']}) has mean regret {best_real['regret_mean_s']:.1f} s, "
            f"against {table['regret_mean_s'].iloc[0]:.1f} s for the model's best ({table['strategy'].iloc[0]}).")
    else:
        say("\nNo real strategies could be reconstructed for this race.")

    if any("S" in s for s in real["strategy"]) is False and len(real):
        say("No finisher ran a soft-tyre strategy here.")
    if args.sweep:
        sw = sweep_soft_advantage(strategies, total, deg, pit_loss, neutral, used, args.sweep)
        say("\nSENSITIVITY: how the recommendation depends on the assumed soft advantage "
            "(medium assumed half as large; same random draws throughout):")
        say(sw.drop(columns=["p_best_is_a_soft_plan"]).round(2).to_string(index=False))
        flip = sw[sw["best_uses_soft"]]
        say(f"The model's best plan first uses softs at an assumed advantage of {flip['soft_adv_s'].iloc[0]} s."
            if len(flip) else "The model's best plan never uses softs over the tested range.")

    if args.deg_scales:
        ds = sweep_degradation_scale(strategies, total, deg, off, pit_loss, neutral, used, args.deg_scales)
        say("\nSENSITIVITY: how much faster would tyres have to wear (x the model's prediction) for the "
            "strategies teams ran to be optimal? (soft advantage drawn from the assumed range)")
        say(ds.round(2).to_string(index=False))

    if args.grid:
        g = sweep_grid(strategies, total, deg, pit_loss, neutral, used, args.grid_adv, args.grid_scales)
        say("\nJOINT SENSITIVITY: gap (s) between the model's best plan and the best plan teams ran, "
            "for each soft advantage (rows) and degradation multiplier (columns). Small = teams' choices "
            "are optimal under those assumptions.")
        say(g.pivot(index="soft_adv_s", columns="deg_scale", values="real_gap_s").round(1).to_string())
        cell = g.loc[g["real_gap_s"].idxmin()]
        say(f"Smallest gap: {cell['real_gap_s']:.2f} s at soft advantage {cell['soft_adv_s']} s and degradation "
            f"x{cell['deg_scale']} (model's best there: {cell['best']}).")
        ok = g[g["real_gap_s"] <= 0.5]
        say("Cells within 0.5 s: " + (", ".join(f"({r.soft_adv_s}, x{r.deg_scale})" for r in ok.itertuples())
                                      if len(ok) else "none"))
        args.plots_dir.mkdir(parents=True, exist_ok=True)
        g.to_csv(args.plots_dir / f"grid_{args.circuit.replace(' ', '_')}_{args.year}"
                 f"{'_replay' if args.replay else ''}.csv", index=False)

    args.plots_dir.mkdir(parents=True, exist_ok=True)
    tag = f"{args.circuit.replace(' ', '_')}_{args.year}" + ("_replay" if args.replay else "")
    table.to_csv(args.plots_dir / f"strategy_{tag}.csv", index=False)
    (args.plots_dir / f"report_strategy_{tag}.txt").write_text(buf.getvalue(), encoding="utf-8")
    say(f"\nSaved plots/report_strategy_{tag}.txt and plots/strategy_{tag}.csv")


if __name__ == "__main__":
    main()
