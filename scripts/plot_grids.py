"""One heatmap per circuit for the held-out test (the figure the README needs).

    python scripts/plot_grids.py --year 2025 --replay

Reads plots/grid_<Circuit>_<year>[_replay].csv (written by `recommend_strategy.py --grid`) and writes
docs/heldout_grids.png. Each cell is the gap, in seconds, between the best strategy teams actually ran and
the simulator's best, for an assumed soft advantage (rows) and degradation multiplier (columns). Green,
bold, outlined cells are within 0.5 s: teams' choices look optimal under those assumptions.
"""
from __future__ import annotations

import argparse
import math
from pathlib import Path

import matplotlib
import pandas as pd

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import Rectangle  # noqa: E402


def load_grids(plots_dir: Path, year: int, replay: bool) -> dict[str, pd.DataFrame]:
    suffix = f"_{year}{'_replay' if replay else ''}.csv"
    grids = {}
    for path in sorted(plots_dir.glob(f"grid_*{suffix}")):
        grids[path.name[len("grid_"):-len(suffix)].replace("_", " ")] = pd.read_csv(path)
    return grids


def plot(grids: dict[str, pd.DataFrame], out: Path, cap: float = 5.0, ok: float = 0.5) -> None:
    ncols = min(3, len(grids))
    nrows = math.ceil(len(grids) / ncols)
    fig, axes = plt.subplots(nrows, ncols, figsize=(4.7 * ncols, 4.1 * nrows), squeeze=False,
                             constrained_layout=True)
    im = None
    for ax, (name, g) in zip(axes.ravel(), grids.items()):
        pv = g.pivot(index="soft_adv_s", columns="deg_scale", values="real_gap_s").sort_index()
        vals = pv.values
        im = ax.imshow(vals, origin="lower", aspect="auto", cmap="RdYlGn_r", vmin=0, vmax=cap)
        ax.set_xticks(range(vals.shape[1]), [f"{c:g}x" for c in pv.columns])
        ax.set_yticks(range(vals.shape[0]), [f"{r:g}" for r in pv.index])
        for i in range(vals.shape[0]):
            for j in range(vals.shape[1]):
                good = vals[i, j] <= ok
                ax.text(j, i, f"{vals[i, j]:.1f}", ha="center", va="center", fontsize=8,
                        fontweight="bold" if good else "normal")
                if good:
                    ax.add_patch(Rectangle((j - 0.5, i - 0.5), 1, 1, fill=False, lw=2, edgecolor="black"))
        ax.set_title(name)
        ax.set_xlabel("tyre wear vs model prediction")
        ax.set_ylabel("assumed soft advantage (s)")
    for ax in axes.ravel()[len(grids):]:
        ax.axis("off")
    fig.colorbar(im, ax=axes.ravel().tolist(), shrink=0.8, label=f"gap to model's best plan (s, capped at {cap:g})")
    fig.suptitle("Held-out test: where do teams' real strategy choices look optimal?", fontsize=13)
    out.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, dpi=150)


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--year", type=int, default=2025)
    p.add_argument("--replay", action="store_true", help="use the grids made with --replay")
    p.add_argument("--plots-dir", type=Path, default=Path("plots"))
    p.add_argument("--out", type=Path, default=Path("docs/heldout_grids.png"))
    args = p.parse_args()
    grids = load_grids(args.plots_dir, args.year, args.replay)
    if not grids:
        raise SystemExit(f"No grid_*_{args.year}{'_replay' if args.replay else ''}.csv files in {args.plots_dir}. "
                         "Run scripts/recommend_strategy.py with --grid first.")
    plot(grids, args.out)
    print(f"Plotted {len(grids)} circuits: {', '.join(grids)}\nSaved {args.out}")


if __name__ == "__main__":
    main()
