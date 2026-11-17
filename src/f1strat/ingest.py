"""Load race data from the free OpenF1 API (api.openf1.org, 2023 onwards).

Two layers, kept apart on purpose:

* ``OpenF1Client``       HTTP + rate limiting + on-disk JSON cache (needs network)
* ``assemble_race_laps`` pure function turning the raw tables into one lap-level
                         DataFrame (no network, fully unit-tested)

The output schema matches what ``clean.flag_laps`` expects, including a
``TrackStatus`` string built with the same codes FastF1 used
(1 clear, 2 yellow, 4 safety car, 5 red, 6 VSC), reconstructed here from race
control messages by checking which time window each lap overlaps.

Every lap is kept. Filtering happens in clean.py.
"""
from __future__ import annotations

import json
import logging
import re
import time
from pathlib import Path

import numpy as np
import pandas as pd

log = logging.getLogger(__name__)

BASE_URL = "https://api.openf1.org/v1"
YELLOW_SECONDS_IF_NEVER_CLEARED = 90


# --------------------------------------------------------------------------- #
# HTTP layer
# --------------------------------------------------------------------------- #
class OpenF1Client:
    """Tiny OpenF1 client. The free tier allows 3 req/s and 30 req/min, so we
    space requests ~2.2 s apart and cache every successful response on disk,
    which means re-running (or changing the assembly logic) costs no API calls."""

    def __init__(self, cache_dir: str | Path = "data/api_cache",
                 min_interval: float = 2.2, max_retries: int = 6):
        import requests  # lazy: assemble_race_laps / tests work without it

        self._requests = requests
        self._http = requests.Session()
        self._http.headers["User-Agent"] = "f1strat (personal research project)"
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.min_interval = min_interval
        self.max_retries = max_retries
        self._last_call = 0.0

    def _cache_path(self, endpoint: str, params: dict) -> Path:
        key = "_".join(f"{k}-{params[k]}" for k in sorted(params))
        key = re.sub(r"[^A-Za-z0-9_.-]", "-", key)
        return self.cache_dir / f"{endpoint}__{key}.json"

    def _throttle(self) -> None:
        wait = self.min_interval - (time.monotonic() - self._last_call)
        if wait > 0:
            time.sleep(wait)
        self._last_call = time.monotonic()

    def get(self, endpoint: str, **params) -> pd.DataFrame:
        """GET one endpoint with equality filters. Returns an empty frame if
        the API has no rows (it answers 404 'No results found')."""
        path = self._cache_path(endpoint, params)
        if path.exists():
            return pd.DataFrame(json.loads(path.read_text(encoding="utf-8")))

        url = f"{BASE_URL}/{endpoint}"
        for attempt in range(self.max_retries):
            self._throttle()
            backoff = min(60, 5 * 2 ** attempt)
            try:
                resp = self._http.get(url, params=params, timeout=60)
            except self._requests.RequestException as exc:
                log.warning("Network error on %s %s (%s); retrying in %ss",
                            endpoint, params, exc, backoff)
                time.sleep(backoff)
                continue

            if resp.status_code == 404:
                return pd.DataFrame()
            if resp.status_code == 429 or resp.status_code >= 500:
                try:
                    delay = float(resp.headers.get("Retry-After", backoff))
                except ValueError:
                    delay = backoff
                log.warning("HTTP %s on %s; sleeping %.0fs", resp.status_code, endpoint, delay)
                time.sleep(delay)
                continue
            resp.raise_for_status()

            data = resp.json()
            if not isinstance(data, list):
                raise RuntimeError(f"Unexpected response from {url}: {str(data)[:200]}")
            if data:  # never cache empties: the data may simply not be published yet
                path.write_text(json.dumps(data), encoding="utf-8")
            return pd.DataFrame(data)

        raise RuntimeError(f"OpenF1 request failed after {self.max_retries} tries: {endpoint} {params}")


def fetch_race_tables(client: OpenF1Client, session_key: int) -> dict[str, pd.DataFrame]:
    """All raw tables needed to assemble one race (6 API calls)."""
    tables = {
        name: client.get(name, session_key=session_key)
        for name in ("laps", "stints", "pit", "race_control", "drivers")
    }
    try:
        tables["weather"] = client.get("weather", session_key=session_key)
    except Exception as exc:  # weather is a nice-to-have, never fatal
        log.warning("No weather for session %s: %s", session_key, exc)
        tables["weather"] = pd.DataFrame()
    return tables


