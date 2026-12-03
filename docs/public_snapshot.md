# What this public repository contains

It is a snapshot built from a private working repository with an explicit
allowlist. Files not on the list are not copied, and the private commit history
is not published.

## Included

| Path | Content |
|---|---|
| `src/`, `scripts/` | The project's code |
| `tests/` | Automated tests with synthetic fixtures |
| `.github/workflows/ci.yml` | Lint and tests |
| `configs/evaluation.toml`, `sources.toml`, `frozen_model.json` | Cohort and protocol settings, frozen model choice |
| `configs/wikipedia_revisions.json` | Revision pins of the transfer **list** pages |
| `configs/source_manifest.json` | URLs, times and fingerprints of downloads; no names |
| `docs/` | Protocol, sources, licences, limits, screenshots |
| `reports/` | Aggregate results and figures |
| `site/` | The static application |
| `README.md`, `LICENSE`, `LICENSE-DATA.md`, `ATTRIBUTION.md`, `pyproject.toml`, `.gitignore` | Project files |

## Excluded

Raw, interim and processed data; saved predictions; audit samples;
player-article revision pins; the announcement review; the official-figure
inputs and their comparison; working notes; caches; local settings and
credentials.

## Changed while copying

`reports/final_results.json` and `reports/model_selection.json` are passed
through the small-number rule in `src/transfer_value/disclosure.py`: counts and
metrics that would reveal one to four deals are removed.
`reports/model_selection.md` is re-rendered from the filtered file. The private
originals are unchanged.

See [publication_limitations.md](publication_limitations.md) for what this
means for reproduction.
