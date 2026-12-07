"""Course and course-pair D/F/W tables for the 2021-2024 cohorts.

The layout follows the two reference tables: one row per focus course, and one
row per pair, with students split into stayed and left. Counts come from
DATA_PATH. Rows with a blank subject code or course number are skipped.
"""

from __future__ import annotations

import shutil
import tempfile
import textwrap
from itertools import combinations
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.workbook import Workbook

ROOT = Path(__file__).resolve().parent
# DATA_PATH = ROOT / "data" / "NDA" / "combined-dataset.xlsx"
DATA_PATH = ROOT / "data" / "FAKE-combined-dataset.xlsx"
OUTPUT_DIR = ROOT / "Defense" /"outputs" / "dfw-course-tables"
WORKBOOK_PATH = OUTPUT_DIR / "dfw-course-tables.xlsx"

# Entry cohorts. 202001 is outside the requested window.
COHORTS = ("202101", "202201", "202301", "202401")
OVERALL = "Overall"

# ENGR 100H is the honors section of ENGR 100 and is counted with it.
# Other honors sections stay separate, matching the grade charts.
COURSES: tuple[tuple[str, str, frozenset[str]], ...] = (
    ("ENGR100", "ENGR", frozenset({"100", "100H"})),
    ("CH201", "CH", frozenset({"201"})),
    ("MTH251", "MTH", frozenset({"251"})),
    ("MTH252", "MTH", frozenset({"252"})),
    ("MTH112Z", "MTH", frozenset({"112Z"})),
    ("WR121Z", "WR", frozenset({"121Z"})),
)
COURSE_LABELS = tuple(label for label, _, _ in COURSES)
COURSE_ORDER = {label: index for index, label in enumerate(COURSE_LABELS)}

# D+, D, and D- are all D grades. NP and I are not D/F/W.
DFW_GRADES = frozenset({"D+", "D", "D-", "F", "W"})
RETAINED = "1"
LEFT = "0"

HEADER_BG = "#1A6C86"
HEADER_FG = "#FFFFFF"
TITLE = "#16324F"
MUTED = "#5C6B7A"
INK = "#1D2939"
ZEBRA = "#F3F6F8"
WHITE = "#FFFFFF"
FOOTNOTE = "#667085"

COLUMNS = [
    "RETENTION_FLAG",
    "COHORT",
    "STUDENT_ID",
    "PAST_TERM",
    "SUBJ_CODE",
    "SUBJ_NUMBER",
    "GRADE",
]


def as_key(series: pd.Series) -> pd.Series:
    text = series.astype("string").str.strip()
    return text.str.replace(r"\.0$", "", regex=True)


def open_workbook(path: Path) -> tuple[pd.ExcelFile, Path | None]:
    try:
        return pd.ExcelFile(path), None
    except PermissionError:
        temporary = Path(tempfile.gettempdir()) / f"dfw-tables-{path.name}"
        shutil.copy2(path, temporary)
        return pd.ExcelFile(temporary), temporary


def load_rows(path: Path) -> pd.DataFrame:
    if not path.exists():
        raise SystemExit(f"Dataset not found: {path}")

    workbook, temporary = open_workbook(path)
    try:
        sheet = "Combined" if "Combined" in workbook.sheet_names else workbook.sheet_names[0]
        frame = pd.read_excel(workbook, sheet_name=sheet, dtype=str, usecols=COLUMNS)
    finally:
        workbook.close()
        if temporary is not None:
            temporary.unlink(missing_ok=True)

    for column in COLUMNS:
        frame[column] = as_key(frame[column])
    frame["SUBJ_CODE"] = frame["SUBJ_CODE"].str.upper()
    frame["SUBJ_NUMBER"] = frame["SUBJ_NUMBER"].str.upper()
    frame["GRADE"] = frame["GRADE"].str.upper()
    frame["COHORT_N"] = pd.to_numeric(frame["COHORT"], errors="coerce")
    frame["TERM_N"] = pd.to_numeric(frame["PAST_TERM"], errors="coerce")
    return frame


def first_year(rows: pd.DataFrame) -> pd.DataFrame:
    """Fall, winter, and spring of the entry year. The next fall is the retention check."""
    window = rows["TERM_N"].between(rows["COHORT_N"], rows["COHORT_N"] + 2)
    return rows.loc[window.fillna(False)].copy()


