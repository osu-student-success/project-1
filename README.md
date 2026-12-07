# First-Year Retention Analysis

Scripts for building a combined student dataset, exploring it, charting course grades against fall-to-fall retention, and training a retention model.

**Definitions used throughout**

- **Cohort / entry term:** `FIRST_TERM_OF_ATTENDANCE`, a term code such as `202401` (Fall 2024).
- **Retained:** the student has a row in the fall one year after entry (cohort + 100, e.g. `202501`).
- **Not retained:** no row in that fall.
- **Unknown:** the next fall is not in the extract yet, so the student is excluded from rates.
- **Entry year:** fall, winter and spring after entry (term codes `cohort` through `cohort + 2`).

The repository ships **fake data only** (`FAKE-*`, `fake-students.csv`). The scripts contain commented-out paths to a real (`NDA`) dataset that is not included.

---

## Data files

| File | What it is |
|---|---|
| `FAKE_Predictive_Modeling_By_Cohort.xlsx` | One sheet per cohort (`202001`–`202401`), 20 columns: student attributes by term (GPA, standing, admit type, campus, etc.). |
| `FAKE_Grades_by_cohort.xlsx` | One sheet per cohort (`202001`–`202401`), 7 columns: `Student_ID`, `PAST_TERM`, `TRANSCRIPT_TERM`, `DEPT_CODE`, `SUBJ_CODE`, `SUBJ_NUMBER`, `GRADE`. |
| `FAKE-combined-dataset.xlsx` | Output of `data-combiner.py`. Single sheet `Combined`, 27 columns, about 20,000 rows covering 765 students in cohorts 2020–2024. Input to most scripts. |
| `fake-students.csv` | Output of `generate-dataset.py`. 210 synthetic students with 16 columns (`gpa`, `credits_*`, `fafsa`, `major`, `dropped_out`, ...). Not used by any other script here. |

The fake extracts contain no financial-aid workbook, so `UNMET_NEED_ROUNDED_1000` and `FA_NEED_RANGE` are absent from the combined file.

---

## Scripts

### 1. Data preparation

| Script | Purpose | Input | Output |
|---|---|---|---|
| `data-combiner.py` | Joins the predictive and grades workbooks (and an optional aid workbook via `AID_PATH`) on `STUDENT_ID` + term, collapses repeated degree-status rows, and adds `RETENTION_FLAG` (1 retained, 0 not, blank if the next fall is not covered). Prints retention by cohort. | `data/FAKE_Predictive_Modeling_By_Cohort.xlsx`, `data/FAKE_Grades_by_cohort.xlsx` | `data/FAKE-combined-dataset.xlsx` |
| `generate-dataset.py` | Generates a synthetic 210-student CSV where dropout probability depends on GPA, credits, dropped classes, major/minor changes, FAFSA, work hours, etc. Seed 42. | none | `data/fake-students.csv` |

### 2. Exploratory data analysis (needs private data)

| Script | Purpose |
|---|---|
| `common.py` | Shared module (not run directly). Loads the three private workbooks, types and cleans columns, builds the first-time full-time (FTFT) roster, and builds student-level aggregates. Contains salted ID hashing (`STUDENT_ID_SALT` environment variable) and a small-cell warning (`MIN_CELL = 10`). |
| `run_eda.py` | Data profile, grain/duplicate checks, roster exclusion waterfall, join audit, missingness by cohort and by outcome, and an outcome-leakage check on `MIN_PAST_TERM`/`MAX_PAST_TERM`. Figures go to `eda_outputs/figures/`. |
| `course_stop-out_analysis.py` | Stop-out rates by course, department, grade and cohort. Writes six PNG figures to `eda_outputs/course_analysis/figures/`. |

> `common.py`, `run_eda.py` and `course_stop-out_analysis.py` read from a `data_private/` folder (workbooks matching `Predictive Modeling By Cohort*.xlsx`, `grades_by_cohort*.xlsx`, and for `common.py` also `cohort FA need*.xlsx`). They **will not run** on the fake files as shipped. `run_eda.py` contains several sections in one file.

### 3. Grade and retention charts and tables (run on the combined dataset)

