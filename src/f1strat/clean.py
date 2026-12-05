"""Lap-level quality flags for the degradation model.

Nothing is dropped here. Every lap gets an `exclude_reason` ("ok" if usable) so
you can audit exactly what was removed and why. That audit table is a good
README plot: it shows you understand the data.

FastF1 TrackStatus codes (a lap's value is a string of every status seen):
    1 clear, 2 yellow, 4 safety car, 5 red flag, 6 VSC deployed, 7 VSC ending
"""
from __future__ import annotations

import numpy as np
import pandas as pd

DRY_COMPOUNDS = {"SOFT", "MEDIUM", "HARD"}
RACE_KEYS = ["Year", "Round"]
STINT_KEYS = ["Year", "Round", "Driver", "Stint"]


def flag_laps(df: pd.DataFrame, slow_threshold: float = 1.07,
              slow_reference: str = "median") -> pd.DataFrame:
    """Annotate laps with status flags, stint features and an exclusion reason.

    A lap is "slow" if it exceeds ``slow_threshold`` times a per-race reference
    pace taken from the other usable laps. The reference is the race *median*
    by default. The race *best* ("best") breaks on races like Monaco 2024, where
    everyone cruised to save tyres and ~half the laps looked slow against one
    quick lap, even though that is simply the race pace.

    A lap whose stint has no tyre age (``TyreLife`` NaN, e.g. a stint row missing
    ``tyre_age_at_start``) is excluded as ``missing_tyre_life``: NaN wear would
    otherwise reach the model likelihood and silently break sampling.
    """
    if slow_reference not in ("median", "best"):
        raise ValueError("slow_reference must be 'median' or 'best'")
    df = df.copy()

    status = df["TrackStatus"].fillna("").astype(str)
    df["is_sc"] = status.str.contains("4")
    df["is_vsc"] = status.str.contains("[67]", regex=True)
    df["is_red"] = status.str.contains("5")
    # Unknown or anything other than pure green counts as non-green (conservative).
    df["non_green"] = ~status.apply(lambda s: s != "" and set(s) <= {"1"})

    if "Deleted" in df:
        deleted = df["Deleted"].fillna(False).astype(bool)
    else:
        deleted = pd.Series(False, index=df.index)
    compound = df["Compound"].fillna("UNKNOWN").astype(str).str.upper()

    # A matched stint with a missing tyre age gives TyreLife NaN; that lap must never
    # reach the model, where wear = TyreLife - 1 would be NaN.
    if "TyreLife" in df:
        tyre_life_na = df["TyreLife"].isna()
    else:
        tyre_life_na = pd.Series(False, index=df.index)

    conditions = [
        df["LapTimeS"].isna(),
        df["LapNumber"] == 1,
        df["InLap"],
        df["OutLap"],
        ~compound.isin(DRY_COMPOUNDS),
        tyre_life_na,
        df["non_green"],
        deleted,
    ]
    reasons = ["missing_time", "lap_one", "in_lap", "out_lap",
               "non_dry_compound", "missing_tyre_life", "non_green", "deleted"]
    df["exclude_reason"] = np.select(conditions, reasons, default="ok")

    # Slow-lap test against a per-race reference built from otherwise usable laps.
    agg = "median" if slow_reference == "median" else "min"
    ref = (
        df[df["exclude_reason"] == "ok"]
        .groupby(RACE_KEYS)["LapTimeS"].agg(agg).rename("slow_ref")
    )
    df = df.join(ref, on=RACE_KEYS)
    slow = (df["exclude_reason"] == "ok") & (df["LapTimeS"] > slow_threshold * df["slow_ref"])
    df.loc[slow, "exclude_reason"] = "slow"

    # Features the model will need.
    df["LapsRemaining"] = df["TotalLaps"] - df["LapNumber"]
    df["StintStartAge"] = (
        df.groupby(STINT_KEYS)["TyreLife"].transform("min") - 1
    )  # >0 means the stint began on used tyres
    df["is_clean"] = df["exclude_reason"] == "ok"
    return df


def exclusion_summary(df: pd.DataFrame) -> pd.Series:
    """Share of laps removed per reason (use for a README plot)."""
    return df["exclude_reason"].value_counts(normalize=True).round(4)
