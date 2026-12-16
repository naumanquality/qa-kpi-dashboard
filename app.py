import sys
import os

from models import (
    db, User, Department, KpiLog, KpiRegister, KpiMonthlyResult,
    ValidationStaff, ValidationAssignment,
    ROLE_DIRECTOR_QA, ROLE_AD_QA, ROLE_AD_QC, ROLE_DATA_ANALYST, ROLE_FOCAL_PERSON,
)

# 🔧 VERCEL PATCH: Ensure project root is in module search path
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from datetime import datetime, date
from flask import (
    Flask, render_template, request, redirect, url_for, flash, send_file, Blueprint
)
from flask_login import LoginManager, login_required, current_user
from flask_wtf.csrf import CSRFProtect
from sqlalchemy import func, extract

from config import Config
from models import (
    db, User, Department, KpiLog, KpiRegister, KpiMonthlyResult,
    ROLE_DIRECTOR_QA, ROLE_AD_QA, ROLE_AD_QC, ROLE_DATA_ANALYST, ROLE_FOCAL_PERSON,
)
import models  # Force import so db.create_all() sees ALL models

from auth import auth_bp, full_access_required
from kpi_logic import GRADES, PENDING_COLOR, MONTHS_SHORT, grade_for_date, reporting_month, build_roster
from report_export import build_report_xlsx

# 🔧 VERCEL PATCH: Detect environment
IS_VERCEL = bool(os.environ.get("VERCEL"))

# Main Blueprint
main_bp = Blueprint("main", __name__)


# =====================================================
#  HELPER FUNCTIONS
# =====================================================
def _parse_range(req):
    def _d(x):
        try:
            return datetime.strptime(x, "%Y-%m-%d").date() if x else None
        except ValueError:
            return None
    s = _d(req.args.get("start"))
    e = _d(req.args.get("end"))
    if not s and not e:
        today = date.today()
        s = today.replace(day=1)
        e = today
    return s, e


def _filtered_logs(start, end):
    q = KpiLog.query
    if start:
        q = q.filter(KpiLog.date >= start)
    if end:
        q = q.filter(KpiLog.date <= end)
    return q.order_by(KpiLog.date.desc(), KpiLog.time.desc()).all()


# =====================================================
#  CORE ROUTES
# =====================================================
@main_bp.route("/")
@login_required
def dashboard():
    return redirect(url_for("main.executive"))


@main_bp.route("/upload", methods=["GET", "POST"])
@full_access_required
def upload():
    roster = build_roster(Department.query.all())

    if request.method == "POST":
        dept = request.form.get("dept", "").strip()
        officer = request.form.get("officer", "").strip()
        date_str = request.form.get("date", "").strip()
        time_str = request.form.get("time", "").strip()

        if not (dept and officer and date_str and time_str):
            flash("All fields are required.", "error")
            return redirect(url_for("main.upload"))

        try:
            d = datetime.strptime(date_str, "%Y-%m-%d").date()
            hh, mm = time_str.split(":")[:2]
            assert 0 <= int(hh) <= 23 and 0 <= int(mm) <= 59
        except (ValueError, AssertionError):
            flash("Invalid date or time.", "error")
            return redirect(url_for("main.upload"))

        g = grade_for_date(d)
        log = KpiLog(
            department=dept, officer=officer, date=d,
            time=f"{int(hh):02d}:{int(mm):02d}",
            score=g["score"], grade_label=g["label"], band=g["band"],
            action=g["action"], submitted_by=current_user.username,
        )
        db.session.add(log)
        db.session.commit()
        flash(f"Saved: {dept} – Score {g['score']} ({g['label']})", "success")
        return redirect(url_for("main.upload", month=d.strftime("%Y-%m")))

    today = date.today()
    selected_month_str = request.args.get("month") or today.strftime("%Y-%m")

    try:
        selected_month_date = datetime.strptime(selected_month_str, "%Y-%m").date()
    except ValueError:
        selected_month_date = today
        selected_month_str = today.strftime("%Y-%m")

    year_str, month_str = selected_month_str.split("-")
    submitted_depts = [
        log.department for log in KpiLog.query.filter(
            extract('year', KpiLog.date) == int(year_str),
            extract('month', KpiLog.date) == int(month_str)
        ).all()
    ]

    return render_template(
        "upload.html",
        roster={k: v for k, v in sorted(roster.items())},
        submitted_depts=submitted_depts,
        selected_month=selected_month_str,
        today_iso=today.isoformat()
    )


@main_bp.route("/log")
@login_required
def log_view():
    start, end = _parse_range(request)
    rows = _filtered_logs(start, end)
    return render_template("log.html", rows=rows, start=start, end=end)


@main_bp.route("/tracker")
@login_required
def tracker():
    start, end = _parse_range(request)
    roster = build_roster(Department.query.all())
    logs = _filtered_logs(start, end)

    first, count = {}, {}
    for l in logs:
        count[l.department] = count.get(l.department, 0) + 1
        cur = first.get(l.department)
        if cur is None or (l.date.isoformat() + l.time) < (cur.date.isoformat() + cur.time):
            first[l.department] = l

    depts = sorted(roster.keys())
    done = sum(1 for d in depts if d in first)
    rows = [{
        "dept": d, "officer": (roster[d] or [""])[0],
        "submitted": d in first, "first": first.get(d),
        "count": count.get(d, 0),
    } for d in depts]

    tiles = {
        "total": len(depts), "done": done, "pending": len(depts) - done,
        "compliance": round(done * 100 / len(depts)) if depts else 0,
    }
    return render_template("tracker.html", rows=rows, tiles=tiles, start=start, end=end)


    # Sort departments by latest available score (3 Green → 0 Red → None Grey)
    def _sort_key(dept_name):
        scores = chart_data.get(dept_name, [])
        last = next((s for s in reversed(scores) if s is not None), -1)
        return (-last, dept_name.lower())

    sorted_depts = sorted(depts, key=_sort_key)

    return render_template(
        "executive.html",
        year=year,
        years=years,
        depts=depts,
        sorted_depts=sorted_depts,
        roster=roster,
        cell=cell,
        today_rep=today_rep,
        month_stats=month_stats,
        tiles=tiles,
        chart_data=chart_data,
    )