| Script | Output |
|---|---|
| `grade-retention-charts.py` | PDFs in `outputs/`: for MTH 251, MTH 252, CH 201 and ENGR 100 (including 100H), students not retained by first grade in the course. Also two multi-course PDFs (retained / not retained) for students who took at least two of the four courses. |
| `grade-retention-charts_1.py` | Identical to the above except the output folder is `Defense/outputs/`. |
| `dfw-course-tables.py` | For the 2021–2024 cohorts, counts of students with a D/F/W (D+, D, D-, F, W) in each focus course (ENGR 100/100H, CH 201, MTH 251, MTH 252, MTH 112Z, WR 121Z) and in each course pair, split into Stayed / Left. Writes PNG tables and `dfw-course-tables.xlsx` to `Defense/outputs/dfw-course-tables/`. |

### 4. Per-sheet retention and course scripts (command-line tools)

These operate on a workbook with one sheet per cohort and write CSV or PNG results. Run `retention.py` first; the others read its `student_outcomes.csv` files.

| Script | Purpose |
|---|---|
| `retention.py` | Fall-to-fall retention per cohort. FTFT = `PAST_TERM == cohort`, `STU_STATUS_CODE_DESC == "New Student"`, `ENROLLMENT_STATUS == "F"`. Writes `retention_summary.csv` and `student_outcomes.csv` per sheet to `retention_output/<sheet>/`. |
| `engr100.py` | How many FTFT students took ENGR 100 and how many were retained vs. not retained, per cohort. Writes `engr100_summary.csv` and `engr100_retention.png`. |
| `engr100_grades_by_outcome.py` | ENGR 100 grade distribution for retained vs. not retained students (counts, or `--percent`). Uses the grade from the student's latest term. |
| `failed_courses_by_outcome.py` | Per cohort, students who failed listed courses (`--courses`), retained vs. not retained. |
| `first_term_course_pairs.py` | Per cohort, students who took both courses of a pair in their first term and failed either one, retained vs. not retained. |

### 5. Retention model (scikit-learn random forest)

| Script | Purpose |
|---|---|
| `dropout-model.py` | Trains a random forest (300 trees, depth 6, min leaf 5, seed 42) on entry years through 2024 to predict **not retained**. Features: admit type, campus, admit college, first-term standing, enrollment status, student type, high school GPA, first-term and first-year GPA, quality points, D/F/W counts and rate. Saves the model and four charts. Subcommands: `train` (default), `predict`. |
| `weighted-model.py` | Same forest, but adds course-taking, course-failure and aid features, and repeats selected columns (weights 1–4) so trees pick them more often. Weights are taken from correlation and failure-table results. Imports `dropout-model.py`. |
| `test-model.py` | Scores a saved model on the held-out cohort (2025 by default) and reports PR-AUC, ROC-AUC, Pearson, F1, precision, recall, balanced accuracy, Matthews correlation, Brier score and the confusion matrix. Does not train. |
| `predict-student.py` | Prompts for a student ID (or takes it as an argument) and prints that student's risk of not returning. |

---

## Typical workflows

### Fake-data pipeline

```bash
# 1. Build the combined workbook (expects the two FAKE_*.xlsx files in data/)
python data-combiner.py

# 2. Charts and tables from the combined workbook
python grade-retention-charts.py
python dfw-course-tables.py

# 3. Train the models
python dropout-model.py                # saves models/FAKE-retention-rf.joblib and charts in outputs/
python weighted-model.py               # saves models/retention-rf-weighted.joblib

# 4. Score one student
python dropout-model.py predict --student-id <ID>
python predict-student.py <ID>

# 5. Evaluate on the held-out cohort
python test-model.py
python test-model.py --model models/retention-rf-weighted.joblib
```

Script file names contain hyphens, so they are run directly (or loaded with `importlib`, as the scripts do for each other). They cannot be imported with a normal `import`.

### Per-sheet retention scripts

```bash
python retention.py "FAKE_Predictive_Modeling_By_Cohort.xlsx" --out-dir out 
python engr100.py "FAKE_Grades_by_cohort.xlsx" --outcomes-dir retention_output
```

See the known issues below about the `retention_coe` naming.

---

## Setup

Python 3.9+ is recommended.

```
pandas
numpy
matplotlib
seaborn
scipy
scikit-learn
joblib
openpyxl
xlsxwriter
ipython   # optional, used by common.py
```

```bash
pip install pandas numpy matplotlib seaborn scipy scikit-learn joblib openpyxl xlsxwriter
```



- **Windows-style paths.** `weighted-model.py`'s docstring shows `.\.venv\Scripts\python.exe`; adjust for your OS.
- **Real data is not included.** Do not commit `data_private/`, `data/NDA/`, or anything containing real student IDs.
