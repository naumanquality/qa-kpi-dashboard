import sys
import os
import re
import calendar as _cal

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
    ValidationStaff, ValidationAssignment,
    DepartmentOfficerHistory,          # ✅ must be here
    ROLE_DIRECTOR_QA, ROLE_AD_QA, ROLE_AD_QC, ROLE_DATA_ANALYST, ROLE_FOCAL_PERSON,
)
import models  # Force import so db.create_all() sees ALL models

from auth import auth_bp, full_access_required
from kpi_logic import GRADES, PENDING_COLOR, MONTHS_SHORT, grade_for_date, reporting_month, build_roster
from report_export import build_report_xlsx

IS_VERCEL = bool(os.environ.get("VERCEL"))
main_bp = Blueprint("main", __name__)


# =====================================================
#  MASTER AREA / DEPARTMENT LIST
# =====================================================
AREA_LIST = [
    "Adm", "All Clinical Depts.", "All Med Depts.", "All Surgical Depts",
    "Anesthesia", "Breast Surg", "CCM", "CSSD", "Derma", "Emergency Medicine",
    "ENT", "Eye", "Family Medicine (PHC)", "Gastro", "Gynea & Obs",
    "HMS", "Log & SP Svcs", "Med Onco", "Neonatology", "Neuro Surg", "Nursing",
    "Orthopedics", "Pain Management Clinic", "Paramedics", "Pathology",
    "Peads", "Pharmacy", "Plastic Surg", "Radiation Onco", "Radiology",
    "Rehab", "Spine Surg", "Thoracic Surg", "Trg",
    "Gastro/Endo", "Matron Office", "Plastic Surgery", "Breast Surgery",
    "Rehab Medicine", "SMO Gynae & Paeds", "Anes", "SMO A & E",
    "MO/IC Med Store", "SMO OT Complex", "Staff Surg Male", "SMO OPD",
    "SMO Offrs Tower", "Adm Offr (P&A)", "Trg Offr", "GSO-II Paramedics",
    "Gynae", "Dermatology", "Spine Surgery", "Staff Surg Female",
    "Stat Offr", "MO/IC EM Eqpt", "CSO", "Gen Surg", "Coy Comd (Mil)",
    "Pain Mgmt Clinic", "Vascular", "Ortho", "Neuro Surgery", "Coy Comd (Civ)",
    "Emer Medicine", "GSO-HMS", "MTO", "Messing Offr", "Bio Med Offr",
    "Thoracic Surgery", "SMO Sldr Tower", "Surg OPD", "SMO Rad Onc",
    "Paeds / Neonatology", "Nutrition",
]
AREAS = sorted(set(AREA_LIST))


# =====================================================
#  DATA VALIDATION PLANNER CONSTANTS
# =====================================================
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


def _parse_threshold_number(thresh_str):
    if not thresh_str:
        return None, None
    s = str(thresh_str).strip().replace('≥', '>=').replace('≤', '<=')
    m = re.search(r'(>=|<=|>|<)?\s*([0-9]+(?:\.[0-9]+)?)', s)
    if not m:
        return None, None
    op = m.group(1) or '>'
    val = float(m.group(2))
    return op, val


def _is_below_threshold(status, result_value, thresh_str):
    if status in ('Below Threshold', 'Unsatisfactory'):
        return True
    if status in ('Achieved', 'Above Threshold'):
        return False
    try:
        rv = float(str(result_value).replace('%', '').strip())
    except (TypeError, ValueError):
        return False
    op, tv = _parse_threshold_number(thresh_str)
    if tv is None:
        return False
    if op == '>=':
        return rv < tv
    if op == '>':
        return rv <= tv
    if op == '<=':
        return rv > tv
    if op == '<':
        return rv >= tv
    return False


def status_class(status):
    mapping = {
        "Achieved": "status-achieved",
        "Below Threshold": "status-below",
        "Above Threshold": "status-above",
        "Data Pending": "status-pending",
        "Not Applicable": "status-na",
        "Under Review": "status-review",
    }
    return mapping.get(status, "status-pending")


def auto_status_from_threshold(result_value, thresh_str):
    """
    Auto-calculate status from numeric result and threshold.
    Returns: ('Achieved' | 'Below Threshold' | 'Data Pending')
    """
    rv = (str(result_value) if result_value is not None else "").strip()
    if not rv:
        return "Data Pending"
    try:
        num = float(rv.replace('%', '').replace(',', '').strip())
    except (TypeError, ValueError):
        return "Data Pending"
    op, tv = _parse_threshold_number(thresh_str)
    if tv is None:
        return "Data Pending"
    if op == '>=':
        ok = num >= tv
    elif op == '>':
        ok = num > tv
    elif op == '<=':
        ok = num <= tv
    elif op == '<':
        ok = num < tv
    else:
        ok = num >= tv
    return "Achieved" if ok else "Below Threshold"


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
        try:
            db.session.add(log)
            db.session.commit()
            flash(f"Saved: {dept} – Score {g['score']} ({g['label']})", "success")
        except Exception as e:
            db.session.rollback()
            flash(f"Save failed: {e}", "error")
        return redirect(url_for("main.upload", month=d.strftime("%Y-%m")))

    today = date.today()
    selected_month_str = request.args.get("month") or today.strftime("%Y-%m")
    try:
        datetime.strptime(selected_month_str, "%Y-%m").date()
    except ValueError:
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


