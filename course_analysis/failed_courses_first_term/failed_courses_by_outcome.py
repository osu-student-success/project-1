#!/usr/bin/env python3
"""
Students who FAILED a course (grade F, D-, D or D+), retained vs not retained, by cohort.

Step 1: run retention_coe.py first (it writes <out>/<sheet>/student_outcomes.csv).
Step 2: python failed_courses_by_outcome.py "Grades by cohort.xlsx" --outcomes-dir retention_coe_output
            [--out-dir failed_output] [--courses "MTH 251" "MTH 252" "ENGR 100" "CH 201"]
            [--any-term] [--id-col STUDENT_ID] [--sheet 202401] [--term-col TRANSCRIPT_TERM]

Each --courses entry is "SUBJ NUMBER". Several numbers can share a row with "/", e.g. "ENGR 100/100H".

Table, one per cohort: a row per course, with two count columns:
  Retained      : retained students who failed that course.
  Not retained  : not-retained students who failed that course.
Only failing students are counted. A student is counted in a course's row if ANY of their records
in that course (in the window) has a failing grade, so someone who failed and then retook and passed
is still counted. The last row counts students who failed at least one of the listed courses
(each student once, even if they failed several).
Column headers show the group sizes. Each cell is  count (% of that group's students in the cohort).
"Took the course" shows how many students (known outcome) have any record in that course.

Failing grades: F, D-, D, D+. Withdrawals (W) and incompletes are not failures.
Window: course records from the cohort's entry term up to, but not including, the next fall
(--any-term uses all terms). Groups come from retention_coe.py: Retained, Not retained (other
college or no next-fall row), and Unknown (next fall not observable; left out and counted separately).
"""
import argparse
import re
from pathlib import Path

import pandas as pd

FAIL = {"F", "D-", "D"}
DEFAULT_COURSES = ["MTH 251", "MTH 252", "ENGR 111", "CH 201"]


def clean(df):
    df.columns = [str(c).strip().upper().replace(" ", "_").rstrip("?") for c in df.columns]
    for c in df.columns:
        df[c] = df[c].fillna("").astype(str).str.strip()
    return df


def find_id_col(df, requested):
    if requested:
        return requested.strip().upper().replace(" ", "_")
    for c in ("STUDENT_ID", "STU_ID", "ID", "STUDENT"):
        if c in df.columns:
            return c
    raise SystemExit(f"Could not find a student ID column; pass --id-col. Columns: {list(df.columns)}")


def pct(n, d):
    return f"{n} ({100 * n / d:.1f}%)" if d else f"{n} (n/a)"


def parse_course(spec):
    parts = spec.strip().upper().split(None, 1)
    if len(parts) != 2:
        raise SystemExit(f"Course '{spec}' must look like 'MTH 251' or 'ENGR 100/100H'.")
    return parts[0], [x.strip() for x in parts[1].split("/") if x.strip()]


def load_outcomes(folder):
    parts = []
    for f in sorted(Path(folder).glob("*/student_outcomes.csv")):
        try:
            d = pd.read_csv(f, dtype=str)
        except pd.errors.EmptyDataError:
            continue
        id_cols = [c for c in d.columns if c not in ("Sheet", "Cohort", "Outcome")]
        if d.empty or not id_cols:
            continue
        parts.append(d.rename(columns={id_cols[0]: "SID"})[["SID", "Cohort", "Outcome"]])
    if not parts:
        raise SystemExit(f"No student_outcomes.csv files found under '{folder}'. "
                         "Run retention_coe.py first, or pass --outcomes-dir.")
    o = pd.concat(parts, ignore_index=True)
    o["SID"] = o["SID"].str.strip()
    o["Cohort"] = o["Cohort"].astype(int)
    o["Group"] = o["Outcome"].map(lambda x: "Retained" if x == "Retained"
                                  else "Not retained" if str(x).startswith("Not retained") else "Unknown")
    return o.drop_duplicates("SID")[["SID", "Cohort", "Group"]]


