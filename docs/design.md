# Design

> **Status:** Draft v0.2, 2026-12-06. **Almost nothing in this document is implemented yet.** It describes the intended shape of the system. Each component carries a status: `Planned`, `Prototype`, `In progress`, or `Done`. Update statuses as the repo changes so this file always reflects what exists.
>
> **What changed from v0.1:** the snapshot store, the scheduled weekly scoring flow, the scheduler, and the hosting decision were removed. The team works with fixed historical cohort files on Box and no new data will be collected. They are replaced by a read-only intake step with a data manifest and by on-demand analysis runs.

## 1. Context

The system is a **retrospective analysis pipeline**, not a service. A modeler runs it on demand. It reads the historical cohort workbooks from Box, verifies them against a recorded manifest, builds features and labels as of a chosen term, trains and evaluates a Random Forest on earlier cohorts, and writes evaluation reports and a table of risk scores for the historical cohorts.

```mermaid
flowchart LR
    BOX[(Box: cohort workbooks, read-only)]

    subgraph REPO [Retention analysis pipeline: this repo]
        INT[Intake: verify hashes, type columns, pseudonymize]
        MAN[(Data manifest)]
        FEAT[Feature and label builder]
        TRAIN[Train and evaluate]
        REG[(Run registry and model store)]
        SCORE[Scorer for historical cohorts]
        OUT[(Scores table)]
        RPT[Evaluation reports]
    end

    OWNER([Data owner])
    MOD([Modeler])

    OWNER -. grants Box access .-> BOX
    BOX --> INT
    INT --> MAN
    INT --> FEAT
    FEAT --> TRAIN
    TRAIN --> REG
    TRAIN --> RPT
    REG --> SCORE
    FEAT --> SCORE
    SCORE --> OUT
    MOD --> TRAIN
    MOD --> RPT
```

| Component | Responsibility | Status |
| --- | --- | --- |
| Intake | Read the Box workbooks, verify each file's hash against the manifest, type columns, report missing values, pseudonymize identifiers | Prototype (loading, typing, and missing-value checks exist in `cohort_eda.ipynb`) |
| Data manifest | Record of exactly which files, versions, and hashes a run used | Planned |
| Feature and label builder | Build features using only rows at or before the as-of term, with a feature allowlist. Build labels from observed re-enrollment | Prototype (cohort roster and outcome logic exist in `cohort_eda.ipynb`) |
| Train and evaluate | Rolling-origin temporal split, Random Forest, baselines, metrics, subgroup report | Planned |
| Run registry and model store | Record every run with commit, manifest, config, and metrics. Store model artifacts | Planned |
| Scorer | Score a historical cohort at an as-of term, assign risk bands, compute explanations | Planned |
| Scores table and reports | Output files written to approved locations only | Planned |

## 2. Source Data

Three Excel workbooks on Box, with the data for each cohort and year. Column lists come from the team's file skeletons. **Grain (what one row means) is not yet confirmed.** `cohort_eda.ipynb` includes a grain report to confirm it before any join is written.

| Workbook | Expected grain | Key columns | Notes |
| --- | --- | --- | --- |
| `Predictive Modeling By Cohort.xlsx` | One row per student per term (`[confirm]`) | `STUDENT_ID`, `PAST_TERM`, `FIRST_TERM_OF_ATTENDANCE`, `STU_TYPE_CODE_DESC`, `ENROLLMENT_STATUS`, `DEGREE_AWARDED_STATUS`, `TERM_GPA`, `HIGH_SCHOOL_GPA` | Defines the cohort. `MIN_PAST_TERM` and `MAX_PAST_TERM` appear to describe each student's observed term range, so they may encode the outcome (see FR-4) |
| `grades_by_cohort.xlsx` | One row per student per term per course (`[confirm]`) | `STUDENT_ID`, `PAST_TERM`, `TRANSCRIPT_TERM`, `SUBJ_CODE`, `SUBJ_NUMBER`, `GRADE` | `DEPT_CODE` and `SUBJ_NUMBER` have missing values. Which term column is the course term is unconfirmed |
| `cohort FA need data.xlsx` | One row per student per term and level (`[confirm]`) | `STUDENT_ID`, `STUDENT_LEVL`, `SFRSTCR_TERM_CODE`, `UNMET_NEED_ROUNDED_1000`, `FA_NEED_RANGE` | `UNMET_NEED_ROUNDED_1000` contains commas.|

How cohorts are separated (one workbook per cohort, or one sheet per cohort) is handled by the loader, which reads every sheet of every matching workbook and records the source file and sheet for each row.

## 3. Key Flows

### 3.1 An analysis run

