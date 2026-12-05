"""Build lightweight, driver-specific OpenF1 traces for dashboard race replay."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from f1strat.ingest import OpenF1Client

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"
GEOMETRY_PATH = DATA_DIR / "processed" / "track_geometry.json"
OUT_PATH = DATA_DIR / "processed" / "dashboard_driver_traces.json"
CIRCUITS = ("Las Vegas", "Catalunya", "Austin", "Baku", "Jeddah", "Hungaroring")
DRIVERS = {"VER": 1, "NOR": 4, "LEC": 16, "HAM": 44}


def _smooth(values: np.ndarray, window: int = 5) -> np.ndarray:
    if len(values) < window or window < 3:
        return values
    pad = window // 2
    return np.convolve(np.pad(values, (pad, pad), mode="edge"), np.ones(window) / window, mode="valid")


def _lap_path(location: pd.DataFrame, lap: pd.Series) -> tuple[np.ndarray, pd.Timestamp]:
    start = pd.to_datetime(lap["LapStart"], utc=True)
    end = start + pd.to_timedelta(float(lap["LapTimeS"]), unit="s")
    xy = location.loc[(location.date >= start - pd.Timedelta(seconds=1)) &
                      (location.date <= end + pd.Timedelta(seconds=1)), ["x", "y"]].to_numpy(dtype=float)
    if len(xy) < 25:
        return np.empty((0, 2)), start
    delta = np.sqrt(np.sum(np.diff(xy, axis=0) ** 2, axis=1))
    if len(delta):
        cutoff = np.nanpercentile(delta, 99.5) * 2.5
        xy = xy[np.r_[True, delta < max(cutoff, 1.0)]]
    if len(xy) < 25:
        return np.empty((0, 2)), start
    xy[:, 0] = _smooth(xy[:, 0])
    xy[:, 1] = _smooth(xy[:, 1])
    lo, hi = np.nanmin(xy, axis=0), np.nanmax(xy, axis=0)
    span = np.maximum(hi - lo, 1e-9)
    return (xy - lo) / span * 76 + 12, start


def build(offline: bool = False) -> None:
    geometry = json.loads(GEOMETRY_PATH.read_text(encoding="utf-8"))
    laps = pd.read_parquet(DATA_DIR / "processed" / "laps_clean.parquet")
    client = OpenF1Client(cache_dir=DATA_DIR / "api_cache", min_interval=0 if offline else 2.2)
    output: dict[str, dict] = {}

    for circuit in CIRCUITS:
        item = geometry.get(circuit)
        if not item:
            continue
        session_key = int(item["session_key"])
        race_laps = laps[(laps.Location == circuit) & (laps.Year == int(item["year"]))]
        driver_traces: dict[str, dict] = {}
        for driver, number in DRIVERS.items():
            selected = race_laps[race_laps.DriverNumber == number].sort_values(["LapNumber", "LapStart"])
            selected = selected[selected.LapStart.notna() & selected.LapTimeS.notna()]
            if selected.empty:
                continue
            replay_base = pd.to_datetime(selected.iloc[0].LapStart, utc=True)
            replay_end = (selected.iloc[-1].LapStart +
                          pd.to_timedelta(float(selected.iloc[-1].LapTimeS), unit="s"))
            try:
                location = client.get("location", session_key=session_key, driver_number=number)
                location["date"] = pd.to_datetime(location.get("date"), utc=True, format="ISO8601", errors="coerce")
                for col in ("x", "y"):
                    location[col] = pd.to_numeric(location.get(col), errors="coerce")
                location = location.dropna(subset=["date", "x", "y"]).sort_values("date")
                location = location[(location.x != 0) | (location.y != 0)]
                if location.empty:
                    continue
                car = client.get("car_data", session_key=session_key, driver_number=number)
                if not car.empty and "date" in car and "speed" in car:
                    car["date"] = pd.to_datetime(car.date, utc=True, format="ISO8601", errors="coerce")
                    car["speed"] = pd.to_numeric(car.speed, errors="coerce")
                    car = car.dropna(subset=["date", "speed"])[["date", "speed"]].sort_values("date")
                    if not car.empty:
                        location = pd.merge_asof(location, car, on="date", direction="nearest",
                                                 tolerance=pd.Timedelta(seconds=0.7))
                if "speed" not in location:
                    location["speed"] = np.nan

                # Normalize each driver's GPS to their own clean lap bounds so
                # all car traces line up with the representative SVG circuit.
                path = np.empty((0, 2))
                chosen = None
                candidates = selected[(selected.LapNumber >= 3) & (selected.LapTimeS > 45) &
                                      (selected.LapTimeS < 180) & selected.is_clean.fillna(False)].sort_values("LapTimeS")
                if not candidates.empty:
                    candidates = candidates.assign(_utc=pd.to_datetime(candidates.LapStart, utc=True))
                    candidates = candidates[candidates._utc >= location.date.min()]
                    candidates = candidates[candidates._utc + pd.to_timedelta(candidates.LapTimeS, unit="s") <= location.date.max()]
                    candidates = candidates.drop(columns="_utc")
                for _, candidate in candidates.head(8).iterrows():
                    path, _ = _lap_path(location, candidate)
                    if len(path):
                        chosen = candidate
                        break
                if chosen is None:
                    path, _ = _lap_path(location, selected.iloc[0])
                    chosen = selected.iloc[0]
                if not len(path):
                    continue

                lap_start = pd.to_datetime(chosen.LapStart, utc=True)
                lap_end = lap_start + pd.to_timedelta(float(chosen.LapTimeS), unit="s")
                lap_points = location.loc[(location.date >= lap_start - pd.Timedelta(seconds=1)) &
                                          (location.date <= lap_end + pd.Timedelta(seconds=1))]
                lap_lo = lap_points[["x", "y"]].min().to_numpy(dtype=float)
                lap_hi = lap_points[["x", "y"]].max().to_numpy(dtype=float)
                lap_span = np.maximum(lap_hi - lap_lo, 1e-9)
                location["px"] = (location.x - lap_lo[0]) / lap_span[0] * 76 + 12
                location["py"] = (location.y - lap_lo[1]) / lap_span[1] * 76 + 12
                location["t_s"] = (location.date - replay_base).dt.total_seconds()
                trace = location[(location.date >= replay_base - pd.Timedelta(seconds=5)) &
                                 (location.date <= replay_end + pd.Timedelta(seconds=5))].iloc[::4]
                samples = []
                for row in trace.itertuples(index=False):
                    speed = float(row.speed) if pd.notna(row.speed) else None
                    samples.append({"t_s": round(float(row.t_s), 3), "x": round(float(row.px), 3),
                                    "y": round(float(row.py), 3),
                                    "speed_kmh": round(speed, 1) if speed is not None else None})
                driver_traces[str(number)] = {
                    "position_trace": samples,
                    "lap_time_s": round(float(chosen.LapTimeS), 3),
                    "lap": int(chosen.LapNumber),
                    "base_utc": replay_base.isoformat(),
                    "source": "OpenF1 location + car_data",
                }
                print(f"{circuit} #{number}: {len(samples)} GPS/speed samples")
            except Exception as exc:
                print(f"{circuit} #{number}: trace unavailable ({exc})")
        output[circuit] = driver_traces

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(json.dumps(output, separators=(",", ":")), encoding="utf-8")
    print(f"Wrote {OUT_PATH}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offline", action="store_true", help="Use only previously cached OpenF1 responses")
    args = parser.parse_args()
    build(offline=args.offline)
