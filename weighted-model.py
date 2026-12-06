"""Retention model weighted toward the Week 9 correlation heat maps and failure tables.

The forest is the same shape as dropout-model.py. Columns that the slides tie to
not returning are repeated so they are chosen more often when a tree samples
features. The unweighted builder is unchanged.

Train, then score the held-out year:

    .\\.venv\\Scripts\\python.exe weighted-model.py
    .\\.venv\\Scripts\\python.exe test-model.py --model models\\retention-rf-weighted.joblib
"""

from __future__ import annotations

import argparse
import importlib.util
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder

ROOT = Path(__file__).resolve().parent
DEFAULT_MODEL = ROOT / "models" / "retention-rf-weighted.joblib"
AID_COLUMN = "UNMET_NEED_ROUNDED_1000"

# Fall GPA under 2.0 is the lowest band on the retention charts.
# High-school GPA under 3.0 is the low-GPA flag from the aid heat maps.
LOW_FALL_GPA = 2.0
LOW_HS_GPA = 3.0

# First-term courses on the enrollment heat map. ENGR 100 includes the honors
# section and ENGR 111, matching the failure tables. WR 121 includes 121Z.
COURSES: dict[str, tuple[str, frozenset[str]]] = {
    "mth251": ("MTH", frozenset({"251"})),
    "wr121": ("WR", frozenset({"121", "121Z"})),
    "mth252": ("MTH", frozenset({"252"})),
    "ch201": ("CH", frozenset({"201"})),
    "ch231": ("CH", frozenset({"231"})),
    "ch232": ("CH", frozenset({"232"})),
    "engr100": ("ENGR", frozenset({"100", "100H", "111"})),
    "engr103": ("ENGR", frozenset({"103"})),
    "cs162": ("CS", frozenset({"162"})),
    "hhs231": ("HHS", frozenset({"231"})),
}

# Copies follow the 2017-2024 nonreturn correlations and the all-cohort
# first-term failure tables. A tree samples columns at random, so a column
# that appears four times is four times as likely to be offered for a split.
# Correlations are with not returning. Leave rates are among students who
# failed that course or pair.
WEIGHTS: dict[str, tuple[int, str]] = {
    "first_term_gpa": (4, "fall GPA vs nonreturn r=-0.44"),
    "first_term_quality_points": (4, "quality points vs nonreturn r=-0.40"),
    "low_fall_gpa": (3, "low fall GPA vs nonreturn r=0.34"),
    "took_mth252": (3, "MTH 252 enrollment vs nonreturn r=-0.23"),
    "high_school_gpa": (2, "high school GPA vs nonreturn r=-0.19"),
    "took_engr103": (2, "ENGR 103 enrollment vs nonreturn r=-0.16"),
    "took_hhs231": (2, "HHS 231 enrollment vs nonreturn r=-0.15"),
    "unmet_need": (2, "unmet need vs nonreturn r=0.13"),
    "took_cs162": (2, "CS 162 enrollment vs nonreturn r=-0.12"),
    "took_mth251": (2, "MTH 251 enrollment vs nonreturn r=-0.11"),
    "any_unmet": (1, "any unmet need vs nonreturn r=0.08"),
    "took_wr121": (1, "WR 121 enrollment vs nonreturn r=-0.07"),
    "took_ch232": (1, "CH 232 enrollment vs nonreturn r=0.06"),
    "low_hs_gpa": (1, "low high school GPA vs nonreturn r=0.05"),
    "took_ch231": (1, "CH 231 enrollment vs nonreturn r=0.05"),
    "took_ch201": (1, "CH 201 enrollment vs nonreturn r=-0.04"),
    "took_engr100": (1, "ENGR 100 enrollment vs nonreturn r=-0.02"),
    "hs_gpa_missing": (1, "missing high school GPA vs nonreturn r=-0.01"),
    "failed_engr100": (4, "ENGR 100/111 failure, 63% left"),
    "failed_engr100_ch201": (4, "ENGR 100/111 and CH 201 failure, 63% left"),
    "failed_ch201": (3, "CH 201 failure, 52% left"),
    "failed_ch201_mth251": (3, "CH 201 and MTH 251 failure, 49% left"),
    "failed_mth251_engr100": (3, "MTH 251 and ENGR 100/111 failure, 48% left"),
    "failed_mth252_ch201": (2, "MTH 252 and CH 201 failure, 42% left"),
    "failed_mth251": (2, "MTH 251 failure, 39% left"),
    "failed_mth251_mth252": (2, "MTH 251 and MTH 252 failure, 37% left"),
    "failed_mth252": (1, "MTH 252 failure, 24% left"),
}

