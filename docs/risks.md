# Risks

> **Last updated:** 2026-12-06 (v0.2).
> 

## How to read this file

- Each risk is written as a **fact about the project as it stands today**, not as a possibility. If the fact stops being true, move the row to the Closed section with the date and what changed.
- **Rank** is ordered by impact first, then likelihood. Ratings are High / Medium / Low.
- **Trigger** is the observable event that tells us the risk has materialized or is about to.
- Update this file at every checkpoint, even if the update is "no change."
- IDs are never reused. A retired risk keeps its ID in the Closed section.

**What changed in v0.2.** The team already has the historical cohort data on Box and will collect no new data. Risks about overwritten source records, missing snapshots, an unnamed data source, and an undecided hosting environment are closed. New risks cover what a fixed, after-the-fact dataset introduces: unconfirmed extract provenance, a fixed number of cohorts, unrecorded file versions, and unspecified handling of working copies.

## 1. Business Risks

| Rank | ID | Fact | Impact | Likelihood | Trigger | Response | Owner |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 6 | B-1 | The number of students advisors could contact (`k`) is unknown, so the main success metric (recall@k) has no value of `k`. | Medium | High | First evaluation is run without a fixed `k` | Fix `k` in config before any evaluation | `[Jackson]` |
| 12 | B-2 | Nothing in the repo records who may see student-level outputs or where they may be stored. | Medium | Medium | A request for scores arrives from someone not on an access list | Define roles and approved locations with the data owner (NFR-3) | `[Trey]` |
| 14 | B-3 | Retention gains cannot be attributed to the model without a comparison group, and no pilot design exists. | Medium | Medium | A claim of "the model improved retention" is made | Keep causal claims out of reports. Design a randomized pilot separately if prospective use is approved | `[Owen]` |

## 2. Technical Risks

| Rank | ID | Fact | Impact | Likelihood | Trigger | Response | Owner |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | T-1 | The label definition does not exist yet: "retained" and its edge cases (returned stop-outs, transfers, graduation, leave of absence) are unwritten. | High | High | First training run starts before `docs/label_rules.md` exists | Write and review label rules first (FR-3). No modeling until done | `[Owen]` |
| 2 | T-12 | The data is fixed: the cohorts on Box are all we will have, and the latest cohort or cohorts may have outcomes that are not yet observable. The number of cohorts usable for testing is unknown and may be small. | High | High | cohorts have an observable outcome, or confidence intervals on test results overlap the baselines | Use rolling-origin evaluation (FR-5), report intervals, and state plainly when results are inconclusive. Do not tune on test cohorts | `[Kellen]` |
| 3 | T-11 | It is unconfirmed whether values in the Box files (grades, academic standing, major, status) are as they stood at each term or the latest corrected values at extraction time. If the latter, a term-limited feature can still contain information from later terms. | High | Medium | The data owner confirms the extracts were generated after the fact, or a value changes between two extracts of the same term | Ask who produced the files and when (requirements Open Question 3). Prefer features that are stable over time, and document which columns are affected | `[Shakil Sumon]` |
| 4 | T-5 | No leakage test or feature allowlist exists yet. The PM file includes `MIN_PAST_TERM` and `MAX_PAST_TERM`, which appear to describe each student's observed term range and so may encode the outcome. A feature built from rows dated after the as-of term would inflate metrics undetected. | High | Medium | Metrics look unusually strong on the first run, or `MAX_PAST_TERM` separates retained from stop-out students almost perfectly | Implement `tests/test_leakage.py` and the feature allowlist (FR-4) before the first model run | `[Jackson]` |
| 5 | T-13 | The repo does not state where downloaded copies of the Box files, and derived student-level outputs, may be stored. Copies outside Box sit outside Box's access controls. | High | Medium | Student-level files appear on a personal machine, in a shared drive, or in a third-party tool | Get an explicit answer from the data owner (requirements Open Question 5), then document it and enforce it with the NFR-2 check | `[Shakil Sumon]` |
| 7 | T-4 | Random Forest probabilities are uncalibrated by default, and risk-band thresholds (High/Medium/Low) are not yet chosen from data. Scores could be read as true probabilities. | Medium | High | A report treats a score of 0.9 as "90% likely to leave" | Label scores as uncalibrated (FR-8). Validate calibration before any probability is shown | `[Trey]` |
| 9 | T-14 | Files on Box can be replaced or edited by anyone with edit access, and the project records no file versions or hashes yet. A result could silently stop matching its inputs. | Medium | Medium | A rerun of a past result gives different numbers | Build the data manifest and hash check (FR-1) before the first real run | `[Kellen]` |
| 10 | T-7 | The explanation method is not chosen. A simple "global importance × encoded value" approach can mislabel protective factors as risk drivers. | Medium | Medium | A reviewer sees a high-attendance student with attendance listed as a risk factor | Implement and test direction-aware explanations (FR-10) before showing factors to anyone | `[Trey]` |
| 11 | T-10 | The cohorts span several years, and changes in policy, calendar, or student population between years are possible but unchecked. A model trained on earlier cohorts may not hold on later ones. | Medium | Medium | Test performance on a later cohort falls well below earlier cohorts | Compare per-cohort results (FR-5) and investigate large drops before pooling | `[Owen]` |

