# Publication limits and what they mean

This repository is a public snapshot of a private working repository. This page
says what was left out, why, and what must travel with any published result. It
is an engineering assessment, not legal advice. Licence detail is in
[data_licences.md](data_licences.md).

## Left out of the public repository

| Not published | Why | Effect |
|---|---|---|
| Raw, interim and processed data, including saved predictions | Records about identifiable people; reuse conditions differ by source | Reports cannot be regenerated from this repository alone |
| Player-article revision pins | Article titles are people's names | A rebuild re-derives them by rule; deleted revisions cannot be recovered |
| Hand-made announcement review | Identifies individual players and records a judgement about each | A rebuild keeps moves the published cohort removed (it warns) |
| Official figures used in a private spot check | The publisher's website terms allow personal use only | The comparison cannot be repeated from here |
| Manual audit samples | Individual records | Only the counts in `reports/extraction_audit.md` are public |
| Private working history | Contains the items above | The public history starts at the release |

Consequently the **published numbers cannot be reproduced exactly from this
repository**. The code, the protocol, the aggregate results and the
fingerprints of the frozen inputs are public; the inputs themselves are not.
See [reproducibility.md](reproducibility.md).

## Small numbers

A count from one to four in a scored group, fee band or outcome, or one that
could be worked out from other published numbers, is withheld (shown as "–" or
"withheld"). A cross-table of expectation against reported fee band and a
per-deal scatter plot were removed. Counts that only describe the pipeline (rows
excluded, fields missing, list membership of the whole cohort) are not covered
by this rule.

**This is not anonymisation.** The underlying events are public, the code is
public, and a determined reader could rebuild much of the cohort from the
sources. Removing names and small cells lowers the chance that this project
singles anyone out; it does not guarantee it.

## What must travel with any published result

- Only disclosed, paid, permanent summer transfers; 19.7% of non-free permanent
  deals have an amount, very unevenly by list.
- The target is a press-reported headline fee, not a verified contract value and
  not a market value. In the manual audit only 3 of 57 sampled amounts could be
  confirmed from a readable cited page.
- The estimate with a known destination is conditional on the buyer.
- The holdout was not blind: some of its reported fees were read during the
  pre-fit audit.
- Intervals are wide, and unreliable for small fees.
- Importances are not causes. Residuals are not evidence of mispricing.
- Not valid for undisclosed, free or loan moves, winter windows, or leagues and
  years unlike the sample.

## Known issues

- Early downloads exceeded Wikimedia's limit for unidentified clients before a
  throttle was added ([data_licences.md](data_licences.md)).
- 498 of 1,458 primary rows cite only the BBC and were not verified at source.
- At least one primary row cites a commercial shirt shop.
- Uncited upstream figures may originate in sources this project may not use;
  that cannot be excluded.
- One reader, the assistant that built the pipeline, did the manual audit and
  the announcement review. Neither was independently checked. The recall of the
  announcement screen was not measured.

## Before individual transfers are ever shown

Not done, and not part of this release: per-row attribution and revision links,
a purpose test for each personal field (no date of birth), the interval beside
every expectation, no ranking by residual and no verdict.
