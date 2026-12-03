# Reproducing the work

PowerShell, from the repository root. Python 3.11. Everything used is free.

## What works from the public repository alone

| Workflow | Needs data? | Command |
|---|---|---|
| Tests (synthetic fixtures and the committed aggregates) | no | `python -m pytest` |
| Lint | no | `python -m ruff check .` |
| The application | no | see [site/README.md](../site/README.md) |
| Rebuild a cohort from the sources | downloads it | `scripts\ingest.py` |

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

Continuous integration runs the tests and the lint. It does **not** download
data or run the pipeline on real records.

## What needs private local files

| Workflow | Needs |
|---|---|
| The published cohort, row for row | `configs/announcement_review.csv` and `configs/player_revisions.json` (not published) |
| `scripts\quality_report.py`, `scripts\audit.py` | a built cohort |
| `scripts\figures.py`, `scripts\report.py`, `scripts\export_site.py` | `data/processed/holdout_predictions.csv`, written by the one final run |
| The comparison with official figures | a private input; skipped when absent |

So the published figures **cannot be reproduced exactly** from this repository.
The reasons are in [publication_limitations.md](publication_limitations.md).

## Building a cohort from the sources

Identify yourself to Wikimedia first. The value is read from the environment,
sent only to Wikimedia hosts and never stored in the repository.

```powershell
$env:TRANSFER_VALUE_USER_AGENT = "research-bot/0.1 (<your contact URL>) python-urllib"
```
```powershell
.\.venv\Scripts\python.exe scripts\ingest.py
```

A first build makes a few thousand requests, serially and throttled, and caches
them. Read Wikimedia's current API etiquette and rate limits before running it.
Without the announcement review the pipeline **warns** and keeps moves that were
agreed before the feature cut-off, so the result contains leaked information and
is not comparable with the published cohort.

## How the recorded results were produced

1. `scripts/train_baseline.py`: fit on 2015–2021, select on 2022, freeze.
2. Commit.
3. `scripts/final_evaluation.py --run-holdout`: once. The commit recorded in
   `reports/final_results.json` is from the private history.

Both scripts now refuse to run while `reports/final_results.json` exists. The
holdout is spent: nothing may be refitted or reselected because of it.

## What was fixed

`configs/frozen_model.json` holds SHA-256 fingerprints of the processed table,
configurations and revision pins.

| Input | Fixed by |
|---|---|
| Transfer list pages | revision id (`configs/wikipedia_revisions.json`) |
| Player articles | revision id (private) |
| ECB rates, Wyscout files | URL and recorded SHA-256 (`configs/source_manifest.json`) |
| Wikidata | **not fixed**: a live database |

Versions used: Python 3.11.9, numpy 2.4.6, pandas 3.1.2, scikit-learn 1.9.1,
scipy 1.17.1, matplotlib 3.11.2. They are not pinned in `pyproject.toml`.
