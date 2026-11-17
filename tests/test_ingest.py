import pandas as pd

from f1strat.clean import flag_laps
from f1strat.ingest import assemble_race_laps

T0 = pd.Timestamp("2024-03-02T15:00:00+00:00")
LAP_S = 90.0
RC_COLS = ["date", "message", "category", "flag", "scope", "sector"]


def iso(seconds):
    return (T0 + pd.Timedelta(seconds=seconds)).isoformat()


def rc_rows(*rows):
    return pd.DataFrame([{**dict.fromkeys(RC_COLS), **r} for r in rows], columns=RC_COLS)


def build(race_control=None, laps=None, stints=None, **kw):
    # Lap n runs from (n-1)*90 s to n*90 s after T0.
    if laps is None:
        laps = pd.DataFrame([
            {"driver_number": 1, "lap_number": n, "lap_duration": LAP_S,
             "is_pit_out_lap": n == 4, "date_start": iso((n - 1) * LAP_S)}
            for n in range(1, 7)])
    if stints is None:
        stints = pd.DataFrame([
            {"driver_number": 1, "stint_number": 1, "lap_start": 1, "lap_end": 3,
             "compound": "MEDIUM", "tyre_age_at_start": 0},
            {"driver_number": 1, "stint_number": 2, "lap_start": 4, "lap_end": 6,
             "compound": "hard", "tyre_age_at_start": 2}])
    pit = pd.DataFrame([{"driver_number": 1, "lap_number": 3, "pit_duration": 22.0}])
    drivers = pd.DataFrame([{"driver_number": 1, "name_acronym": "VER", "team_name": "Red Bull Racing"}])
    weather = pd.DataFrame([
        {"date": iso(0), "track_temperature": 30.0, "air_temperature": 22.0, "rainfall": 0},
        {"date": iso(200), "track_temperature": 35.0, "air_temperature": 23.0, "rainfall": 0}])
    session = {"year": 2024, "session_key": 99, "circuit_short_name": "Sakhir"}
    out = assemble_race_laps(session, laps, stints, pit,
                             race_control if race_control is not None else pd.DataFrame(),
                             weather, drivers, meeting_name="Bahrain Grand Prix",
                             round_number=1, **kw)
    return out.set_index("LapNumber")


def test_stints_compound_and_tyre_life():
    df = build()
    assert df.loc[1, "Compound"] == "MEDIUM" and df.loc[4, "Compound"] == "HARD"
    assert df.loc[1, "TyreLife"] == 1 and df.loc[3, "TyreLife"] == 3
    assert df.loc[4, "TyreLife"] == 3   # second set already had 2 laps on it
    assert df.loc[6, "TyreLife"] == 5
    assert bool(df.loc[1, "FreshTyre"]) and not bool(df.loc[4, "FreshTyre"])


def test_in_and_out_laps():
    df = build()
    assert df["InLap"].tolist() == [False, False, True, False, False, False]
    assert df["OutLap"].tolist() == [False, False, False, True, False, False]


def test_metadata_and_names():
    df = build()
    assert (df["Driver"] == "VER").all() and (df["Team"] == "Red Bull Racing").all()
    assert (df["TotalLaps"] == 6).all() and (df["Location"] == "Sakhir").all()
    assert (df["EventName"] == "Bahrain Grand Prix").all()


def test_weather_is_matched_at_lap_start():
    df = build()
    assert df.loc[1, "TrackTemp"] == 30.0 and df.loc[3, "TrackTemp"] == 30.0
    assert df.loc[4, "TrackTemp"] == 35.0


def test_clear_track_status_without_race_control():
    assert set(build()["TrackStatus"]) == {"1"}


def test_safety_car_marks_overlapping_laps_only():
    rc = rc_rows({"date": iso(365), "message": "SAFETY CAR DEPLOYED", "category": "SafetyCar"},
                 {"date": iso(440), "message": "SAFETY CAR IN THIS LAP", "category": "SafetyCar"})
    df = build(rc, sc_buffer_laps=0)
    assert [("4" in s) for s in df["TrackStatus"]] == [False, False, False, False, True, False]