# --------------------------------------------------------------------------- #
# Pure assembly layer
# --------------------------------------------------------------------------- #
def _ensure(df: pd.DataFrame, cols: list[str]) -> pd.DataFrame:
    df = df.copy()
    for c in cols:
        if c not in df.columns:
            df[c] = pd.NA
    return df


def _dt(s: pd.Series) -> pd.Series:
    out = pd.to_datetime(s, utc=True, format="ISO8601", errors="coerce")
    return out.dt.as_unit("ns")


def _num(s: pd.Series) -> pd.Series:
    return pd.to_numeric(s, errors="coerce")


def _pair(dates, starts, ends, session_end, name: str = "") -> list[tuple]:
    """Turn start/end marker events into (start, end) intervals."""
    out, open_t = [], None
    for t, is_start, is_end in zip(dates, starts, ends):
        if is_start and open_t is None:
            open_t = t
        elif is_end and open_t is not None:
            out.append((open_t, t))
            open_t = None
    if open_t is not None:  # never closed: assume it lasted to the end of the race
        log.warning("%s interval starting %s never closed; running it to session end", name, open_t)
        out.append((open_t, session_end))
    return out


def race_control_intervals(rc: pd.DataFrame, session_end: pd.Timestamp,
                           sc_buffer: pd.Timedelta) -> dict[str, list[tuple]]:
    """Safety car / VSC / red flag / yellow flag time windows from race control.

    Judgement calls (worth a README section):
    * the SC window is extended by ``sc_buffer`` (default one lap) to cover the
      in-lap and the restart lap, both of which are unrepresentative;
    * any sector yellow counts, because it can affect every car in the lap;
    * a VSC is closed by "VSC ENDING", by a safety car deployment (VSC converting
      into an SC) or by a track-wide CLEAR flag, whichever comes first;
    * red flag handling is the least reliable part: check the exclusion summary.
    """
    rc = _ensure(rc, ["date", "message", "flag", "scope", "sector"])
    ev = pd.DataFrame({
        "date": _dt(rc["date"]),
        "msg": rc["message"].fillna("").astype(str).str.upper(),
        "flag": rc["flag"].fillna("").astype(str).str.upper(),
        "scope": rc["scope"].fillna("").astype(str).str.upper(),
        "sector": _num(rc["sector"]),
    }).dropna(subset=["date"]).sort_values("date").reset_index(drop=True)

    virtual = ev["msg"].str.contains("VIRTUAL")
    # Stewards' notes can mention the safety car in free text; ignore those rows.
    official = ~ev["msg"].str.startswith(("INCIDENT", "FIA STEWARDS"))
    track_clear = ev["flag"].eq("CLEAR") & ev["scope"].eq("TRACK")
    sc_start = ev["msg"].str.contains("SAFETY CAR DEPLOYED") & ~virtual & official
    sc_end = (ev["msg"].str.contains("SAFETY CAR IN THIS LAP") & ~virtual & official) | track_clear
    vsc_start = ev["msg"].str.contains("VIRTUAL SAFETY CAR DEPLOYED") & official
    # A VSC often turns into a full safety car with no "VSC ENDING" message
    # (China and Qatar 2024), so a safety car deployment also ends the VSC window.
    vsc_end = (ev["msg"].str.contains("VIRTUAL SAFETY CAR ENDING") & official) | sc_start | track_clear
    red_start = ev["flag"].eq("RED")
    red_end = (ev["flag"].isin(["GREEN", "CLEAR"]) & ev["scope"].eq("TRACK")) | \
        ev["msg"].str.contains("PIT EXIT OPEN")

    d = ev["date"]
    sc = [(a, b + sc_buffer) for a, b in _pair(d, sc_start, sc_end, session_end, "SC")]
    vsc = _pair(d, vsc_start, vsc_end, session_end, "VSC")
    red = _pair(d, red_start, red_end, session_end, "red flag")

    yellow = []
    clears = ev[ev["flag"].eq("CLEAR")]
    for _, r in ev[ev["flag"].isin(["YELLOW", "DOUBLE YELLOW"])].iterrows():
        same = clears["sector"].eq(r["sector"]) if pd.notna(r["sector"]) else clears["sector"].isna()
        later = clears[same & (clears["date"] > r["date"])]
        end = later["date"].iloc[0] if len(later) else r["date"] + pd.Timedelta(seconds=YELLOW_SECONDS_IF_NEVER_CLEARED)
        yellow.append((r["date"], end))

    return {"sc": sc, "vsc": vsc, "red": red, "yellow": yellow}


