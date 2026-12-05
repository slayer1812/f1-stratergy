"""Build timestamped OpenF1 position traces for the dashboard replay circuits."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from f1strat.ingest import OpenF1Client

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"
GEOMETRY = DATA_DIR / "processed" / "track_geometry.json"
SUPPORTED = None


def main() -> None:
    laps = pd.read_parquet(DATA_DIR / "processed" / "laps_clean.parquet")
    geometry = json.loads(GEOMETRY.read_text(encoding="utf-8"))
    client = OpenF1Client(cache_dir=DATA_DIR / "api_cache", min_interval=2.2)

    for circuit in sorted(geometry):
        g = geometry.get(circuit)
        if not g:
            continue
        session_key = int(g["session_key"])
        driver_number = int(g["driver_number"])
        sub = laps[(laps["Location"] == circuit) & (laps["Year"] == 2025) &
                   (laps["DriverNumber"] == driver_number)].copy()
        sub = sub[sub["LapStart"].notna()].sort_values("LapStart")
        if sub.empty:
            continue
        base = pd.to_datetime(sub.iloc[0]["LapStart"], utc=True)

        location = client.get("location", session_key=session_key, driver_number=driver_number)
        loc = location.copy()
        loc["date"] = pd.to_datetime(loc["date"], utc=True, format="ISO8601", errors="coerce")
        loc = loc.dropna(subset=["date", "x", "y"]).sort_values("date")
        if loc.empty:
            continue

        # Align the car speed channel to each location timestamp.
        car = client.get("car_data", session_key=session_key, driver_number=driver_number)
        if not car.empty and "date" in car.columns and "speed" in car.columns:
            car["date"] = pd.to_datetime(car["date"], utc=True, format="ISO8601", errors="coerce")
            car["speed"] = pd.to_numeric(car["speed"], errors="coerce")
            car = car.dropna(subset=["date", "speed"])[["date", "speed"]].sort_values("date")
            if not car.empty:
                loc = pd.merge_asof(loc, car, on="date", direction="nearest", tolerance=pd.Timedelta(seconds=0.7))
        if "speed" not in loc.columns:
            loc["speed"] = np.nan

        lo = loc[["x", "y"]].min().to_numpy(dtype=float)
        hi = loc[["x", "y"]].max().to_numpy(dtype=float)
        span = np.maximum(hi - lo, 1e-9)
        loc["px"] = (loc["x"] - lo[0]) / span[0] * 76 + 12
        loc["py"] = (loc["y"] - lo[1]) / span[1] * 76 + 12
        loc["t_s"] = (loc["date"] - base).dt.total_seconds()
        # Keep the original ~3.7 Hz trace but cap payload size for a static dashboard.
        loc = loc[(loc["t_s"] >= -5) & (loc["t_s"] <= (sub["LapStart"].max() - base).total_seconds() + 180)]
        loc = loc.iloc[::2].copy()

        samples = []
        for _, row in loc.iterrows():
            samples.append({
                "t_s": round(float(row["t_s"]), 3),
                "x": round(float(row["px"]), 3),
                "y": round(float(row["py"]), 3),
                "speed_kmh": round(float(row["speed"]), 1) if pd.notna(row["speed"]) else None,
            })
        g["position_trace"] = samples
        g["trace_base_utc"] = base.isoformat()
        g["trace_sample_hz"] = 1.85
        g["trace_driver_number"] = driver_number
        g["trace_session_key"] = session_key
        print(f"{circuit}: {len(samples)} timestamped samples, speed matches={sum(s['speed_kmh'] is not None for s in samples)}")

    GEOMETRY.write_text(json.dumps(geometry, indent=2), encoding="utf-8")
    print(f"updated {GEOMETRY}")


if __name__ == "__main__":
    main()
