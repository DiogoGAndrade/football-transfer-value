# Data feasibility report

Verdict: **feasible, for a narrower question than the one asked**. Disclosed,
paid, permanent summer fees can be modelled from openly licensed sources at zero
cost. Market mispricing cannot be established from this data.

## Sources

Full register: [data_source_register.md](data_source_register.md).

| Need | Result |
|---|---|
| Transfer records with fees | English Wikipedia national transfer lists (CC BY-SA 4.0): 72 of 77 configured pages exist; some have no fee column |
| Player identity and age | Wikidata (CC0) |
| Pre-transfer career | Player article revisions dated before the cut-off |
| Currency | ECB monthly rates |
| Season-level performance | Not available openly for these years and leagues; Wyscout open data covers 2017/18 only |
| Contract length, wages, clauses | Not available |
| Market values | Not used: not a fee, and the main source is excluded |
| Transfermarkt and derivatives | Excluded |

## Real sample

29,632 table rows, 17,974 unique permanent-transfer records, 1,934 with a
numeric fee, **1,458** in the primary cohort (856 train, 116 validation, 171
calibration, 315 holdout). The registered gate (at least 300 development and 50
later transfers) passed. Step-by-step counts are in
[cohort_and_selection_bias.md](../reports/cohort_and_selection_bias.md).

## Risks that remain

| Risk | Effect | Where |
|---|---|---|
| Selective disclosure | Results do not carry over to undisclosed deals | selection-bias report |
| Fees are press reports | Noise and unknown definitions in the target | extraction audit |
| League mix changes by year | Chronological test is also a change of sample | final evaluation, section 1 |
| No performance, contract or injury data | Large unexplained variation | explainability report |
| Small groups | No reliable league or goalkeeper breakdown | final evaluation, section 6 |
| Rights of row-level publication | Share-alike applies | publication limitations |
