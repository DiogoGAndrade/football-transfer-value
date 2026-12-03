# Evaluation protocol (version 1)

Written and committed **before any model was fitted**. Parameters live in
[`configs/evaluation.toml`](../configs/evaluation.toml). A change to this
document or that file after the first fit must be recorded in the amendment log
below, with its reason.

## 1. Question and target

Estimate the **reported headline fee** of an observed paid permanent summer
transfer from information available before it.

- Target: natural log of the fee in nominal euros.
- Non-euro fees are converted with the ECB monthly average of the month
  *before* the transfer.
- The fee is what Wikipedia editors recorded from cited reporting. It is not a
  confirmed contractual fee, a market value or a measure of player quality.
- Where a source itemises "fixed + add-ons", the target is the fixed part and
  the row is flagged.

## 2. Cohort

One record per deal after deduplication. Excluded, with the reason recorded:
not a disclosed paid permanent transfer; cites an excluded domain; sources
disagree on the fee by more than 10% or on paid versus free; the amount is a
bound or a range; no date, or a date outside January–October of the window
year; player not identified; date of birth missing; age outside 15–42.

Loans, loan fees, free transfers, undisclosed fees, swaps and compensation are
never given a fee of zero and never enter the target.

## 3. Splits

Chronological, by summer window year. No random row splits.

| Split | Windows | Use |
|---|---|---|
| train | 2015–2021 | fit |
| validation | 2022 | model and hyper-parameter selection |
| calibration | 2023 | prediction-interval quantiles only |
| holdout | 2024–2025 | one frozen execution, **not in milestone 1** |

Feasibility gate: at least 300 development and 50 later test transfers.

**Disclosure.** While building the parser, raw fee strings and a few example
rows from all years, including holdout years, were viewed. No model, and no
summary statistic of holdout fees, was computed.

## 4. Information allowed

Fixed feature list:

- age at transfer; position group; window year;
- origin and destination club country; big-five flags;
- number and median fee of the destination club's paid signings, and of the
  origin club's paid sales, in **earlier windows only**;
- career statistics from the player's article **as it stood at least 7 days
  before the transfer**: senior appearances and goals, goals per appearance,
  latest spell appearances and goals, number of senior spells and parent clubs,
  years since senior debut, senior national caps.

Excluded: market values, anything dated after the cut-off, later performances,
contract terms and wages (unavailable, treated as missing), the list the row
came from, the fee currency, citation fields and the add-on flag.

Position comes from the pre-transfer article; where absent it falls back to the
current Wikidata value, a small, documented hindsight risk.

## 5. Models

1. Historical median of training fees.
2. Ridge regression on log fee (median imputation with missing indicators,
   standardised numerics, one-hot categoricals; categories seen fewer than 10
   times are pooled).
3. Histogram gradient boosting on the same inputs. No early stopping, because
   its internal split would be random.

## 6. Selection and metrics

- Hyper-parameters are chosen by log-scale MAE on validation, fitting on train.
- The model with the lowest validation log MAE is selected. If ridge is within
  0.01 of the best, ridge is preferred.
- Reported: log MAE, log RMSE, median absolute log error, MAE and median
  absolute error in euros, mean signed log error, and the median ratio of
  predicted to actual fee. Back-transformed predictions are estimates of a
  typical (median-like) fee, not of the mean.
- 95% bootstrap intervals for validation log MAE and for each model's
  difference from the median baseline.
- Subgroups (suppressed below n = 20): position, age band, destination and
  origin big five, predicted-fee tercile, citation present, player seen in
  training, career history available.

Diagnostics that **do not** drive selection: ridge and boosting without career
features; training without uncited fees; training without itemised add-on rows;
rolling-origin results for 2019, 2020 and 2021 inside the training period.

## 7. Prediction intervals

Split conformal on absolute log residuals, levels 80% and 90%, using the
finite-sample quantile. In milestone 1 the model is fitted on train and the
quantiles come from calibration. A rehearsal inside the training period
(fit 2015–2019, calibrate 2020, test 2021) checks coverage on later data.

Market drift and changes in list coverage break exchangeability, so nominal
coverage is not guaranteed. It must be measured on the holdout.

## 8. Final holdout

Not executed in milestone 1. Preconditions for the single frozen execution:

1. the selected specification and hyper-parameters are committed;
2. the data fingerprints (source manifest and revision pins) are committed;
3. the quality report is reviewed;
4. this protocol is unchanged, or amendments are logged;
5. the user explicitly approves the run.

Then: refit the frozen specification on 2015–2022, take interval quantiles
from 2023, evaluate 2024–2025 once, and report the result whatever it is.

## 9. Interpretation

Coefficients and permutation importances describe the fitted model, not causes.
A residual is "above" or "below model expectation"; it is not evidence of
overpayment, underpayment or an inefficient market.

## Amendment log

1. **Before any fit.** The club-history *number* of earlier paid signings or
   sales is expressed per earlier window. A running total grows with the window
   year by construction, which a chronological split would force every model to
   extrapolate.

