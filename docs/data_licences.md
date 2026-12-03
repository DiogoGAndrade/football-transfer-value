# Data licences, provenance and what they allow here

Pages read on 2026-12-02 and 2026-12-03. This is an engineering assessment, not
legal advice. **The code and the data are separate things.** A licence on this
repository's code would not and could not relicense anything extracted from a
source. No data file with individual records is in the public repository.
Code: [MIT](../LICENSE). Data-derived material: [CC BY-SA 4.0](../LICENSE-DATA.md).
Attribution: [ATTRIBUTION.md](../ATTRIBUTION.md).

## Summary

| Source | Reproduce | Adapt / model | Redistribute | Commercial | Attribution |
|---|---|---|---|---|---|
| Wikipedia text and tables | Yes | Yes | Yes, share-alike (CC BY-SA 4.0) | Yes | Page and revision |
| Wikidata structured data | Yes | Yes | Yes (CC0) | Yes | Not required |
| ECB statistics | Yes | Used for conversion; statistics not altered | Rates are not redistributed | Yes | "Source: ECB statistics" |
| Wyscout open data | Yes | Yes | Yes (CC BY 4.0) | Yes | Cite Pappalardo et al. 2019 |
| StatsBomb open data | For research | Analysis | **No** | **No** | Logo required |
| FIFA website content | Private, non-commercial use of the site | Not addressed | Limited display, non-commercial | No | Required |
| One club's website content (private spot check) | Personal use | Not addressed | **No** | **No** | – |

## Three kinds of material in this project

1. **Facts** — that a player moved between two clubs on a date for a reported
   amount. A single fact is generally not protected by copyright. A selection or
   arrangement of many facts can be, and database rights may apply in some
   places. We do not rely on "facts are free" to ignore the source licence.
2. **Extracted table content** — rows taken from Wikipedia list pages and
   infobox values taken from player articles. Treated as reuse of CC BY-SA 4.0
   material.
3. **Adaptations** — the merged, converted and filtered transfer table and any
   row-level output derived from it (for example expected values per transfer).
   CC BY-SA 4.0 section 4(b) says that including all or a substantial portion of
   a database's contents in a database in which you hold database rights makes
   that database adapted material. We therefore treat any published row-level
   table as adapted material.

## Obligations if anything row-level is published

- Attribute Wikipedia contributors and link each source page **at the revision
  used** — section 3(a).
- Say that the material was changed: parsed, merged, converted to euros,
  filtered.
- Release the table under CC BY-SA 4.0 or a compatible licence — section 3(b)
  and section 4(b).
- Keep it clearly separated from the code's licence.
- State that CC BY-SA covers the compilation and does not certify any figure.

Whether a fitted model or aggregate statistics are adapted material is not
settled by anything read here. Aggregate results and figures are therefore
published under CC BY-SA 4.0 with attribution, as a precaution. No row-level
table, fitted model or article text is published. The list pages are linked at
the revisions used; player-article revisions are attributed collectively because
listing them would name the people in the data. **A public application that
shows individual records needs this settled first**, with per-row revision
links.

## Wikimedia access rules

Read on 2026-12-03: `Wikimedia APIs/Rate limits` (edited 8 November 2026),
`API:Etiquette` (13 May 2026), the Wikidata Query Service limits (27 November
2026) and the User-Agent Policy.

- Unidentified clients: 10 requests a minute. Clients with a compliant
  User-Agent that gives contact information: 200 a minute, at most 3 in
  parallel.
- Requests here are strictly serial and at most one a second. Without contact
  information in the User-Agent the client slows itself to about 9 a minute.
- `maxlag` is sent and honoured; `429` and `Retry-After` are honoured; refusals
  (401, 403) are raised and never worked around.
- Contact details come only from the `TRANSFER_VALUE_USER_AGENT` environment
  variable, are sent only to Wikimedia hosts and are not stored in the
  repository.
- Every response is cached and revisions are pinned, so a rerun does not repeat
  completed requests.

**Disclosed shortfall.** Early runs on 2026-12-02 and 2026-12-03 sent requests
at up to about one a second with a User-Agent that carried no contact detail.
That was above the limit for unidentified clients. It was noticed on
2026-12-03, the run was stopped, the throttle above was added, and the later
downloads ran as an identified client.

## Upstream citations

Among the 2,229 table rows with a numeric permanent fee, 354 (15.9%) carry no
citation and the rest cite 296 distinct domains (1,968 citation uses). The
largest are the BBC (689 across two domains), club websites and national sports
press.

- **No Transfermarkt domain or address** appears among the citations or archive
  links of those rows. Rows citing it would be excluded automatically.
- Some cited sites are secondary aggregators (for example `fichajes.com`) whose
  own sources are unknown.
- An editor could have copied an uncited or cited figure from a source this
  project may not use. That cannot be ruled out from the page. The primary
  cohort requires a citation; the wider cohort that adds uncited rows is used
  only as a labelled sensitivity run.
- The manual audit (`reports/extraction_audit.md`) compares a sample of rows
  with their cited sources.

## Transfermarkt

The project brief records that Transfermarkt's terms restrict automated access
and AI/ML development. The terms page could not be read (the fetch tool refused
the host and it was not retried), so the exclusion rests on that restriction and
on caution. No Transfermarkt page or derivative dataset was downloaded or used.

## Personal data

The records concern professional footballers: name, date of birth, position,
career statistics and reported fees. Raw and processed data stay out of Git.
Review this again before a public application exposes individual records.

## Attribution

The full statement, with revision links, is in
[ATTRIBUTION.md](../ATTRIBUTION.md).

## Code

The code is licensed under the [MIT licence](../LICENSE), copyright Diogo
Andrade. That licence covers code only. Dependencies are open source: NumPy,
pandas, scikit-learn and SciPy (BSD-3-Clause), Matplotlib (Matplotlib licence,
BSD-style), pytest and Ruff (MIT).
