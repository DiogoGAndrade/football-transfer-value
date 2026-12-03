"""The fixed model feature list (see docs/evaluation_protocol.md, section 4)."""

from __future__ import annotations

import numpy as np
import pandas as pd

FIRST_WINDOW = 2015
CAREER_NUMERIC = [
    "career_apps",
    "career_goals",
    "goals_per_app",
    "latest_spell_apps",
    "latest_spell_goals",
    "senior_spells",
    "parent_clubs",
    "years_since_debut",
    "national_caps",
]
BASE_NUMERIC = ["window_year", "origin_big5", "dest_big5"]
NUMERIC = ["age_at_reference", "window_year"] + CAREER_NUMERIC
CATEGORICAL = ["position_group", "origin_country", "dest_country"]
# Inputs that are only known once the buyer is. The player-and-origin variant
# drops them; the conditional-on-destination variant keeps them.
DESTINATION = [
    "dest_country",
    "dest_big5",
    "dest_prior_paid_per_window",
    "dest_prior_median_log_fee",
]


def model_matrix(
    deals: pd.DataFrame, career: bool = True, destination: bool = True
) -> pd.DataFrame:
    """Return only the allowed columns, so nothing else can reach a model.

    ``age`` is the age at 31 May of the window year, not at the transfer date.
    """
    frame = pd.DataFrame(index=deals.index)
    frame["age"] = pd.to_numeric(deals["age_at_reference"], errors="coerce").astype(float)
    for column in BASE_NUMERIC:
        frame[column] = pd.to_numeric(deals[column], errors="coerce").astype(float)
    # Per earlier window: a running total would grow mechanically with time.
    earlier = (deals["window_year"].astype(float) - FIRST_WINDOW).clip(lower=1)
    frame["dest_prior_paid_per_window"] = deals["dest_prior_paid_count"].astype(float) / earlier
    frame["origin_prior_paid_per_window"] = deals["origin_prior_paid_count"].astype(float) / earlier
    frame["dest_prior_median_log_fee"] = np.log(deals["dest_prior_median_fee"].astype(float))
    frame["origin_prior_median_log_fee"] = np.log(deals["origin_prior_median_fee"].astype(float))
    if career:
        for column in CAREER_NUMERIC:
            values = deals.get(column, pd.Series(np.nan, index=deals.index))
            frame[column] = pd.to_numeric(values, errors="coerce")
    for column in CATEGORICAL:
        frame[column] = deals[column].astype(object).where(deals[column].notna(), "missing")
    return frame if destination else frame.drop(columns=DESTINATION)
