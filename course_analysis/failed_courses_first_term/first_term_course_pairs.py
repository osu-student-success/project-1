#!/usr/bin/env python3
"""
First-term course PAIRS: of the students who took BOTH courses in their first term, how many failed
either one, retained vs not retained, by cohort.

Step 1: run retention_coe.py first (it writes <out>/<sheet>/student_outcomes.csv).
Step 2: python first_term_course_pairs.py "Grades by cohort.xlsx" --outcomes-dir retention_coe_output
            [--out-dir pairs_output] [--courses "MTH 251" "MTH 252" "CH 201" "ENGR 100"]
            [--id-col STUDENT_ID] [--sheet 202401] [--term-col TRANSCRIPT_TERM]

Each --courses entry is "SUBJ NUMBER" ("ENGR 100/100H" lets several numbers share a course).
Every pair of the listed courses becomes a row (Course 1, Course 2).

First term = the cohort's entry term (the term equal to the cohort number, e.g. 202401). Only
records in that term are used.

For each pair, per cohort:
  Took both          : students (known outcome) with a record in BOTH courses in the first term.
                       Shown separately for Retained and Not retained; this is the denominator.
  Failed either      : of those who took both, students who failed course 1 OR course 2
                       (grade F, D-, D or D+). Each student counted once per row, even if they
                       failed both. Cell = count (% of that group's students who took both).
A student with several first-term records in a course counts as failed if ANY of them is failing.
A withdrawal (W) counts as taking the course but not as failing it.
Groups come from retention_coe.py: Retained, Not retained (other college or no next-fall row), and
Unknown (next fall not observable; left out and counted separately).
Counts are descriptive; small groups swing a lot, so check the "Took both" columns.
"""
import argparse
import itertools
import re
from pathlib import Path

import pandas as pd

FAIL = {"F", "D-", "D", "D+"}
DEFAULT_COURSES = ["MTH 251", "MTH 252", "CH 201", "ENGR 111"]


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
    labels = [s.strip().upper() for s in args.courses]
    df["COURSE"] = ""
    for spec, lab in zip(args.courses, labels):
        s, nums = parse_course(spec)
        df.loc[(subj == s) & num.isin(nums), "COURSE"] = lab
    df["FAIL"] = df["GRADE"].str.upper().isin(FAIL)

    m = df[df["COURSE"] != ""].merge(out, on="SID", how="inner")
    n_listed = len(m)
    m = m[m["TERM"] == m["Cohort"]]
    print(f"Records in the listed courses (FTFT-in-CoE students): {n_listed}   "
          f"in the first term (used): {len(m)}   other terms (ignored): {n_listed - len(m)}")

    rows = []
    for c in sorted(set(out.loc[out["SID"].isin(seen), "Cohort"])):
        oc = out[out["Cohort"] == c]
        ret_ids = set(oc.loc[oc["Group"] == "Retained", "SID"])
        nr_ids = set(oc.loc[oc["Group"] == "Not retained", "SID"])
        unk = int((oc["Group"] == "Unknown").sum())
        mc = m[m["Cohort"] == c]
        took = {lab: set(mc.loc[mc["COURSE"] == lab, "SID"]) for lab in labels}
        failed = {lab: set(mc.loc[(mc["COURSE"] == lab) & mc["FAIL"], "SID"]) for lab in labels}
        print(f"\nCohort {c}: {len(oc)} FTFT-in-CoE students; Retained n={len(ret_ids)}, "
              f"Not retained n={len(nr_ids)}, Unknown outcome (excluded) n={unk}")
        table = []
        for a, b in itertools.combinations(labels, 2):
            both = took[a] & took[b]
            fail_either = both & (failed[a] | failed[b])
            br, bn = len(both & ret_ids), len(both & nr_ids)
            fr, fn = len(fail_either & ret_ids), len(fail_either & nr_ids)
            table.append({"Course 1": a, "Course 2": b,
                          "Took both: Retained": br, "Took both: Not retained": bn,
                          "Failed either: Retained": pct(fr, br),
                          "Failed either: Not retained": pct(fn, bn)})
            rows.append({"Cohort": c, "Course 1": a, "Course 2": b,
                         "Took both, retained": br, "Took both, not retained": bn,
                         "Failed either, retained": fr, "Failed either, not retained": fn,
                         "Unknown outcome (excluded)": unk})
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
    ap.add_argument("--id-col")
    ap.add_argument("--sheet", help="Run only this sheet (default: every sheet, one at a time)")
    ap.add_argument("--out-dir", default="pairs_output")
    args = ap.parse_args()
    args.term_col = args.term_col.strip().upper().replace(" ", "_")
    if len(args.courses) < 2:
        raise SystemExit("Give at least two courses with --courses.")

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
        pd.DataFrame(all_rows).to_csv(out_dir / "first_term_course_pairs.csv", index=False)
        print(f"\nCounts saved to {out_dir / 'first_term_course_pairs.csv'}")


if __name__ == "__main__":
    main()
