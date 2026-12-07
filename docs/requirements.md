# Requirements

> **Status:** Draft v0.2, 2026-12-06. Revised after two facts were confirmed: the team already has the historical cohort data, hosted on Box, and there are no plans to collect new data.
>
> **What changed from v0.1:** snapshot capture, scheduled data feeds, and the hosting-environment question were removed. They only mattered if we were pulling live data from the Student Information System (SIS). They are replaced by a lighter requirement that every run records exactly which Box files it used.

## 1. Problem Statement

Our institution loses students between terms. Advisors have no systematic way to know which students are most likely not to re-enroll, early enough to contact them. This project builds and evaluates a model that, for first-time full-time (FTFT) students and estimates the probability of **not re-enrolling at the next census date**, using only information available at a fixed **as-of point** (a term boundary, for example the end of the entry term).

The model family for this phase is a **Random Forest classifier**.

**This is a retrospective project.** It works only with the historical cohort files the team already has on Box. It does not collect new data and does not connect to the SIS or learning management system. It therefore answers the question "could we have identified these students early, and how well?" and does **not** produce live scores for currently enrolled students.

Two properties of this problem shape the requirements:

- **The outcome is observed only once per term.** A model can look excellent on a label we construct ourselves (from survey answers or grade thresholds) without telling us anything about real departures. The label must come from observed re-enrollment.
- **The files were produced after the fact.** Rows can be limited by term, but it is unconfirmed whether each value (grades, academic standing, major, status) is what was known at that term or the latest corrected value at extraction time. Features must be built so they cannot use later terms, and the team must find out how the extracts were generated (see Open Questions).

## 2. Functional Requirements

Each requirement has an ID. Where behavior is not obvious, an acceptance criterion (AC) is given. Test paths are **proposed**; none exist yet. When a requirement is finished, replace its AC with the name of the CI test that proves it.

| ID | Requirement | Acceptance criterion / CI test |
| --- | --- | --- |
| FR-1 | Treat the Box cohort workbooks as **read-only inputs** and record a **data manifest** for every run: file name, Box file ID or path, file size, SHA-256 hash, Box version or modified date (if available), sheets read, and load date. | A run fails if any input file's hash differs from the manifest the run is configured with. The manifest is stored in every run-registry record. Tests use small synthetic workbooks. *Proposed test:* `tests/test_manifest.py` |
| FR-2 | **Pseudonymize** student identifiers at intake. Raw identifiers never reach feature tables, model artifacts, logs, or outputs. | A test scans feature tables, model artifacts, and logs for any column or value from the identifier list and fails if found. *Proposed test:* `tests/test_no_raw_ids.py` |
| FR-3 | Build the **label** (`not_retained`) from observed re-enrollment at the next census date, following written label rules. Cohorts whose outcome term is not in the data are marked *not yet observable* and excluded from training and testing. | The label rules document lists each edge case (returned stop-outs, transfers, graduation, approved leave of absence, withdrawn by the institution). Each has a fixture record with an expected label. A fixture cohort with no outcome term is excluded. *Proposed test:* `tests/test_label_rules.py` |
| FR-4 | Build **features** using only rows dated at or before the as-of term. Use a **feature allowlist**: any column not declared in the feature registry is rejected. | Every feature declares its source file and term column. The build fails if any row used has a term later than the as-of term, or if an unlisted column reaches the model. Fixtures include an outcome-like column (such as `MAX_PAST_TERM`) and an identifier column (a name), both of which must be rejected. *Proposed test:* `tests/test_leakage.py` |
| FR-5 | Evaluate with a **temporal, rolling-origin split**. For each test cohort N with an observable outcome, train only on cohorts earlier than N. | No student or cohort appears in both train and test. Seeds are fixed, so identical inputs give identical metrics. Results are reported per test cohort and pooled. *Proposed test:* `tests/test_temporal_split.py` |
| FR-6 | Every evaluation report includes **two baselines** on the same test cohorts: last year's retention rate by program, and a logistic regression on a small set of core features. | The report fails to generate if either baseline is missing. |
| FR-7 | Evaluation reports **PR-AUC, ROC-AUC, precision@k, recall@k, Brier score, and a calibration curve**, each with bootstrap confidence intervals. | Metrics are computed on held-out test cohorts only. `k` comes from config (see Open Questions). |
| FR-8 | Convert probabilities into **risk bands** (High / Medium / Low) using thresholds chosen on validation data and recorded in config. | Thresholds are not hard-coded. The config records which data and commit they were chosen from. Band precision and recall are reported on the held-out cohort. Probabilities are labeled "uncalibrated" in outputs unless a calibration step has been validated. |
| FR-9 | **Score a historical cohort** on demand at a given as-of term and write an output table. | Output has the columns in `design.md` §4.3. Every row carries a model version and the manifest ID of its inputs. |
| FR-10 | Provide a **per-student explanation** (top contributing factors) that respects the **direction** of each factor's effect. | A synthetic student whose only change is *higher* attendance must not receive a *higher* attendance contribution to risk. *Proposed test:* `tests/test_explanation_direction.py` |
| FR-11 | Produce a **subgroup report**: recall and false-negative rate by `[permitted groups]`. | The report is generated on every evaluation. The maximum acceptable gap is set in config, and the evaluation flags a breach. |
| FR-12 | Record every training and scoring run in a **run registry**: code commit, data manifest, config, hyperparameters, metrics. | A scoring run refuses to start without a registry record for the model it uses. |
| FR-13 | Keep a **run log**: who ran what, when, and on which inputs. | Every run writes a log entry that links to its registry record. |

