import numpy as np
import pandas as pd

from f1strat.race_inputs import (estimate_prior_strength, neutralisation_periods,
                                 neutralisation_rates, pit_loss_by_circuit, pit_stop_losses)


def driver_laps(n_laps=20, in_lap=10, in_extra=10.0, out_extra=14.0, **over):
    rows = []
    for lap in range(1, n_laps + 1):
        t = 90.0 + (in_extra if lap == in_lap else out_extra if lap == in_lap + 1 else 0.0)
        rows.append(dict(Year=2024, Round=1, Location="X", Driver="VER", LapNumber=lap, LapTimeS=t,
                         InLap=lap == in_lap, OutLap=lap == in_lap + 1,
                         is_clean=lap not in (in_lap, in_lap + 1), non_green=False,
                         TotalLaps=n_laps, is_sc=False, is_vsc=False, is_red=False))
    df = pd.DataFrame(rows)
    for k, v in over.items():
        df[k] = v
    return df


def test_pit_loss_is_in_plus_out_minus_two_reference_laps():
    stops = pit_stop_losses(driver_laps())
    assert len(stops) == 1 and abs(stops["loss"].iloc[0] - 24.0) < 1e-9   # (100 + 104) - 2 * 90


def test_stops_under_yellow_or_safety_car_are_skipped():
    df = driver_laps()
    df.loc[df["LapNumber"] == 10, "non_green"] = True
    assert pit_stop_losses(df).empty


def test_stop_without_reference_laps_on_both_sides_is_skipped():
    assert pit_stop_losses(driver_laps(n_laps=12, in_lap=10)).empty   # only one lap after the stop
    assert pit_stop_losses(driver_laps(n_laps=20, in_lap=2)).empty    # only one lap before it
    assert len(pit_stop_losses(driver_laps(n_laps=20, in_lap=3))) == 1


def test_circuit_summary_drops_gross_outliers():
    stops = pd.DataFrame({"Location": ["A"] * 6, "loss": [21.0, 22.0, 22.5, 23.0, 23.5, 60.0]})
    s = pit_loss_by_circuit(stops).iloc[0]
    assert s["n_stops"] == 5 and s["dropped"] == 1 and 22.0 <= s["median_loss"] <= 23.0


def race_laps(sc_laps=(), vsc_laps=(), rnd=1, loc="X", n=30):
    rows = [dict(Year=2024, Round=rnd, Location=loc, Driver="VER", LapNumber=lap, TotalLaps=n,
                 is_sc=lap in sc_laps, is_vsc=lap in vsc_laps, is_red=False) for lap in range(1, n + 1)]
    return pd.DataFrame(rows)


def test_periods_are_runs_of_consecutive_laps():
    p = neutralisation_periods(race_laps(sc_laps=(5, 6, 7, 20), vsc_laps=(12,)))
    sc = p[p["kind"] == "SC"].sort_values("start_lap")
    assert sc["start_lap"].tolist() == [5, 20] and sc["n_laps"].tolist() == [3, 1]
    assert p[p["kind"] == "VSC"]["n_laps"].tolist() == [1]


def test_period_running_to_the_last_lap_is_closed():
    p = neutralisation_periods(race_laps(sc_laps=(28, 29, 30)))
    assert p["n_laps"].tolist() == [3]


def test_rates_are_shrunk_toward_the_global_rate():
    laps = pd.concat([race_laps(sc_laps=(5, 6), rnd=1, loc="A"), race_laps(rnd=2, loc="A"),
                      race_laps(rnd=3, loc="B"), race_laps(rnd=4, loc="B")], ignore_index=True)
    r = neutralisation_rates(laps, neutralisation_periods(laps))
    a = r[(r["Location"] == "A") & (r["kind"] == "SC")].iloc[0]
    b = r[(r["Location"] == "B") & (r["kind"] == "SC")].iloc[0]
    assert a["raw_rate"] == 0.5 and b["raw_rate"] == 0.0
    assert b["shrunk_rate"] < a["shrunk_rate"] and 0 < b["shrunk_rate"] < a["raw_rate"]


def test_prior_strength_is_large_when_circuits_look_alike_and_small_when_they_differ():
    races = np.full(10, 4.0)
    alike = np.array([2, 3, 2, 3, 2, 3, 2, 3, 2, 3])          # close to the Poisson spread
    different = np.array([0, 0, 0, 0, 0, 8, 8, 8, 8, 8])      # two clear groups
    assert estimate_prior_strength(alike, races) > 10
    assert estimate_prior_strength(different, races) < 3
    assert estimate_prior_strength(np.zeros(5), np.full(5, 3.0)) == 50.0   # no events: capped
