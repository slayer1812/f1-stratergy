"""Build compact JSON data for the interactive F1 strategy dashboard."""
from __future__ import annotations

import json
from pathlib import Path
import numpy as np
import pandas as pd

def build_data():
    base_dir = Path("f1-strategy") if Path("f1-strategy").exists() else Path(".")
    data_dir = base_dir / "data" / "processed"
    plots_dir = base_dir / "plots"
    out_file = base_dir / "dashboard" / "data.json"
    driver_trace_path = data_dir / "dashboard_driver_traces.json"

    # 1. Pit losses
    pit_df = pd.read_csv(data_dir / "pit_loss_by_circuit.csv")
    pit_dict = {
        row["Location"]: {
            "median_loss": round(float(row["median_loss"]), 2),
            "sd": round(float(row["sd"]), 2),
            "stops": int(row["n_stops"])
        }
        for _, row in pit_df.iterrows()
    }

    # 2. Neutralisation rates
    neut_df = pd.read_csv(data_dir / "neutralisation_rates.csv")
    neut_dict = {}
    for loc, g in neut_df.groupby("Location"):
        neut_dict[loc] = {}
        for _, r in g.iterrows():
            neut_dict[loc][r["kind"]] = {
                "rate": round(float(r["shrunk_rate"]), 3),
                "raw_rate": round(float(r["raw_rate"]), 3),
                "mean_laps": round(float(r["mean_laps"]), 1)
            }

    # 3. Posterior degradation
    post_file = data_dir / "posterior_fuel-0.050_centered_y2023-2024-2025_curv.npz"
    post_data = {}
    if post_file.exists():
        d = np.load(post_file)
        circuits = [str(x) for x in d["circuit_names"]]
        seasons = [int(x) for x in d["season_labels"]]
        mu = d["mu_log_deg"]  # (1000, 3)
        tc = d["tau_circuit"][:, None] * d["circuit_z"]  # (1000, 24)
        ts = d["tau_season"][:, None] * d["season_z"]   # (1000, 3)
        tcs = d["tau_circuit_season"][:, None] * d["circuit_season_z"] if "tau_circuit_season" in d else None

        for ci, circ in enumerate(circuits):
            post_data[circ] = {}
            for si, yr in enumerate(seasons):
                shift = tc[:, ci] + ts[:, si]
                if tcs is not None:
                    cs_idx = ci * len(seasons) + si
                    shift = shift + tcs[:, cs_idx]
                log_deg = mu + shift[:, None]
                deg_samples = np.exp(log_deg)
                means = deg_samples.mean(axis=0)
                p05 = np.percentile(deg_samples, 5, axis=0)
                p95 = np.percentile(deg_samples, 95, axis=0)
                post_data[circ][yr] = {
                    "SOFT": {"mean": round(float(means[0]), 3), "p05": round(float(p05[0]), 3), "p95": round(float(p95[0]), 3)},
                    "MEDIUM": {"mean": round(float(means[1]), 3), "p05": round(float(p05[1]), 3), "p95": round(float(p95[1]), 3)},
                    "HARD": {"mean": round(float(means[2]), 3), "p05": round(float(p05[2]), 3), "p95": round(float(p95[2]), 3)},
                }

    # 4. Strategy reports and tables for key circuits
    strategies_data = {}
    test_circuits = ["Las Vegas", "Catalunya", "Austin", "Baku", "Jeddah", "Hungaroring"]
    for circ in test_circuits:
        c_slug = circ.replace(" ", "_")
        strat_csv = plots_dir / f"strategy_{c_slug}_2025_replay.csv"
        grid_csv = plots_dir / f"grid_{c_slug}_2025_replay.csv"
        rep_txt = plots_dir / f"report_strategy_{c_slug}_2025_replay.txt"

        circ_entry = {"recommended": [], "real": [], "sensitivity": [], "grid": []}

        if strat_csv.exists():
            df_strat = pd.read_csv(strat_csv)
            circ_entry["recommended"] = [
                {
                    "strategy": r["strategy"],
                    "stops": int(r["stops"]),
                    "mean_vs_best_s": round(float(r["mean_vs_best_s"]), 2),
                    "regret_mean_s": round(float(r["regret_mean_s"]), 2),
                    "regret_p90_s": round(float(r["regret_p90_s"]), 2),
                    "prob_best": round(float(r["prob_best"]), 3),
                    "used_by": int(r["used_by"])
                }
                for _, r in df_strat.head(8).iterrows()
            ]
            real_df = df_strat[df_strat["used_by"] > 0]
            circ_entry["real"] = [
                {
                    "strategy": r["strategy"],
                    "stops": int(r["stops"]),
                    "regret_mean_s": round(float(r["regret_mean_s"]), 2),
                    "used_by": int(r["used_by"])
                }
                for _, r in real_df.iterrows()
            ]

        if grid_csv.exists():
            df_grid = pd.read_csv(grid_csv)
            circ_entry["grid"] = [
                {
                    "soft_adv_s": round(float(r.get("soft_adv_s", r.name if hasattr(r, "name") else 0)), 2),
                    "deg_scale": round(float(r["deg_scale"]), 2),
                    "best": str(r["best"]),
                    "real_gap_s": round(float(r["real_gap_s"]), 2)
                }
                for _, r in df_grid.iterrows()
            ]

        # Stint and total laps
        total_laps = 57
        if circ == "Las Vegas": total_laps = 50
        elif circ == "Catalunya": total_laps = 66
        elif circ == "Austin": total_laps = 56
        elif circ == "Baku": total_laps = 51
        elif circ == "Jeddah": total_laps = 50
        elif circ == "Hungaroring": total_laps = 70
        circ_entry["total_laps"] = total_laps

        strategies_data[circ] = circ_entry

    # 5. Clean lap telemetry samples
    laps_path = data_dir / "laps_clean.parquet"
    telemetry_samples = {}
    if laps_path.exists():
        df_laps = pd.read_parquet(laps_path)
        for circ in ["Las Vegas", "Catalunya", "Austin", "Jeddah"]:
            sub = df_laps[(df_laps["Location"] == circ) & (df_laps["Year"] == 2024)]
            if sub.empty:
                sub = df_laps[df_laps["Location"] == circ]
            
            c_samples = {}
            for comp in ["SOFT", "MEDIUM", "HARD"]:
                c_sub = sub[sub["Compound"] == comp]
                if not c_sub.empty:
                    # pick a fast stint from a frontrunner
                    top_driver = c_sub["Driver"].value_counts().index[0]
                    drv_laps = c_sub[c_sub["Driver"] == top_driver].sort_values("TyreLife")
                    if len(drv_laps) > 5:
                        c_samples[comp] = [
                            {
                                "lap": int(row["LapNumber"]),
                                "tyre_life": int(row["TyreLife"]),
                                "lap_time": round(float(row["LapTimeS"]), 3),
                                "driver": str(row["Driver"])
                            }
                            for _, row in drv_laps.head(28).iterrows()
                        ]
            telemetry_samples[circ] = c_samples

    # 6. High-fidelity Circuit vector layouts
    # Normalized 0-100 coordinates representing track perimeters
    track_coords = {
        "Catalunya": [
            [20, 85], [45, 85], [68, 85], [80, 80], [86, 70], [84, 55], [78, 48],
            [68, 45], [60, 48], [55, 58], [48, 62], [38, 60], [30, 50], [28, 38],
            [35, 28], [50, 22], [70, 20], [82, 22], [88, 30], [85, 38], [75, 40],
            [65, 36], [58, 38], [52, 45], [40, 48], [30, 52], [22, 60], [18, 72]
        ],
        "Las Vegas": [
            [15, 85], [50, 85], [85, 85], [88, 82], [88, 70], [85, 68], [70, 68],
            [65, 65], [65, 45], [72, 40], [85, 38], [88, 30], [85, 22], [70, 20],
            [40, 20], [20, 22], [15, 30], [18, 42], [25, 48], [25, 65], [18, 70]
        ],
        "Austin": [
            [15, 80], [25, 85], [40, 82], [50, 75], [58, 68], [65, 60], [72, 55],
            [78, 45], [82, 35], [78, 25], [65, 22], [50, 25], [42, 35], [40, 48],
            [35, 55], [28, 58], [22, 55], [18, 45], [20, 35], [15, 30], [12, 45],
            [10, 62], [12, 75]
        ],
        "Spa-Francorchamps": [
            [25, 90], [35, 92], [42, 85], [48, 70], [55, 55], [65, 40], [75, 28],
            [85, 20], [88, 25], [84, 38], [75, 50], [68, 60], [62, 70], [55, 78],
            [45, 80], [35, 82], [28, 78], [22, 68], [20, 55], [18, 40], [20, 28],
            [28, 22], [32, 28], [28, 45], [25, 65], [22, 80]
        ],
        "Silverstone": [
            [20, 75], [35, 82], [55, 80], [70, 75], [82, 65], [85, 50], [80, 38],
            [68, 32], [55, 30], [45, 35], [40, 48], [48, 58], [60, 58], [70, 52],
            [68, 42], [58, 40], [48, 45], [35, 48], [25, 45], [18, 50], [15, 62]
        ],
        "Monza": [
            [20, 88], [45, 88], [75, 88], [85, 84], [86, 72], [80, 62], [70, 58],
            [72, 48], [78, 42], [80, 30], [75, 20], [65, 18], [55, 22], [50, 32],
            [48, 48], [45, 62], [40, 70], [30, 75], [20, 78], [15, 82]
        ],
        "Baku": [
            [10, 85], [45, 85], [88, 85], [92, 80], [92, 60], [88, 55], [75, 55],
            [75, 42], [82, 38], [82, 25], [75, 20], [60, 20], [52, 28], [50, 38],
            [42, 40], [35, 42], [28, 40], [22, 45], [20, 60], [18, 75]
        ],
        "Jeddah": [
            [25, 92], [35, 85], [38, 72], [42, 58], [45, 42], [48, 28], [52, 15],
            [58, 12], [62, 18], [60, 32], [56, 48], [52, 62], [48, 75], [42, 85],
            [35, 92], [28, 95]
        ],
        "Hungaroring": [
            [20, 82], [42, 85], [65, 82], [78, 75], [82, 62], [78, 50], [68, 45],
            [55, 48], [52, 58], [60, 65], [68, 62], [65, 52], [52, 40], [42, 32],
            [32, 30], [25, 38], [28, 52], [35, 58], [32, 68], [22, 72]
        ]
    }

    # 7. Historical lap replay samples. These are measured lap-level fields;
    # Lap rows carry measured elapsed session offsets. Position traces are added
    # by Phase 3 for the supported dashboard circuits.
    replay = {}
    replay_circuits = ["Las Vegas", "Catalunya", "Austin", "Jeddah", "Baku", "Hungaroring"]
    replay_drivers = ["VER", "NOR", "LEC", "HAM"]
    if laps_path.exists():
        for circ in replay_circuits:
            cdf = df_laps[df_laps["Location"] == circ].copy()
            if cdf.empty:
                continue
            # Prefer 2025 for the held-out replay, then 2024, then latest data.
            years = sorted(cdf["Year"].dropna().unique().tolist(), reverse=True)
            preferred_year = 2025 if 2025 in years else (2024 if 2024 in years else years[0])
            ydf = cdf[cdf["Year"] == preferred_year].copy()
            replay[circ] = {"year": int(preferred_year), "drivers": {}}
            for driver in replay_drivers:
                ddf = ydf[ydf["Driver"] == driver].sort_values(["LapNumber", "LapStart"])
                if ddf.empty:
                    continue
                valid_starts = ddf["LapStart"].dropna()
                replay_base = valid_starts.iloc[0] if len(valid_starts) else None
                rows = []
                for _, row in ddf.iterrows():
                    if pd.isna(row.get("LapTimeS")) or pd.isna(row.get("LapNumber")):
                        continue
                    rows.append({
                        "lap": int(row["LapNumber"]),
                        "elapsed_s": round(float((row["LapStart"] - replay_base).total_seconds()), 3) if replay_base is not None and pd.notna(row["LapStart"]) else None,
                        "lap_time_s": round(float(row["LapTimeS"]), 3),
                        "compound": str(row["Compound"]),
                        "tyre_life": int(row["TyreLife"]) if pd.notna(row["TyreLife"]) else None,
                        "stint": int(row["Stint"]) if pd.notna(row["Stint"]) else None,
                        "track_temp_c": round(float(row["TrackTemp"]), 1) if pd.notna(row["TrackTemp"]) else None,
                        "air_temp_c": round(float(row["AirTemp"]), 1) if pd.notna(row["AirTemp"]) else None,
                        "rainfall": bool(row["Rainfall"]) if pd.notna(row["Rainfall"]) else False,
                        "track_status": str(row["TrackStatus"]) if pd.notna(row["TrackStatus"]) else "1",
                        "is_sc": bool(row["is_sc"]),
                        "is_vsc": bool(row["is_vsc"]),
                        "is_clean": bool(row["is_clean"]),
                    })
                if rows:
                    replay[circ]["drivers"][driver] = rows
                    replay[circ].setdefault("base_utc", replay_base.isoformat() if replay_base is not None else None)

    # 6b. Replace the former hand-authored circuit paths when the Phase 2
    # position-derived geometry artifact is available. Keep the old paths as
    # a fallback so the builder remains usable before geometry is downloaded.
    geometry_file = data_dir / "track_geometry.json"
    track_geometry = {}
    if geometry_file.exists():
        track_geometry = json.loads(geometry_file.read_text(encoding="utf-8"))
        for circuit, item in track_geometry.items():
            if item.get("points"):
                track_coords[circuit] = item["points"]

    if driver_trace_path.exists():
        driver_traces = json.loads(driver_trace_path.read_text(encoding="utf-8"))
        for circuit, traces in driver_traces.items():
            if circuit in track_geometry and traces:
                track_geometry[circuit]["driver_traces"] = traces

    # Exact OpenF1 pit-in laps and tyre changes belong to the selected driver.
    # The separate simulator inputs below remain circuit-level aggregates.
    driver_keys = {1: "VER", 4: "NOR", 16: "LEC", 44: "HAM"}
    cache_dir = base_dir / "data" / "api_cache"
    for circuit, race in replay.items():
        geometry = track_geometry.get(circuit, {})
        session_key = geometry.get("session_key")
        if session_key is None:
            continue
        pit_path = cache_dir / f"pit__session_key-{session_key}.json"
        stints_path = cache_dir / f"stints__session_key-{session_key}.json"
        if not pit_path.exists():
            continue
        pit_events = json.loads(pit_path.read_text(encoding="utf-8"))
        stint_events = json.loads(stints_path.read_text(encoding="utf-8")) if stints_path.exists() else []
        pit_history = {driver: [] for driver in driver_keys.values()}
        for event in pit_events:
            driver = driver_keys.get(int(event.get("driver_number", -1)))
            lap = event.get("lap_number")
            if driver not in pit_history or lap is None:
                continue
            number = int(lap)
            driver_stints = [s for s in stint_events if int(s.get("driver_number", -1)) == int(event["driver_number"])]
            before = [s for s in driver_stints if int(s.get("lap_end", 0)) <= number]
            after = [s for s in driver_stints if int(s.get("lap_start", 0)) > number]
            old = max(before, key=lambda s: int(s.get("lap_end", 0))) if before else None
            new = min(after, key=lambda s: int(s.get("lap_start", 10**9))) if after else None
            pit_history[driver].append({
                "lap": number,
                "from": str(old.get("compound", "UNKNOWN")).upper() if old else "UNKNOWN",
                "to": str(new.get("compound", "UNKNOWN")).upper() if new else "UNKNOWN",
                "pit_duration_s": round(float(event["pit_duration"]), 2) if event.get("pit_duration") is not None else None,
                "stationary_s": round(float(event["stop_duration"]), 2) if event.get("stop_duration") is not None else None,
            })
        for stops in pit_history.values():
            stops.sort(key=lambda stop: stop["lap"])
        race["pit_stops"] = pit_history

    full_payload = {
        "circuits": sorted(list(pit_dict.keys())),
        "pit_loss": pit_dict,
        "neutralisation": neut_dict,
        "posterior_deg": post_data,
        "strategies": strategies_data,
        "telemetry": telemetry_samples,
        "track_coords": track_coords,
        "track_geometry": track_geometry,
        "circuit_metadata": {
            circuit: item.get("metadata", {})
            for circuit, item in track_geometry.items()
            if item.get("metadata")
        },
        "replay": replay,
        "data_provenance": {
            "replay": "measured lap-level OpenF1-derived fields; browser interpolation is not GPS telemetry",
            "pit_history": "driver-specific OpenF1 pit-in laps and tyre-stint records; pit-lane time is not stationary service time",
            "driver_traces": "OpenF1 location and car-speed samples normalized to the representative racing line; selected-driver traces when available",
            "tyre_physics": "model estimate derived from posterior degradation, tyre age, lap pace, and weather",
            "track_coords": "normalized XY path derived from an OpenF1 location trace; representative racing line, not a surveyed boundary",
            "circuit_metadata": "sector boundaries are timing-aligned projections; corners are curvature-derived numbered candidates; DRS zones are clustered OpenF1 telemetry activations, not official FIA zone definitions",
            "pit_loss": "shared circuit-level estimate, not selected-driver specific",
            "neutralisation": "shared circuit-level historical rate, not selected-driver specific",
            "strategies": "shared circuit-level model ranking, not selected-driver specific"
        }
    }

    out_file.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(full_payload, indent=2)
    out_file.write_text(payload, encoding="utf-8")
    compact = json.dumps(full_payload, separators=(",", ":"), ensure_ascii=False)
    (out_file.parent / "data.js").write_text(f"window.F1_DASHBOARD_DATA = {compact};\n", encoding="utf-8")

    docs_dir = base_dir / "docs"
    if docs_dir.exists():
        for name in ("data.json", "data.js"):
            (docs_dir / name).write_bytes((out_file.parent / name).read_bytes())
    print(f"Successfully generated {out_file} ({out_file.stat().st_size / 1024:.1f} KB) and compact data.js")

if __name__ == "__main__":
    build_data()
