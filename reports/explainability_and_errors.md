# Explainability and error analysis

Written by hand from `final_results.json`, `final_evaluation.md` and
`model_selection.md`, after the single holdout run. Nothing was changed in the
models, cohort or features afterwards. The primary model is gradient boosting
with a known destination; it is a **conditional** estimate that assumes the
buyer. It estimates a typical **reported** fee: not a verified contract amount,
not a market value and not a player's worth.

**The holdout was not blind.** While the extraction and the announcement screen
were audited, before any model was fitted, some reported fees from the holdout
years were read. No model had been fitted and no holdout statistic had been
computed (`docs/evaluation_protocol.md`, amendments 2 and 3). The windows were
scored once and nothing was changed afterwards.

All "log" errors are errors in the logarithm of the fee. The log R² of 0.63 says
how much of the variation in log fees the expectations follow; it is not accuracy
in euros, where the mean absolute error is about €9.3m.

## 1. Headline findings

1. **The model beats simple references clearly.** Holdout log MAE is 0.66,
   against 1.34 for a single historical median and 1.06 for a median by age,
   position and buying country. 62% of held-out fees lie within a factor of two
   of the expectation, and 43% within a factor of 1.5.
2. **Who is buying matters.** Adding destination information lowers log MAE from
   0.82 to 0.66 (difference −0.17, 95% interval −0.24 to −0.10). The input the
   model relies on most is the median fee the buying club paid in earlier
   windows.
3. **Uncertainty is large.** The 80% interval is the expectation divided and
   multiplied by 2.8. It covered 79.7% of held-out fees: close to nominal
   overall, but only 25% for fees under €1m.
4. **Errors are pulled towards the middle.** For reported fees under €1m the
   median expectation is 6.2 times the report; for €40m and above it is 0.67
   times.
5. **Most fees are not published.** 19.7% of non-free permanent deals carry an
   amount, from about 3% to 63% depending on the national list.
6. **The sample changes over time.** The median disclosed fee is €5.0m in
   2015–2021 and €14.9m in 2024–2025, and the share of moves to Spanish clubs
   falls from 39% to 4%.

A smaller point: ridge regression with destination reaches 0.71, so a linear
model gets most of the way. Boosting is still better by 0.05 on the holdout; it
was selected on validation, where the gap was 0.10.

## 2. What the fitted models rely on

Permutation importance on the holdout: the increase in log MAE when one input is
shuffled. **This is not a causal effect.** Correlated inputs share importance,
and shuffling creates combinations that do not occur.

| input | known destination | player and origin |
|---|---|---|
| buying club's earlier median fee | 0.33 | not given |
| selling club's earlier median fee | 0.08 | 0.11 |
| age at 31 May | 0.05 | 0.17 |
| senior national caps | 0.03 | 0.08 |
| appearances in the latest spell | 0.02 | 0.06 |
| career appearances | 0.01 | 0.05 |
| club country (buyer, then seller) | 0.02, 0.02 | –, 0.04 |

Reading it:

- The largest single input describes the buyer, not the player. It stands for
  budget, league and recruiting level together; the data cannot separate them.
- Without the buyer, age, the seller's level and international experience carry
  more.
- Removing career statistics (validation, a pre-registered sensitivity run)
  moves log MAE from 0.56 to 0.59 with the buyer, and from 0.73 to 0.92
  without it.
- Goals add little as measured here. That says something about these inputs
  (career and latest-spell totals from articles, no minutes, no season-level
  performance), not about the importance of goals in football.

## 3. Where the errors are

| group (holdout, known destination) | n | log MAE | mean log error |
|---|---|---|---|
| moves to big-five clubs | 240 | 0.60 | −0.01 |
| moves to other clubs | 75 | 0.82 | +0.22 |
| moves to English clubs | 181 | 0.57 | +0.06 |
| moves to Scottish clubs | 27 | 0.80 | +0.50 |
| players not in the fitting data | 284 | 0.67 | +0.06 |
| players in the fitting data | 31 | 0.54 | −0.09 |
| defenders | 88 | 0.71 | +0.15 |
| midfielders | 66 | 0.66 | +0.08 |
| forwards | 142 | 0.62 | −0.04 |
| 2024 | 126 | 0.66 | +0.10 |
| 2025 | 189 | 0.66 | +0.02 |

A positive mean log error means the model expected more than was reported.

- Goalkeepers and most single countries are below the minimum group size.
- "League" is only the club's country. Division is not recorded.
- Groups are small and were not tested against each other; treat differences of
  about 0.1 as noise.
- The seen-player advantage rests on 31 rows.

### Fee bands

Grouping by the reported fee conditions on the outcome, so any model with error
tends to expect too much for the cheapest deals and too little for the dearest.
The size of the effect is still a practical limit: **the model is not usable for
deals reported under about €1m** (24 held-out rows, median expectation 6.2
times the report).

### Validation against holdout

Log MAE rose from 0.56 (2022, also used to choose the model) to 0.66
(2024–2025). The bootstrap intervals overlap (0.47–0.66 and 0.59–0.72).
Rolling-origin tests inside the training period gave 0.76, 0.71 and 0.75 for
2019–2021, so error in 2022 was lower than in those years. One window cannot
show why.

### Systematic direction

On the log scale the holdout bias is small (mean +0.05). In euros the
expectation is lower than the report by €3.1m on average, and the median ratio
is 0.90: expectations estimate a typical fee, not a mean, and the largest fees
are under-predicted.

## 4. Prediction intervals

| level | factor (× and ÷) | holdout coverage | below | above | median width |
|---|---|---|---|---|---|
| 80% | 2.81 | 79.7% | 12.7% | 7.6% | €36m |
| 90% | 6.01 | 95.2% | – | – | €86m |

- A dash is a number withheld because it would reveal how a very small number of
  deals (one to four) fell.
- A €15m expectation has an 80% interval of roughly €5m to €42m.
- The 90% interval over-covers: 2023 had a heavier tail of large errors than
  2024–2025, and that tail sets its width.
- Misses are not symmetric, and coverage varies by fee band. Coverage was
  measured once on one later period; it is not guaranteed for another.
- The intervals cover model error as seen in 2023. They do not cover reporting
  error in the fee itself, selection into disclosure, or a market change.

## 5. Reported against expected

Only held-out deals are compared. Training residuals are never used to rank
players.

| held-out deals (315) | above 80% interval | below 80% interval | above 90% | below 90% |
|---|---|---|---|---|
| known destination | 24 | 40 | – | – |

A well calibrated 80% interval would leave about 63 deals outside; 64 were
outside. At 90%, 15 were outside; the split by direction is withheld.

Individual rows are in `data/processed/holdout_predictions.csv`, which stays
local. A fee **below** model expectation is not evidence of a bargain, and a fee
**above** it is not evidence of overpayment. The model does not see, among other
things:

- time left on the contract, release clauses and wages;
- bargaining position and the selling club's finances;
- injuries and fitness;
- add-ons, instalments, sell-on shares and swaps;
- minutes, season-by-season performance and playing level;
- what the buyer expected the player to become;
- whether the reported figure was accurate.

## 6. The research question

"Does the transfer market misprice players?" **This study does not answer it.**
It estimates what fee was typically reported for a deal with given
characteristics. The gap between a report and that expectation mixes omitted
information, reporting error and chance with anything one might call
mispricing, and no later outcome was studied that could separate them. The
results neither support nor reject mispricing.
