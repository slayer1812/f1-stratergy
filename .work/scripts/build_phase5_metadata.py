"""Build circuit metadata from OpenF1 timing, position, and car telemetry."""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import pandas as pd

from f1strat.ingest import OpenF1Client

ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = ROOT / "data"
GEOMETRY = DATA_DIR / "processed" / "track_geometry.json"


def nearest_trace(trace: list[dict], t_s: float) -> tuple[int, dict]:
    idx = min(range(len(trace)), key=lambda i: abs(float(trace[i]["t_s"]) - t_s))
    return idx, trace[idx]


def path_point(points: list[list[float]], fraction: float) -> list[float]:
    if not points:
        return [50.0, 50.0]
    pos = max(0.0, min(0.999, fraction)) * len(points)
    i = int(pos) % len(points)
    j = (i + 1) % len(points)
    f = pos - int(pos)
    return [round(points[i][0] * (1 - f) + points[j][0] * f, 3),
            round(points[i][1] * (1 - f) + points[j][1] * f, 3)]


def curvature_corners(points: list[list[float]]) -> list[dict]:
    p = np.asarray(points, dtype=float)
    n = len(p)
    if n < 20:
        return []
    step = max(2, n // 35)
    scores = np.zeros(n)
    for i in range(n):
        a = p[(i - step) % n] - p[i]
        b = p[(i + step) % n] - p[i]
        na, nb = np.linalg.norm(a), np.linalg.norm(b)
        if na and nb:
            scores[i] = math.acos(float(np.clip(np.dot(a, b) / (na * nb), -1, 1)))
    candidates = [i for i in range(n) if scores[i] >= scores[(i - 1) % n] and scores[i] >= scores[(i + 1) % n] and scores[i] > 0.16]
    candidates.sort(key=lambda i: scores[i], reverse=True)
    chosen: list[int] = []
    min_sep = max(6, n // 18)
    for i in candidates:
        circular_dist = [min(abs(i - j), n - abs(i - j)) for j in chosen]
        if not chosen or all(d >= min_sep for d in circular_dist):
            chosen.append(i)
        if len(chosen) >= 20:
            break
    chosen.sort()
    return [{
        "label": f"T{k + 1:02d}",
        "fraction": round(i / n, 4),
        "x": round(float(p[i, 0]), 3),
        "y": round(float(p[i, 1]), 3),
        "curvature_rad": round(float(scores[i]), 3),
        "source": "curvature peak on OpenF1 racing line",
    } for k, i in enumerate(chosen)]


def drs_zones(trace: list[dict], points: list[list[float]], car: pd.DataFrame, base: pd.Timestamp) -> list[dict]:
    if car.empty or "drs" not in car.columns:
        return []
    car = car.copy()
    car["date"] = pd.to_datetime(car["date"], utc=True, format="ISO8601", errors="coerce")
    car["drs"] = pd.to_numeric(car["drs"], errors="coerce")
    car = car.dropna(subset=["date", "drs"]).sort_values("date")
    car["t_s"] = (car["date"] - base).dt.total_seconds()
    car["active"] = car["drs"].isin([10, 12, 14])
    active = car[car["active"]].copy()
    status = "active"
    if active.empty:
        # Value 8 means the car was detected and eligible in an activation
        # zone; retain it as a lower-confidence fallback rather than inventing
        # an official zone coordinate.
        active = car[car["drs"] == 8].copy()
        status = "eligible"
    if active.empty:
        return []
    runs = []
    start = prev = None
    for t in active["t_s"].tolist():
        if start is None or t - prev > 1.5:
            if start is not None:
                runs.append((start, prev))
            start = t
        prev = t
    if start is not None:
        runs.append((start, prev))
    observations = []
    for a, b in runs:
        if b - a < 0.5:
            continue
        ia, _ = nearest_trace(trace, a)
        ib, _ = nearest_trace(trace, b)
        observations.append({"start": ia / len(trace), "end": ib / len(trace)})
    if not observations:
        return []
    # Group repeated lap observations into spatial zones by start fraction.
    observations.sort(key=lambda x: x["start"])
    groups: list[list[dict]] = []
    for obs in observations:
        if not groups or obs["start"] - groups[-1][-1]["start"] > 0.08:
            groups.append([obs])
        else:
            groups[-1].append(obs)
    if len(groups) > 1 and groups[0][0]["start"] + 1 - groups[-1][-1]["start"] < 0.08:
        groups[0] = groups[-1] + groups[0]
        groups.pop()
    zones = []
    for k, group in enumerate(groups, 1):
        sf = float(np.mean([x["start"] for x in group])) % 1
        ef = float(np.mean([x["end"] for x in group])) % 1
        zones.append({
            "label": f"DRS {k}",
            "start_fraction": round(sf, 4),
            "end_fraction": round(ef, 4),
            "start": path_point(points, sf),
            "end": path_point(points, ef),
            "observations": len(group),
            "status": status,
            "source": "OpenF1 car_data DRS-active states 10/12/14" if status == "active" else "OpenF1 car_data DRS-eligible state 8",
        })
    return zones


def main() -> None:
    geometry = json.loads(GEOMETRY.read_text(encoding="utf-8"))
    client = OpenF1Client(cache_dir=DATA_DIR / "api_cache", min_interval=2.2)
    for circuit, item in geometry.items():
        trace = item.get("position_trace", [])
        points = item.get("points", [])
        if not trace or not points:
            continue
        base = pd.to_datetime(item["trace_base_utc"], utc=True)
        session_key = int(item["session_key"])
        driver_number = int(item["driver_number"])
        laps = client.get("laps", session_key=session_key, driver_number=driver_number)
        laps["lap_number"] = pd.to_numeric(laps.get("lap_number"), errors="coerce")
        lap = laps[laps["lap_number"] == int(item["lap"])].head(1)
        sectors = []
        if not lap.empty:
            row = lap.iloc[0]
            lap_start = pd.to_datetime(row["date_start"], utc=True)
            t0 = float((lap_start - base).total_seconds())
            durations = [float(row.get(f"duration_sector_{i}") or 0) for i in (1, 2, 3)]
            elapsed = t0
            for i, duration in enumerate(durations, 1):
                if duration <= 0:
                    continue
                elapsed += duration
                idx, sample = nearest_trace(trace, elapsed)
                sectors.append({
                    "label": f"S{i}",
                    "boundary_t_s": round(elapsed, 3),
                    "fraction": round(idx / len(trace), 4),
                    "x": round(float(sample["x"]), 3),
                    "y": round(float(sample["y"]), 3),
                    "source": "OpenF1 lap sector duration",
                })
        car = client.get("car_data", session_key=session_key, driver_number=driver_number)
        item["metadata"] = {
            "sectors": sectors,
            "corners": curvature_corners(points),
            "drs_zones": drs_zones(trace, points, car, base),
            "metadata_notes": {
                "sectors": "Boundary projected from the representative lap's measured sector durations.",
                "corners": "Numbered curvature peaks; official corner names are not supplied by OpenF1.",
                "drs_zones": "Repeated DRS-active telemetry windows clustered spatially; not an official FIA zone map.",
            },
        }
        print(f"{circuit}: sectors={len(sectors)} corners={len(item['metadata']['corners'])} drs={len(item['metadata']['drs_zones'])}")
    GEOMETRY.write_text(json.dumps(geometry, indent=2), encoding="utf-8")
    print(f"updated {GEOMETRY}")


if __name__ == "__main__":
    main()