@main_bp.route("/executive")
@login_required
def executive():
    year = request.args.get("year", type=int) or date.today().year
    roster = build_roster(Department.query.all())
    depts = sorted(roster.keys())

    cell = {}
    for l in KpiLog.query.order_by(KpiLog.date.asc(), KpiLog.time.asc()):
        ry, rm = reporting_month(l.date)
        if ry != year:
            continue
        k = (l.department, rm)
        if k not in cell:
            cell[k] = l

    today_rep = reporting_month(date.today())

    month_stats = []
    for m in range(1, 13):
        entries = [cell[(d, m)] for d in depts if (d, m) in cell]
        n = len(entries)
        avg = (sum(x.score for x in entries) / n) if n else 0
        month_stats.append({"n": n, "avg": round(avg, 2)})

    all_cells = list(cell.values())
    avg_all = round(sum(x.score for x in all_cells) / len(all_cells), 2) if all_cells else 0
    ontime = sum(1 for x in all_cells if x.score > 0)

    tiles = {
        "tracked": len(depts),
        "received": len(all_cells),
        "avg": avg_all,
        "ontime_pct": round(ontime * 100 / len(all_cells)) if all_cells else 0,
    }

    years = sorted({reporting_month(l.date)[0] for l in KpiLog.query.all()} | {today_rep[0]}, reverse=True)

    chart_data = {}
    for d in depts:
        d_scores = []
        for m in range(1, 13):
            log_entry = cell.get((d, m))
            d_scores.append(log_entry.score if log_entry else None)
        chart_data[d] = d_scores

    def _sort_key(dept_name):
        scores = chart_data.get(dept_name, [])
        last = next((s for s in reversed(scores) if s is not None), -1)
        return (-last, dept_name.lower())

    sorted_depts = sorted(depts, key=_sort_key)

    return render_template(
        "executive.html", year=year, years=years, depts=depts,
        sorted_depts=sorted_depts, roster=roster, cell=cell,
        today_rep=today_rep, month_stats=month_stats, tiles=tiles,
        chart_data=chart_data
    )