PAIRS = (
    "failed_mth251_mth252",
    "failed_mth252_ch201",
    "failed_engr100_ch201",
    "failed_ch201_mth251",
    "failed_mth251_engr100",
)


def _load_sibling(filename: str):
    path = ROOT / filename
    spec = importlib.util.spec_from_file_location(path.stem.replace("-", "_"), path)
    if spec is None or spec.loader is None:
        raise ImportError(f"Cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


base = _load_sibling("dropout-model.py")

DEFAULT_DATA = base.DEFAULT_DATA
TRAIN_THROUGH_YEAR = base.TRAIN_THROUGH_YEAR
TEST_YEAR = base.TEST_YEAR
DECISION_THRESHOLD = base.DECISION_THRESHOLD
TARGET = base.TARGET
CATEGORICAL = list(base.CATEGORICAL)

NUMERIC = [
    "high_school_gpa",
    "first_term_gpa",
    "first_year_gpa",
    "first_term_quality_points",
    "first_term_dfw",
    "first_year_dfw_rate",
    "low_fall_gpa",
    "low_hs_gpa",
    "hs_gpa_missing",
    "unmet_need",
    "any_unmet",
    *[f"took_{name}" for name in COURSES],
    "failed_mth251",
    "failed_mth252",
    "failed_ch201",
    "failed_engr100",
    *PAIRS,
]


def copies_for(column: str) -> int:
    found = WEIGHTS.get(column)
    return found[0] if found else 1


def weighted_names(column: str) -> list[str]:
    names = [column]
    for index in range(2, copies_for(column) + 1):
        names.append(f"{column}__{index}")
    return names


MODEL_NUMERIC = [name for column in NUMERIC for name in weighted_names(column)]
FEATURES = CATEGORICAL + MODEL_NUMERIC

split_students = base.split_students
labeled_students = base.labeled_students


def load_course_rows(path: Path) -> pd.DataFrame:
    """Same course extract as the unweighted model, plus unmet need when the file has it."""
    if not path.exists():
        raise SystemExit(f"Dataset not found: {path}")

    workbook, temporary = base.open_workbook(path)
    try:
        sheet = base.SHEET_NAME if base.SHEET_NAME in workbook.sheet_names else workbook.sheet_names[0]
        header = set(pd.read_excel(workbook, sheet_name=sheet, nrows=0).columns)
        usecols = list(base.USECOLS)
        if AID_COLUMN in header:
            usecols.append(AID_COLUMN)
        frame = pd.read_excel(workbook, sheet_name=sheet, usecols=usecols)
    finally:
        workbook.close()
        if temporary is not None:
            temporary.unlink(missing_ok=True)

    missing = [column for column in base.USECOLS if column not in frame.columns]
    if missing:
        raise SystemExit(f"Dataset is missing columns: {', '.join(missing)}")
    if AID_COLUMN not in frame.columns:
        frame[AID_COLUMN] = np.nan

    frame[base.ID_COLUMN] = base.as_text(frame[base.ID_COLUMN])
    frame["SUBJ_CODE"] = base.as_text(frame["SUBJ_CODE"]).str.upper()
    frame["SUBJ_NUMBER"] = base.as_text(frame["SUBJ_NUMBER"]).str.upper()
    frame["GRADE"] = base.as_text(frame["GRADE"]).str.upper()
    for column in (
        "ACAD_STAND_CODE_DESC",
        "STU_TYPE_CODE_DESC",
        "ENROLLMENT_STATUS",
        "PRIMARY_CAMPUS_CODE",
        "ADMIT_TYPE_CODE_DESC",
    ):
        frame[column] = base.as_text(frame[column])
    for column in (
        "RETENTION_FLAG",
        "COHORT",
        "PAST_TERM",
        "ADMIT_COLLEGE",
        "TERM_OSU_GPA",
        "TERM_OSU_QUALITY_POINTS",
        "HIGH_SCHOOL_GPA",
        AID_COLUMN,
    ):
        frame[column] = pd.to_numeric(frame[column], errors="coerce")
    return frame


def _course_key(code: object, number: object) -> str | None:
    for name, (subject, numbers) in COURSES.items():
        if code == subject and number in numbers:
            return name
    return None


def slide_feature_table(rows: pd.DataFrame) -> pd.DataFrame:
    """First-term enrollment, D/F/W flags, and aid fields from the heat maps."""
    student_id = base.ID_COLUMN
    first = rows.loc[rows["PAST_TERM"] == rows["COHORT"], [student_id, "SUBJ_CODE", "SUBJ_NUMBER", "GRADE"]].copy()
    first["course"] = [
        _course_key(code, number)
        for code, number in zip(first["SUBJ_CODE"], first["SUBJ_NUMBER"], strict=True)
    ]
    first = first.loc[first["course"].notna()]
    failed = first["GRADE"].isin(base.DFW_GRADES)
    index = rows[student_id].drop_duplicates()
    features = pd.DataFrame({student_id: index}).set_index(student_id)

    for name in COURSES:
        took = first.loc[first["course"] == name, student_id].drop_duplicates()
        features[f"took_{name}"] = features.index.isin(set(took)).astype(float)
        if name in {"mth251", "mth252", "ch201", "engr100"}:
            flagged = first.loc[failed & (first["course"] == name), student_id].drop_duplicates()
            features[f"failed_{name}"] = features.index.isin(set(flagged)).astype(float)

    features["failed_mth251_mth252"] = ((features["failed_mth251"] == 1) & (features["failed_mth252"] == 1)).astype(float)
    features["failed_mth252_ch201"] = ((features["failed_mth252"] == 1) & (features["failed_ch201"] == 1)).astype(float)
    features["failed_engr100_ch201"] = ((features["failed_engr100"] == 1) & (features["failed_ch201"] == 1)).astype(float)
    features["failed_ch201_mth251"] = ((features["failed_ch201"] == 1) & (features["failed_mth251"] == 1)).astype(float)
    features["failed_mth251_engr100"] = ((features["failed_mth251"] == 1) & (features["failed_engr100"] == 1)).astype(float)

    need = rows.groupby(student_id, sort=False)[AID_COLUMN].max()
    features["unmet_need"] = need.reindex(features.index)
    features["any_unmet"] = np.where(
        features["unmet_need"].isna(),
        np.nan,
        (features["unmet_need"] > 0).astype(float),
    )
    return features.reset_index()


def student_table(rows: pd.DataFrame, labeled_only: bool = True) -> pd.DataFrame:
    students = base.student_table(rows, labeled_only=labeled_only)
    extra = slide_feature_table(rows)
    students = students.merge(extra, on=base.ID_COLUMN, how="left")
    for column in NUMERIC:
        if column in {"low_fall_gpa", "low_hs_gpa", "hs_gpa_missing", "unmet_need", "any_unmet"}:
            continue
        if column.startswith("took_") or column.startswith("failed_"):
            students[column] = students[column].fillna(0)
    gpa = students["first_term_gpa"]
    students["low_fall_gpa"] = np.where(gpa.isna(), np.nan, (gpa < LOW_FALL_GPA).astype(float))
    high_school = students["high_school_gpa"]
    students["low_hs_gpa"] = np.where(high_school.isna(), np.nan, (high_school < LOW_HS_GPA).astype(float))
    students["hs_gpa_missing"] = high_school.isna().astype(float)
    return students


def feature_frame(students: pd.DataFrame) -> pd.DataFrame:
    needed = CATEGORICAL + NUMERIC
    missing = [column for column in needed if column not in students.columns]
    if missing:
        raise SystemExit(f"Student table is missing: {', '.join(missing)}")

    data: dict[str, pd.Series] = {}
    for column in CATEGORICAL:
        values = students[column].astype(object)
        data[column] = values.where(values.notna(), np.nan)
    for column in NUMERIC:
        values = pd.to_numeric(students[column], errors="coerce")
        for name in weighted_names(column):
            data[name] = values
    return pd.DataFrame(data, index=students.index).loc[:, FEATURES]


def build_pipeline() -> Pipeline:
    preprocessor = ColumnTransformer(
        transformers=[
            (
                "categories",
                Pipeline(
                    [
                        ("impute", SimpleImputer(strategy="most_frequent")),
                        ("onehot", OneHotEncoder(handle_unknown="ignore", sparse_output=False)),
                    ]
                ),
                CATEGORICAL,
            ),
            ("numbers", SimpleImputer(strategy="median"), MODEL_NUMERIC),
        ]
    )
    forest = RandomForestClassifier(
        n_estimators=300,
        max_depth=6,
        min_samples_leaf=5,
        random_state=42,
        n_jobs=-1,
    )
    return Pipeline([("preprocess", preprocessor), ("forest", forest)])


def train(
    data_path: Path,
    model_path: Path,
    train_through_year: int = TRAIN_THROUGH_YEAR,
    test_year: int = TEST_YEAR,
) -> tuple[Pipeline, dict]:
    """Fit on labeled students through train_through_year. Leave test_year untouched."""
    rows = load_course_rows(data_path)
    students = student_table(rows, labeled_only=False)
    train_students, test_students, unused_students = split_students(
        students,
        train_through_year,
        test_year,
    )
    fit_students = labeled_students(train_students)
    if fit_students.empty:
        raise SystemExit(
            f"No students with a known retention flag in entry years through {train_through_year}."
        )

    pipeline = build_pipeline()
    pipeline.fit(feature_frame(fit_students), fit_students[TARGET].astype(int))

    train_years = sorted(int(year) for year in fit_students["cohort"].map(base.cohort_year).dropna().unique())
    unused_years = sorted(int(year) for year in unused_students["cohort"].map(base.cohort_year).dropna().unique())
    labeled_test = labeled_students(test_students)
    summary = {
        "train_students": int(len(fit_students)),
        "test_students": int(len(test_students)),
        "test_labeled": int(len(labeled_test)),
        "unused_students": int(len(unused_students)),
        "train_through_year": int(train_through_year),
        "test_year": int(test_year),
        "train_years": train_years,
        "unused_years": unused_years,
        "retention_rate": float(fit_students["retained"].mean()),
    }

    model_path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(
        {
            "pipeline": pipeline,
            "builder": "weighted-model.py",
            "features": FEATURES,
            "categorical": CATEGORICAL,
            "numeric": MODEL_NUMERIC,
            "base_numeric": NUMERIC,
            "feature_weights": {name: copies for name, (copies, _reason) in WEIGHTS.items()},
            "target": TARGET,
            "train_through_year": int(train_through_year),
            "test_year": int(test_year),
            "decision_threshold": DECISION_THRESHOLD,
            "train_students": int(len(fit_students)),
            "train_not_retained_rate": float(fit_students[TARGET].mean()),
            "data_path": str(data_path.resolve()),
            "report_name": "model-test-2025-weighted.json",
        },
        model_path,
    )
    return pipeline, summary


def print_summary(summary: dict) -> None:
    years = ", ".join(str(year) for year in summary["train_years"])
    print(
        f"Trained on {summary['train_students']} students from entry years through "
        f"{summary['train_through_year']} ({years})."
    )
    print(f"Training retention rate: {summary['retention_rate']:.1%}")
    print(
        f"Held out for testing: {summary['test_students']} students from {summary['test_year']} "
        f"({summary['test_labeled']} with a retention flag)."
    )
    if summary["unused_students"]:
        later = ", ".join(str(year) for year in summary["unused_years"]) or "unknown entry year"
        print(f"Not used: {summary['unused_students']} students from {later}.")
    print("Repeated columns are drawn from the Week 9 heat maps and failure tables.")
    print("\nFeature copies:")
    width = max(len(name) for name in WEIGHTS)
    for name, (copies, reason) in WEIGHTS.items():
        print(f"  {name:<{width}}  x{copies}  {reason}")
    print("\nThis step fits the model only. Score the held-out year with test-model.py.")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Train a retention model that gives extra weight to the Week 9 "
            "correlation and course-failure findings. The 2025 cohort is left for test-model.py."
        )
    )
    parser.add_argument("--data", type=Path, default=DEFAULT_DATA, help="Path to the combined workbook.")
    parser.add_argument("--model", type=Path, default=DEFAULT_MODEL, help="Where to save the model.")
    parser.add_argument("--train-through-year", type=int, default=TRAIN_THROUGH_YEAR)
    parser.add_argument("--test-year", type=int, default=TEST_YEAR)
    return parser


def main() -> None:
    args = build_parser().parse_args()
    _pipeline, summary = train(
        args.data,
        args.model,
        train_through_year=args.train_through_year,
        test_year=args.test_year,
    )
    print_summary(summary)
    print(f"\nSaved model to {args.model}")
    print(f"Test it with: .\\.venv\\Scripts\\python.exe test-model.py --model {args.model}")


if __name__ == "__main__":
    main()