def _overlaps(start: pd.Series, end: pd.Series, intervals: list[tuple]) -> pd.Series:
    mask = pd.Series(False, index=start.index)
    for a, b in intervals:
        mask |= (start < b) & (end > a)  # NaT compares False
    return mask


def assemble_race_laps(session: dict, laps: pd.DataFrame, stints: pd.DataFrame,
                       pit: pd.DataFrame, race_control: pd.DataFrame,
                       weather: pd.DataFrame, drivers: pd.DataFrame,
                       meeting_name: str = "", round_number: int = 0,
                       sc_buffer_laps: float = 1.0) -> pd.DataFrame:
    """Combine raw OpenF1 tables into one row per driver-lap (all laps kept)."""
    laps = _ensure(laps, ["driver_number", "lap_number", "lap_duration",
                          "is_pit_out_lap", "date_start"])
    df = pd.DataFrame({
        "DriverNumber": _num(laps["driver_number"]),
        "LapNumber": _num(laps["lap_number"]),
        "LapTimeS": _num(laps["lap_duration"]),
        "OutLapFlag": laps["is_pit_out_lap"].map(lambda v: bool(v) if pd.notna(v) else False),
        "LapStart": _dt(laps["date_start"]),
    }).dropna(subset=["DriverNumber", "LapNumber"])
    if df.empty:
        raise ValueError("OpenF1 returned no laps for this session")
    df = df.astype({"DriverNumber": int, "LapNumber": int})
    df = df.sort_values(["DriverNumber", "LapNumber"]).reset_index(drop=True)

    # --- driver / team names ------------------------------------------------
    drivers = _ensure(drivers, ["driver_number", "name_acronym", "team_name"])
    dmap = pd.DataFrame({
        "DriverNumber": _num(drivers["driver_number"]),
        "Driver": drivers["name_acronym"],
        "Team": drivers["team_name"],
    }).dropna(subset=["DriverNumber"]).drop_duplicates("DriverNumber")
    dmap["DriverNumber"] = dmap["DriverNumber"].astype(int)
    df = df.merge(dmap, on="DriverNumber", how="left")
    df["Driver"] = df["Driver"].fillna(df["DriverNumber"].astype(str))

    # --- tyre stint per lap -------------------------------------------------
    stints = _ensure(stints, ["driver_number", "stint_number", "lap_start",
                              "lap_end", "compound", "tyre_age_at_start"])
    st = pd.DataFrame({
        "DriverNumber": _num(stints["driver_number"]),
        "Stint": _num(stints["stint_number"]),
        "lap_start": _num(stints["lap_start"]),
        "lap_end": _num(stints["lap_end"]),
        "Compound": stints["compound"].astype("string").str.upper(),
        "age0": _num(stints["tyre_age_at_start"]),
    }).dropna(subset=["DriverNumber", "lap_start"])
    st["DriverNumber"] = st["DriverNumber"].astype(int)
    st["lap_end"] = st["lap_end"].fillna(10_000)  # open-ended final stint
    st["is_last"] = st.groupby("DriverNumber")["Stint"].transform("max") == st["Stint"]

    m = df[["DriverNumber", "LapNumber"]].reset_index().merge(st, on="DriverNumber", how="inner")
    m = m[(m["LapNumber"] >= m["lap_start"]) & (m["LapNumber"] <= m["lap_end"])]
    m = m.drop_duplicates("index").set_index("index")

    df["Stint"] = m["Stint"]
    df["Compound"] = m["Compound"].astype(object)
    # Tyre age counted like FastF1's TyreLife: 1 on the first lap of a new set.
    df["TyreLife"] = m["age0"] + (m["LapNumber"] - m["lap_start"]) + 1
    df["FreshTyre"] = (m["age0"] == 0).reindex(df.index)
    stint_first = ((m["LapNumber"] == m["lap_start"]) & (m["Stint"] > 1)).reindex(df.index, fill_value=False)
    stint_last_lap = ((m["LapNumber"] == m["lap_end"]) & ~m["is_last"]).reindex(df.index, fill_value=False)

    # --- pit in / out laps --------------------------------------------------
    pit = _ensure(pit, ["driver_number", "lap_number"])
    p = pd.DataFrame({"d": _num(pit["driver_number"]), "l": _num(pit["lap_number"])}).dropna().astype(int)
    pairs = set(zip(p["d"], p["l"]))
    in_pit = pd.Series([(d, l) in pairs for d, l in zip(df["DriverNumber"], df["LapNumber"])], index=df.index)
    after_pit = pd.Series([(d, l - 1) in pairs for d, l in zip(df["DriverNumber"], df["LapNumber"])], index=df.index)
    df["InLap"] = in_pit | stint_last_lap
    df["OutLap"] = df["OutLapFlag"] | stint_first | after_pit

    # --- lap time windows and track status ---------------------------------
    end_from_duration = df["LapStart"] + pd.to_timedelta(df["LapTimeS"], unit="s")
    next_start = df.groupby("DriverNumber")["LapStart"].shift(-1)
    df["LapEnd"] = end_from_duration.fillna(next_start)

    missing_start = df["LapStart"].isna().mean()
    if missing_start > 0.5:
        log.warning("%.0f%% of laps have no start time: track status will be unknown", 100 * missing_start)

    rc_dates = _dt(_ensure(race_control, ["date"])["date"])
    ends = [df["LapEnd"].max()] + ([rc_dates.max()] if len(rc_dates) else [])
    session_end = max(e for e in ends if pd.notna(e)) if any(pd.notna(e) for e in ends) else pd.Timestamp.now(tz="UTC")
    median_lap = float(np.nanmedian(df["LapTimeS"])) if df["LapTimeS"].notna().any() else 90.0
    iv = race_control_intervals(race_control, session_end,
                                pd.Timedelta(seconds=median_lap * sc_buffer_laps))

    status = pd.Series("1", index=df.index, dtype=object)
    for code, key in (("2", "yellow"), ("4", "sc"), ("5", "red"), ("6", "vsc")):
        hit = _overlaps(df["LapStart"], df["LapEnd"], iv[key])
        status = status + hit.map({True: code, False: ""})
    unknown = df["LapStart"].isna() | df["LapEnd"].isna()
    df["TrackStatus"] = status.where(~unknown, "")

    # --- weather at lap start ----------------------------------------------
    df["TrackTemp"], df["AirTemp"], df["Rainfall"] = np.nan, np.nan, False
    weather = _ensure(weather, ["date", "track_temperature", "air_temperature", "rainfall"])
    w = pd.DataFrame({
        "date": _dt(weather["date"]),
        "TrackTemp": _num(weather["track_temperature"]),
        "AirTemp": _num(weather["air_temperature"]),
        "rain": _num(weather["rainfall"]),
    }).dropna(subset=["date"]).sort_values("date")
    valid = df["LapStart"].notna()
    if len(w) and valid.any():
        left = df.loc[valid, ["LapStart"]].sort_values("LapStart").reset_index()
        merged = pd.merge_asof(left, w, left_on="LapStart", right_on="date",
                               direction="backward").set_index("index")
        df.loc[merged.index, "TrackTemp"] = merged["TrackTemp"]
        df.loc[merged.index, "AirTemp"] = merged["AirTemp"]
        df.loc[merged.index, "Rainfall"] = merged["rain"].fillna(0) > 0

    # --- metadata -----------------------------------------------------------
    df["Deleted"] = False  # OpenF1 has no lap-deletion flag
    df["Year"] = int(session.get("year", 0))
    df["Round"] = int(round_number)
    df["SessionKey"] = int(session.get("session_key", 0))
    df["EventName"] = meeting_name or str(session.get("country_name", ""))
    df["Location"] = str(session.get("circuit_short_name", ""))
    df["TotalLaps"] = int(df["LapNumber"].max())

    keep = ["Year", "Round", "SessionKey", "EventName", "Location", "TotalLaps",
            "Driver", "DriverNumber", "Team", "LapNumber", "Stint", "Compound",
            "TyreLife", "FreshTyre", "LapTimeS", "InLap", "OutLap", "TrackStatus",
            "Deleted", "TrackTemp", "AirTemp", "Rainfall", "LapStart"]
    return df[keep]


def load_race_laps(client: OpenF1Client, session: dict, meeting_name: str = "",
                   round_number: int = 0) -> pd.DataFrame:
    """Fetch + assemble one race."""
    t = fetch_race_tables(client, int(session["session_key"]))
    return assemble_race_laps(session, t["laps"], t["stints"], t["pit"],
                              t["race_control"], t["weather"], t["drivers"],
                              meeting_name=meeting_name, round_number=round_number)