def course_labels(frame: pd.DataFrame) -> pd.Series:
    """Map subject and number to a focus course. Blank codes stay blank."""
    code = frame["SUBJ_CODE"].astype("string")
    number = frame["SUBJ_NUMBER"].astype("string")
    labels = pd.Series(pd.NA, index=frame.index, dtype="string")
    for label, subject, numbers in COURSES:
        # eq() is <NA> when the subject code is missing, which cannot be used as a boolean.
        match = code.eq(subject).fillna(False) & number.isin(numbers).fillna(False)
        labels = labels.mask(match, label)
    return labels


def prepare(rows: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, dict[str, int]]:
    """Return first-year focus rows, one D/F/W row per student and course, and row counts."""
    selected = rows[rows["COHORT"].isin(COHORTS)].copy()
    window = first_year(selected)
    window["COURSE"] = course_labels(window)
    focus = window[window["COURSE"].notna()].copy()

    presence = (
        focus.groupby("COURSE").size().reindex(COURSE_LABELS, fill_value=0).astype(int).to_dict()
    )

    dfw = focus[focus["GRADE"].isin(DFW_GRADES)].copy()
    flags = dfw.groupby("STUDENT_ID")["RETENTION_FLAG"].agg(lambda values: set(values.dropna()))
    conflicts = [student for student, values in flags.items() if len(values) > 1]
    if conflicts:
        print(f"Excluded {len(conflicts)} students with conflicting retention flags")
        dfw = dfw[~dfw["STUDENT_ID"].isin(conflicts)]

    known = dfw["RETENTION_FLAG"].isin([RETAINED, LEFT]).fillna(False)
    dropped = int((~known).sum())
    if dropped:
        print(f"Excluded {dropped} D/F/W rows with an unknown retention flag")
    dfw = dfw.loc[known]

    events = (
        dfw.groupby(["STUDENT_ID", "COURSE"], as_index=False)
        .agg(COHORT=("COHORT", "first"), RETENTION_FLAG=("RETENTION_FLAG", "first"))
    )
    return focus, events, presence


def slice_events(events: pd.DataFrame, cohort: str) -> pd.DataFrame:
    if cohort == OVERALL:
        return events
    return events[events["COHORT"] == cohort]


