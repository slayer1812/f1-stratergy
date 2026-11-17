"""Show WHY laps in one race were marked non-green.

    python scripts/inspect_race_control.py --event Chinese
    python scripts/inspect_race_control.py --event Qatar | Tee-Object -FilePath qatar.txt

Reads the cached OpenF1 race-control messages (data/api_cache) and prints:
  1. the share of laps per track-status code,
  2. the safety car / VSC / red flag messages,
  3. every interval the pipeline derived from them, flagging any that never
     closed (an interval left open runs to the end of the race and wrongly
     removes every lap after it).
Status codes: 1 clear, 2 yellow, 4 safety car, 5 red flag, 6 VSC.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import pandas as pd

from f1strat.ingest import _dt, race_control_intervals

KEYWORDS = "SAFETY CAR|VIRTUAL|RED FLAG|PIT EXIT|RESUME|RESTART|DEPLOYED|ENDING|IN THIS LAP"
COLS = ["date", "lap_number", "flag", "scope", "sector", "message"]


def show_status_mix(race_laps: pd.DataFrame) -> None:
    mix = (race_laps["TrackStatus"].fillna("").replace("", "(unknown)")
           .value_counts(normalize=True).round(3))
    print("Share of laps per TrackStatus value:")
    print(mix.to_string())


def show_messages(rc: pd.DataFrame) -> None:
    rc = rc.copy()
    for c in COLS:
        if c not in rc.columns:
            rc[c] = None
    flag = rc["flag"].fillna("").astype(str).str.upper()
    scope = rc["scope"].fillna("").astype(str).str.upper()
    msg = rc["message"].fillna("").astype(str).str.upper()
    yellow = flag.isin(["YELLOW", "DOUBLE YELLOW"])
    clear = flag.eq("CLEAR")
    key = msg.str.contains(KEYWORDS) | flag.isin(["RED", "GREEN", "CHEQUERED"]) | (clear & scope.eq("TRACK"))
    print(f"\nRace control rows: {len(rc)} | yellow flags: {yellow.sum()} | clear flags: {clear.sum()}")
    print("\nSafety car / VSC / red / green messages:")
    print(rc.loc[key & ~yellow, COLS].to_string(index=False, max_colwidth=55))


def show_intervals(rc: pd.DataFrame, race_laps: pd.DataFrame) -> None:
    ends = [race_laps["LapStart"].max() + pd.Timedelta(minutes=2)]
    dates = _dt(rc["date"]).dropna() if "date" in rc.columns else []
    if len(dates):
        ends.append(dates.max())
    session_end = max(ends)
    iv = race_control_intervals(rc, session_end, pd.Timedelta(0))

    print("\nIntervals derived by the pipeline (SC buffer set to 0 here):")
    for kind in ("sc", "vsc", "red"):
        for a, b in iv[kind]:
            mins = (b - a).total_seconds() / 60
            note = "   <-- NEVER CLOSED, runs to end of race" if b >= session_end else ""
            print(f"  {kind:<4} {a:%H:%M:%S} -> {b:%H:%M:%S}  ({mins:5.1f} min){note}")
        if not iv[kind]:
            print(f"  {kind:<4} none")
    long_y = [(a, b) for a, b in iv["yellow"] if (b - a).total_seconds() > 300]
    print(f"  yellow: {len(iv['yellow'])} intervals, {len(long_y)} longer than 5 min")
    for a, b in long_y[:10]:
        print(f"    {a:%H:%M:%S} -> {b:%H:%M:%S}  ({(b - a).total_seconds() / 60:.1f} min)")


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--event", required=True, help="substring of the race name, e.g. Chinese")
    p.add_argument("--data-dir", type=Path, default=Path("data"))
    args = p.parse_args()

    laps = pd.read_parquet(args.data_dir / "processed" / "laps_flagged.parquet")
    laps = laps[laps["EventName"].str.contains(args.event, case=False, na=False)]
    if laps.empty:
        raise SystemExit(f"No race matching '{args.event}'")
    sk = int(laps["SessionKey"].iloc[0])
    print(f"{laps['EventName'].iloc[0]} {int(laps['Year'].iloc[0])} (session {sk}, {len(laps)} laps)\n")

    show_status_mix(laps)
    path = args.data_dir / "api_cache" / f"race_control__session_key-{sk}.json"
    if not path.exists():
        raise SystemExit(f"\nNo cached race control file at {path}")
    rc = pd.DataFrame(json.loads(path.read_text(encoding="utf-8")))
    show_messages(rc)
    show_intervals(rc, laps)


if __name__ == "__main__":
    main()