## 3. Non-Functional Requirements

| ID | Requirement | Acceptance criterion |
| --- | --- | --- |
| NFR-1 | **Reproducibility.** Any past result can be rebuilt from its registry record and the Box files named in its manifest. | Re-running a registered run reproduces its metrics exactly. Checked each time the code or data manifest changes. |
| NFR-2 | **Privacy.** No real student data in the repository, CI logs, or issue tracker. | The repo uses synthetic fixtures only. A pre-commit/CI check blocks files matching the data file patterns. |
| NFR-3 | **Approved locations only.** Student-level working copies and outputs are kept only in locations the data owner approves. | Current location that allows student data to exist is on the team Box |
| NFR-4 | **Performance.** A full pipeline run (intake, features, training, evaluation) completes within 35 minutes on any team members' pc. | Timed in CI on a synthetic dataset of the target size. |
| NFR-5 | **Maintainability.** Lint, type checks, and tests run on every pull request. | CI must pass before merge. |
| NFR-6 | **Observability.** Failed, empty, or mismatched runs are visible without reading logs. | A run that produces zero rows, a schema mismatch, or a manifest mismatch fails loudly. |
| NFR-7 | **Data retention.** Local working copies and derived student-level files have a deletion schedule. | documented in the repo. |
| NFR-8 | **Portability.** Runs on Python 3.15.2 with pinned dependencies. | A lockfile is committed and CI installs from it. |

## 4. Constraints

These are limits imposed on us, not choices we made.

- **The data is fixed.** The cohorts already on Box are all the data we will have. No new data will be collected, so no new cohort or newer outcome will arrive during the project.
- **Outcomes arrive once per term**, so the latest cohort or cohorts may have outcomes that are not yet observable and cannot be used for evaluation.
- **Provenance of the extracts is unconfirmed.** We do not yet know whether values reflect each term as it happened or the latest corrected state at extraction time (Open Question 3).
- **Small samples are likely.** Per-program, per-term, or per-subgroup subsets may be small, which limits what temporal and subgroup evaluation can show.
- **Real student data cannot be put in the repository or shared with outside tools.** Access terms for the Box data apply to every copy of it.
- **Team capacity:** team size of 4, 2-3 weekly hours per person, along with weekly deadlines for capstone class.
- **External prerequisites:** the data has been received through Box. There are no other outstanding prerequisites (see `risks.md` §4).

## 5. Success Metrics

Targets in brackets are agreed **before** the first evaluation run, so they cannot be tuned to the results.

| Metric | Target |
| --- | --- |
| PR-AUC vs. best baseline on held-out cohorts | Beats both baselines by at least `[0.05]`, with confidence intervals that exclude zero difference |
| Recall@k (k = outreach capacity used for evaluation) | `[0.05]%` or higher |
| Brier score | Better than the baseline-rate predictor |
| Subgroup recall gap | Within `[0.05]` points for every reported group |
| Reproducibility | 100% of registered runs reproduce exactly |
| Input integrity | 100% of runs verify input hashes against their manifest |
| Leakage tests | 0 failures in CI |

## 6. Non-Goals

- Collecting new data, or connecting to the SIS, the learning management system, or any live data source.
- Capturing dated copies (snapshots) of changing source data, scheduled data feeds, or any process that depends on source records being overwritten.
- Live, real-time, or prospective scoring of currently enrolled students. This would need a new data feed and is not planned.
- Choosing or operating a hosting platform. The data lives on Box, and the code runs wherever the data owner's access terms allow.
- Automatic or continuous retraining.
- Delivering or managing interventions, or claiming that predictions improve retention. That needs a separate controlled pilot.
- Model families other than Random Forest in this phase (the baselines in FR-6 are comparison points only).
- A production dashboard. Output tables and static reports are enough for this phase.
- Any label built from survey answers, grade thresholds, or other rules applied to the model's own inputs.

## 7. Open Questions

| # | Question | Needed for | Owner | Status |
| --- | --- | --- | --- | --- |
| 1 | What is the exact definition of "retained" (term-to-term, year-to-year, completion), and the rules for each edge case in FR-3? | FR-3 | `[Owen]` | Open |
| 2 | Which term boundary is the as-of point (for example, end of the entry term)? Are several as-of points needed? | FR-4 | `[Kellen]` | Open |
| 3 | Were the Box extracts generated as of each term, or after the fact, so values may reflect later corrections? Who produced them and when? | FR-4, NFR-1 | `[Shakil Sumon]` | Open |
| 4 | Which cohorts and years are on Box, and for which cohorts is the outcome term present in the data? | FR-3, FR-5 | `[Trey]` | Open |
| 5 | What value of `k` (outreach capacity) should recall@k use for evaluation? | FR-7, success metrics | `[Jackson]` | Open |

### Resolved

| Question | Answer | Resolved |
| --- | --- | --- |
| What is the data source, and how many cohorts are available? | Historical cohort workbooks hosted on Box, one per cohort and year (exact list: Open Question 4) | 2026-11-14 |
| Do source systems keep or overwrite history? | Not applicable: the project uses fixed historical extracts and collects no new data | 2026-11-14 |
| Where will the pipeline run and store snapshots? | Not applicable: no snapshots are captured. Data stays on Box, and handling of working copies is Open Question 5 | 2026-12-01 |
