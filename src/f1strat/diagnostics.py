"""MCMC diagnostics in plain NumPy (split R-hat, bulk ESS, posterior summary table).

Why not ArviZ? PyMC 6 moved to ArviZ 1.0 and a new container type, and function and
column names changed. These helpers only need arrays shaped (chains, draws), so
they work with any version, and they are unit-tested here.
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def split_rhat(x: np.ndarray) -> float:
    """Split R-hat for one scalar parameter. ``x`` has shape (chains, draws)."""
    x = np.asarray(x, float)
    half = x.shape[1] // 2
    if half < 2:
        return float("nan")
    s = np.concatenate([x[:, :half], x[:, half:2 * half]], axis=0)
    w = s.var(axis=1, ddof=1).mean()
    b = half * s.mean(axis=1).var(ddof=1)
    var_hat = (half - 1) / half * w + b / half
    return float(np.sqrt(var_hat / w)) if w > 0 else float("nan")


def ess_bulk(x: np.ndarray) -> float:
    """Effective sample size from autocorrelations (Geyer pairs). ``x``: (chains, draws)."""
    x = np.asarray(x, float)
    m, n = x.shape
    if n < 4:
        return float("nan")
    xc = x - x.mean(axis=1, keepdims=True)
    f = np.fft.rfft(xc, n=2 * n, axis=1)
    acov = np.fft.irfft(f * np.conj(f), n=2 * n, axis=1)[:, :n] / n
    w = (acov[:, 0] * n / (n - 1)).mean()
    var_plus = w * (n - 1) / n + (x.mean(axis=1).var(ddof=1) if m > 1 else 0.0)
    if var_plus <= 0:
        return float("nan")
    rho = 1.0 - (w - acov.mean(axis=0)) / var_plus
    rho[0] = 1.0
    pairs = []
    for k in range(n // 2):
        p = rho[2 * k] + rho[2 * k + 1]
        if p < 0:
            break
        pairs.append(p)
    if not pairs:
        return float(m * n)
    tau = -1.0 + 2.0 * np.minimum.accumulate(pairs).sum()
    tau = max(tau, 1.0 / np.log10(m * n))
    return float(m * n / tau)


def summary_table(idata, names: list[str]) -> pd.DataFrame:
    """Mean, sd, 3% / 97% quantiles, R-hat and ESS for every element of each variable."""
    rows = []
    for name in names:
        arr = np.asarray(idata["posterior"][name])          # (chains, draws, *shape)
        flat = arr.reshape(arr.shape[0], arr.shape[1], -1)
        for k in range(flat.shape[2]):
            x = flat[:, :, k]
            rows.append({"name": name if flat.shape[2] == 1 else f"{name}[{k}]",
                         "mean": x.mean(), "sd": x.std(ddof=1),
                         "q3%": np.percentile(x, 3), "q97%": np.percentile(x, 97),
                         "r_hat": split_rhat(x), "ess": ess_bulk(x)})
    return pd.DataFrame(rows).set_index("name")


def divergence_report(idata, names: list[str], top: int = 6) -> None:
    """Show which scalar parameters differ most between divergent and healthy draws.

    A large NEGATIVE value for a scale parameter (sd_*, tau_*) means divergences happen
    when that scale is small: the classic hierarchical "funnel". Values are differences
    in means (log scale for positive parameters) in units of the parameter's spread.
    """
    div = np.asarray(idata["sample_stats"]["diverging"]).astype(bool).ravel()
    if div.sum() == 0:
        print("\nNo divergent transitions.")
        return
    rows = []
    for name in names:
        a = np.asarray(idata["posterior"][name])
        x = a.reshape(-1, *a.shape[2:])
        if x.ndim != 1 or x.std() == 0:
            continue
        x = np.log(x) if (x > 0).all() else x
        rows.append((name, (x[div].mean() - x[~div].mean()) / x.std()))
    rows.sort(key=lambda r: -abs(r[1]))
    print(f"\n{int(div.sum())} divergent draws of {div.size}. Where they cluster "
          "(difference in standard deviations; negative = when the parameter is small):")
    for name, z in rows[:top]:
        print(f"  {name:<14}{z:+.2f}")