@main_bp.route("/departments", methods=["GET", "POST"])
@full_access_required
def departments():
    if request.method == "POST":
        action = request.form.get("action")

        # ---------- ADD ----------
        if action == "add":
            name = request.form.get("name", "").strip()
            officer = request.form.get("officer", "").strip()
            if not (name and officer):
                flash("Department name and officer are required.", "error")
            else:
                try:
                    dept = Department.query.filter(func.lower(Department.name) == name.lower()).first()
                    today = date.today()
                    month_str = today.strftime("%Y-%m")

                    if dept:
                        old_officer = dept.officer
                        dept.officer = officer
                        dept.status = "ACTIVE"
                        if old_officer and old_officer != officer:
                            # Log the change
                            db.session.add(DepartmentOfficerHistory(
                                department=dept.name,
                                officer=officer,
                                effective_from=today,
                                effective_month=month_str,
                                changed_by=current_user.username,
                                note="Added via Add Department form",
                            ))
                    else:
                        db.session.add(Department(name=name, officer=officer, status="ACTIVE"))
                        db.session.add(DepartmentOfficerHistory(
                            department=name,
                            officer=officer,
                            effective_from=today,
                            effective_month=month_str,
                            changed_by=current_user.username,
                            note="Initial assignment",
                        ))
                    db.session.commit()
                    flash(f"Department '{name}' saved.", "success")
                except Exception as e:
                    db.session.rollback()
                    flash(f"Could not save department: {e}", "error")
            return redirect(url_for("main.departments"))

        # ---------- UPDATE (focal person change) ----------
        elif action == "update":
            name = request.form.get("name", "").strip()
            officer = request.form.get("officer", "").strip()
            note = request.form.get("note", "").strip()

            if not (name and officer):
                flash("Department name and new focal person are required.", "error")
            else:
                try:
                    dept = Department.query.filter(func.lower(Department.name) == name.lower()).first()
                    today = date.today()
                    month_str = today.strftime("%Y-%m")

                    old_officer = None
                    if dept:
                        old_officer = dept.officer
                        dept.officer = officer
                        dept.status = "ACTIVE"
                    else:
                        db.session.add(Department(name=name, officer=officer, status="ACTIVE"))

                    # Log the change (skip if identical)
                    if old_officer != officer:
                        db.session.add(DepartmentOfficerHistory(
                            department=name,
                            officer=officer,
                            effective_from=today,
                            effective_month=month_str,
                            changed_by=current_user.username,
                            note=note or None,
                        ))

                    db.session.commit()
                    flash(f"Focal person for '{name}' updated to {officer}.", "success")
                except Exception as e:
                    db.session.rollback()
                    flash(f"Could not update department: {e}", "error")
            return redirect(url_for("main.departments"))

        # ---------- DELETE ----------
        elif action == "delete":
            name = request.form.get("name", "").strip()
            try:
                dept = Department.query.filter_by(name=name).first()
                if dept:
                    dept.status = "DELETED"
                else:
                    db.session.add(Department(name=name, officer="", status="DELETED"))
                db.session.commit()
                flash(f"Department '{name}' removed.", "success")
            except Exception as e:
                db.session.rollback()
                flash(f"Could not delete department: {e}", "error")
            return redirect(url_for("main.departments"))

    # ---------- GET ----------
    roster = build_roster(Department.query.all())

    # Build a map of current focal person + "since" month (latest history row)
    latest_history = {}
    for h in (DepartmentOfficerHistory.query
              .order_by(DepartmentOfficerHistory.effective_from.desc())
              .all()):
        if h.department not in latest_history:
            latest_history[h.department] = h

    rows = []
    for d in sorted(roster):
        officer = (roster[d] or [""])[0]
        latest = latest_history.get(d)
        since = latest.effective_month if latest and latest.officer == officer else ""
        rows.append({
            "name": d,
            "officer": officer,
            "since": since,
        })

    # Full history grouped by department
    all_hist = (DepartmentOfficerHistory.query
                .order_by(DepartmentOfficerHistory.effective_from.desc(),
                          DepartmentOfficerHistory.id.desc())
                .all())
    history_by_dept = {}
    for h in all_hist:
        history_by_dept.setdefault(h.department, []).append(h)

    return render_template("departments.html", rows=rows,
                           history_by_dept=history_by_dept)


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
    return send_file(BytesIO(data), as_attachment=True, download_name=filename,
                     mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


# =====================================================
#  KPI REGISTER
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
            data_source = request.form.get("data_source", "Manual").strip() or "Manual"

            if raw_id and not raw_id.upper().startswith("KPI"):
                try:
                    k_id = f"KPI-{int(raw_id):02d}"
                except ValueError:
                    k_id = f"KPI-{raw_id}"
            else:
                k_id = raw_id

            if not all([k_id, k_type, category, dept, desc, thresh]):
                flash("All fields are required.", "error")
            else:
                try:
                    db.session.add(KpiRegister(
                        kpi_id=k_id, kpi_type=k_type, category=category,
                        department=dept, description=desc, threshold=thresh,
                        data_source=data_source
                    ))
                    db.session.commit()
                    flash(f"KPI {k_id} registered.", "success")
                except Exception as e:
                    db.session.rollback()
                    flash(f"KPI save error: {e}", "error")

        elif action == "edit":
            k = KpiRegister.query.get(request.form.get("kpi_db_id"))
            if k:
                raw_id = request.form.get("kpi_id", "").strip()
                if raw_id and not raw_id.upper().startswith("KPI"):
                    try:
                        k.kpi_id = f"KPI-{int(raw_id):02d}"
                    except ValueError:
                        k.kpi_id = f"KPI-{raw_id}"
                else:
                    k.kpi_id = raw_id

                k.kpi_type = request.form.get("kpi_type")
                k.category = request.form.get("category", "").strip()
                k.department = request.form.get("department")
                k.description = request.form.get("description", "").strip()
                k.threshold = request.form.get("threshold", "").strip()
                k.data_source = request.form.get("data_source", k.data_source or "Manual").strip() or "Manual"
                try:
                    db.session.commit()
                    flash("KPI updated.", "success")
                except Exception as e:
                    db.session.rollback()
                    flash(f"KPI update error: {e}", "error")

        elif action == "delete":
            k = KpiRegister.query.get(request.form.get("kpi_db_id"))
            if k:
                try:
                    KpiMonthlyResult.query.filter_by(kpi_id=k.id).delete()
                    db.session.delete(k)
                    db.session.commit()
                    flash("KPI deleted.", "success")
                except Exception as e:
                    db.session.rollback()
                    flash(f"KPI delete error: {e}", "error")

        return redirect(url_for("main.kpi_register"))

    depts = ["NEW_DEPT"] + AREAS
    registered_kpis = KpiRegister.query.order_by(KpiRegister.kpi_id).all()

    max_num = 0
    for k in registered_kpis:
        parts = k.kpi_id.upper().replace("KPI-", "").replace("KPI", "").strip()
        if parts.isdigit():
            max_num = max(max_num, int(parts))

    return render_template("kpi_register.html", depts=depts,
                           registered=registered_kpis, next_kpi_num=max_num + 1)


# =====================================================
#  KPI TRACKER (inherits data_source from KpiRegister)
# =====================================================
@main_bp.route("/kpi-tracker", methods=["GET", "POST"])
@login_required
def kpi_tracker():
    today = date.today()

    sel_month = (
        request.form.get("month")
        or request.args.get("month")
        or today.strftime("%Y-%m")
    ).strip()
    try:
        datetime.strptime(sel_month, "%Y-%m")
    except ValueError:
        sel_month = today.strftime("%Y-%m")

    sel_dept = (
        request.form.get("department")
        or request.args.get("department")
        or "All"
    ).strip()

    if request.method == "POST":
        if not current_user.has_full_access and current_user.role != ROLE_FOCAL_PERSON:
            flash("You do not have permission to submit data.", "error")
            return redirect(url_for("main.kpi_tracker", month=sel_month, department=sel_dept))

        try:
            kpi_id = int(request.form.get("kpi_id"))
        except (TypeError, ValueError):
            flash("Invalid KPI ID.", "error")
            return redirect(url_for("main.kpi_tracker", month=sel_month, department=sel_dept))

        res_val = request.form.get("result_value", "").strip()

        # ✅ Enforce numeric-only result (server-side)
        if res_val:
            # Allow only digits and a single decimal point
            if not re.fullmatch(r"\d+(\.\d+)?", res_val):
                flash(f"Invalid result '{res_val}' — only numbers allowed (0-9 and one decimal point).", "error")
                return redirect(url_for("main.kpi_tracker", month=sel_month, department=sel_dept))

        # ✅ Read status / remarks from the form, inherit source from the KPI itself
        status = request.form.get("status")
        remarks = request.form.get("remarks", "").strip()

        kpi_obj = KpiRegister.query.get(kpi_id)
        source = (kpi_obj.data_source if kpi_obj and kpi_obj.data_source else "Manual")

        try:
            existing = KpiMonthlyResult.query.filter_by(kpi_id=kpi_id, month=sel_month).first()
            if existing:
                existing.result_value = res_val
                existing.status = status
                existing.data_source = source
                existing.remarks = remarks
                existing.submitted_by = current_user.username
                existing.logged_at = datetime.utcnow()
            else:
                db.session.add(KpiMonthlyResult(
                    kpi_id=kpi_id, month=sel_month,
                    result_value=res_val, status=status,
                    data_source=source, remarks=remarks,
                    submitted_by=current_user.username
                ))
            db.session.commit()
            flash(f"Result saved for {sel_month}.", "success")
        except Exception as e:
            db.session.rollback()
            flash(f"Could not save result: {e}", "error")

        return redirect(url_for("main.kpi_tracker", month=sel_month, department=sel_dept))

    # ---------- GET ----------
    query = KpiRegister.query
    if current_user.role == ROLE_FOCAL_PERSON and current_user.department:
        query = query.filter(KpiRegister.department == current_user.department)
    elif sel_dept != "All":
        query = query.filter(KpiRegister.department == sel_dept)

    kpis = query.order_by(KpiRegister.kpi_id).all()
    results = {int(r.kpi_id): r for r in KpiMonthlyResult.query.filter_by(month=sel_month).all()}
    depts = sorted({d[0] for d in db.session.query(KpiRegister.department).distinct().all()})

    return render_template(
        "kpi_tracker.html",
        kpis=kpis, results=results,
        sel_month=sel_month, sel_dept=sel_dept, depts=depts
    )

# =====================================================
#  LEADERSHIP DASHBOARD (with heatmap)
# =====================================================
@main_bp.route("/leadership-dashboard")
@login_required
def leadership_dashboard():
    today = date.today()
    sel_month = request.args.get("month") or today.strftime("%Y-%m")
    year_str = sel_month[:4]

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
    results_this_month = {
        int(r.kpi_id): r
        for r in KpiMonthlyResult.query.filter_by(month=sel_month).all()
    }

    all_year_results = KpiMonthlyResult.query.filter(
        KpiMonthlyResult.month.like(f"{year_str}-%")
    ).all()
    year_map = {}
    for r in all_year_results:
        try:
            mnum = int(r.month.split("-")[1])
            year_map[(int(r.kpi_id), mnum)] = r
        except Exception:
            pass

    total_kpis = len(kpis)
    clinical_kpis = sum(1 for k in kpis if k.kpi_type == 'Clinical')
    non_clinical_kpis = sum(1 for k in kpis if k.kpi_type == 'Non-Clinical')

    achieved = below = above = pending = 0
    exceptions = []

    for k in kpis:
        res = results_this_month.get(k.id)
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
            sum(1 for k in kpis if results_this_month.get(k.id)
                and results_this_month.get(k.id).status == 'Under Review')
        ],
        'colors': ['#27ae60', '#e74c3c', '#f39c12', '#7f8c8d', '#3498db'],
    }

    clinical_achieved = sum(
        1 for k in kpis
        if k.kpi_type == 'Clinical' and results_this_month.get(k.id)
        and results_this_month.get(k.id).status == 'Achieved'
    )
    non_clinical_achieved = sum(
        1 for k in kpis
        if k.kpi_type == 'Non-Clinical' and results_this_month.get(k.id)
        and results_this_month.get(k.id).status == 'Achieved'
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
        if results_this_month.get(k.id) and results_this_month.get(k.id).status == 'Achieved':
            categories[cat]['achieved'] += 1

    try:
        sel_label = datetime.strptime(sel_month, "%Y-%m").strftime("%B %Y")
    except ValueError:
        sel_label = sel_month

    # ===== HEATMAP ROWS (uniform % display, threshold-aware red/green) =====
    grouped = {}
    for k in sorted(kpis, key=lambda x: (x.category or "", x.kpi_id or "")):
        cat = k.category or "Uncategorised"
        grouped.setdefault(cat, [])

        month_cells = []
        for mnum in range(1, 13):
            r = year_map.get((k.id, mnum))
            if not r or not (r.result_value or "").strip():
                month_cells.append({
                    "display": "—", "is_below": False, "is_good": False
                })
                continue

            raw_val = str(r.result_value).strip()
            is_below = _is_below_threshold(r.status or "", raw_val, k.threshold or "")
            is_good = (r.status == 'Achieved') or (
                not is_below and r.status not in ('Data Pending', 'Not Applicable')
            )

            # Normalize to clean percentage display
            cleaned = raw_val.replace('%', '').replace(',', '').strip()
            try:
                num = float(cleaned)
                # integer if whole number, else 1 decimal
                if num.is_integer():
                    disp = f"{int(num)}%"
                else:
                    disp = f"{num:.1f}%"
            except (TypeError, ValueError):
                # Not numeric (e.g. "N/A", "OK") → show raw
                disp = raw_val

            month_cells.append({
                "display": disp,
                "is_below": is_below,
                "is_good": is_good,
            })

        grouped[cat].append({
            "kpi_id": k.kpi_id,
            "description": k.description,
            "threshold": k.threshold,
            "months": month_cells,
        })

    heatmap_rows = sorted(grouped.items(), key=lambda kv: kv[0].lower())

    return render_template(
        "leadership.html",
        total=total_kpis, clinical=clinical_kpis, non_clinical=non_clinical_kpis,
        achieved=achieved, below=below, above=above, pending=pending,
        completeness=completeness, exceptions=exceptions,
        status_data=status_data, compare_data=compare_data,
        categories=categories, kpis=kpis, results=results_this_month,
        sel_month=sel_month, sel_label=sel_label, available_months=available_months,
        heatmap_rows=heatmap_rows,
    )


# =====================================================
#  EXPORTS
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

    headers = ["KPI ID", "Type", "Category", "Department", "Description", "Threshold", "Data Source"]
    ws.append(headers)
    for col in range(1, 8):
        c = ws.cell(row=1, column=col)
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="1F497D")

    for k in KpiRegister.query.order_by(KpiRegister.kpi_id).all():
        ws.append([k.kpi_id, k.kpi_type, k.category, k.department, k.description, k.threshold,
                   getattr(k, 'data_source', 'Manual') or 'Manual'])

    for col in ws.columns:
        ws.column_dimensions[col[0].column_letter].width = max(len(str(c.value or '')) for c in col) + 3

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
    results = {int(r.kpi_id): r for r in KpiMonthlyResult.query.filter_by(month=sel_month).all()}

    wb = Workbook()
    ws = wb.active
    ws.title = f"KPI Results {sel_month}"

    headers = ["KPI ID", "Department", "Description", "Threshold",
               "Result Achieved", "Status", "Data Source", "Remarks"]
    ws.append(headers)
    for col in range(1, 9):
        c = ws.cell(row=1, column=col)
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="1F497D")

    for k in kpis:
        r = results.get(k.id)
        ws.append([
            k.kpi_id, k.department, k.description, k.threshold,
            r.result_value if r else "",
            r.status if r else "Data Pending",
            (getattr(k, 'data_source', 'Manual') or 'Manual'),
            r.remarks if r else ""
        ])

    for col in ws.columns:
        ws.column_dimensions[col[0].column_letter].width = max(len(str(c.value or '')) for c in col) + 3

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

    headers = ["Date", "Time", "Department", "Focal Person",
               "Score", "Grade", "Band", "Submitted By"]
    ws.append(headers)
    for col in range(1, 9):
        c = ws.cell(row=1, column=col)
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="1F497D")

    for l in rows:
        ws.append([l.date.strftime("%Y-%m-%d"), l.time, l.department, l.officer,
                   l.score, l.grade_label, l.band, l.submitted_by])

    for col in ws.columns:
        ws.column_dimensions[col[0].column_letter].width = max(len(str(c.value or '')) for c in col) + 3

    buf = BytesIO()
    wb.save(buf)
    buf.seek(0)
    return send_file(buf, as_attachment=True, download_name=f"QA_Submission_Logs_{start}_to_{end}.xlsx",
                     mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


# =====================================================
#  LEADERSHIP DASHBOARD EXPORT (month / quarter / year)
# =====================================================
def _month_range_from_label(period: str, year: int):
    p = period.lower()
    if p.startswith("month:"):
        y, m = p.split(":")[1].split("-")
        return int(y), [int(m)]
    if p == "q1":
        return year, [1, 2, 3]
    if p == "q2":
        return year, [4, 5, 6]
    if p == "q3":
        return year, [7, 8, 9]
    if p == "q4":
        return year, [10, 11, 12]
    if p == "h1":
        return year, [1, 2, 3, 4, 5, 6]
    if p == "h2":
        return year, [7, 8, 9, 10, 11, 12]
    if p == "year":
        return year, list(range(1, 13))
    today = date.today()
    return today.year, [today.month]


@main_bp.route("/leadership-dashboard/export")
@login_required
def export_leadership_excel():
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment
    from openpyxl.utils import get_column_letter
    from io import BytesIO
    from flask import current_app

    try:
        period = (request.args.get("period") or "month").strip().lower()
        year_arg = request.args.get("year", type=int)

        if period.startswith("month:"):
            part = period.split(":", 1)[1]
            if "-" not in part:
                raise ValueError("Invalid month format")
            y_str, m_str = part.split("-", 1)
            sel_year = int(y_str)
            month_num = int(m_str)
            months = [month_num]
            report_title = f"Monthly Report ({sel_year}-{month_num:02d})"
        else:
            sel_year = year_arg or date.today().year
            sel_year, months = _month_range_from_label(period, sel_year)
            period_label_map = {
                "q1": f"Q1 ({sel_year}: Jan–Mar)",
                "q2": f"Q2 ({sel_year}: Apr–Jun)",
                "q3": f"Q3 ({sel_year}: Jul–Sep)",
                "q4": f"Q4 ({sel_year}: Oct–Dec)",
                "h1": f"Half-Year 1 ({sel_year}: Jan–Jun)",
                "h2": f"Half-Year 2 ({sel_year}: Jul–Dec)",
                "year": f"Yearly Report ({sel_year}: Jan–Dec)",
            }
            report_title = period_label_map.get(period, f"Report ({sel_year})")

        kpis = KpiRegister.query.order_by(KpiRegister.kpi_id).all()

        all_year_results = KpiMonthlyResult.query.filter(
            KpiMonthlyResult.month.like(f"{sel_year}-%")
        ).all()

        res_map = {}
        for r in all_year_results:
            try:
                mnum = int(r.month.split("-")[1])
                res_map[(int(r.kpi_id), mnum)] = r
            except Exception:
                continue

        wb = Workbook()
        ws = wb.active
        ws.title = "Leadership Report"

        ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=3 + len(months))
        title_cell = ws.cell(row=1, column=1, value=f"QA – KPI Dashboard | {report_title}")
        title_cell.font = Font(size=16, bold=True, color="FFFFFF")
        title_cell.fill = PatternFill("solid", fgColor="1F497D")

        header_row = 2
        month_names_short = ["Jan","Feb","Mar","Apr","May","Jun",
                             "Jul","Aug","Sep","Oct","Nov","Dec"]
        headers = ["KPI ID", "Description", "Threshold"] + [
            month_names_short[m - 1] for m in months
        ]
        for col_idx, h in enumerate(headers, start=1):
            c = ws.cell(row=header_row, column=col_idx, value=h)
            c.font = Font(bold=True, color="FFFFFF")
            c.fill = PatternFill("solid", fgColor="1F497D")
            c.alignment = Alignment(horizontal="center", vertical="center")

        row_idx = header_row + 1
        for k in kpis:
            ws.cell(row=row_idx, column=1, value=k.kpi_id or "").font = Font(bold=True)
            ws.cell(row=row_idx, column=2, value=k.description or "")
            ws.cell(row=row_idx, column=3, value=k.threshold or "")

            for j, mnum in enumerate(months, start=4):
                r = res_map.get((k.id, mnum))
                if not r or not (r.result_value or "").strip():
                    cell = ws.cell(row=row_idx, column=j, value="—")
                    cell.alignment = Alignment(horizontal="center")
                    continue

                val_disp = r.result_value
                try:
                    f = float(str(val_disp).replace('%', '').replace(',', '').strip())
                    if f.is_integer():
                        val_disp = f"{int(f)}%"
                    else:
                        val_disp = f"{f:.1f}%"
                except Exception:
                    pass

                cell = ws.cell(row=row_idx, column=j, value=val_disp)
                cell.alignment = Alignment(horizontal="center")

                try:
                    is_below = _is_below_threshold(r.status or "", r.result_value or "", k.threshold or "")
                except Exception:
                    is_below = False

                if is_below:
                    cell.fill = PatternFill("solid", fgColor="FFB3B3")
                    cell.font = Font(bold=True, color="B71C1C")
                elif r.status == "Achieved":
                    cell.fill = PatternFill("solid", fgColor="E6F7EA")
                    cell.font = Font(color="166534")
                elif r.status in ("Data Pending", "Not Applicable", "Under Review"):
                    cell.fill = PatternFill("solid", fgColor="F1F5F9")

            row_idx += 1

        for col_idx in range(1, ws.max_column + 1):
            max_len = 0
            for row_idx2 in range(1, ws.max_row + 1):
                cell = ws.cell(row=row_idx2, column=col_idx)
                val = cell.value
                try:
                    if val is not None:
                        max_len = max(max_len, len(str(val)))
                except Exception:
                    pass
            col_letter = get_column_letter(col_idx)
            ws.column_dimensions[col_letter].width = max(12, max_len + 2)

        buf = BytesIO()
        wb.save(buf)
        buf.seek(0)

        safe_title = report_title.replace(" ", "_").replace("/", "-").replace(":", "-")
        return send_file(
            buf,
            as_attachment=True,
            download_name=f"QA_KPI_{safe_title}.xlsx",
            mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )

    except Exception as e:
        current_app.logger.error(f"Leadership export failed: {e}")
        print(f"Leadership export failed: {e}")
        flash(f"Could not generate Excel report: {e}", "error")
        return redirect(url_for("main.leadership_dashboard"))