def course_table(events: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for label in COURSE_LABELS:
        course = events[events["COURSE"] == label]
        stayed = int((course["RETENTION_FLAG"] == RETAINED).sum())
        left = int((course["RETENTION_FLAG"] == LEFT).sum())
        rows.append({"Course": label, "Stayed": stayed, "Left": left})
    table = pd.DataFrame(rows)
    table["_order"] = table["Course"].map(COURSE_ORDER)
    table = table.sort_values(
        ["Left", "Stayed", "_order"], ascending=[False, False, True], kind="mergesort"
    )
    return table.drop(columns="_order").reset_index(drop=True)


def pair_table(events: pd.DataFrame) -> pd.DataFrame:
    if events.empty:
        courses_by_student: dict[str, set[str]] = {}
        flag_by_student: dict[str, str] = {}
    else:
        courses_by_student = (
            events.groupby("STUDENT_ID")["COURSE"].agg(lambda values: set(values)).to_dict()
        )
        flag_by_student = events.groupby("STUDENT_ID")["RETENTION_FLAG"].first().to_dict()

    rows = []
    for left_course, right_course in combinations(COURSE_LABELS, 2):
        stayed = 0
        left = 0
        for student, courses in courses_by_student.items():
            if left_course not in courses or right_course not in courses:
                continue
            if flag_by_student[student] == RETAINED:
                stayed += 1
            else:
                left += 1
        rows.append(
            {
                "Course 1": left_course,
                "Course 2": right_course,
                "Stayed": stayed,
                "Left": left,
                "_order": COURSE_ORDER[left_course] * 10 + COURSE_ORDER[right_course],
            }
        )
    table = pd.DataFrame(rows)
    table = table.sort_values(
        ["Left", "Stayed", "_order"], ascending=[False, False, True], kind="mergesort"
    )
    return table.drop(columns="_order").reset_index(drop=True)


def term_line(cohort: str) -> str:
    if cohort == OVERALL:
        return "Cohorts 202101, 202201, 202301, and 202401"
    return f"Term {cohort}"


def draw_table(
    title: str,
    cohort: str,
    headers: list[str],
    body: list[list[str]],
    footer: str,
    destination: Path,
) -> None:
    row_height = 0.40
    header_height = 0.44
    left = 0.48
    if len(headers) == 3:
        widths = [4.3, 2.9, 2.9]
    else:
        widths = [2.55, 2.55, 2.5, 2.5]
    wrapped = textwrap.fill(footer, width=108)
    footer_lines = wrapped.count("\n") + 1
    figure_height = 1.55 + header_height + len(body) * row_height + 0.28 + footer_lines * 0.22
    figure_width = 11.0
    figure = plt.figure(figsize=(figure_width, figure_height), facecolor=WHITE)
    axis = figure.add_axes([0, 0, 1, 1])
    axis.set_xlim(0, figure_width)
    axis.set_ylim(0, figure_height)
    axis.axis("off")

    y = figure_height - 0.42
    axis.text(left, y, title, fontsize=20, fontweight="bold", color=TITLE, ha="left", va="top")
    y -= 0.38
    axis.text(left, y, term_line(cohort), fontsize=12, color=MUTED, ha="left", va="top")
    y -= 0.32
    axis.text(
        left,
        y,
        "Students who earned a D, F, or W in one or more focus courses",
        fontsize=11,
        color=MUTED,
        ha="left",
        va="top",
    )
    y -= 0.28

    def paint_row(top: float, height: float, color: str) -> None:
        x = left
        for width in widths:
            axis.add_patch(
                plt.Rectangle(
                    (x, top - height),
                    width,
                    height,
                    facecolor=color,
                    edgecolor=WHITE,
                    linewidth=1.4,
                    joinstyle="miter",
                )
            )
            x += width

    paint_row(y, header_height, HEADER_BG)
    x = left
    for header, width in zip(headers, widths, strict=True):
        axis.text(
            x + width / 2,
            y - header_height / 2,
            header,
            ha="center",
            va="center",
            color=HEADER_FG,
            fontsize=12,
            fontweight="bold",
        )
        x += width
    y -= header_height

    for index, record in enumerate(body):
        paint_row(y, row_height, ZEBRA if index % 2 else WHITE)
        x = left
        for column, (value, width) in enumerate(zip(record, widths, strict=True)):
            if headers[column].startswith("Course"):
                axis.text(x + 0.16, y - row_height / 2, value, ha="left", va="center", color=INK, fontsize=12)
            else:
                axis.text(
                    x + width / 2,
                    y - row_height / 2,
                    value,
                    ha="center",
                    va="center",
                    color=INK,
                    fontsize=12,
                )
            x += width
        y -= row_height

    axis.text(left, y - 0.28, wrapped, ha="left", va="top", color=FOOTNOTE, fontsize=8.5, linespacing=1.45)
    destination.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(destination, dpi=160)
    plt.close(figure)


def human_list(labels: list[str]) -> str:
    if len(labels) == 1:
        return labels[0]
    if len(labels) == 2:
        return f"{labels[0]} and {labels[1]}"
    return ", ".join(labels[:-1]) + f", and {labels[-1]}"


def footer_text(presence: dict[str, int], distinct_students: int) -> str:
    missing = [label for label in COURSE_LABELS if presence.get(label, 0) == 0]
    verb = "does" if len(missing) == 1 else "do"
    missing_note = (
        f"{human_list(missing)} {verb} not appear in this extract, so those counts are zero. "
        if missing
        else ""
    )
    return (
        missing_note
        + f"{distinct_students} students earned a D, F, or W in at least one focus course. "
        "Stayed means enrolled in the fall one year after entry. Left means not enrolled then. "
        "Grades are from the fall, winter, and spring of the entry year. "
        "A student is counted once per course if any attempt in that year is a D, F, or W. "
        f"ENGR100 includes ENGR100H. Source: {DATA_PATH.name}."
    )


def records(table: pd.DataFrame) -> list[list[str]]:
    return [[str(value) for value in row] for row in table.itertuples(index=False, name=None)]


def write_workbook(course_frames: dict[str, pd.DataFrame], pair_frames: dict[str, pd.DataFrame]) -> None:
    workbook = Workbook()
    course_sheet = workbook.active
    course_sheet.title = "Course counts"
    pair_sheet = workbook.create_sheet("Course pair counts")

    fill = PatternFill("solid", fgColor="1A6C86")
    header_font = Font(bold=True, color="FFFFFF", name="Calibri", size=12)
    body_font = Font(name="Calibri", size=11, color="1D2939")
    zebra = PatternFill("solid", fgColor="F3F6F8")
    thin = Border(
        left=Side(style="thin", color="FFFFFF"),
        right=Side(style="thin", color="FFFFFF"),
        top=Side(style="thin", color="FFFFFF"),
        bottom=Side(style="thin", color="FFFFFF"),
    )
    center = Alignment(horizontal="center", vertical="center")
    left_align = Alignment(horizontal="left", vertical="center", indent=1)

    def write_sheet(sheet, headers: list[str], frames: dict[str, pd.DataFrame]) -> None:
        sheet.append(headers)
        for cohort, frame in frames.items():
            for row in frame.itertuples(index=False):
                sheet.append([cohort, *list(row)])
        for cell in sheet[1]:
            cell.fill = fill
            cell.font = header_font
            cell.alignment = center
            cell.border = thin
        for index, row in enumerate(sheet.iter_rows(min_row=2), start=2):
            shade = zebra if index % 2 == 0 else PatternFill("solid", fgColor="FFFFFF")
            for column, cell in enumerate(row, start=1):
                cell.font = body_font
                cell.fill = shade
                cell.border = thin
                cell.alignment = left_align if column <= 3 and headers[column - 1] != "Stayed" else center
        for index, header in enumerate(headers, start=1):
            width = 18 if header.startswith("Course") or header == "Cohort" else 12
            sheet.column_dimensions[get_column_letter(index)].width = width
        sheet.auto_filter.ref = sheet.dimensions
        sheet.freeze_panes = "A2"
        sheet.row_dimensions[1].height = 22

    write_sheet(course_sheet, ["Cohort", "Course", "Stayed", "Left"], course_frames)
    write_sheet(pair_sheet, ["Cohort", "Course 1", "Course 2", "Stayed", "Left"], pair_frames)
    workbook.save(WORKBOOK_PATH)


def print_table(heading: str, table: pd.DataFrame) -> None:
    print(heading)
    print(table.to_string(index=False))
    print()


def main() -> None:
    rows = load_rows(DATA_PATH)
    _focus, events, presence = prepare(rows)
    print(f"Loaded {len(rows):,} course rows from {DATA_PATH.name}.")
    print("First-year rows in the focus courses, 2021-2024 cohorts:")
    for label in COURSE_LABELS:
        print(f"  {label}: {presence[label]:,} rows")

    groups = [*COHORTS, OVERALL]
    course_frames: dict[str, pd.DataFrame] = {}
    pair_frames: dict[str, pd.DataFrame] = {}

    for cohort in groups:
        subset = slice_events(events, cohort)
        courses = course_table(subset)
        pairs = pair_table(subset)
        course_frames[cohort] = courses
        pair_frames[cohort] = pairs
        students = int(subset["STUDENT_ID"].nunique())
        note = footer_text(presence, students)
        slug = "overall" if cohort == OVERALL else cohort

        draw_table(
            "Course counts",
            cohort,
            ["Course", "Stayed", "Left"],
            records(courses),
            note,
            OUTPUT_DIR / f"course-counts-{slug}.png",
        )
        draw_table(
            "Course pair counts",
            cohort,
            ["Course 1", "Course 2", "Stayed", "Left"],
            records(pairs),
            note,
            OUTPUT_DIR / f"course-pair-counts-{slug}.png",
        )
        label = "Overall 2021-2024" if cohort == OVERALL else f"Term {cohort}"
        print_table(f"{label}: course counts ({students} students with a focus-course D/F/W)", courses)
        print_table(f"{label}: course pair counts", pairs)

    write_workbook(course_frames, pair_frames)
    print(f"Wrote {WORKBOOK_PATH}")
    print(f"Wrote {len(groups) * 2} table images to {OUTPUT_DIR}")


if __name__ == "__main__":
    main()