## 3. Team Risks

| Rank | ID | Fact | Impact | Likelihood | Trigger | Response | Owner |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 8 | M-1 | The repo does not record who owns each requirement, so work could be duplicated or dropped. | Medium | High | Two people work on the same component, or a requirement has no activity | Assign an owner to each FR/NFR in `requirements.md` | `[Owen]` |
| 13 | M-2 | Team size, weekly availability, and deadlines are not recorded in the repo. Plans cannot be checked against capacity. | Medium | Medium | A deadline is set without a capacity check | Fill in the Constraints section of `requirements.md` | `[Kellen]` |

## 4. External Prerequisites

**As of 2026-12-06 the team reports no outstanding external prerequisites.** The data has already been received through Box. This section is a log: add one row the moment anything outside the team's control is needed. Each row records who asked and when, so a delay can be traced.

| Prerequisite (approval, account, review, recruitment) | Requested by | Date requested | Needed by | Status | Last checked | Blocks |
| --- | --- | --- | --- | --- | --- | --- |
| Access to the historical cohort workbooks on Box | `[Group CS.050]` | `[11/2/2026]` | n/a | Received | 2026-12-06 | Nothing |

### Things that would turn into prerequisites

These are not current prerequisites. They are conditions under which one would appear, so the team can notice early:

- Any plan to **collect new data** or connect to a live source (for example the SIS) would need data access approval and would reopen the snapshot and hosting questions.
- Copying the data **outside Box's approved sharing terms** (a new tool, a shared drive, a hosted service) would need approval from the data owner and possibly a security review.
- Using **any attribute that identifies a protected group** as an input, or for auditing, would need compliance sign-off.
- A **pilot with advisors** would need recruitment, time commitments, and agreement on the intervention.
- Adopting a **new library or dataset with its own license** requires a license check.

## 5. Checkpoint Log

| Date | Changes | Updated by |
| --- | --- | --- |
| 2026-11-01 | Initial draft (v0.1). | `[Trey]` |
| 2026-12-06 | v0.2. Data confirmed as historical cohort files on Box with no new collection. Closed T-2, T-3, T-6, T-9. Rewrote B-1. Added T-11, T-12, T-13, T-14. Updated T-5 and T-10. Logged Box access as received. | `[Trey]` |

## 6. Closed Risks

| ID | Closed on | What changed |
| --- | --- | --- |
| T-2 | 2026-12-06 | Was: unconfirmed whether source systems keep past record states, so uncaptured as-of dates could be lost. No longer applies: the team has fixed historical extracts and no new data will be collected, so there is nothing to overwrite or capture. The related question of when the extracts were generated is now T-11 |
| T-3 | 2026-12-06 | Was: the data source was not named in the repo. The source is now the historical cohort workbooks on Box |
| T-6 | 2026-12-06 | Superseded by T-12. Was: the amount of data was unknown. The data is now known to be fixed, and the open question is how many cohorts have observable outcomes |
| T-9 | 2026-12-06 | Was: hosting and access control were undecided. Hosting is no longer a decision, since the data stays on Box. Handling of working copies is now T-13 |