def analyze(df, out, args, name):
    ID = find_id_col(df, args.id_col)
    need = [ID, args.term_col, "SUBJ_CODE", "SUBJ_NUMBER", "GRADE"]
    missing = [c for c in need if c not in df.columns]
    if missing:
        raise SystemExit(f"Sheet '{name}' is missing columns {missing}. Found: {list(df.columns)}")

    df = df.rename(columns={ID: "SID"}).copy()
    df["TERM"] = pd.to_numeric(df[args.term_col], errors="coerce")
    df = df[(df["SID"] != "") & df["TERM"].notna()].copy()
    df["TERM"] = df["TERM"].astype(int)
    seen = set(df["SID"])
    subj = df["SUBJ_CODE"].str.upper()
    num = df["SUBJ_NUMBER"].str.upper().str.replace(r"\.0$", "", regex=True)
    df["COURSE"] = ""
    for spec in args.courses:
        s, nums = parse_course(spec)
        df.loc[(subj == s) & num.isin(nums), "COURSE"] = spec.strip().upper()
    df["FAIL"] = df["GRADE"].str.upper().isin(FAIL)

    m = df[df["COURSE"] != ""].merge(out, on="SID", how="inner")
    m["NEXT"] = (m["Cohort"] // 100 + 1) * 100 + 1
    in_window = (m["TERM"] >= m["Cohort"]) & (m["TERM"] < m["NEXT"])
    print(f"Records in the listed courses: {int((df['COURSE'] != '').sum())}   "
          f"outside the first-year window ({'kept, --any-term' if args.any_term else 'excluded'}): "
          f"{int((~in_window).sum())}")
    if not args.any_term:
        m = m[in_window]

    rows = []
    for c in sorted(set(out.loc[out["SID"].isin(seen), "Cohort"])):
        oc = out[out["Cohort"] == c]
        ret_ids = set(oc.loc[oc["Group"] == "Retained", "SID"])
        nr_ids = set(oc.loc[oc["Group"] == "Not retained", "SID"])
        unk = int((oc["Group"] == "Unknown").sum())
        mc = m[m["Cohort"] == c]
        nret, nnr = len(ret_ids), len(nr_ids)
        print(f"\nCohort {c}: {len(oc)} FTFT-in-CoE students; Retained n={nret}, Not retained n={nnr}, "
              f"Unknown outcome (excluded) n={unk}")
        table = []

        def add(label, took_ids, failed_ids):
            fr, fn = len(failed_ids & ret_ids), len(failed_ids & nr_ids)
            table.append({"Course": label, "Took the course (known outcome)": len(took_ids & (ret_ids | nr_ids)),
                          f"Retained (n={nret})": pct(fr, nret),
                          f"Not retained (n={nnr})": pct(fn, nnr)})
            rows.append({"Cohort": c, "Course": label, "Took (known outcome)": len(took_ids & (ret_ids | nr_ids)),
                         "Failed, retained": fr, "Retained group size": nret,
                         "Failed, not retained": fn, "Not retained group size": nnr,
                         "Unknown outcome (excluded)": unk})

        for spec in args.courses:
            lab = spec.strip().upper()
            sub = mc[mc["COURSE"] == lab]
            add(lab, set(sub["SID"]), set(sub.loc[sub["FAIL"], "SID"]))
        sub_all = mc
        add("Failed >=1 of the courses above (each student once)",
            set(sub_all["SID"]), set(sub_all.loc[sub_all["FAIL"], "SID"]))
        print(pd.DataFrame(table).to_string(index=False))
    if not rows:
        print("\nNo FTFT-in-CoE students were found in this sheet. Check that the student IDs match.")
    return rows


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("data", help="Grades workbook (one sheet per cohort)")
    ap.add_argument("--outcomes-dir", default="retention_coe_output")
    ap.add_argument("--courses", nargs="+", default=DEFAULT_COURSES,
                    help='Courses as "SUBJ NUMBER", e.g. "MTH 251" "ENGR 100/100H"')
    ap.add_argument("--term-col", default="TRANSCRIPT_TERM")
    ap.add_argument("--any-term", action="store_true",
                    help="Use records from any term, not just the first-year window")
    ap.add_argument("--id-col")
    ap.add_argument("--sheet", help="Run only this sheet (default: every sheet, one at a time)")
    ap.add_argument("--out-dir", default="failed_output")
    args = ap.parse_args()
    args.term_col = args.term_col.strip().upper().replace(" ", "_")

    out = load_outcomes(args.outcomes_dir)
    p = Path(args.data)
    if p.suffix.lower() in {".xlsx", ".xlsm", ".xls"}:
        sheets = pd.read_excel(p, sheet_name=args.sheet if args.sheet else None, dtype=str)
        if isinstance(sheets, pd.DataFrame):
            sheets = {args.sheet: sheets}
    else:
        sheets = {p.stem: pd.read_csv(p, dtype=str)}

    all_rows = []
    for name, d in sheets.items():
        print("\n" + "=" * 70 + f"\nSHEET: {name}\n" + "=" * 70)
        all_rows += analyze(clean(d), out, args, name)
    if all_rows:
        out_dir = Path(args.out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        pd.DataFrame(all_rows).to_csv(out_dir / "failed_courses_by_cohort.csv", index=False)
        print(f"\nCounts saved to {out_dir / 'failed_courses_by_cohort.csv'}")


if __name__ == "__main__":
    main()