2. **Before any fit on real data, and before the holdout was scored.** The data
   audits changed the cohort, the features and the model list. Where this
   amendment differs from the sections above, it applies.

   **Primary cohort.** One cited, single, exact reported amount for a permanent
   transfer. Additionally excluded: rows whose fee is itemised as fixed plus
   add-ons; uncited rows; dates outside **March–October** of the window year
   (section 2 said January); a club missing; an identity Wikidata does not mark
   as a footballer; an article birth date that differs from Wikidata; a later
   listing of the same deal (same player and clubs in consecutive windows, fees
   within 10%). The **wider sensitivity cohort** adds the fixed part of add-on
   rows and the uncited rows. Reason: a smaller sample with one fee definition
   is preferable to a larger mixed one.

   **Cut-off.** Article features come from the revision at or before
   min(31 May of the window year, transfer date − 30 days), replacing the 7-day
   rule, because moves are often announced well before the recorded date. A
   permanent infobox spell at the buying club starting in the cut-off year is
   removed. No other buffer is tried.

   **Features.** Age is measured at 31 May of the window year, so it does not
   depend on the transfer date. Position comes only from the pre-cut-off
   article; the current-Wikidata fallback is removed. A career total is missing
   if any of its parts is missing. United Kingdom clubs are split into nations
   by the location of their ground or office; England and Wales count as big
   five, Scotland does not (the earlier country value merged them).
   Club history counts primary-cohort deals from earlier windows, so 2024 fees
   inform the history features of 2025 rows; that is information available
   before the 2025 window.

   **Models.** Added: a median conditioned on age band, position and club
   country (origin, or destination when known), falling back to coarser groups
   below 10 training rows. Two variants are declared:

   - *player and origin*: no destination input;
   - *known destination*: all inputs, an explicitly conditional estimate.

   Seven models in all: one global median, and the conditioned median, ridge
   and boosting in each variant. Grids are unchanged. Selection is applied
   within each variant. The known-destination variant is **primary** only if its
   selected model beats the other's validation log MAE by at least 0.01.

   **Metrics.** Also log R², RMSE in euros and mean signed error in euros.
   Subgroups: reported fee band (<€1m, €1–5m, €5–15m, €15–40m, €40m+; this
   conditions on the outcome and is labelled so), season, position, age band,
   origin and destination country, player seen or unseen in the fitting data,
   career history status, article linking the destination. Differences in log
   MAE against the median baselines, and between variants, use the player-level
   bootstrap. Sensitivity runs: without career features; training on the wider
   cohort; training without articles that link the destination.

   **Final execution.** The frozen file `configs/frozen_model.json` records each
   model's parameters, the selection, the splits and SHA-256 fingerprints of the
   processed table, configurations and revision pins; it is committed before the
   run. All seven models are refitted on 2015–2022, interval quantiles come from
   2023, and 2024–2025 are scored once. Pre-registered extras: unseen and seen
   players separately; coverage overall, by season and by reported fee band;
   the two selected models also scored on the holdout rows that only the wider
   cohort contains. `scripts/final_evaluation.py` refuses a second run, a changed
   fingerprint or uncommitted code. The user's instruction for this milestone
   authorised one such run provided the protocol, data audit and feasibility
   checks pass.

   **Further disclosure.** The extraction audit compares individual records,
   including some from 2024–2025, with their sources before any model is fitted.
   The official cross-check table also shows a few holdout fees. No model has
   been fitted to any real record and no holdout fee statistic has been
   computed. Any parser correction applies to all years by the same rule.

3. **Before any fit on real data, and before the holdout was scored.** Found by
   the temporal audit and the extraction audit.

   **Moves known at the cut-off.** The date buffer of amendment 2 does not catch
   moves agreed months ahead. A text screen of the pre-cut-off revisions flagged
   205 articles that mention a signing or agreement near the buying club, and
   each was read. A deal is removed from **both** cohorts
   (`announced_before_cutoff`) when the article shows that a permanent move to
   the buyer was already agreed, announced or obligatory, or when the infobox
   already showed the permanent spell. This removed 82 rows that would otherwise
   be in the primary cohort: 46 train, 4 validation, 6 calibration, 26 holdout.
   Decisions are in `configs/announcement_review.csv`, tied to the article
   revision. A loan with only an option to buy is kept and added as a reported
   subgroup. The screen's recall was not measured.

   **Parser.** An "In" or "Out" heading written at club-heading level now keeps
   the club instead of replacing it (22 rows on one 2022 page). The rule applies
   to every year.

   **Subgroups.** Added: option loan at the buyer, and article linking the
   destination. "Citation present" from section 6 is dropped from the primary
   cohort, where every row is cited.

   **Disclosure.** The person-level reading (done by the assistant that built the
   pipeline) showed article sentences that state some reported fees, including
   fees of holdout-year deals. No model had been fitted, no holdout statistic
   was computed, and the removal rule depends on what was announced, not on the
   amount. Splits, model list, grids, metrics and selection rules are unchanged.
