# =====================================================
#  DATA VALIDATION PLANNER (PER-STAFF AREA)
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
    first_day = date(sel_year, sel_month_num, 1)
    last_day_num = _cal.monthrange(sel_year, sel_month_num)[1]
    last_day = date(sel_year, sel_month_num, last_day_num)

    assigns = ValidationAssignment.query.filter(
        ValidationAssignment.assign_date >= first_day,
        ValidationAssignment.assign_date <= last_day
    ).all()

    # -----------------------------------------------------------
    # Build per-day and per-staff assignment maps
    # -----------------------------------------------------------
    by_day = {}                   # iso -> [ (staff, area), ... ]
    day_assignments_json = {}     # iso -> [staff_id, ...]
    day_staff_area_json = {}      # iso -> { str(staff_id): area }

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

    staff_payload = []
    for s in staff_rows:
        staff_payload.append({
            "id": s.id, "name": s.name, "color": s.color,
            "color_name": s.color_name or COLOR_NAMES.get(s.color, "Custom"),
            "days_assigned": days_per_staff.get(s.id, 0),
        })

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
                "assignments": by_day.get(iso, []),  # list of (staff, area)
            })

    workdays_total = sum(
        1 for d in range(1, last_day_num + 1)
        if date(sel_year, sel_month_num, d).weekday() < 5
    )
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

    return render_template(
        "data_validation_planner.html",
        staff=staff_payload,
        calendar_cells=calendar_cells,
        sel_month=sel_month,
        sel_month_num=sel_month_num,
        sel_month_name=MONTH_NAMES[sel_month_num - 1],
        sel_year=sel_year,
        years_list=sorted(set(range(today.year - 1, today.year + 3))),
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
        # Delete previous assignments for this day
        ValidationAssignment.query.filter_by(assign_date=d_obj).delete()
        # Re-insert each staff with their own area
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

    # Group by date, then by staff (preserving each area)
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
        s_past = sum(1 for a in assigns if a.staff_id == s.id and a.assign_date.weekday() < 5 and a.assign_date <= today)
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