def test_safety_car_buffer_covers_restart_lap():
    rc = rc_rows({"date": iso(365), "message": "SAFETY CAR DEPLOYED"},
                 {"date": iso(440), "message": "SAFETY CAR IN THIS LAP"})
    df = build(rc, sc_buffer_laps=1.0)
    assert "4" in df.loc[5, "TrackStatus"] and "4" in df.loc[6, "TrackStatus"]


def test_vsc_is_not_confused_with_safety_car():
    rc = rc_rows({"date": iso(100), "message": "VIRTUAL SAFETY CAR DEPLOYED"},
                 {"date": iso(150), "message": "VIRTUAL SAFETY CAR ENDING"})
    df = build(rc)
    assert "6" in df.loc[2, "TrackStatus"] and "4" not in df.loc[2, "TrackStatus"]
    assert df.loc[1, "TrackStatus"] == "1" and df.loc[3, "TrackStatus"] == "1"


def test_yellow_flag_window_ends_at_matching_clear():
    rc = rc_rows({"date": iso(190), "flag": "YELLOW", "scope": "Sector", "sector": 7,
                  "message": "YELLOW IN TRACK SECTOR 7"},
                 {"date": iso(210), "flag": "CLEAR", "scope": "Sector", "sector": 7,
                  "message": "CLEAR IN TRACK SECTOR 7"})
    df = build(rc)
    assert "2" in df.loc[3, "TrackStatus"]
    assert df.loc[2, "TrackStatus"] == "1" and df.loc[4, "TrackStatus"] == "1"


def test_red_flag_window():
    rc = rc_rows({"date": iso(280), "flag": "RED", "scope": "Track", "message": "RED FLAG"},
                 {"date": iso(350), "flag": "GREEN", "scope": "Track", "message": "GREEN LIGHT"})
    df = build(rc)
    assert "5" in df.loc[4, "TrackStatus"] and df.loc[5, "TrackStatus"] == "1"


def test_lap_without_start_time_has_unknown_status():
    laps = pd.DataFrame([
        {"driver_number": 1, "lap_number": n, "lap_duration": LAP_S, "is_pit_out_lap": False,
         "date_start": None if n == 2 else iso((n - 1) * LAP_S)} for n in range(1, 4)])
    df = build(laps=laps, stints=pd.DataFrame())
    assert df.loc[2, "TrackStatus"] == "" and df.loc[3, "TrackStatus"] == "1"


def test_end_to_end_with_cleaning():
    out = flag_laps(build().reset_index())
    assert out["exclude_reason"].tolist() == ["lap_one", "ok", "in_lap", "out_lap", "ok", "ok"]


def test_missing_stints_become_non_dry_compound():
    out = flag_laps(build(stints=pd.DataFrame()).reset_index())
    assert set(out.loc[out["LapNumber"] > 1, "exclude_reason"]) <= {"non_dry_compound", "in_lap", "out_lap"}


def test_vsc_converting_to_safety_car_closes_the_vsc_window():
    # China / Qatar 2024: VSC deployed, then SC deployed with no "VSC ENDING".
    rc = rc_rows({"date": iso(100), "message": "VIRTUAL SAFETY CAR DEPLOYED"},
                 {"date": iso(140), "message": "SAFETY CAR DEPLOYED"},
                 {"date": iso(200), "message": "SAFETY CAR IN THIS LAP"})
    df = build(rc, sc_buffer_laps=0)
    assert "6" in df.loc[2, "TrackStatus"] and "4" in df.loc[2, "TrackStatus"]
    assert "4" in df.loc[3, "TrackStatus"] and "6" not in df.loc[3, "TrackStatus"]
    assert df.loc[4, "TrackStatus"] == "1" and df.loc[5, "TrackStatus"] == "1"


def test_vsc_without_ending_is_closed_by_track_clear():
    rc = rc_rows({"date": iso(100), "message": "VIRTUAL SAFETY CAR DEPLOYED"},
                 {"date": iso(150), "flag": "CLEAR", "scope": "Track", "message": "TRACK CLEAR"})
    df = build(rc)
    assert "6" in df.loc[2, "TrackStatus"] and df.loc[3, "TrackStatus"] == "1"


def test_stewards_notes_do_not_start_a_safety_car():
    rc = rc_rows({"date": iso(100),
                  "message": "INCIDENT INVOLVING CAR 63 (RUS) NOTED - SAFETY CAR DEPLOYED INFRINGEMENT"})
    assert set(build(rc)["TrackStatus"]) == {"1"}