@main_bp.route("/departments", methods=["GET", "POST"])
@full_access_required
def departments():
    if request.method == "POST":
        action = request.form.get("action")

        if action == "add":
            name = request.form.get("name", "").strip()
            officer = request.form.get("officer", "").strip()
            if not (name and officer):
                flash("Department name and officer are required.", "error")
            else:
                dept = Department.query.filter(func.lower(Department.name) == name.lower()).first()
                if dept:
                    dept.officer = officer
                    dept.status = "ACTIVE"
                    flash(f"Department '{name}' updated.", "success")
                else:
                    db.session.add(Department(name=name, officer=officer, status="ACTIVE"))
                    flash(f"Department '{name}' added.", "success")
                db.session.commit()
            return redirect(url_for("main.departments"))

        elif action == "delete":
            name = request.form.get("name", "").strip()
            dept = Department.query.filter_by(name=name).first()
            if dept:
                dept.status = "DELETED"
            else:
                # Hardcoded dept has no DB row → create a DELETED row so build_roster hides it
                db.session.add(Department(name=name, officer="", status="DELETED"))
            db.session.commit()
            flash(f"Department '{name}' removed from active roster.", "success")
            return redirect(url_for("main.departments"))

    roster = build_roster(Department.query.all())
    rows = [{"name": d, "officer": (roster[d] or [""])[0]} for d in sorted(roster)]
    return render_template("departments.html", rows=rows)


