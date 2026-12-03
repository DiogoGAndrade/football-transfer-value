# Football Transfer Value

An independent Data Science portfolio project by Diogo Andrade.

## [Live demo →](https://football-transfer-value.pages.dev/)

**Question the data can answer:** how well can the *reported* fee of a paid,
permanent summer transfer be estimated from information available beforehand?

The motivating question, whether the transfer market misprices players, is
**not** answered here.

## Result

Two summer windows, 2024 and 2025 (315 transfers), scored once.

| model | log MAE | within a factor of 2 |
|---|---|---|
| historical median | 1.34 | – |
| median by age, position, buying country | 1.06 | – |
| gradient boosting, player and selling club | 0.82 | – |
| **gradient boosting, buyer known** | **0.66** | **62%** |

- The primary estimate is **conditional on the buyer**. Without the buyer the
  error is higher (0.82).
- Typical size in money: mean absolute error about €9.3m, median about €6.8m.
- Log R² is 0.63. It describes variation in the *logarithm* of fees and is not
  accuracy in euros.
- The 80% interval is the expectation divided and multiplied by 2.8. It covered
  79.7% of held-out fees, but only 25% of those under €1m.

![Model error on the validation window and the holdout](reports/figures/model_comparison.png)

## What the numbers are, and are not

| Term | Meaning here |
|---|---|
| Reported fee | A press or club figure compiled by Wikipedia editors. Not a verified contract amount: only 3 of 57 audited amounts could be confirmed from an accessible citation |
| Model expectation | A typical reported fee for deals like this one. Not a market value, and not what a player is worth |
| Conditional estimate | Assumes the destination club is already known |
| Above / below expectation | A gap between a report and an expectation. It mixes omitted information, reporting error and chance; it is not evidence of mispricing |

## Limits

- **Selection.** Only disclosed, paid, permanent summer transfers: about one in
  five non-free permanent deals, from about 3% to 63% depending on the national
  list. Nothing here applies to undisclosed, free or loan moves.
- **The holdout was not blind.** Some of its reported fees were read during the
  extraction and announcement audits, before any model was fitted. It was scored
  once and nothing was changed afterwards.
- **The sample shifts over time.** Which national lists carry a fee column
  changes by year; moves to Spanish clubs fall from 39% of the fitting years to
  4% of the holdout. The median disclosed fee rises from €5.0m to €14.9m.
- **Announcement screen.** Moves already agreed at the feature cut-off were
  removed by reading articles; how many were missed is unmeasured.
- **Missing variables.** No contract length, wages, injuries, add-ons or
  negotiating position.
- **Intervals** are wide, and cover low fees poorly.
- **Review.** The project was built with an AI coding assistant. The assistant
  did the manual audit and the announcement review; neither was independently
  checked.

## Application

A static page, [live here](https://football-transfer-value.pages.dev/) with its
source in [site/](site/README.md), presents these results as aggregates. It names no player or club and offers no estimate for a real individual.

![Where the model fails, by reported fee](docs/screenshots/failures.png)

## Reports

| Topic | File |
|---|---|
| Final evaluation | [reports/final_evaluation.md](reports/final_evaluation.md) |
| Interpretation and errors | [reports/explainability_and_errors.md](reports/explainability_and_errors.md) |
| Cohort and selection bias | [reports/cohort_and_selection_bias.md](reports/cohort_and_selection_bias.md) |
| Leakage checks | [reports/temporal_audit.md](reports/temporal_audit.md) |
| Manual extraction audit | [reports/extraction_audit.md](reports/extraction_audit.md) |
| Data quality | [reports/data_quality.md](reports/data_quality.md) |
| Model selection | [reports/model_selection.md](reports/model_selection.md) |
| Protocol and amendments | [docs/evaluation_protocol.md](docs/evaluation_protocol.md) |
| Sources and licences | [register](docs/data_source_register.md), [licences](docs/data_licences.md), [attribution](ATTRIBUTION.md) |
| What is not published | [limits](docs/publication_limitations.md), [snapshot contents](docs/public_snapshot.md) |
| Reproduce | [docs/reproducibility.md](docs/reproducibility.md) |

## Run the checks

```powershell
py -3.11 -m venv .venv
```
```powershell
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
```
```powershell
.\.venv\Scripts\python.exe -m pytest
```
```powershell
.\.venv\Scripts\python.exe -m ruff check .
```

Tests use synthetic fixtures and the committed aggregates. They need no data or
network, and do not exercise the pipeline on real records. This repository does
not contain the data, so the published numbers **cannot be reproduced exactly**
from it; see [docs/reproducibility.md](docs/reproducibility.md).

## Stack

Python 3.11, pandas, NumPy, scikit-learn, SciPy, Matplotlib; pytest and Ruff.
The application is plain HTML, CSS and JavaScript with no library.

## Licence

- Code: [MIT](LICENSE), © 2026 Diogo Andrade.
- Reports, figures and other data-derived material:
  [CC BY-SA 4.0](LICENSE-DATA.md).
- Sources: [ATTRIBUTION.md](ATTRIBUTION.md). Wikipedia (CC BY-SA 4.0), Wikidata
  (CC0), ECB statistics, Wyscout open data (CC BY 4.0, join check only). No
  Transfermarkt data.
