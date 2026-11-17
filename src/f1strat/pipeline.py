"""Multi-season download + clean, using the free OpenF1 API (2023 onwards).

    python -m f1strat.pipeline --start 2023 --end 2025

Raw per-race parquet files go to data/raw and every raw API response is cached
in data/api_cache, so reruns only fetch what is missing. A manifest records every
race's outcome, so failures are visible rather than silently skipped.

Note: 2026 uses new technical regulations. It is a different "era" for tyre
behaviour, so keep it out of the default range and treat it separately.
"""
from __future__ import annotations

import argparse
import logging
from pathlib import Path

import pandas as pd

from .clean import exclusion_summary, flag_laps

log = logging.getLogger("f1strat.pipeline")


def download_season(client, year: int, raw_dir: Path) -> list[dict]:
    from .ingest import load_race_laps

    sessions = client.get("sessions", year=year, session_name="Race")
    if sessions.empty:
        log.warning("No race sessions returned for %s", year)
        return [{"year": year, "round": 0, "event": "", "status": "failed",
                 "n_laps": 0, "error": "no sessions returned"}]

    sessions["_start"] = pd.to_datetime(sessions["date_start"], utc=True,
                                        format="ISO8601", errors="coerce")
    sessions = sessions[sessions["_start"] < pd.Timestamp.now(tz="UTC")]
    sessions = sessions.sort_values("_start").reset_index(drop=True)

    meetings = client.get("meetings", year=year)
    names = {}
    if not meetings.empty and "meeting_name" in meetings.columns:
        names = dict(zip(meetings["meeting_key"], meetings["meeting_name"]))

    manifest = []
    for rnd, (_, s) in enumerate(sessions.iterrows(), start=1):
        sk = int(s["session_key"])
        meeting = names.get(s.get("meeting_key"), "")
        path = raw_dir / f"laps_{year}_{rnd:02d}_{sk}.parquet"
        row = {"year": year, "round": rnd, "event": meeting or s.get("country_name", ""),
               "status": "ok", "n_laps": 0, "error": ""}
        try:
            if path.exists():
                row["status"], row["n_laps"] = "cached", len(pd.read_parquet(path))
            else:
                laps = load_race_laps(client, s.to_dict(), meeting_name=meeting, round_number=rnd)
                laps.to_parquet(path, index=False)
                row["n_laps"] = len(laps)
                log.info("Saved %s (%d laps)", path.name, len(laps))
        except Exception as exc:
            row.update(status="failed", error=str(exc)[:200])
            log.warning("Failed %s R%d: %s", year, rnd, exc)
        manifest.append(row)
    return manifest


def build_clean(raw_dir: Path, out_dir: Path, slow_threshold: float = 1.07) -> pd.DataFrame:
    files = sorted(raw_dir.glob("laps_*.parquet"))
    if not files:
        raise FileNotFoundError(f"No raw files in {raw_dir}")
    # Flag per race so the "fastest lap" reference never leaks across races.
    flagged = [flag_laps(pd.read_parquet(f), slow_threshold=slow_threshold) for f in files]
    laps = pd.concat(flagged, ignore_index=True)
    laps.to_parquet(out_dir / "laps_flagged.parquet", index=False)
    laps[laps["is_clean"]].to_parquet(out_dir / "laps_clean.parquet", index=False)
    return laps


def main() -> None:
    from .ingest import OpenF1Client

    p = argparse.ArgumentParser()
    p.add_argument("--start", type=int, default=2023)
    p.add_argument("--end", type=int, default=2025)
    p.add_argument("--data-dir", type=Path, default=Path("data"))
    p.add_argument("--skip-download", action="store_true")
    p.add_argument("--slow-threshold", type=float, default=1.07,
                   help="a lap is 'slow' above this multiple of the race median (default 1.07)")
    args = p.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    raw_dir, out_dir = args.data_dir / "raw", args.data_dir / "processed"
    raw_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)

    if not args.skip_download:
        client = OpenF1Client(cache_dir=args.data_dir / "api_cache")
        manifest = []
        for year in range(args.start, args.end + 1):
            manifest += download_season(client, year, raw_dir)
        pd.DataFrame(manifest).to_csv(raw_dir / "manifest.csv", index=False)
        failed = [m for m in manifest if m["status"] == "failed"]
        log.info("Races: %d ok/cached, %d failed", len(manifest) - len(failed), len(failed))

    laps = build_clean(raw_dir, out_dir, args.slow_threshold)
    print(f"\nTotal laps: {len(laps):,}  |  usable: {laps['is_clean'].sum():,}")
    print("\nWhy laps were excluded:\n", exclusion_summary(laps))


if __name__ == "__main__":
    main()
