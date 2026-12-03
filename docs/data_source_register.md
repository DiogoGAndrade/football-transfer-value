# Data source register

Sources were first read on **2026-12-02**; downloads continued on 2026-12-03. Cost of every used source: zero, no
account, no payment details. "Used" means the pipeline reads it. Exact file URLs,
revision ids, retrieval times and SHA-256 fingerprints are in
`configs/source_manifest.json` and `configs/wikipedia_revisions.json`. The pins
for player articles are kept private because the titles are people's names
(see [ATTRIBUTION.md](../ATTRIBUTION.md)). Rights detail is in
[data_licences.md](data_licences.md).

This is an engineering assessment, not legal advice.

## Used

| # | Source | Primary location | Terms | Coverage used | Redistribution | Unresolved |
|---|---|---|---|---|---|---|
| 1 | English Wikipedia transfer lists (English, Spanish, Italian, Portuguese, Scottish, Belgian, Dutch) | `https://en.wikipedia.org/wiki/List_of_English_football_transfers_summer_2018` and siblings, via the MediaWiki API | CC BY-SA 4.0; Wikimedia Terms of Use, Robot Policy, User-Agent Policy | Summer windows 2015–2025, 72 pages exist of 77 configured | Allowed with attribution and share-alike | Fees are editors' records of third-party reporting; Contact details must be supplied through an environment variable before downloading |
| 2 | English Wikipedia player articles at a past revision | Same API, `rvstart` before each transfer | As above | One revision per modelling candidate and per sampled undisclosed deal | As above | Statistics can lag reality |
| 3 | Wikidata | `https://query.wikidata.org/sparql`, `pageprops` | CC0 1.0 (structured data) | Ids, dates of birth, positions, club country (UK clubs split by ground or office), sitelink counts for the bias analysis only | Unrestricted | Live source, values can change between builds |
| 4 | ECB euro reference rates | `https://data-api.ecb.europa.eu/service/data/EXR/M.GBP+USD.EUR.SP00.A` | ESCB statistics reuse policy: free, attribute "Source: ECB statistics", statistics not modified | Monthly 2014-01 to 2025-12 | Rates are not redistributed here | Policy wording read through a summarising fetch |
| 5 | Wyscout match data (Pappalardo et al. 2019) | `https://doi.org/10.6084/m9.figshare.c.4415000.v5` | CC BY 4.0 (confirmed per file through the figshare API) | Season 2017/18 line-ups and players; join audit only | Allowed with attribution | One season only |

## Inspected, not used

| Source | Location | What was read | Decision |
|---|---|---|---|
| StatsBomb Open Data | `https://github.com/statsbomb/open-data` | `LICENSE.pdf` (user agreement, 8 September 2023) and `competitions.json` (sample, not stored in the repository) | Not used. Research use is allowed, redistribution and commercial exploitation are not, publications need the logo. Not needed for the selected cohort |
| FIFA Global Transfer Reports and website | `https://inside.fifa.com/transfer-system/transfer-reports` | Disclaimer (28 January 2026), methodology (3 February 2026), website terms (27 January 2026) | Not used. No general right to extract or redistribute the statistics; no data download found; no data retrieved |
| One listed club's annual report, 2024/25 | the club's own website | The report and the website's account terms | Private spot check only. The terms allow personal use, so no figure is published; the report is not stored here and is not a training input |
| A second listed club's regulatory filings (CMVM) | via search | News coverage of results; no terms for CMVM's system found | Not retrieved |
| dcaribou/transfermarkt-datasets | `https://github.com/dcaribou/transfermarkt-datasets` | LICENSE (CC0), README, discussion 383 (updates paused, data to 6 July 2026) | **Excluded.** Built from Transfermarkt; a repository licence cannot grant upstream rights. No data downloaded |
| Football Transfers Dataset 2005–2024 (Cumetti) | `https://doi.org/10.5281/zenodo.17921143` | Zenodo record (CC BY 4.0) and repository README, which says it was collected from transfermarkt.com | **Excluded**, same reason. No data downloaded |
| Soccer Player Transfer Dataset (IEEE Data Descriptions) | via search | Search summary only: CC BY 4.0, appears to derive from Transfermarkt | Excluded pending provenance; not verified |
| "Global Football Transfer Market 2010-2026" (Kaggle) | via search | Search summary only: states that bulk player names are generated | Rejected as partly synthetic |
| Transfermarkt | `https://www.transfermarkt.com/intern/agb` | **Not read**: the fetch tool refused the host, and it was not retried | **Excluded.** No page or derived dataset was retrieved. Rows citing its domains are excluded (none found) |