```mermaid
sequenceDiagram
    participant M as Modeler
    participant I as Intake
    participant F as Feature builder
    participant T as Trainer and evaluator
    participant R as Run registry

    M->>I: start run with config (as-of term, cohorts)
    I->>I: read Box workbooks and hash each file
    I->>I: compare hashes with the manifest, fail on mismatch
    I->>I: type columns and pseudonymize IDs
    I-->>F: typed, pseudonymized tables
    F->>F: apply feature allowlist, keep rows at or before the as-of term
    F->>F: build labels from observed re-enrollment
    F-->>T: feature and label tables
    T->>T: rolling-origin train and test, baselines, metrics, subgroup report
    T->>R: record run with commit, manifest, config, metrics
    T-->>M: evaluation report and scores table
```

### 3.2 Training and evaluation

```mermaid
flowchart TD
    A[Select cohorts whose outcome term is in the data] --> B[For each test cohort N: train only on cohorts before N]
    B --> C[Tune the Random Forest with time-aware validation inside the training cohorts]
    C --> D[Choose risk-band thresholds on validation data]
    D --> E[Evaluate once on test cohort N]
    E --> F[Compare to both baselines]
    F --> G[Subgroup report]
    G --> H[Pool results across test cohorts with confidence intervals]
    H --> I{Meets pre-agreed targets?}
    I -- yes --> J[Register model as approved candidate]
    I -- no --> K[Do not use; record result and reason]
```

Each test cohort is evaluated **once**. Tuning on it invalidates the result. With few cohorts, the rolling-origin design gives several test estimates instead of one.

## 4. Decisions Made and Deferred

### Decided (proposed, pending team confirmation)

| Decision | Reason |
| --- | --- |
| Data source is the historical cohort workbooks on Box, treated as read-only | The team already has them, and no new data will be collected |
| Every run records a data manifest of file hashes | Box files can be replaced or edited. Hashes prove which version a result came from |
| Model family is Random Forest for this phase | Team decision at kickoff. Handles mixed feature types and gives global importances |
| Label is observed re-enrollment at the next census date | A constructed label (survey rules, grade thresholds) measures our rule, not student departures |
| The as-of point is a term boundary, and features may not use later terms | The extracts are term-level, so mid-term (weekly) cutoffs are not possible. Assumption to confirm (Open Question 2) |
| Features come from an allowlist | Prevents outcome-like columns (such as `MAX_PAST_TERM`) and identifiers from reaching the model |
| Evaluation uses a rolling-origin temporal split, never a random split | A random split lets the model see future cohorts. Rolling-origin gives several test estimates from a fixed number of cohorts |
| The pipeline runs on demand against fixed data, with no scheduler | There is no live feed and no new data to process |
| Per-student explanations must account for the direction of each factor's effect | A simple "importance × encoded value" heuristic can rank a protective factor as a risk driver |
| Synthetic fixtures only in the repo | Real student data must not live in the repository |

### Deferred on purpose

| Decision | Why deferred | Decide by |
| --- | --- | --- |
| Explanation method (e.g., TreeSHAP vs. permutation-based) | Needs a library license check and a test on real feature types | Before FR-10 is implemented |
| Probability calibration method (e.g., isotonic, Platt) | Needs real outcome data and enough samples to calibrate | After the first temporal evaluation |
| Whether demographic attributes are model inputs | Legal and fairness review required | Before the feature list is frozen |
| Output format and location for reports and score tables | Depends on what the data owner approves (Open Question 5) | Before the first student-level output is written |

### Out of scope

Live or prospective scoring, snapshot capture, scheduled data feeds, a hosting platform, a dashboard, and automated retraining are all out of scope (see `requirements.md` §6). Prospective scoring would require a new data source and would reopen the hosting and snapshot questions.

## 5. Interfaces and Contracts

### 5.1 Data manifest contract

One manifest per run configuration, stored in the run registry.

| Field | Type | Notes |
| --- | --- | --- |
| `manifest_id` | string | Deterministic, from the hash of the entries below |
| `file_name` | string | Workbook name |
| `box_file_id` | string | Box file ID or path, as recorded by the team |
| `box_version` | string | Box version or modified date, if available |
| `sha256` | string | Hash of the file contents |
| `size_bytes` | int | |
| `sheets_read` | list | Sheets loaded from the workbook |
| `loaded_at` | timestamp | When the run read the file |

Rule: inputs are never modified. If a file on Box changes, the run fails until the manifest is deliberately updated and the change is recorded.

### 5.2 Feature table contract

| Column | Type | Notes |
| --- | --- | --- |
| `student_key` | string | Pseudonymous token, never a raw ID |
| `as_of_term` | int | Term code of the as-of point |
| `manifest_id` | string | Source manifest |
| `<feature_n>` | numeric/categorical | Each feature declares `source_file` and `source_term_column` in a feature registry file |

### 5.3 Scores output contract

| Column | Type | Notes |
| --- | --- | --- |
| `student_key` | string | Pseudonymous token |
| `as_of_term` | int | |
| `cohort` | int | Entering cohort |
| `model_version` | string | Registry ID |
| `manifest_id` | string | |
| `risk_score` | float [0,1] | Labeled uncalibrated unless a calibration step is validated |
| `risk_band` | enum | High / Medium / Low, from config thresholds |
| `top_factors` | list | Up to 3 factors with signed direction |
| `generated_at` | timestamp | |

