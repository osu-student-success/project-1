"""Score the saved retention model on the held-out cohort.

Run this after dropout-model.py or weighted-model.py has written a model file. This script does not train.
The positive class is "not retained": the student did not enroll the following fall.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import warnings
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.metrics import (
    average_precision_score,
    balanced_accuracy_score,
    brier_score_loss,
    confusion_matrix,
    f1_score,
    matthews_corrcoef,
    precision_score,
    recall_score,
    roc_auc_score,
)

ROOT = Path(__file__).resolve().parent
REPORT_PATH = ROOT / "outputs" / "model-test-2025.json"


def _load_sibling(filename: str):
    path = ROOT / filename
    spec = importlib.util.spec_from_file_location(path.stem.replace("-", "_"), path)
    if spec is None or spec.loader is None:
        raise ImportError(f"Cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


model = _load_sibling("dropout-model.py")


def pearson(y_true: np.ndarray, scores: np.ndarray) -> float | None:
    """Pearson correlation between the predicted probability and the outcome."""
    if len(y_true) < 2 or np.std(y_true) == 0 or np.std(scores) == 0:
        return None
    correlation = float(np.corrcoef(y_true, scores)[0, 1])
    if np.isnan(correlation):
        return None
    return correlation


def _metric(function) -> float | None:
    try:
        value = float(function())
    except ValueError:
        return None
    if np.isnan(value):
        return None
    return value


def evaluate(y_true: np.ndarray, probabilities: np.ndarray, threshold: float) -> dict:
    predictions = (probabilities >= threshold).astype(int)
    both_classes = set(np.unique(y_true).tolist()) >= {0, 1}
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        matrix = confusion_matrix(y_true, predictions, labels=[0, 1])
        pr_auc = _metric(lambda: average_precision_score(y_true, probabilities)) if both_classes else None
        roc_auc = _metric(lambda: roc_auc_score(y_true, probabilities)) if both_classes else None
        f1 = _metric(lambda: f1_score(y_true, predictions, zero_division=0))
        precision = _metric(lambda: precision_score(y_true, predictions, zero_division=0))
        recall = _metric(lambda: recall_score(y_true, predictions, zero_division=0))
        balanced_accuracy = _metric(lambda: balanced_accuracy_score(y_true, predictions))
        matthews = _metric(lambda: matthews_corrcoef(y_true, predictions))
        brier = _metric(lambda: brier_score_loss(y_true, probabilities))
    retained_predicted_retained = int(matrix[0, 0])
    retained_predicted_not = int(matrix[0, 1])
    not_retained_predicted_retained = int(matrix[1, 0])
    not_retained_predicted_not = int(matrix[1, 1])
    return {
        "students": int(len(y_true)),
        "not_retained": int(y_true.sum()),
        "not_retained_rate": float(y_true.mean()) if len(y_true) else None,
        "threshold": float(threshold),
        "pr_auc": pr_auc,
        "roc_auc": roc_auc,
        "pearson": pearson(y_true, probabilities),
        "f1": f1,
        "precision": precision,
        "recall": recall,
        "balanced_accuracy": balanced_accuracy,
        "matthews_corrcoef": matthews,
        "brier_score": brier,
        "predicted_not_retained": int(predictions.sum()),
        "confusion_matrix": {
            "actual_retained": {
                "predicted_retained": retained_predicted_retained,
                "predicted_not_retained": retained_predicted_not,
            },
            "actual_not_retained": {
                "predicted_retained": not_retained_predicted_retained,
                "predicted_not_retained": not_retained_predicted_not,
            },
        },
    }


def builder_for(payload: dict):
    """Load the script that trained this file. Older models are the unweighted builder."""
    name = Path(str(payload.get("builder") or "dropout-model.py")).name
    if name == "dropout-model.py":
        return model
    return _load_sibling(name)


def load_artifact(path: Path) -> dict:
    if not path.exists():
        raise SystemExit(
            f"No saved model at {path}. "
            "Run dropout-model.py or weighted-model.py first. This script does not train."
        )
    payload = joblib.load(path)
    if "pipeline" not in payload:
        raise SystemExit(f"{path} does not contain a retention model.")
    builder = builder_for(payload)
    saved_features = list(payload.get("features", []))
    if saved_features != list(builder.FEATURES):
        script = Path(str(payload.get("builder") or "dropout-model.py")).name
        raise SystemExit(
            f"The saved model features do not match {script}. "
            f"Train again with {script}, then rerun this test."
        )
    payload["builder_module"] = builder
    return payload


def resolve_data(explicit: Path | None, payload: dict) -> Path:
    if explicit is not None:
        return explicit
    saved = payload.get("data_path")
    if saved:
        return Path(saved)
    return payload["builder_module"].DEFAULT_DATA


def held_out_students(
    builder,
    data_path: Path,
    train_through_year: int,
    test_year: int,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    rows = builder.load_course_rows(data_path)
    students = builder.student_table(rows, labeled_only=False)
    _train, test_students, _unused = builder.split_students(students, train_through_year, test_year)
    labeled = builder.labeled_students(test_students)
    return test_students, labeled


def format_metric(value: float | None) -> str:
    if value is None:
        return "undefined"
    return f"{value:.3f}"


def print_report(test_year: int, data_path: Path, results: dict) -> None:
    print(f"Test cohort: {test_year}")
    print(f"Workbook: {data_path}")
    print(f"Students scored: {results['students']}")
    print(f"Not retained: {results['not_retained']} ({results['not_retained_rate']:.1%})")
    print(f"Positive class: not retained. Decision threshold: {results['threshold']:.2f}")
    print()
    print(f"PR-AUC:                {format_metric(results['pr_auc'])}")
    print(f"ROC-AUC:               {format_metric(results['roc_auc'])}")
    print(f"Pearson:               {format_metric(results['pearson'])}")
    print(f"F1:                    {format_metric(results['f1'])}")
    print(f"Precision:             {format_metric(results['precision'])}")
    print(f"Recall:                {format_metric(results['recall'])}")
    print(f"Balanced accuracy:     {format_metric(results['balanced_accuracy'])}")
    print(f"Matthews correlation:  {format_metric(results['matthews_corrcoef'])}")
    print(f"Brier score:           {format_metric(results['brier_score'])}")
    print()
    print("Confusion matrix (positive class = not retained):")
    actual_retained = results["confusion_matrix"]["actual_retained"]
    actual_not = results["confusion_matrix"]["actual_not_retained"]
    print(
        f"  Actual retained:     predicted retained {actual_retained['predicted_retained']}, "
        f"predicted not retained {actual_retained['predicted_not_retained']}"
    )
    print(
        f"  Actual not retained: predicted retained {actual_not['predicted_retained']}, "
        f"predicted not retained {actual_not['predicted_not_retained']}"
    )
    print()
    print(
        "PR-AUC and ROC-AUC use the predicted probability. "
        "Pearson is the correlation between that probability and the outcome. "
        "F1, precision, recall, balanced accuracy, and Matthews correlation use the threshold above. "
        "Brier score is lower when the probabilities match the outcomes."
    )
    if results["pr_auc"] is None or results["roc_auc"] is None:
        print("PR-AUC or ROC-AUC is undefined because the test cohort has only one outcome.")


def write_report(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Score the saved retention model on the 2025 cohort. Does not train."
    )
    parser.add_argument("--model", type=Path, default=model.DEFAULT_MODEL, help="Saved model file.")
    parser.add_argument(
        "--data",
        type=Path,
        default=None,
        help="Combined workbook. Defaults to the file recorded in the model.",
    )
    parser.add_argument(
        "--test-year",
        type=int,
        default=None,
        help="Entry year to score. Defaults to the year stored in the model.",
    )
    parser.add_argument(
        "--report",
        type=Path,
        default=None,
        help="Where to write the JSON results. Defaults to the name stored in the model.",
    )
    return parser


def main() -> None:
    args = build_parser().parse_args()
    payload = load_artifact(args.model)
    builder = payload["builder_module"]
    data_path = resolve_data(args.data, payload)
    train_through_year = int(payload.get("train_through_year", builder.TRAIN_THROUGH_YEAR))
    test_year = int(args.test_year if args.test_year is not None else payload.get("test_year", builder.TEST_YEAR))
    threshold = float(payload.get("decision_threshold", builder.DECISION_THRESHOLD))
    report_path = args.report or (ROOT / "outputs" / str(payload.get("report_name") or REPORT_PATH.name))

    if not data_path.exists():
        raise SystemExit(f"Dataset not found: {data_path}")

    test_students, labeled = held_out_students(builder, data_path, train_through_year, test_year)
    if test_students.empty:
        raise SystemExit(
            f"No {test_year} students in {data_path.name}. "
            f"The model was trained through {train_through_year} and was not scored."
        )
    if labeled.empty:
        raise SystemExit(
            f"The {test_year} cohort has {len(test_students)} students, but none have a retention flag. "
            "Fall-to-fall retention for that cohort is enrollment in the next fall, and that term is not "
            "in the extract yet. PR-AUC, ROC-AUC, Pearson, and F1 need those outcomes. "
            "The model was not scored."
        )

    features = builder.feature_frame(labeled)
    y_true = labeled[builder.TARGET].astype(int).to_numpy()
    probabilities = payload["pipeline"].predict_proba(features)[:, 1]
    results = evaluate(y_true, probabilities, threshold)
    results["test_year"] = test_year
    results["train_through_year"] = train_through_year
    results["model"] = str(args.model.resolve())
    results["data"] = str(data_path.resolve())

    print_report(test_year, data_path, results)
    write_report(report_path, results)
    print(f"\nSaved test results to {report_path}")


if __name__ == "__main__":
    main()