@main_bp.route("/export")
@full_access_required
def export_excel():
    start, end = _parse_range(request)
    roster = build_roster(Department.query.all())
    roster_list = [{"dept": d, "officer": (v or [""])[0]} for d, v in roster.items()]

    logs_raw = _filtered_logs(start, end)
    logs = [{
        "dept": l.department, "officer": l.officer,
        "date": l.date.isoformat(), "time": l.time,
        "score": l.score, "label": l.grade_label,
        "band": l.band, "action": l.action,
        "color": GRADES[l.score]["color"],
    } for l in reversed(logs_raw)]

    filename, data = build_report_xlsx(logs, roster_list, start, end)
    from io import BytesIO
    return send_file(BytesIO(data), as_attachment=True,
                     download_name=filename,
                     mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


# =====================================================
#  KPI REGISTER ROUTES
# =====================================================
@main_bp.route("/kpi-register", methods=["GET", "POST"])
@full_access_required
def kpi_register():
    if request.method == "POST":
        action = request.form.get("action")

        if action == "add":
            raw_id = request.form.get("kpi_id", "").strip()
            k_type = request.form.get("kpi_type")
            category = request.form.get("category", "").strip()
            dept = request.form.get("department")

            if dept == "NEW_DEPT":
                dept = request.form.get("new_department_name", "").strip()
                if dept:
                    existing_dept = Department.query.filter(func.lower(Department.name) == dept.lower()).first()
                    if not existing_dept:
                        db.session.add(Department(name=dept, officer="Pending Assignment"))
                        db.session.commit()
            desc = request.form.get("description", "").strip()
            thresh = request.form.get("threshold", "").strip()

            if raw_id and not raw_id.upper().startswith("KPI"):
                try:
                    num = int(raw_id)
                    k_id = f"KPI-{num:02d}"
                except ValueError:
                    k_id = f"KPI-{raw_id}"
            else:
                k_id = raw_id

            if not all([k_id, k_type, category, dept, desc, thresh]):
                flash("All fields are required.", "error")
            else:
                new_kpi = KpiRegister(
                    kpi_id=k_id, kpi_type=k_type, category=category,
                    department=dept, description=desc, threshold=thresh
                )
                db.session.add(new_kpi)
                db.session.commit()
                flash(f"KPI {k_id} successfully registered.", "success")

        elif action == "edit":
            kpi_db_id = request.form.get("kpi_db_id")
            k = KpiRegister.query.get(kpi_db_id)
            if k:
                raw_id = request.form.get("kpi_id", "").strip()
                if raw_id and not raw_id.upper().startswith("KPI"):
                    try:
                        num = int(raw_id)
                        k.kpi_id = f"KPI-{num:02d}"
                    except ValueError:
                        k.kpi_id = f"KPI-{raw_id}"
                else:
                    k.kpi_id = raw_id

                k.kpi_type = request.form.get("kpi_type")
                k.category = request.form.get("category", "").strip()
                k.department = request.form.get("department")
                k.description = request.form.get("description", "").strip()
                k.threshold = request.form.get("threshold", "").strip()
                db.session.commit()
                flash("KPI updated successfully.", "success")

        elif action == "delete":
            kpi_db_id = request.form.get("kpi_db_id")
            k = KpiRegister.query.get(kpi_db_id)
            if k:
                KpiMonthlyResult.query.filter_by(kpi_id=k.id).delete()
                db.session.delete(k)
                db.session.commit()
                flash("KPI deleted successfully.", "success")

        return redirect(url_for("main.kpi_register"))

    depts = [
        "NEW_DEPT",
        "Adm", "All Clinical Depts.", "All Med Depts.", "All Surgical Depts",
        "Anesthesia", "Breast Surg", "CCM", "CSSD", "Derma", "Emergency Medicine",
        "ENT", "Eye", "Family Medicine (PHC)", "Gastro", "Gynea & Obs",
        "HMS", "Log & SP Svcs", "Med Onco", "Neonatology", "Neuro Surg", "Nursing",
        "Orthopedics", "Pain Management Clinic", "Paramedics", "Pathology",
        "Peads", "Pharmacy", "Plastic Surg", "Radiation Onco", "Radiology",
        "Rehab", "Spine Surg", "Thoracic Surg", "Trg",
    ]

    registered_kpis = KpiRegister.query.order_by(KpiRegister.kpi_id).all()

    max_num = 0
    for k in registered_kpis:
        parts = k.kpi_id.upper().replace("KPI-", "").replace("KPI", "").strip()
        if parts.isdigit():
            max_num = max(max_num, int(parts))

    next_kpi_num = max_num + 1

    return render_template("kpi_register.html", depts=depts, registered=registered_kpis, next_kpi_num=next_kpi_num)


# =====================================================
#  KPI TRACKER ROUTES
# =====================================================
@main_bp.route("/kpi-tracker", methods=["GET", "POST"])
@login_required
def kpi_tracker():
    today = date.today()
    sel_month = request.args.get("month") or today.strftime("%Y-%m")
    sel_dept = request.args.get("department", "All")

    if request.method == "POST":
        if not current_user.has_full_access and current_user.role != ROLE_FOCAL_PERSON:
            flash("You do not have permission to submit data.", "error")
            return redirect(url_for("main.kpi_tracker"))

        kpi_id = request.form.get("kpi_id")
        res_val = request.form.get("result_value", "").strip()
        status = request.form.get("status")
        source = request.form.get("data_source")
        remarks = request.form.get("remarks", "").strip()

        existing = KpiMonthlyResult.query.filter_by(kpi_id=kpi_id, month=sel_month).first()
        if existing:
            existing.result_value = res_val
            existing.status = status
            existing.data_source = source
            existing.remarks = remarks
            existing.submitted_by = current_user.username
            existing.logged_at = datetime.utcnow()
        else:
            new_res = KpiMonthlyResult(
                kpi_id=kpi_id, month=sel_month, result_value=res_val,
                status=status, data_source=source, remarks=remarks,
                submitted_by=current_user.username
            )
            db.session.add(new_res)

        db.session.commit()
        flash("Result saved successfully.", "success")
        return redirect(url_for("main.kpi_tracker", month=sel_month, department=sel_dept))

    query = KpiRegister.query
    if current_user.role == ROLE_FOCAL_PERSON and current_user.department:
        query = query.filter(KpiRegister.department == current_user.department)
    elif sel_dept != "All":
        query = query.filter(KpiRegister.department == sel_dept)

    kpis = query.order_by(KpiRegister.kpi_id).all()
    results = {r.kpi_id: r for r in KpiMonthlyResult.query.filter_by(month=sel_month).all()}
    depts = [d[0] for d in db.session.query(KpiRegister.department).distinct().all()]
    depts.sort()

    return render_template("kpi_tracker.html", kpis=kpis, results=results,
                           sel_month=sel_month, sel_dept=sel_dept, depts=depts)


# =====================================================
#  LEADERSHIP DASHBOARD ROUTES
# =====================================================
@main_bp.route("/leadership-dashboard")
@login_required
def leadership_dashboard():
    today = date.today()
    sel_month = request.args.get("month") or today.strftime("%Y-%m")

    months_db = (
        db.session.query(KpiMonthlyResult.month)
        .distinct()
        .order_by(KpiMonthlyResult.month.desc())
        .all()
    )
    available_months = sorted(
        {m[0] for m in months_db if m[0]} | {today.strftime("%Y-%m")},
        reverse=True,
    )

    kpis = KpiRegister.query.all()
    results = {
        r.kpi_id: r
        for r in KpiMonthlyResult.query.filter_by(month=sel_month).all()
    }

    total_kpis = len(kpis)
    clinical_kpis = sum(1 for k in kpis if k.kpi_type == 'Clinical')
    non_clinical_kpis = sum(1 for k in kpis if k.kpi_type == 'Non-Clinical')

    achieved = below = above = pending = 0
    exceptions = []

    for k in kpis:
        res = results.get(k.id)
        if not res or res.status in ['Data Pending', 'Not Applicable']:
            pending += 1
            continue
        if res.status == 'Achieved':
            achieved += 1
        elif res.status == 'Below Threshold':
            below += 1
            exceptions.append({'kpi': k, 'res': res})
        elif res.status == 'Above Threshold':
            above += 1
            exceptions.append({'kpi': k, 'res': res})
        elif res.status == 'Under Review':
            exceptions.append({'kpi': k, 'res': res})

    completeness = round(((total_kpis - pending) / total_kpis * 100), 1) if total_kpis > 0 else 0

    status_data = {
        'labels': ['Achieved', 'Below Threshold', 'Above Threshold',
                   'Pending / Incomplete', 'Under Review'],
        'data': [
            achieved, below, above, pending,
            sum(1 for k in kpis if results.get(k.id) and results.get(k.id).status == 'Under Review')
        ],
        'colors': ['#27ae60', '#e74c3c', '#f39c12', '#7f8c8d', '#3498db'],
    }

    clinical_achieved = sum(
        1 for k in kpis
        if k.kpi_type == 'Clinical' and results.get(k.id)
        and results.get(k.id).status == 'Achieved'
    )
    non_clinical_achieved = sum(
        1 for k in kpis
        if k.kpi_type == 'Non-Clinical' and results.get(k.id)
        and results.get(k.id).status == 'Achieved'
    )
    compare_data = {
        'clinical':     {'total': clinical_kpis,     'achieved': clinical_achieved},
        'non_clinical': {'total': non_clinical_kpis, 'achieved': non_clinical_achieved},
    }

    categories = {}
    for k in kpis:
        cat = k.category
        categories.setdefault(cat, {'total': 0, 'achieved': 0})
        categories[cat]['total'] += 1
        if results.get(k.id) and results.get(k.id).status == 'Achieved':
            categories[cat]['achieved'] += 1

    try:
        sel_label = datetime.strptime(sel_month, "%Y-%m").strftime("%B %Y")
    except ValueError:
        sel_label = sel_month

    return render_template(
        "leadership.html",
        total=total_kpis, clinical=clinical_kpis, non_clinical=non_clinical_kpis,
        achieved=achieved, below=below, above=above, pending=pending,
        completeness=completeness, exceptions=exceptions,
        status_data=status_data, compare_data=compare_data,
        categories=categories, kpis=kpis, results=results,
        sel_month=sel_month, sel_label=sel_label, available_months=available_months,
    )


# =====================================================
#  EXPORT ROUTES
# =====================================================
@main_bp.route("/export-kpi-register")
@full_access_required
def export_kpi_register():
    from openpyxl import Workbook
    from io import BytesIO
    from openpyxl.styles import Font, PatternFill

    wb = Workbook()
    ws = wb.active
    ws.title = "KPI Register"

    headers = ["KPI ID", "Type", "Category", "Department", "Description", "Threshold"]
    ws.append(headers)
    for col in range(1, 7):
        cell = ws.cell(row=1, column=col)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="1F497D")

    kpis = KpiRegister.query.order_by(KpiRegister.kpi_id).all()
    for k in kpis:
        ws.append([k.kpi_id, k.kpi_type, k.category, k.department, k.description, k.threshold])

    for col in ws.columns:
        max_length = max(len(str(cell.value or '')) for cell in col)
        ws.column_dimensions[col[0].column_letter].width = max_length + 3

    buf = BytesIO()
    wb.save(buf)
    buf.seek(0)
    return send_file(buf, as_attachment=True, download_name="QA_KPI_Register.xlsx",
                     mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


@main_bp.route("/export-kpi-tracker")
@login_required
def export_kpi_tracker():
    from openpyxl import Workbook
    from io import BytesIO
    from openpyxl.styles import Font, PatternFill

    sel_month = request.args.get("month") or date.today().strftime("%Y-%m")
    sel_dept = request.args.get("department", "All")

    query = KpiRegister.query
    if current_user.role == ROLE_FOCAL_PERSON and current_user.department:
        query = query.filter(KpiRegister.department == current_user.department)
    elif sel_dept != "All":
        query = query.filter(KpiRegister.department == sel_dept)
    kpis = query.order_by(KpiRegister.kpi_id).all()

    results = {r.kpi_id: r for r in KpiMonthlyResult.query.filter_by(month=sel_month).all()}

    wb = Workbook()
    ws = wb.active
    ws.title = f"KPI Results {sel_month}"

    headers = ["KPI ID", "Department", "Description", "Threshold", "Result Achieved", "Status", "Data Source", "Remarks"]
    ws.append(headers)
    for col in range(1, 9):
        cell = ws.cell(row=1, column=col)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="1F497D")

    for k in kpis:
        r = results.get(k.id)
        res_val = r.result_value if r else ""
        status = r.status if r else "Data Pending"
        source = r.data_source if r else ""
        remarks = r.remarks if r else ""
        ws.append([k.kpi_id, k.department, k.description, k.threshold, res_val, status, source, remarks])

    for col in ws.columns:
        max_length = max(len(str(cell.value or '')) for cell in col)
        ws.column_dimensions[col[0].column_letter].width = max_length + 3

    buf = BytesIO()
    wb.save(buf)
    buf.seek(0)
    return send_file(buf, as_attachment=True, download_name=f"QA_KPI_Results_{sel_month}.xlsx",
                     mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


@main_bp.route("/export-submission-logs")
@login_required
def export_submission_logs():
    from openpyxl import Workbook
    from io import BytesIO
    from openpyxl.styles import Font, PatternFill

    start, end = _parse_range(request)
    rows = _filtered_logs(start, end)

    wb = Workbook()
    ws = wb.active
    ws.title = "Submission Logs"

    headers = ["Date", "Time", "Department", "Focal Person", "Score", "Grade", "Band", "Submitted By"]
    ws.append(headers)
    for col in range(1, 9):
        cell = ws.cell(row=1, column=col)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="1F497D")

    for l in rows:
        ws.append([l.date.strftime("%Y-%m-%d"), l.time, l.department, l.officer, l.score, l.grade_label, l.band, l.submitted_by])

    for col in ws.columns:
        max_length = max(len(str(cell.value or '')) for cell in col)
        ws.column_dimensions[col[0].column_letter].width = max_length + 3

    buf = BytesIO()
    wb.save(buf)
    buf.seek(0)
    return send_file(buf, as_attachment=True, download_name=f"QA_Submission_Logs_{start}_to_{end}.xlsx",
                     mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


# =====================================================
#  DATA VALIDATION PLANNER ROUTES
# =====================================================
import calendar as _cal

DEFAULT_VALIDATION_STAFF = [
    ("Dr. Haseeb Ullah Awan", "#27ae60", "Green"),
    ("Mr. Mohammad Syed Baqir", "#3498db", "Blue"),
    ("Mr. Nauman Khan", "#84cc16", "Lime green"),
    ("Mr. Haroon Badshah", "#65a30d", "Olive green"),
    ("Ms. Anisha", "#ec4899", "Pink"),
]

MONTH_NAMES = ["January","February","March","April","May","June",
               "July","August","September","October","November","December"]

COLOR_NAMES = {
    "#27ae60": "Green", "#3498db": "Blue", "#84cc16": "Lime green",
    "#65a30d": "Olive green", "#ec4899": "Pink", "#f39c12": "Amber",
    "#8e44ad": "Purple", "#e74c3c": "Red",
}


def _ensure_default_validation_staff():
    if ValidationStaff.query.count() == 0:
        for name, color, cname in DEFAULT_VALIDATION_STAFF:
            db.session.add(ValidationStaff(name=name, color=color, color_name=cname))
        db.session.commit()


@main_bp.route("/data-validation-planner")
@login_required
def data_validation_planner():
    _ensure_default_validation_staff()

    today = date.today()
    sel_month = request.args.get("month") or today.strftime("%Y-%m")
    try:
        y_str, m_str = sel_month.split("-")
        sel_year, sel_month_num = int(y_str), int(m_str)
    except Exception:
        sel_year, sel_month_num = today.year, today.month
        sel_month = f"{sel_year:04d}-{sel_month_num:02d}"

    staff_rows = ValidationStaff.query.order_by(ValidationStaff.id.asc()).all()
    staff_ids = {s.id for s in staff_rows}

    # Assignments for this month
    first_day = date(sel_year, sel_month_num, 1)
    last_day_num = _cal.monthrange(sel_year, sel_month_num)[1]
    last_day = date(sel_year, sel_month_num, last_day_num)

    assigns = ValidationAssignment.query.filter(
        ValidationAssignment.assign_date >= first_day,
        ValidationAssignment.assign_date <= last_day
    ).all()

    # Map iso_date -> list of staff
    by_day = {}
    day_assignments_json = {}
    for a in assigns:
        if a.staff_id not in staff_ids:
            continue
        iso = a.assign_date.isoformat()
        by_day.setdefault(iso, []).append(a.staff)
        day_assignments_json.setdefault(iso, []).append(a.staff_id)

    # Days assigned per staff
    days_per_staff = {}
    for a in assigns:
        days_per_staff[a.staff_id] = days_per_staff.get(a.staff_id, 0) + 1

    staff_payload = []
    for s in staff_rows:
        staff_payload.append({
            "id": s.id, "name": s.name, "color": s.color,
            "color_name": s.color_name or COLOR_NAMES.get(s.color, "Custom"),
            "days_assigned": days_per_staff.get(s.id, 0),
        })

    # Build calendar cells starting Monday
    cal = _cal.Calendar(firstweekday=0)  # Monday=0
    month_days = cal.monthdayscalendar(sel_year, sel_month_num)

    calendar_cells = []
    for week in month_days:
        for day_num in week:
            if day_num == 0:
                calendar_cells.append({"day": None})
                continue
            d_obj = date(sel_year, sel_month_num, day_num)
            iso = d_obj.isoformat()
            weekday = d_obj.weekday()  # 0=Mon .. 5=Sat, 6=Sun
            is_weekend = weekday >= 5
            is_today = (d_obj == today)
            is_active = (d_obj >= today and d_obj <= last_day)
            calendar_cells.append({
                "day": day_num,
                "iso": iso,
                "is_weekend": is_weekend,
                "is_today": is_today,
                "is_active": is_active,
                "assignments": by_day.get(iso, []),
            })

    # Audit summary: conducted = unique days in the PAST/TODAY that have >= 1 staff assigned;
    # missed = working days (Mon-Fri) in the month that are in the past/today and have NO staff.
    workdays_total = sum(1 for d in range(1, last_day_num + 1)
                         if date(sel_year, sel_month_num, d).weekday() < 5)
    past_workdays = []
    for d in range(1, last_day_num + 1):
        d_obj = date(sel_year, sel_month_num, d)
        if d_obj.weekday() < 5 and d_obj <= today:
            past_workdays.append(d_obj)

    conducted = sum(1 for d in past_workdays if d.isoformat() in by_day)
    missed = len(past_workdays) - conducted
    compliance_pct = round((conducted / len(past_workdays) * 100), 1) if past_workdays else 0

    # Per-staff summary (conducted = assigned days in the past/today; missed = assigned days in future are ignored)
    staff_summary = []
    for s in staff_rows:
        s_past_assigned = sum(
            1 for a in assigns
            if a.staff_id == s.id and a.assign_date.weekday() < 5 and a.assign_date <= today
        )
        s_total_assigned = days_per_staff.get(s.id, 0)
        pct = round((s_past_assigned / s_total_assigned * 100), 1) if s_total_assigned else 0
        staff_summary.append({
            "name": s.name, "color": s.color,
            "assigned": s_total_assigned,
            "conducted": s_past_assigned,
            "missed": s_total_assigned - s_past_assigned,
            "pct": min(pct, 100),
        })

    years_list = sorted(set(range(today.year - 1, today.year + 3)), reverse=False)
    months_list = [(i + 1, m) for i, m in enumerate(MONTH_NAMES)]

    return render_template(
        "data_validation_planner.html",
        staff=staff_payload,
        calendar_cells=calendar_cells,
        sel_month=sel_month,
        sel_month_num=sel_month_num,
        sel_month_name=MONTH_NAMES[sel_month_num - 1],
        sel_year=sel_year,
        years_list=years_list,
        months_list=months_list,
        day_assignments_json=day_assignments_json,
        audit_summary={
            "conducted": conducted,
            "missed": missed,
            "compliance_pct": compliance_pct,
            "total_workdays": workdays_total,
        },
        staff_summary=staff_summary,
    )


@main_bp.route("/data-validation-planner/assign", methods=["POST"])
@full_access_required
def assign_validation_day():
    iso_date = request.form.get("assign_date", "").strip()
    month_str = request.form.get("month", "").strip()
    selected_ids = request.form.getlist("staff_ids")

    try:
        d_obj = datetime.strptime(iso_date, "%Y-%m-%d").date()
    except ValueError:
        flash("Invalid date.", "error")
        return redirect(url_for("main.data_validation_planner", month=month_str))

    ValidationAssignment.query.filter_by(assign_date=d_obj).delete()
    for sid in selected_ids:
        try:
            ValidationAssignment(assign_date=d_obj, staff_id=int(sid))
            db.session.add(ValidationAssignment(assign_date=d_obj, staff_id=int(sid)))
        except ValueError:
            pass
    db.session.commit()
    flash(f"Assignments updated for {iso_date}.", "success")
    return redirect(url_for("main.data_validation_planner", month=month_str))


@main_bp.route("/data-validation-planner/staff/add", methods=["POST"])
@full_access_required
def add_validation_staff():
    name = request.form.get("name", "").strip()
    color = request.form.get("color", "#27ae60").strip()
    month_str = request.form.get("month", "").strip()

    if not name:
        flash("Staff name is required.", "error")
    else:
        cname = COLOR_NAMES.get(color.lower(), "Custom")
        db.session.add(ValidationStaff(name=name, color=color, color_name=cname))
        db.session.commit()
        flash(f"Staff '{name}' added.", "success")
    return redirect(url_for("main.data_validation_planner", month=month_str))


# =====================================================
#  DATA VALIDATION PLANNER ROUTES
# =====================================================
import calendar as _cal

DEFAULT_VALIDATION_STAFF = [
    ("Dr. Haseeb Ullah Awan", "#27ae60", "Green"),
    ("Mr. Mohammad Syed Baqir", "#3498db", "Blue"),
    ("Mr. Nauman Khan", "#84cc16", "Lime green"),
    ("Mr. Haroon Badshah", "#65a30d", "Olive green"),
    ("Ms. Anisha", "#ec4899", "Pink"),
]

MONTH_NAMES = ["January","February","March","April","May","June",
               "July","August","September","October","November","December"]

COLOR_NAMES = {
    "#27ae60": "Green", "#3498db": "Blue", "#84cc16": "Lime green",
    "#65a30d": "Olive green", "#ec4899": "Pink", "#f39c12": "Amber",
    "#8e44ad": "Purple", "#e74c3c": "Red",
}


def _ensure_default_validation_staff():
    if ValidationStaff.query.count() == 0:
        for name, color, cname in DEFAULT_VALIDATION_STAFF:
            db.session.add(ValidationStaff(name=name, color=color, color_name=cname))
        db.session.commit()


@main_bp.route("/data-validation-planner")
@login_required
def data_validation_planner():
    _ensure_default_validation_staff()

    today = date.today()
    sel_month = request.args.get("month") or today.strftime("%Y-%m")
    try:
        y_str, m_str = sel_month.split("-")
        sel_year, sel_month_num = int(y_str), int(m_str)
    except Exception:
        sel_year, sel_month_num = today.year, today.month
        sel_month = f"{sel_year:04d}-{sel_month_num:02d}"

    staff_rows = ValidationStaff.query.order_by(ValidationStaff.id.asc()).all()
    staff_ids = {s.id for s in staff_rows}

    # Assignments for this month
    first_day = date(sel_year, sel_month_num, 1)
    last_day_num = _cal.monthrange(sel_year, sel_month_num)[1]
    last_day = date(sel_year, sel_month_num, last_day_num)

    assigns = ValidationAssignment.query.filter(
        ValidationAssignment.assign_date >= first_day,
        ValidationAssignment.assign_date <= last_day
    ).all()

    # Map iso_date -> list of staff
    by_day = {}
    day_assignments_json = {}
    for a in assigns:
        if a.staff_id not in staff_ids:
            continue
        iso = a.assign_date.isoformat()
        by_day.setdefault(iso, []).append(a.staff)
        day_assignments_json.setdefault(iso, []).append(a.staff_id)

    # Days assigned per staff
    days_per_staff = {}
    for a in assigns:
        days_per_staff[a.staff_id] = days_per_staff.get(a.staff_id, 0) + 1

    staff_payload = []
    for s in staff_rows:
        staff_payload.append({
            "id": s.id, "name": s.name, "color": s.color,
            "color_name": s.color_name or COLOR_NAMES.get(s.color, "Custom"),
            "days_assigned": days_per_staff.get(s.id, 0),
        })

    # Build calendar cells starting Monday
    cal = _cal.Calendar(firstweekday=0)  # Monday=0
    month_days = cal.monthdayscalendar(sel_year, sel_month_num)

    calendar_cells = []
    for week in month_days:
        for day_num in week:
            if day_num == 0:
                calendar_cells.append({"day": None})
                continue
            d_obj = date(sel_year, sel_month_num, day_num)
            iso = d_obj.isoformat()
            weekday = d_obj.weekday()  # 0=Mon .. 5=Sat, 6=Sun
            is_weekend = weekday >= 5
            is_today = (d_obj == today)
            is_active = (d_obj >= today and d_obj <= last_day)
            calendar_cells.append({
                "day": day_num,
                "iso": iso,
                "is_weekend": is_weekend,
                "is_today": is_today,
                "is_active": is_active,
                "assignments": by_day.get(iso, []),
            })

    # Audit summary: conducted = unique days in the PAST/TODAY that have >= 1 staff assigned;
    # missed = working days (Mon-Fri) in the month that are in the past/today and have NO staff.
    workdays_total = sum(1 for d in range(1, last_day_num + 1)
                         if date(sel_year, sel_month_num, d).weekday() < 5)
    past_workdays = []
    for d in range(1, last_day_num + 1):
        d_obj = date(sel_year, sel_month_num, d)
        if d_obj.weekday() < 5 and d_obj <= today:
            past_workdays.append(d_obj)

    conducted = sum(1 for d in past_workdays if d.isoformat() in by_day)
    missed = len(past_workdays) - conducted
    compliance_pct = round((conducted / len(past_workdays) * 100), 1) if past_workdays else 0

    # Per-staff summary (conducted = assigned days in the past/today; missed = assigned days in future are ignored)
    staff_summary = []
    for s in staff_rows:
        s_past_assigned = sum(
            1 for a in assigns
            if a.staff_id == s.id and a.assign_date.weekday() < 5 and a.assign_date <= today
        )
        s_total_assigned = days_per_staff.get(s.id, 0)
        pct = round((s_past_assigned / s_total_assigned * 100), 1) if s_total_assigned else 0
        staff_summary.append({
            "name": s.name, "color": s.color,
            "assigned": s_total_assigned,
            "conducted": s_past_assigned,
            "missed": s_total_assigned - s_past_assigned,
            "pct": min(pct, 100),
        })

    years_list = sorted(set(range(today.year - 1, today.year + 3)), reverse=False)
    months_list = [(i + 1, m) for i, m in enumerate(MONTH_NAMES)]

    return render_template(
        "data_validation_planner.html",
        staff=staff_payload,
        calendar_cells=calendar_cells,
        sel_month=sel_month,
        sel_month_num=sel_month_num,
        sel_month_name=MONTH_NAMES[sel_month_num - 1],
        sel_year=sel_year,
        years_list=years_list,
        months_list=months_list,
        day_assignments_json=day_assignments_json,
        audit_summary={
            "conducted": conducted,
            "missed": missed,
            "compliance_pct": compliance_pct,
            "total_workdays": workdays_total,
        },
        staff_summary=staff_summary,
    )


@main_bp.route("/data-validation-planner/assign", methods=["POST"])
@full_access_required
def assign_validation_day():
    iso_date = request.form.get("assign_date", "").strip()
    month_str = request.form.get("month", "").strip()
    selected_ids = request.form.getlist("staff_ids")

    try:
        d_obj = datetime.strptime(iso_date, "%Y-%m-%d").date()
    except ValueError:
        flash("Invalid date.", "error")
        return redirect(url_for("main.data_validation_planner", month=month_str))

    ValidationAssignment.query.filter_by(assign_date=d_obj).delete()
    for sid in selected_ids:
        try:
            ValidationAssignment(assign_date=d_obj, staff_id=int(sid))
            db.session.add(ValidationAssignment(assign_date=d_obj, staff_id=int(sid)))
        except ValueError:
            pass
    db.session.commit()
    flash(f"Assignments updated for {iso_date}.", "success")
    return redirect(url_for("main.data_validation_planner", month=month_str))


@main_bp.route("/data-validation-planner/staff/add", methods=["POST"])
@full_access_required
def add_validation_staff():
    name = request.form.get("name", "").strip()
    color = request.form.get("color", "#27ae60").strip()
    month_str = request.form.get("month", "").strip()

    if not name:
        flash("Staff name is required.", "error")
    else:
        cname = COLOR_NAMES.get(color.lower(), "Custom")
        db.session.add(ValidationStaff(name=name, color=color, color_name=cname))
        db.session.commit()
        flash(f"Staff '{name}' added.", "success")
    return redirect(url_for("main.data_validation_planner", month=month_str))


@main_bp.route("/data-validation-planner/staff/delete/<int:staff_id>", methods=["POST"])
@full_access_required
def delete_validation_staff(staff_id):
    s = ValidationStaff.query.get(staff_id)
    if s:
        ValidationAssignment.query.filter_by(staff_id=staff_id).delete()
        db.session.delete(s)
        db.session.commit()
        flash(f"Staff '{s.name}' removed.", "success")
    return redirect(url_for("main.data_validation_planner"))


@main_bp.route("/data-validation-planner/export/schedule")
@login_required
def export_validation_schedule():
    _ensure_default_validation_staff()
    sel_month = request.args.get("month") or date.today().strftime("%Y-%m")
    try:
        y_str, m_str = sel_month.split("-")
        sel_year, sel_month_num = int(y_str), int(m_str)
    except Exception:
        sel_year, sel_month_num = date.today().year, date.today().month

    last_day_num = _cal.monthrange(sel_year, sel_month_num)[1]
    first_day = date(sel_year, sel_month_num, 1)
    last_day = date(sel_year, sel_month_num, last_day_num)

    assigns = ValidationAssignment.query.filter(
        ValidationAssignment.assign_date >= first_day,
        ValidationAssignment.assign_date <= last_day
    ).all()

    by_day = {}
    for a in assigns:
        by_day.setdefault(a.assign_date, []).append(a.staff.name)

    from openpyxl import Workbook
    from io import BytesIO
    wb = Workbook()
    ws = wb.active
    ws.title = f"Schedule {sel_month}"
    ws.append([f"Data Validation Schedule – {MONTH_NAMES[sel_month_num-1]} {sel_year}"])
    ws.append(["Date", "Day", "Staff Assigned"])
    for d in range(1, last_day_num + 1):
        d_obj = date(sel_year, sel_month_num, d)
        ws.append([
            d_obj.isoformat(),
            d_obj.strftime("%A"),
            ", ".join(by_day.get(d_obj, [])) or "—"
        ])
    buf = BytesIO()
    wb.save(buf)
    buf.seek(0)
    return send_file(
        buf, as_attachment=True,
        download_name=f"QA_Validation_Schedule_{sel_month}.xlsx",
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )


@main_bp.route("/data-validation-planner/export/summary")
@login_required
def export_validation_summary():
    _ensure_default_validation_staff()
    sel_month = request.args.get("month") or date.today().strftime("%Y-%m")
    try:
        y_str, m_str = sel_month.split("-")
        sel_year, sel_month_num = int(y_str), int(m_str)
    except Exception:
        sel_year, sel_month_num = date.today().year, date.today().month

    today = date.today()
    last_day_num = _cal.monthrange(sel_year, sel_month_num)[1]
    first_day = date(sel_year, sel_month_num, 1)
    last_day = date(sel_year, sel_month_num, last_day_num)

    assigns = ValidationAssignment.query.filter(
        ValidationAssignment.assign_date >= first_day,
        ValidationAssignment.assign_date <= last_day
    ).all()

    by_day = {}
    for a in assigns:
        by_day.setdefault(a.assign_date, set()).add(a.staff_id)

    past_workdays = [
        date(sel_year, sel_month_num, d)
        for d in range(1, last_day_num + 1)
        if date(sel_year, sel_month_num, d).weekday() < 5 and date(sel_year, sel_month_num, d) <= today
    ]
    conducted = sum(1 for d in past_workdays if d in by_day)
    missed = len(past_workdays) - conducted
    pct = round(conducted / len(past_workdays) * 100, 1) if past_workdays else 0

    staff_rows = ValidationStaff.query.order_by(ValidationStaff.id.asc()).all()

    from openpyxl import Workbook
    from io import BytesIO
    wb = Workbook()
    ws = wb.active
    ws.title = f"Audit Summary {sel_month}"
    ws.append([f"Data Validation Audit Summary – {MONTH_NAMES[sel_month_num-1]} {sel_year}"])
    ws.append(["Conducted Audits", conducted])
    ws.append(["Missed Audits", missed])
    ws.append(["Compliance %", f"{pct}%"])
    ws.append([])
    ws.append(["Staff Name", "Assigned Days", "Conducted", "Missed", "Completion %"])
    for s in staff_rows:
        s_total = sum(1 for a in assigns if a.staff_id == s.id)
        s_past = sum(1 for a in assigns if a.staff_id == s.id and a.assign_date.weekday() < 5 and a.assign_date <= today)
        ws.append([s.name, s_total, s_past, s_total - s_past, f"{round(s_past/s_total*100,1) if s_total else 0}%"])
    buf = BytesIO()
    wb.save(buf)
    buf.seek(0)
    return send_file(
        buf, as_attachment=True,
        download_name=f"QA_Validation_Audit_Summary_{sel_month}.xlsx",
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )


# =====================================================
#  APP FACTORY & SEEDING
# =====================================================
def create_app():
    app = Flask(__name__)
    app.config.from_object(Config)

    if not IS_VERCEL:
        if app.config.get("UPLOAD_FOLDER"):
            os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)

        if "sqlite" in app.config["SQLALCHEMY_DATABASE_URI"]:
            db_path = app.config["SQLALCHEMY_DATABASE_URI"].replace("sqlite:///", "")
            parent = os.path.dirname(db_path)
            if parent:
                os.makedirs(parent, exist_ok=True)
    else:
        app.config["UPLOAD_FOLDER"] = "/tmp/uploads"
        os.makedirs("/tmp/uploads", exist_ok=True)

    db.init_app(app)
    CSRFProtect(app)

    lm = LoginManager()
    lm.login_view = "auth.login"
    lm.login_message = "Please log in to access the QA KPI Dashboard."
    lm.login_message_category = "info"
    lm.init_app(app)

    @lm.user_loader
    def load_user(uid):
        return db.session.get(User, int(uid))

    app.register_blueprint(auth_bp)
    app.register_blueprint(main_bp)

    with app.app_context():
        try:
            db.create_all()
            _seed_admin()
        except Exception as e:
            print(f"DB init error: {e}")
            raise

    @app.context_processor
    def inject_globals():
        return {
            "GRADES": GRADES,
            "PENDING_COLOR": PENDING_COLOR,
            "MONTHS": MONTHS_SHORT,
            "today_iso": date.today().isoformat(),
        }

    return app


