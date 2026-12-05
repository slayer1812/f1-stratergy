"""Fit the hierarchical Bayesian degradation model.

    python scripts/fit_bayes.py --simulate --chains 2 --draws 300 --tune 300   # quick smoke test
    python scripts/fit_bayes.py --simulate                                     # parameter recovery
    python scripts/fit_bayes.py --simulate --centered                          # alternative parameterisation
    python scripts/fit_bayes.py --years 2024 --max-races 6                     # small real-data run
    python scripts/fit_bayes.py --years 2024 --max-races 6 --fuel-mean -0.04   # prior sensitivity

    python scripts/fit_bayes.py --years 2023 2024 2025 --max-circuits 6 --centered --target-accept 0.97
    python scripts/fit_bayes.py --simulate --sim-years 2023 2024 2025 --max-races 4 --centered
    python scripts/fit_bayes.py --simulate --sim-years 2023 2024 2025 --max-races 4 --centered --evolution 0.6
    python scripts/fit_bayes.py --simulate --sim-years 2023 2024 2025 --max-races 4 --centered --evolution 0.6 --curvature

Everything printed is also saved to plots/report_<tag>.txt (attach that one file).
Needs:  pip install pymc matplotlib h5netcdf      (and optionally: pip install nutpie)
ALWAYS run --simulate first: if the model cannot recover known parameters from fake
data, its answers on real data mean nothing.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import matplotlib
import numpy as np
import pandas as pd

from f1strat.diagnostics import divergence_report, summary_table
from f1strat.model import COMPOUNDS, build_model, prepare_model_data, simulate_laps

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

COLORS = {"SOFT": "#e8002d", "MEDIUM": "#f5c400", "HARD": "#7a7a7a"}
PARAMS = ["mu_fuel", "sd_fuel", "off_soft_mu", "off_med_mu", "sd_off", "log_deg_hard", "inc_med",
          "inc_soft", "tau_circuit", "tau_season", "tau_race", "tau_rc", "sd_driver", "sd_stint",
          "sigma", "nu"]


class Tee:
    """Write to the terminal and to a report file at the same time."""

    def __init__(self, main, extra):
        self._main, self._extra = main, extra

    def write(self, text):
        self._main.write(text)
        self._extra.write(text)
        return len(text)

    def flush(self):
        self._main.flush()
        self._extra.flush()

    def __getattr__(self, name):          # isatty, encoding, ... come from the real stdout
        return getattr(self._main, name)


def has_var(idata, name: str) -> bool:
    try:
        idata["posterior"][name]
        return True
    except Exception:
        return False


def present_params(idata) -> list[str]:
    return [p for p in PARAMS + ["curv_mu", "sd_curv"] if has_var(idata, p)]


def flat(idata, name: str) -> np.ndarray:
    """Posterior draws as (samples, *shape), for ArviZ 0.x and 1.x containers alike."""
    a = np.asarray(idata["posterior"][name])
    return a.reshape(-1, *a.shape[2:])


def diagnostics(idata) -> None:
    names = present_params(idata)
    summ = summary_table(idata, names + ["deg_global"])
    try:
        div = int(np.asarray(idata["sample_stats"]["diverging"]).sum())
    except Exception:
        div = None
    print(f"\nDiagnostics: divergences = {div if div is not None else 'n/a'} "
          f"| max R-hat = {summ['r_hat'].max():.3f} | min ESS = {summ['ess'].min():.0f}")
    n_draws = int(np.asarray(idata["sample_stats"]["diverging"]).size) if div is not None else 0
    if summ["r_hat"].max() > 1.01 or summ["ess"].min() < 400 or (div or 0) > max(3, 0.002 * n_draws):
        print("  WARNING: sampling problems. Do not trust the numbers below until this is fixed.")
    elif (div or 0) > 0:
        print(f"  Note: {div} divergence(s) in {n_draws} draws (under 0.2%). Minor, but mention it.")
    print("\nParameters (posterior mean, 94% interval):")
    print(summ.to_string(float_format=lambda v: f"{v:.4g}"))
    if (div or 0) > 0:
        divergence_report(idata, names)


def global_degradation(idata) -> np.ndarray:
    draws = flat(idata, "deg_global")
    print("\nGlobal degradation (s per lap of wear):  mean [5%, 95%]")
    for i, comp in enumerate(COMPOUNDS):
        lo, hi = np.percentile(draws[:, i], [5, 95])
        print(f"  {comp:<7}{draws[:, i].mean():.3f}  [{lo:.3f}, {hi:.3f}]")
    gap = draws[:, 0] - draws[:, 2]
    print(f"  soft minus hard: {gap.mean():.3f}  [{np.percentile(gap, 5):.3f}, {np.percentile(gap, 95):.3f}]"
          "  <- identified from the data; the absolute level depends on the fuel prior")
    return draws


def season_degradation(idata, data: dict, truth: dict | None = None) -> None:
    if data["n_season"] < 2:
        return
    ds = flat(idata, "deg_season")                       # (samples, n_season, 3)
    mean, (lo, hi) = ds.mean(0), np.percentile(ds, [5, 95], axis=0)
    print("\nGlobal degradation by season (posterior mean [5%, 95%]), s per lap of wear:")
    for si, year in enumerate(data["season_labels"]):
        parts = [f"{c} {mean[si, i]:.3f} [{lo[si, i]:.3f}, {hi[si, i]:.3f}]"
                 for i, c in enumerate(COMPOUNDS)]
        line = f"  {year}: " + " | ".join(parts)
        if truth is not None:
            real = np.exp(np.log(truth["deg"][data["season_of_race"] == si]).mean(0))
            line += "   realised: " + " ".join(f"{v:.3f}" for v in real)
        print(line)
    # Circuit x season degradation
    if "deg_circuit_season" in idata["posterior"]:
        cs = flat(idata, "deg_circuit_season")           # (samples, n_circuit, n_season, 3)
        cs_mean, (cs_lo, cs_hi) = cs.mean(0), np.percentile(cs, [5, 95], axis=0)
        print("\nDegradation by circuit x season (posterior mean [5%, 95%]), s per lap of wear:")
        # circuit_names is one entry per race; unique names in first-appearance
        # order match the circuit indices 0..n_circuit-1 of deg_circuit_season.
        unique_circuits = list(dict.fromkeys(data["circuit_names"]))
        for ci, circ in enumerate(unique_circuits):
            for si, year in enumerate(data["season_labels"]):
                parts = [f"{c} {cs_mean[ci, si, i]:.3f} [{cs_lo[ci, si, i]:.3f}, {cs_hi[ci, si, i]:.3f}]"
                         for i, c in enumerate(COMPOUNDS)]
                line = f"  {circ} {year}: " + " | ".join(parts)
                if truth is not None and "circuit_season_eff" in truth:
                    real = np.exp(
                        np.log(truth["deg_global"])
                        + truth["circuit_eff"][ci]
                        + truth["season_eff"][si]
                        + truth["circuit_season_eff"][ci, si]
                    )
                    line += "   realised: " + " ".join(f"{v:.3f}" for v in real)
                print(line)


def recovery_check(idata, data: dict, truth: dict) -> None:
    post = flat(idata, "deg")
    lo, hi = np.percentile(post, [5, 95], axis=0)
    mask = data["present"]
    covered = ((truth["deg"] >= lo) & (truth["deg"] <= hi))[mask].mean()
    rmse = np.sqrt(((post.mean(0) - truth["deg"])[mask] ** 2).mean())
    print("\nRECOVERY CHECK (simulated data, truth known):")
    print(f"  per-race degradation: truth inside the 90% interval for {covered:.0%} of race-compounds "
          "(aim for roughly 85-95%)")
    print(f"  per-race degradation RMSE: {rmse:.3f} s/lap")
    print(f"  mu_fuel: posterior mean {flat(idata, 'mu_fuel').mean():+.3f} "
          f"vs true mean {truth['fuel'].mean():+.3f}")
    realised_off = truth["off_rc"].mean(axis=0)
    print("  compound pace vs HARD at zero wear, s (posterior mean [5%, 95%] | nominal | realised):")
    for comp, var, i in (("SOFT", "off_soft_mu", 0), ("MEDIUM", "off_med_mu", 1)):
        d_ = flat(idata, var)
        lo_o, hi_o = np.percentile(d_, [5, 95])
        inside = "inside" if lo_o <= realised_off[i] <= hi_o else "OUTSIDE"
        print(f"    {comp:<7}{d_.mean():+.3f} [{lo_o:+.3f}, {hi_o:+.3f}] | {truth['offsets'][i]:+.3f} | "
              f"{realised_off[i]:+.3f}  -> realised value {inside} the interval")
    # The global parameter is the typical (geometric-mean) degradation across races. With only a
    # few simulated races, the realised average differs from the nominal value purely by chance
    # (about 14% for 6 races), so compare against both.
    gd = flat(idata, "deg_global")
    lo_g, hi_g = np.percentile(gd, [5, 95], axis=0)
    realised = np.exp(np.log(truth["deg"]).mean(axis=0))
    print("  global degradation (posterior mean [5%, 95%] | nominal truth | realised in these races):")
    for i, comp in enumerate(COMPOUNDS):
        inside = "inside" if lo_g[i] <= realised[i] <= hi_g[i] else "OUTSIDE"
        print(f"    {comp:<7}{gd[:, i].mean():.3f} [{lo_g[i]:.3f}, {hi_g[i]:.3f}] | "
              f"{truth['deg_global'][i]:.3f} | {realised[i]:.3f}  -> realised value {inside} the interval")
    # Circuit x season interaction recovery
    if "circuit_season_eff" in truth and "tau_circuit_season" in idata["posterior"]:
        # circuit_season_z is stored 1-D of length n_circuit * n_season (circuit-major,
        # like circuit_season_of_race), so give each sample (n_circuit, n_season) shape.
        cs_post = flat(idata, "circuit_season_z").reshape(-1, data["n_circuit"], data["n_season"])
        cs_true = truth["circuit_season_eff"]
        lo_cs, hi_cs = np.percentile(cs_post, [5, 95], axis=0)
        covered = ((cs_true >= lo_cs) & (cs_true <= hi_cs)).mean()
        rmse_cs = np.sqrt(((cs_post.mean(0) - cs_true) ** 2).mean())
        print(f"  circuit x season interaction: truth inside 90% interval for {covered:.0%} of circuit-season pairs")
        print(f"  circuit x season interaction RMSE: {rmse_cs:.3f}")
        tau_cs = flat(idata, "tau_circuit_season")
        print(f"  tau_circuit_season: posterior mean {tau_cs.mean():.3f} [5%, 95%] = [{np.percentile(tau_cs, 5):.3f}, {np.percentile(tau_cs, 95):.3f}]")


def export_posterior(idata, data: dict, path: Path, max_draws: int = 1000) -> None:
    """Save just what the strategy simulator needs as plain NumPy arrays (no ArviZ needed)."""
    n = flat(idata, "tau_race").shape[0]
    pick = np.linspace(0, n - 1, min(n, max_draws)).round().astype(int)
    names = {int(i): str(nm) for i, nm in zip(data["circuit_of_race"], data["circuit_names"])}
    save_dict = dict(
        mu_log_deg=np.log(flat(idata, "deg_global")[pick]),
        tau_circuit=flat(idata, "tau_circuit")[pick], tau_season=flat(idata, "tau_season")[pick],
        tau_race=flat(idata, "tau_race")[pick], tau_rc=flat(idata, "tau_rc")[pick],
        circuit_z=flat(idata, "circuit_z")[pick], season_z=flat(idata, "season_z")[pick],
        circuit_names=np.array([names[i] for i in range(data["n_circuit"])]),
        season_labels=np.array(data["season_labels"], dtype=int))
    # Add circuit x season interaction if present
    if "tau_circuit_season" in idata["posterior"]:
        save_dict["tau_circuit_season"] = flat(idata, "tau_circuit_season")[pick]
        save_dict["circuit_season_z"] = flat(idata, "circuit_season_z")[pick]
    np.savez_compressed(path, **save_dict)


def plot(idata, draws: np.ndarray, out: Path, prior: tuple[float, float], data: dict) -> None:
    multi = data["n_season"] > 1
    fig, axes = plt.subplots(1, 3 if multi else 2, figsize=(15 if multi else 11, 4.2))
    a1, a2 = axes[0], axes[1]
    for i, comp in enumerate(COMPOUNDS):
        a1.hist(draws[:, i], bins=40, alpha=0.6, color=COLORS[comp], label=comp, density=True)
    a1.set(xlabel="Global degradation (s per lap of wear)", title="Posterior by compound")
    a1.legend()
    a2.hist(flat(idata, "mu_fuel"), bins=40, alpha=0.7, density=True, label="posterior")
    xs = np.linspace(prior[0] - 3.5 * prior[1], prior[0] + 3.5 * prior[1], 200)
    a2.plot(xs, np.exp(-0.5 * ((xs - prior[0]) / prior[1]) ** 2) / (prior[1] * np.sqrt(2 * np.pi)),
            "k--", label="prior")
    a2.set(xlabel="Fuel + track evolution mu (s/lap)", title="Prior vs posterior")
    a2.legend()
    if multi:
        ds = flat(idata, "deg_season")
        lo, hi = np.percentile(ds, [5, 95], axis=0)
        for i, comp in enumerate(COMPOUNDS):
            x = np.arange(data["n_season"]) + (i - 1) * 0.15
            axes[2].errorbar(x, ds.mean(0)[:, i], yerr=[ds.mean(0)[:, i] - lo[:, i], hi[:, i] - ds.mean(0)[:, i]],
                             fmt="o", color=COLORS[comp], label=comp, capsize=3)
        axes[2].set_xticks(range(data["n_season"]), [str(y) for y in data["season_labels"]])
        axes[2].set(ylabel="Degradation (s per lap of wear)", title="By season (90% interval)")
        axes[2].legend()
    fig.tight_layout()
    out.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, dpi=150)


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--simulate", action="store_true", help="fit fake data with known truth")
    p.add_argument("--years", type=int, nargs="*", default=None)
    p.add_argument("--max-races", type=int, default=6,
                   help="spread this many races across the calendar (simulation: races per season)")
    p.add_argument("--max-circuits", type=int, default=None,
                   help="use this many circuits, with every selected season of each")
    p.add_argument("--curvature", action="store_true",
                   help="add a per-race quadratic lap term (nonlinear track evolution)")
    p.add_argument("--evolution", type=float, default=0.0,
                   help="simulation only: seconds of nonlinear track evolution to add")
    p.add_argument("--sim-years", type=int, nargs="*", default=None,
                   help="simulate several seasons at the same circuits")
    p.add_argument("--draws", type=int, default=1000)
    p.add_argument("--tune", type=int, default=1000)
    p.add_argument("--chains", type=int, default=4)
    p.add_argument("--target-accept", type=float, default=0.95,
                   help="higher = smaller steps, fewer divergences, slower sampling")
    p.add_argument("--centered", action="store_true",
                   help="centred parameterisation for driver and stint effects")
    p.add_argument("--fuel-mean", type=float, default=-0.05)
    p.add_argument("--fuel-sd", type=float, default=0.015)
    p.add_argument("--sampler", default=None, help="'pymc' or 'nutpie' (default: let PyMC choose)")
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--data-dir", type=Path, default=Path("data"))
    p.add_argument("--plots-dir", type=Path, default=Path("plots"))
    args = p.parse_args()

    import pymc as pm

    tag = ("sim" if args.simulate else f"fuel{args.fuel_mean:+.3f}") + ("_centered" if args.centered else "")
    if args.years and not args.simulate:  # keep runs for different seasons from overwriting each other
        tag += "_y" + "-".join(str(y) for y in args.years)
    if args.max_circuits:
        tag += f"_c{args.max_circuits}"
    if args.curvature:
        tag += "_curv"
    if args.simulate and args.evolution:
        tag += f"_evo{args.evolution:g}"
    args.plots_dir.mkdir(parents=True, exist_ok=True)
    real_stdout = sys.stdout
    report = open(args.plots_dir / f"report_{tag}.txt", "w", encoding="utf-8")
    sys.stdout = Tee(real_stdout, report)
    try:
        if args.simulate:
            laps, truth = simulate_laps(n_races=args.max_races, seed=args.seed, years=args.sim_years,
                                        evolution=args.evolution)
        else:
            laps, truth = pd.read_parquet(args.data_dir / "processed" / "laps_flagged.parquet"), None
        multi_sim = args.simulate and bool(args.sim_years)
        data = prepare_model_data(laps, years=args.years,
                                  max_races=None if (multi_sim or args.max_circuits) else args.max_races,
                                  max_circuits=args.max_circuits)
        print(f"{len(data['y'])} laps | {data['n_race']} races | {data['n_circuit']} circuits | "
              f"{data['n_season']} seasons | {data['n_driver']} driver-races | {data['n_stint']} stints",
              flush=True)
        for label, present in zip(data["race_labels"], data["present"]):
            print(f"  {label:<34} compounds: {[c for c, ok in zip(COMPOUNDS, present) if ok]}")

        print("\nBuilding the model. The FIRST run compiles it (can take several minutes) "
              "before any sampling progress appears.", flush=True)
        model = build_model(data, args.fuel_mean, args.fuel_sd, centered_groups=args.centered,
                            curvature=args.curvature)
        extra = {"nuts_sampler": args.sampler} if args.sampler else {}
        sys.stdout = real_stdout              # keep the progress bar out of the report file
        with model:
            idata = pm.sample(draws=args.draws, tune=args.tune, chains=args.chains,
                              target_accept=args.target_accept, random_seed=args.seed, **extra)
        sys.stdout = Tee(real_stdout, report)

        try:  # save first, so a reporting problem never throws away a long sampling run
            out = args.data_dir / "processed" / f"trace_{tag}.nc"
            out.parent.mkdir(parents=True, exist_ok=True)
            idata.to_netcdf(str(out))
            print(f"Saved {out}")
        except Exception as exc:
            print(f"(trace not saved: {exc})")

        if not args.simulate:
            try:
                npz = args.data_dir / "processed" / f"posterior_{tag}.npz"
                export_posterior(idata, data, npz)
                print(f"Saved {npz}  (input for scripts/recommend_strategy.py)")
            except Exception as exc:
                print(f"(posterior export failed: {exc!r})")

        try:
            diagnostics(idata)
        except Exception as exc:
            print(f"(diagnostics failed: {exc!r})")
        draws = global_degradation(idata)
        season_degradation(idata, data, truth)
        if truth is not None:
            recovery_check(idata, data, truth)
        plot(idata, draws, args.plots_dir / f"bayes_{tag}.png", (args.fuel_mean, args.fuel_sd), data)
        print(f"\nSaved plots\\bayes_{tag}.png and plots\\report_{tag}.txt")
    finally:
        sys.stdout = real_stdout
        report.close()


if __name__ == "__main__":
    main()
