# Extraction and identity audit

Done on 2026-12-03, **before any model was fitted**. The sample is drawn by
`scripts/audit.py` with a fixed seed and written to
`data/processed/manual_audit_sample.csv` (not in Git). The comparison was done
by the assistant that built the pipeline, not by an independent reviewer.

## 1. Sample

57 records: a simple random block of 24 from the primary cohort, and 33 chosen
at random inside targeted strata. **Only the random block says anything about
the cohort as a whole**; the targeted strata look for particular failures. No
repeat-listing stratum was drawn because no record was in it.

| Stratum | Records |
|---|---|
| random primary | 24 |
| high fee, low fee | 5, 5 |
| non-euro fee, merged from several rows | 4, 4 |
| excluded: add-ons, conflicting sources, bound or range | 3, 3, 2 |
| excluded: no citation, identity | 3, 4 |

## 2. Against the pinned page revision

| Check | Result |
|---|---|
| Amount, currency, qualifier and type match the row text | 57 of 57 |
| Player, clubs and date match the row or rows | 57 of 57 |
| Add-on rows keep only the fixed part and are excluded | 3 of 3 |
| "Up to" and "plus" amounts are treated as bounds | 2 of 2 |

For the random block, 24 of 24 gives a 95% Wilson lower bound of about 86%
correct. A sample this size cannot rule out rare defects, and indeed the defect
in section 5 was found by a name screen, not by this sample.

## 3. Against the cited sources

| Outcome | Random block (24) | All records (57) |
|---|---|---|
| A cited page states the same amount | 1 | 3 |
| Page confirms the move; fee undisclosed or not stated | 5 | 10 |
| Cited only to the BBC, which refuses automated reading | 9 | 23 |
| Other source refused, missing, empty or not an article | 9 | 18 |
| No citation | 0 | 3 |

- **No readable source contradicted a list amount.** That is weak evidence:
  only three of 57 amounts could be confirmed.
- Club announcements usually give no figure. Where the list has a number and
  the club says "undisclosed", the number is a press report. One of the three
  confirmations is a news site's "believed to be around" estimate.
- One random record cites a shirt shop as its source, which supports nothing.
  It is the only such domain in the primary cohort and was left in.
- The BBC pages were not retried or reached through any other copy. 498 of the
  1,458 primary rows cite only the BBC. A person can check the sampled ones from
  `data/processed/manual_audit_bbc_to_check.csv`.

**So the target is a press-reported headline fee, not a verified contract
value.**

## 4. Identity, duplicates and conflicts

- Identity exclusions sampled (4): three have an article birth date differing
  from Wikidata by days or months, and one player's Wikidata item lacked the
  footballer occupation. All four look like the right person, so these rules
  exclude some good records. They were kept as registered.
- Conflicts sampled (3): two are real disagreements between lists (about 20% and
  25%). The third merged two rows with the same buyer but different sellers,
  one of which may be a different deal; it is excluded as a conflict either way.
- Duplicates: 1,604 repeated rows were merged into their deals and never summed.

## 5. Defects found and fixed before fitting

| Defect | Found by | Effect | Fix |
|---|---|---|---|
| One page gives "In"/"Out" headings the same level as the club; one club's 22 rows got the league as the club | screening club names | 22 rows, one page | heading handling, regression test |
| Wikidata calls English and Scottish clubs "United Kingdom", so Scottish clubs counted as big five | inspecting countries | club country and big-five inputs | split by ground or office, regression test |
| Moves already agreed before the feature cut-off | screening articles | 82 primary rows | removed, see `temporal_audit.md` |

Earlier parser defects (footnote digits joined to amounts, per-club tables
losing the club) are also covered by tests.

## 6. Official disclosures

A small number of figures from one listed club's annual report were compared
with the list values privately. The publisher's website terms allow personal use
only, so neither the figures nor the comparison is published. The sample was far
too small to measure how accurate list amounts are. Official figures can also be
a "total investment" including agent and solidarity costs, or include achieved
contingent amounts, so they are not the same quantity as a reported fee. They
never replaced a list value and are not a model input.

## 7. What this does not establish

- That reported fees are accurate.
- That the cohort is free of parsing errors beyond the stated bound.
- That uncited or BBC-only figures have no origin this project may not use.