def _seed_admin():
    if User.query.count() > 0:
        return

    # 🔐 PILOT CREDENTIALS (username / password)
    users = [
        ("dirqa",      "Director Quality Assurance",         ROLE_DIRECTOR_QA,  None,  "dirqa2027"),
        ("asstdirqa",  "Assistant Director QA",              ROLE_AD_QA,        None,  "asstdirqa2027"),
        ("asstdirqc",  "Assistant Director Quality Control", ROLE_AD_QC,        None,  "asstdirqc2027"),
        ("dataanyl",   "Data Analyst",                       ROLE_DATA_ANALYST, None,  "dataanyl2027"),
        ("docexe",     "Doctor Executive",                   ROLE_AD_QA,        None,  "docexe2027"),
        ("focal",      "Focal Person – Eye",                 ROLE_FOCAL_PERSON, "Eye", "focal2027"),
        ("Drfara",     "Dr Fara",                            ROLE_FOCAL_PERSON, None,  "fara2027"),
    ]

    for un, fn, role, dept, pw in users:
        u = User(username=un, full_name=fn, role=role, department=dept)
        u.set_password(pw)
        db.session.add(u)
    db.session.commit()


# 🔧 VERCEL PATCH: Add top-level app instance for Vercel detection
app = create_app()

if __name__ == "__main__":
    print("Starting QA KPI Dashboard...")
    print("App built successfully!")
    print("Starting server on http://127.0.0.1:5000")
    print("Press CTRL+C to stop")
    print("-" * 50)
    app.run(
        debug=False,
        host="0.0.0.0",
        port=5000,
        use_reloader=False,
        threaded=True,
    )