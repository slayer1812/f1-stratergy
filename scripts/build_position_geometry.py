"""Extract representative position-derived racing-line geometry for each circuit.

OpenF1 location coordinates are approximate car positions, not surveyed circuit
boundaries. We therefore store a representative clean lap as a racing-line
geometry with provenance, then normalize it for the dashboard SVG.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from f1strat.ingest import OpenF1Client

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"
OUT = DATA_DIR / "processed" / "track_geometry.json"


def _smooth(values: np.ndarray, window: int = 5) -> np.ndarray:
    if len(values) < window or window < 3:
        return values
    pad = window // 2
    padded = np.pad(values, (pad, pad), mode="edge")
    kernel = np.ones(window) / window
    return np.convolve(padded, kernel, mode="valid")


def _lap_candidates(laps: pd.DataFrame, circuit: str, driver_number: int) -> pd.DataFrame:
    sub = laps[(laps["Location"] == circuit) & (laps["Year"] == 2025) &
               (laps["DriverNumber"] == driver_number)].copy()
    sub = sub[sub["LapStart"].notna() & sub["LapTimeS"].notna() & sub["is_clean"].fillna(False)]
    # Avoid formation/opening/late interrupted laps and prefer a representative fast lap.
    sub = sub[(sub["LapNumber"] >= 3) & (sub["LapTimeS"] > 45) & (sub["LapTimeS"] < 180)]
    return sub.sort_values("LapTimeS").head(8)


def _extract_lap(location: pd.DataFrame, lap_row: pd.Series) -> np.ndarray:
    loc = location.copy()
    loc["date"] = pd.to_datetime(loc["date"], utc=True, format="ISO8601", errors="coerce")
    loc = loc.dropna(subset=["date", "x", "y"]).sort_values("date")
    start = pd.to_datetime(lap_row["LapStart"], utc=True)
    end = start + pd.to_timedelta(float(lap_row["LapTimeS"]), unit="s")
    pts = loc[(loc["date"] >= start - pd.Timedelta(seconds=1)) & (loc["date"] <= end + pd.Timedelta(seconds=1))]
    if len(pts) < 25:
        return np.empty((0, 2))
    xy = pts[["x", "y"]].to_numpy(dtype=float)
    # Remove the occasional jump before smoothing.
    delta = np.sqrt(np.sum(np.diff(xy, axis=0) ** 2, axis=1))
    if len(delta):
        cutoff = np.nanpercentile(delta, 99.5) * 2.5
        keep = np.r_[True, delta < max(cutoff, 1.0)]
        xy = xy[keep]
    if len(xy) < 25:
        return np.empty((0, 2))
    xy[:, 0] = _smooth(xy[:, 0])
    xy[:, 1] = _smooth(xy[:, 1])
    # Uniformly sample along the observed time order for a compact browser payload.
    idx = np.linspace(0, len(xy) - 1, 140).round().astype(int)
    xy = xy[idx]
    lo = np.nanmin(xy, axis=0)
    hi = np.nanmax(xy, axis=0)
    span = np.maximum(hi - lo, 1e-9)
    norm = (xy - lo) / span * 76 + 12
    return norm


def main() -> None:
    laps = pd.read_parquet(DATA_DIR / "processed" / "laps_clean.parquet")
    # Pick one 2025 driver with the most usable laps per circuit, making the
    # representative geometry robust to a single driver's pit-stop anomalies.
    grouped = (laps[laps["Year"] == 2025]
                .groupby(["Location", "DriverNumber"], dropna=True)
                .size().reset_index(name="n"))
    # Prefer drivers exposed by the dashboard so the position trace and tyre
    # state remain aligned; fall back to the most complete driver otherwise.
    dashboard_driver_numbers = {1: 0, 4: 1, 16: 2, 44: 3}
    grouped["dashboard_priority"] = grouped["DriverNumber"].map(dashboard_driver_numbers).fillna(99)
    grouped = grouped.sort_values(["Location", "dashboard_priority", "n"], ascending=[True, True, False])
    client = OpenF1Client(cache_dir=DATA_DIR / "api_cache", min_interval=2.2)
    output: dict[str, dict] = {}

    for circuit, g in grouped.groupby("Location", sort=True):
        driver_number = int(g.iloc[0]["DriverNumber"])
        session = laps[(laps["Location"] == circuit) & (laps["Year"] == 2025)].iloc[0]
        session_key = int(session["SessionKey"])
        candidates = _lap_candidates(laps, circuit, driver_number)
        if candidates.empty:
            continue
        try:
            location = client.get("location", session_key=session_key, driver_number=driver_number)
        except Exception as exc:
            print(f"{circuit}: location request failed: {exc}")
            continue
        chosen = None
        geometry = np.empty((0, 2))
        for _, lap_row in candidates.iterrows():
            geometry = _extract_lap(location, lap_row)
            if len(geometry):
                chosen = lap_row
                break
        if chosen is None:
            print(f"{circuit}: no usable location lap")
            continue
        output[str(circuit)] = {
            "source": "OpenF1 location endpoint",
            "source_url": "https://openf1.org/docs/",
            "geometry_type": "representative_racing_line",
            "boundary_available": False,
            "session_key": session_key,
            "driver_number": driver_number,
            "year": 2025,
            "lap": int(chosen["LapNumber"]),
            "lap_time_s": round(float(chosen["LapTimeS"]), 3),
            "points": [[round(float(x), 3), round(float(y), 3)] for x, y in geometry],
        }
        print(f"{circuit}: {len(geometry)} points from driver {driver_number}, lap {int(chosen['LapNumber'])}")

    OUT.write_text(json.dumps(output, indent=2), encoding="utf-8")
    print(f"wrote {OUT} ({len(output)} circuits)")


if __name__ == "__main__":
    main()
