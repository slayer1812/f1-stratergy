import pandas as pd
import pytest

from f1strat.clean import flag_laps


def make_laps(rows):
    base = dict(Year=2024, Round=1, Driver="VER", Stint=1, Compound="MEDIUM",
                TyreLife=1.0, TrackStatus="1", InLap=False, OutLap=False,
                Deleted=False, TotalLaps=50)
    return pd.DataFrame([{**base, **r} for r in rows])


def reasons(df):
    return flag_laps(df)["exclude_reason"].tolist()


def test_ok_lap_is_kept():
    df = make_laps([{"LapNumber": 5, "LapTimeS": 90.0}])
    assert reasons(df) == ["ok"]


@pytest.mark.parametrize("override, expected", [
    ({"LapNumber": 1}, "lap_one"),
    ({"InLap": True}, "in_lap"),
    ({"OutLap": True}, "out_lap"),
    ({"Compound": "INTERMEDIATE"}, "non_dry_compound"),
    ({"Compound": None}, "non_dry_compound"),
    ({"TrackStatus": "14"}, "non_green"),
    ({"TrackStatus": "16"}, "non_green"),
    ({"TrackStatus": None}, "non_green"),
    ({"Deleted": True}, "deleted"),
    ({"LapTimeS": None}, "missing_time"),
])
def test_exclusions(override, expected):
    row = {"LapNumber": 5, "LapTimeS": 90.0, **override}
    df = make_laps([{"LapNumber": 6, "LapTimeS": 90.0}, row])
    assert reasons(df)[1] == expected


def test_slow_lap_relative_to_race_median():
    df = make_laps([{"LapNumber": n, "LapTimeS": s}
                    for n, s in [(2, 90.0), (3, 91.0), (4, 92.0), (5, 93.0), (6, 100.0)]])
    # median 92 -> limit 98.44, so only the 100 s lap is slow
    assert reasons(df) == ["ok", "ok", "ok", "ok", "slow"]


def test_slow_lap_relative_to_race_best_when_requested():
    df = make_laps([
        {"LapNumber": 5, "LapTimeS": 90.0},
        {"LapNumber": 6, "LapTimeS": 98.0},   # > 107% of 90 (96.3)
        {"LapNumber": 7, "LapTimeS": 92.0},
    ])
    out = flag_laps(df, slow_reference="best")
    assert out["exclude_reason"].tolist() == ["ok", "slow", "ok"]


def test_processional_race_is_not_mostly_slow():
    # Monaco-style: one quick lap, everything else 5-8% slower but consistent.
    times = [74.0] + [78.0 + 0.2 * i for i in range(20)]
    df = make_laps([{"LapNumber": n + 2, "LapTimeS": t} for n, t in enumerate(times)])
    by_best = flag_laps(df, slow_reference="best")["exclude_reason"].eq("slow").mean()
    by_median = flag_laps(df)["exclude_reason"].eq("slow").mean()
    assert by_best > 0.5 and by_median == 0


def test_invalid_reference_rejected():
    with pytest.raises(ValueError):
        flag_laps(make_laps([{"LapNumber": 5, "LapTimeS": 90.0}]), slow_reference="mean")


def test_reference_does_not_leak_across_races():
    df = pd.concat([
        make_laps([{"LapNumber": 5, "LapTimeS": 80.0}]),
        make_laps([{"LapNumber": 5, "LapTimeS": 100.0, "Round": 2}]),
    ], ignore_index=True)
    assert reasons(df) == ["ok", "ok"]


def test_stint_start_age_detects_used_tyres():
    df = make_laps([
        {"LapNumber": 5, "LapTimeS": 90.0, "TyreLife": 4.0},
        {"LapNumber": 6, "LapTimeS": 90.0, "TyreLife": 5.0},
    ])
    out = flag_laps(df)
    assert out["StintStartAge"].tolist() == [3.0, 3.0]
    assert out["LapsRemaining"].tolist() == [45, 44]