# =====================================================
#  DATA VALIDATION PLANNER
# =====================================================
@main_bp.route("/data-validation-planner")
@login_required
def data_validation_planner():
    _ensure_default_validation_staff()
    today = date.today()

    raw_month = (request.args.get("month") or "").strip()
    raw_year  = (request.args.get("year") or "").strip()

    sel_year = None
    sel_month_num = None

    if raw_month and "-" in raw_month:
        try:
            y_str, m_str = raw_month.split("-", 1)
            sel_year = int(y_str)
            sel_month_num = int(m_str)
        except Exception:
            sel_year = sel_month_num = None
    elif raw_month and raw_month.isdigit():
        try:
            sel_month_num = int(raw_month)
            sel_year = int(raw_year) if raw_year.isdigit() else today.year
        except Exception:
            sel_year = sel_month_num = None

    if not sel_year or not sel_month_num or not (1 <= sel_month_num <= 12):
        sel_year = today.year
        sel_month_num = today.month

    sel_month = f"{sel_year:04d}-{sel_month_num:02d}"

    staff_rows = ValidationStaff.query.order_by(ValidationStaff.id.asc()).all()
    staff_ids = {s.id for s in staff_rows}

    first_day = date(sel_year, sel_month_num, 1)
    last_day_num = _cal.monthrange(sel_year, sel_month_num)[1]
    last_day = date(sel_year, sel_month_num, last_day_num)

    assigns = ValidationAssignment.query.filter(
        ValidationAssignment.assign_date >= first_day,
        ValidationAssignment.assign_date <= last_day
    ).all()

    by_day = {}
    day_assignments_json = {}
    day_staff_area_json = {}

    for a in assigns:
        if a.staff_id not in staff_ids:
            continue
        iso = a.assign_date.isoformat()
        by_day.setdefault(iso, []).append((a.staff, a.area or ""))
        day_assignments_json.setdefault(iso, []).append(a.staff_id)
        day_staff_area_json.setdefault(iso, {})[str(a.staff_id)] = a.area or ""

    days_per_staff = {}
    for a in assigns:
        days_per_staff[a.staff_id] = days_per_staff.get(a.staff_id, 0) + 1

    staff_payload = [{
        "id": s.id, "name": s.name, "color": s.color,
        "color_name": s.color_name or COLOR_NAMES.get(s.color, "Custom"),
        "days_assigned": days_per_staff.get(s.id, 0),
    } for s in staff_rows]

    cal = _cal.Calendar(firstweekday=0)
    month_days = cal.monthdayscalendar(sel_year, sel_month_num)
    calendar_cells = []
    for week in month_days:
        for day_num in week:
            if day_num == 0:
                calendar_cells.append({"day": None})
                continue
            d_obj = date(sel_year, sel_month_num, day_num)
            iso = d_obj.isoformat()
            calendar_cells.append({
                "day": day_num, "iso": iso,
                "is_weekend": d_obj.weekday() >= 5,
                "is_today": d_obj == today,
                "is_active": today <= d_obj <= last_day,
                "assignments": by_day.get(iso, []),
            })

    workdays_total = sum(1 for d in range(1, last_day_num + 1)
                         if date(sel_year, sel_month_num, d).weekday() < 5)
    past_workdays = [
        date(sel_year, sel_month_num, d)
        for d in range(1, last_day_num + 1)
        if date(sel_year, sel_month_num, d).weekday() < 5
        and date(sel_year, sel_month_num, d) <= today
    ]

    conducted = sum(1 for d in past_workdays if d.isoformat() in by_day)
    missed = len(past_workdays) - conducted
    compliance_pct = round((conducted / len(past_workdays) * 100), 1) if past_workdays else 0

    staff_summary = []
    for s in staff_rows:
        s_past = sum(1 for a in assigns
                     if a.staff_id == s.id and a.assign_date.weekday() < 5 and a.assign_date <= today)
        s_total = days_per_staff.get(s.id, 0)
        pct = round((s_past / s_total * 100), 1) if s_total else 0
        staff_summary.append({
            "name": s.name, "color": s.color,
            "assigned": s_total, "conducted": s_past,
            "missed": s_total - s_past, "pct": min(pct, 100),
        })

    years_list = sorted(set(range(today.year - 1, today.year + 4)))

    return render_template(
        "data_validation_planner.html",
        staff=staff_payload,
        calendar_cells=calendar_cells,
        sel_month=sel_month,
        sel_month_num=sel_month_num,
        sel_month_name=MONTH_NAMES[sel_month_num - 1],
        sel_year=sel_year,
        years_list=years_list,
        months_list=[(i + 1, m) for i, m in enumerate(MONTH_NAMES)],
        day_assignments_json=day_assignments_json,
        day_staff_area_json=day_staff_area_json,
        areas=AREAS,
        audit_summary={
            "conducted": conducted, "missed": missed,
            "compliance_pct": compliance_pct, "total_workdays": workdays_total,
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

    try:
        ValidationAssignment.query.filter_by(assign_date=d_obj).delete()
        for sid_str in selected_ids:
            try:
                sid = int(sid_str)
            except ValueError:
                continue
            area = request.form.get(f"area_{sid}", "").strip()
            db.session.add(ValidationAssignment(
                assign_date=d_obj, staff_id=sid, area=area or None
            ))
        db.session.commit()
        flash(f"Assignments updated for {iso_date}.", "success")
    except Exception as e:
        db.session.rollback()
        flash(f"Could not save assignments: {e}", "error")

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
        try:
            db.session.add(ValidationStaff(
                name=name, color=color,
                color_name=COLOR_NAMES.get(color.lower(), "Custom")
            ))
            db.session.commit()
            flash(f"Staff '{name}' added.", "success")
        except Exception as e:
            db.session.rollback()
            flash(f"Could not add staff: {e}", "error")
    return redirect(url_for("main.data_validation_planner", month=month_str))


@main_bp.route("/data-validation-planner/staff/delete/<int:staff_id>", methods=["POST"])
@full_access_required
def delete_validation_staff(staff_id):
    s = ValidationStaff.query.get(staff_id)
    if s:
        try:
            ValidationAssignment.query.filter_by(staff_id=staff_id).delete()
            db.session.delete(s)
            db.session.commit()
            flash(f"Staff '{s.name}' removed.", "success")
        except Exception as e:
            db.session.rollback()
            flash(f"Could not remove staff: {e}", "error")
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
        by_day.setdefault(a.assign_date, []).append((a.staff.name, a.area or "—"))

    from openpyxl import Workbook
    from io import BytesIO
    wb = Workbook()
    ws = wb.active
    ws.title = f"Schedule {sel_month}"
    ws.append([f"Data Validation Schedule – {MONTH_NAMES[sel_month_num-1]} {sel_year}"])
    ws.append(["Date", "Day", "Staff Assigned", "Department / Area"])

    for d in range(1, last_day_num + 1):
        d_obj = date(sel_year, sel_month_num, d)
        pairs = by_day.get(d_obj, [])
        if pairs:
            for staff_name, area in pairs:
                ws.append([d_obj.isoformat(), d_obj.strftime("%A"), staff_name, area])
        else:
            ws.append([d_obj.isoformat(), d_obj.strftime("%A"), "—", "—"])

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
        if date(sel_year, sel_month_num, d).weekday() < 5
        and date(sel_year, sel_month_num, d) <= today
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
        s_past = sum(1 for a in assigns
                     if a.staff_id == s.id and a.assign_date.weekday() < 5 and a.assign_date <= today)
        ws.append([
            s.name, s_total, s_past, s_total - s_past,
            f"{round(s_past/s_total*100,1) if s_total else 0}%"
        ])
    buf = BytesIO()
    wb.save(buf)
    buf.seek(0)
    return send_file(
        buf, as_attachment=True,
        download_name=f"QA_Validation_Audit_Summary_{sel_month}.xlsx",
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )


# =====================================================
#  APP FACTORY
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
            _ensure_default_validation_staff()
        except Exception as e:
            print(f"DB init error: {e}")
            db.session.rollback()

    @app.context_processor
    def inject_globals():
        return {
            "GRADES": GRADES,
            "PENDING_COLOR": PENDING_COLOR,
            "MONTHS": MONTHS_SHORT,
            "today_iso": date.today().isoformat(),
            "status_class": status_class,
        }
    return app


def _seed_admin():
    if User.query.count() > 0:
        return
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


# 🔧 VERCEL ENTRYPOINT
app = create_app()

if __name__ == "__main__":
    print("Starting QA KPI Dashboard...")
    print("App built successfully!")
    print("Starting server on http://127.0.0.1:5000")
    app.run(debug=False, host="0.0.0.0", port=5000, use_reloader=False, threaded=True)