The mapping from `student_key` back to a real student is held **outside** this repo, by the data owner.

### 5.4 Proposed command-line interface

| Command | Purpose |
| --- | --- |
| `retention verify-inputs --manifest PATH` | Hash the Box files and compare with the manifest |
| `retention build-features --as-of-term T` | Produce the feature and label tables |
| `retention train --config path` | Run rolling-origin training and evaluation, write the report, register the run |
| `retention score --cohort C --model VERSION` | Write the scores table for a historical cohort |
| `retention verify --run ID` | Rebuild a registered run and compare metrics |

Names are placeholders, to be settled when the first command is implemented.

### 5.5 Run registry record

| Field | Notes |
| --- | --- |
| `run_id` | |
| `type` | train / score |
| `code_commit` | Git SHA |
| `manifest_id` | Inputs used |
| `config` | Full config, including seeds, as-of term, and thresholds |
| `hyperparameters` | |
| `metrics` | With confidence intervals |
| `status` | candidate / approved / retired |
| `approved_by`, `approved_at` | Required to move to `approved` |

## 6. Data Model

```mermaid
erDiagram
    MANIFEST ||--|{ SOURCE_FILE : lists
    MANIFEST ||--o{ FEATURE_ROW : "built from"
    FEATURE_ROW ||--o| OUTCOME : "labeled by"
    FEATURE_ROW ||--o| SCORE : "scored into"
    MODEL_RUN ||--o{ SCORE : generates
    MODEL_RUN }o--|| MANIFEST : uses

    MANIFEST {
        string manifest_id PK
        timestamp created_at
    }
    SOURCE_FILE {
        string file_name
        string box_file_id
        string sha256
        string box_version
    }
    FEATURE_ROW {
        string student_key
        string manifest_id FK
        int as_of_term
        float feature_values
    }
    OUTCOME {
        string student_key
        int cohort
        boolean not_retained
        string label_rule_version
    }
    MODEL_RUN {
        string run_id PK
        string code_commit
        string status
        json config
        json metrics
    }
    SCORE {
        string student_key
        string run_id FK
        float risk_score
        string risk_band
        json top_factors
    }
```

Notes:

- `OUTCOME` comes from terms after the as-of term, and is never available to feature building for the same as-of term.
- `label_rule_version` ties each label to the written edge-case rules, so changing a rule is visible and does not silently rewrite history.

## 7. Repository Layout (proposed)

```
.
├── requirements.md
├── design.md
├── risks.md
├── config/              # as-of terms, thresholds, k, subgroup settings, approved manifest
├── docs/
│   ├── label_rules.md   # written edge-case rules for the label
│   └── data_dictionary.md
├── notebooks/
│   └── cohort_eda.ipynb # exploratory counts and missing-value audit
├── src/retention/
│   ├── intake/          # loader, manifest, hashing, pseudonymization
│   ├── features/        # feature registry (allowlist) with source term columns
│   ├── labels/
│   ├── models/
│   ├── evaluation/
│   ├── explain/
│   └── cli.py
├── tests/               # manifest, leakage, labels, split, explanation direction
├── fixtures/            # synthetic data only
└── ci/
```

## 8. Runtime and Data Handling

- **Form:** on-demand command-line runs. No always-on service, no scheduler, and no deployment.
- **Data location:** the source is on Box. The code never writes back to the source files.
- **Where code runs and where working copies live:** Whatever is approved, student-level files stay only in approved locations and follow the deletion schedule in NFR-7.
- **Local development and CI:** run entirely on synthetic fixtures. No access to real data is needed.
- **Rollback:** a scoring run names its model version, so going back means pointing at the previous approved version. Inputs are read-only, so there is nothing to roll back.

## 9. Open Technical Questions

1. Which term boundary is the as-of point, and is more than one needed (for example, end of term 1 and end of term 2)? Several as-of points multiply the feature tables and change how cohorts are split.
2. Is one model trained per as-of term, or one model with a `terms_since_entry` feature?
3. Do the extracts hold values as of each term, or the latest corrected values at extraction time? If the latter, which columns are affected (grades, standing, major, status)?
4. How many cohorts have an observable outcome, and is that enough for a rolling-origin evaluation with meaningful confidence intervals?
5. How are students who first appear mid-sequence (late enrollees, transfers) handled at an as-of term?
6. How are missing values represented in feature tables, and does the Random Forest implementation chosen handle them natively?
7. How is class imbalance handled (class weights, sampling), and is it tuned only on validation data?
8. How are pseudonymization keys managed, and who holds them?
9. Which grade rows count as belonging to the entry term: `TRANSCRIPT_TERM` or `PAST_TERM`?
10. Can the explanation method run fast enough for a full cohort within NFR-4?
