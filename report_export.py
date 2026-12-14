"""
Excel export — Python replacement for the Apps Script exportReport().
Produces a styled .xlsx with two sheets: KPI Report + Dashboard.
"""
import io
from datetime import date

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill, Border, Side
from openpyxl.utils import get_column_letter

from kpi_logic import GRADES, PENDING_COLOR, MONTHS_SHORT, reporting_month

NAVY = "1F497D"

THIN = Side(style="thin", color="BFBFBF")
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)


def _rep_label(start, end) -> str:
    """Reporting-month label, e.g. 'Oct 2026' or 'Sep 2026 to Oct 2026'."""
    a = reporting_month(start or end or date.today())
    b = reporting_month(end or start or date.today())
    fa = f"{MONTHS_SHORT[a[1] - 1]} {a[0]}"
    fb = f"{MONTHS_SHORT[b[1] - 1]} {b[0]}"
    return fa if fa == fb else f"{fa} to {fb}"


def build_report_xlsx(logs, roster_list, start, end):
    """
    logs         = list of dicts: {dept, officer, date, time, score, label, band, action, color}
    roster_list  = [{'dept': ..., 'officer': ...}, ...]  (full active roster)
    start, end   = datetime.date or None

    Returns (filename, file_bytes).
    """
    wb = Workbook()
    ws = wb.active
    ws.title = "KPI Report"

    cols = ["S.No", "Department", "Focal Person", "Date", "Time",
            "Score", "Grading", "Action"]
    widths = [8, 30, 30, 14, 8, 9, 34, 55]
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w

    # ---- Header band ----
    ws.merge_cells("A1:H1")
    ws["A1"] = "CMH Rawalpindi – Quality Assurance Department"
    ws["A1"].font = Font(size=18, bold=True, color="FFFFFF")
    ws["A1"].alignment = Alignment(vertical="center")

    ws.merge_cells("A2:H2")
    ws["A2"] = "Monthly KPI Submission Report"
    ws["A2"].font = Font(size=13, color="FFFFFF")

    ws.merge_cells("A3:H3")
    ws["A3"] = f"Reporting Month: {_rep_label(start, end)}"
    ws["A3"].font = Font(size=12, bold=True, color="FFFFFF")

    for r in (1, 2, 3):
        for c in range(1, 9):
            ws.cell(row=r, column=c).fill = PatternFill("solid", fgColor=NAVY)
        ws.row_dimensions[r].height = 30

    # ---- Column headers ----
    hdr = 5
    for i, h in enumerate(cols, 1):
        cell = ws.cell(row=hdr, column=i, value=h)
        cell.fill = PatternFill("solid", fgColor=NAVY)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[hdr].height = 26

    # ---- First submission per department ----
    first = {}
    for l in logs:
        if l["dept"] not in first:
            first[l["dept"]] = l
    pending = [r for r in roster_list if r["dept"] not in first]

    # ---- Data rows ----
    row = hdr + 1
    for idx, l in enumerate(logs, 1):
        vals = [
            idx,
            l["dept"],
            l["officer"],
            l["date"],
            l["time"],
            l["score"],
            f"{l['label']} ({l['band']})",
            l["action"],
        ]
        color = l["color"]
        for c, v in enumerate(vals, 1):
            cell = ws.cell(row=row, column=c, value=v)
            cell.border = BORDER
            cell.alignment = Alignment(
                horizontal="center" if c in (1, 4, 5) else "left",
                vertical="center",
            )
            if c in (6, 7):
                cell.fill = PatternFill("solid", fgColor=color.lstrip("#"))
                cell.font = Font(
                    bold=True,
                    color="000000" if color == "#f1c40f" else "FFFFFF",
                )
        row += 1

    # ---- Pending rows ----
    for idx, p in enumerate(pending, 1):
        vals = [
            len(logs) + idx,
            p["dept"],
            p.get("officer", ""),
            "–",
            "–",
            0,
            f"Not Submitted / Pending ({GRADES[0]['perf']})",
            GRADES[0]["action"],
        ]
        for c, v in enumerate(vals, 1):
            cell = ws.cell(row=row, column=c, value=v)
            cell.border = BORDER
            if c in (6, 7):
                cell.fill = PatternFill(
                    "solid", fgColor=PENDING_COLOR.lstrip("#")
                )
                cell.font = Font(bold=True, color="FFFFFF")
        row += 1

    # ---- Summary block ----
    avg = (sum(l["score"] for l in logs) / len(logs)) if logs else 0
    summary = [
        ("Total Entries", len(logs)),
        ("Departments Submitted", len(first)),
        ("Pending / Not Submitted", len(pending)),
        ("Submitted by 9th (Score ≥ 1)", sum(1 for l in logs if l["score"] > 0)),
        ("Average Score (out of 3)", round(avg, 2)),
    ]
    srow = row + 1
    for i, (k, v) in enumerate(summary):
        kc = ws.cell(row=srow + i, column=2, value=k)
        kc.font = Font(bold=True)
        kc.fill = PatternFill("solid", fgColor="DCE6F1")
        ws.cell(row=srow + i, column=3, value=v)

    ws.freeze_panes = f"A{hdr + 1}"

    # =====================================================
    #  DASHBOARD SHEET
    # =====================================================
    ds = wb.create_sheet("Dashboard")
    for i in range(1, 13):
        ds.column_dimensions[get_column_letter(i)].width = 12
    ds.column_dimensions["A"].width = 26

    ds.merge_cells("A1:L1")
    ds["A1"] = "CMH Rawalpindi – KPI Grading Dashboard"
    ds["A1"].font = Font(size=16, bold=True, color="FFFFFF")
    ds.merge_cells("A2:L2")
    ds["A2"] = f"Reporting Month: {_rep_label(start, end)}"
    ds["A2"].font = Font(size=11, bold=True, color="FFFFFF")
    for r in (1, 2):
        for c in range(1, 13):
            ds.cell(row=r, column=c).fill = PatternFill(
                "solid", fgColor=NAVY
            )

    cats = [
        ("Excellent",      3,  sum(1 for l in first.values() if l["score"] == 3), GRADES[3]["color"]),
        ("Good",           2,  sum(1 for l in first.values() if l["score"] == 2), GRADES[2]["color"]),
        ("Satisfactory",   1,  sum(1 for l in first.values() if l["score"] == 1), GRADES[1]["color"]),
        ("Unsatisfactory", 0,  sum(1 for l in first.values() if l["score"] == 0), GRADES[0]["color"]),
        ("Pending",        "–", len(pending),                                    PENDING_COLOR),
    ]

    r0 = 4
    for i, h in enumerate(["Grade", "Score", "Departments"], 1):
        cell = ds.cell(row=r0, column=i, value=h)
        cell.fill = PatternFill("solid", fgColor=NAVY)
        cell.font = Font(bold=True, color="FFFFFF")

    for i, (name, score, count, color) in enumerate(cats):
        r = r0 + 1 + i
        c1 = ds.cell(row=r, column=1, value=name)
        c1.fill = PatternFill("solid", fgColor=color.lstrip("#"))
        c1.font = Font(
            bold=True,
            color="000000" if color == "#f1c40f" else "FFFFFF",
        )
        ds.cell(row=r, column=2, value=score)
        ds.cell(row=r, column=3, value=count)

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)

    label = _rep_label(start, end).replace(" ", "_")
    filename = f"CMH_QA_KPI_Report_{label}.xlsx"
    return filename, buf.read()