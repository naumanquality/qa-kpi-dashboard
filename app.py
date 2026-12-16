{% extends "base.html" %}
{% block content %}
<style>
  .dv-header { display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 12px; margin-bottom: 16px; }
  .dv-header h2 { margin: 0; color: #1F497D; }
  .dv-sub { color: #64748b; font-size: 13px; margin-top: 4px; }

  .staff-badges { display: grid; grid-template-columns: repeat(auto-fit, minmax(210px, 1fr)); gap: 12px; margin-bottom: 18px; }
  .staff-card { background: #fff; border: 1px solid #e2e8f0; border-radius: 10px; padding: 12px 14px; box-shadow: 0 2px 6px rgba(0,0,0,0.03); display: flex; flex-direction: column; gap: 8px; }
  .staff-card-top { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
  .staff-name { font-weight: 700; font-size: 13.5px; color: #1e293b; display: flex; align-items: center; gap: 8px; }
  .staff-dot { width: 12px; height: 12px; border-radius: 50%; flex-shrink: 0; }
  .staff-meta { display: flex; justify-content: space-between; align-items: center; font-size: 12px; color: #64748b; }
  .accent-pill { padding: 2px 8px; border-radius: 12px; font-size: 11px; font-weight: 600; }
  .staff-del-btn { background: transparent; border: none; color: #cbd5e1; cursor: pointer; font-size: 15px; padding: 2px 4px; line-height: 1; }
  .staff-del-btn:hover { color: #e74c3c; }

  .dv-controls { display: flex; flex-wrap: wrap; gap: 12px; align-items: flex-end; background: #f8fafc; padding: 12px 14px; border-radius: 10px; border: 1px solid #e2e8f0; margin-bottom: 16px; }
  .dv-controls label { font-size: 12px; font-weight: 600; color: #475569; display: block; margin-bottom: 4px; }
  .dv-controls select { padding: 7px 10px; border: 1px solid #cbd5e1; border-radius: 6px; background: #fff; font-size: 13px; min-width: 130px; }
  .btn-green { background: #27ae60; color: #fff; border: none; padding: 8px 14px; border-radius: 7px; font-weight: 600; cursor: pointer; font-size: 13px; }
  .btn-blue { background: #2980b9; color: #fff; border: none; padding: 8px 14px; border-radius: 7px; font-weight: 600; cursor: pointer; font-size: 13px; }
  .btn-outline { background: #fff; color: #1F497D; border: 1px solid #cbd5e1; padding: 8px 14px; border-radius: 7px; font-weight: 600; cursor: pointer; font-size: 13px; }

  .cal-wrap { background: #fff; border: 1px solid #e2e8f0; border-radius: 12px; overflow: hidden; }
  .cal-header-row { display: grid; grid-template-columns: repeat(7, 1fr); background: #1F497D; color: #fff; text-align: center; font-weight: 700; font-size: 13px; padding: 10px 0; }
  .cal-grid { display: grid; grid-template-columns: repeat(7, 1fr); border-left: 1px solid #e2e8f0; border-top: 1px solid #e2e8f0; }
  .cal-cell { min-height: 112px; padding: 8px; border-right: 1px solid #e2e8f0; border-bottom: 1px solid #e2e8f0; background: #fff; cursor: pointer; transition: background .12s; position: relative; display: flex; flex-direction: column; gap: 5px; }
  .cal-cell:hover { background: #f1f5f9; }
  .cal-cell.weekend { background: #f1f5f9; }
  .cal-cell.empty { background: #fafbfc; cursor: default; }
  .cal-cell.today { box-shadow: inset 0 0 0 2px #2980b9; }
  .cal-cell.active-day { background: #eef6fb; box-shadow: inset 0 0 0 2px #2980b9; }
  .day-num { font-weight: 700; font-size: 13px; color: #1e293b; display: flex; justify-content: space-between; align-items: center; }
  .active-tag { font-size: 9px; text-transform: uppercase; color: #2980b9; font-weight: 700; }

  .assign-pill { font-size: 11px; padding: 3px 7px; border-radius: 5px; font-weight: 600; display: flex; align-items: center; gap: 5px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .assign-pill .mini-dot { width: 7px; height: 7px; border-radius: 50%; flex-shrink: 0; }
  .assign-pill .area-tag { font-size: 9px; opacity: .85; font-weight: 500; margin-left: 3px; }

  .assign-popover { display: none; position: fixed; z-index: 2000; inset: 0; background: rgba(15,23,42,0.35); align-items: center; justify-content: center; padding: 16px; }
  .assign-popover.show { display: flex; }
  .assign-box { background: #fff; border-radius: 10px; padding: 18px; width: 100%; max-width: 420px; box-shadow: 0 10px 30px rgba(0,0,0,0.2); }
  .assign-box h4 { margin: 0 0 10px 0; color: #1F497D; font-size: 15px; }
  .assign-list { display: flex; flex-direction: column; gap: 8px; margin-bottom: 14px; max-height: 280px; overflow-y: auto; padding-right: 4px; }

  /* Each staff row in popup: checkbox + name + area dropdown */
  .assign-item { display: flex; align-items: flex-start; gap: 9px; padding: 8px 9px; border-radius: 7px; border: 1px solid #e2e8f0; }
  .assign-item:hover { background: #f8fafc; }
  .assign-item input[type="checkbox"] { width: 16px; height: 16px; cursor: pointer; margin-top: 3px; flex-shrink: 0; }
  .assign-staff-col { flex: 1; }
  .assign-staff-row { display: flex; align-items: center; gap: 7px; font-weight: 700; font-size: 13px; color: #1e293b; }
  .assign-area-sel { width: 100%; padding: 6px 8px; border: 1px solid #cbd5e1; border-radius: 6px; font-size: 12.5px; margin-top: 6px; background: #fff; }
  .assign-area-sel:disabled { background: #f1f5f9; opacity: 0.6; }

  .assign-actions { display: flex; justify-content: flex-end; gap: 8px; }
  .summary-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap: 12px; margin-bottom: 16px; }
  .sum-card { background: #fff; border: 1px solid #e2e8f0; border-radius: 10px; padding: 12px 14px; border-left: 4px solid #1F497D; }
  .sum-card .val { font-size: 24px; font-weight: 800; color: #1F497D; }
  .sum-card .lbl { font-size: 11px; text-transform: uppercase; color: #64748b; font-weight: 700; margin-top: 2px; }
  .sum-card.green { border-left-color: #27ae60; }
  .sum-card.red { border-left-color: #e74c3c; }
  .sum-card.amber { border-left-color: #f39c12; }
  .stats-table { width: 100%; border-collapse: collapse; font-size: 13px; }
  .stats-table th { background: #1F497D; color: #fff; padding: 8px 10px; text-align: left; font-size: 12px; }
  .stats-table td { padding: 8px 10px; border-bottom: 1px solid #e2e8f0; }
  .progress-bar-bg { background: #e2e8f0; height: 8px; border-radius: 4px; overflow: hidden; width: 100%; }
  .progress-bar-fill { height: 100%; border-radius: 4px; }
</style>

<section class="panel">
  <div class="dv-header">
    <div>
      <h2>🗓️ Data Validation Planner</h2>
      <div class="dv-sub">Schedule and assign staff <em>and their department/area</em> for monthly Data Validation duties.</div>
    </div>
    <div style="display:flex; gap:8px; flex-wrap:wrap;">
      <button type="button" class="btn-blue" onclick="openStaffModal()">➕ Add Staff</button>
      <a href="{{ url_for('main.export_validation_schedule', month=sel_month) }}" class="btn-green" style="text-decoration:none;">⬇ Download Schedule (Excel)</a>
      <a href="{{ url_for('main.export_validation_summary', month=sel_month) }}" class="btn-outline" style="text-decoration:none;">⬇ Audit % Summary</a>
    </div>
  </div>

  <div class="staff-badges">
    {% for s in staff %}
    <div class="staff-card">
      <div class="staff-card-top">
        <div class="staff-name">
          <span class="staff-dot" style="background:{{ s.color }};"></span>
          <span>{{ s.name }}</span>
        </div>
        {% if current_user.has_full_access %}
        <form method="post" action="{{ url_for('main.delete_validation_staff', staff_id=s.id) }}"
              onsubmit="return confirm('Remove {{ s.name }}?')">
          <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
          <button type="submit" class="staff-del-btn">✕</button>
        </form>
        {% endif %}
      </div>
      <div class="staff-meta">
        <span><b>{{ s.days_assigned }}</b> Days Assigned</span>
        <span class="accent-pill" style="background:{{ s.color }}22; color:{{ s.color }}; border:1px solid {{ s.color }}55;">{{ s.color_name }}</span>
      </div>
    </div>
    {% endfor %}
  </div>

  <form method="get" class="dv-controls" id="monthForm">
    <div>
      <label>Month</label>
      <select name="month" onchange="this.form.submit()">
        {% for mnum, mname in months_list %}
          <option value="{{ mnum }}" {% if mnum == sel_month_num %}selected{% endif %}>{{ mname }}</option>
        {% endfor %}
      </select>
    </div>
    <div>
      <label>Year</label>
      <select name="year" onchange="this.form.submit()">
        {% for y in years_list %}
          <option value="{{ y }}" {% if y == sel_year %}selected{% endif %}>{{ y }}</option>
        {% endfor %}
      </select>
    </div>
    <div style="font-size:12px; color:#64748b; margin-left:auto;">
      💡 Click any day to assign staff &amp; their area. Weekends are shaded gray.
    </div>
  </form>

  <div class="cal-wrap">
    <div class="cal-header-row">
      <div>Mon</div><div>Tue</div><div>Wed</div><div>Thu</div><div>Fri</div><div>Sat</div><div>Sun</div>
    </div>
    <div class="cal-grid">
      {% for cell in calendar_cells %}
        {% if cell.day is none %}
          <div class="cal-cell empty"></div>
        {% else %}
          <div class="cal-cell {% if cell.is_weekend %}weekend{% endif %} {% if cell.is_today %}today{% endif %} {% if cell.is_active %}active-day{% endif %}"
               onclick="openDayModal('{{ cell.iso }}', '{{ cell.day }} {{ sel_month_name }} {{ sel_year }}')">
            <div class="day-num">
              <span>{{ cell.day }}</span>
              {% if cell.is_active %}<span class="active-tag">Active</span>{% endif %}
            </div>
            {% for a, area in cell.assignments %}
              <div class="assign-pill" style="background:{{ a.color }}22; color:#1e293b; border:1px solid {{ a.color }}55;"
                   title="{{ a.name }}{% if area %} — {{ area }}{% endif %}">
                <span class="mini-dot" style="background:{{ a.color }};"></span>
                <span>{{ a.name }}{% if area %} <span class="area-tag">· {{ area }}</span>{% endif %}</span>
              </div>
            {% endfor %}
          </div>
        {% endif %}
      {% endfor %}
    </div>
  </div>
</section>

<section class="panel" style="margin-top:18px;">
  <h2>📊 Monthly Validation Audit Performance — {{ sel_month_name }} {{ sel_year }}</h2>
  <div class="summary-grid">
    <div class="sum-card green"><div class="val">{{ audit_summary.conducted }}</div><div class="lbl">Conducted Audits</div></div>
    <div class="sum-card red"><div class="val">{{ audit_summary.missed }}</div><div class="lbl">Missed Audits</div></div>
    <div class="sum-card amber"><div class="val">{{ audit_summary.compliance_pct }}%</div><div class="lbl">Compliance Rate</div></div>
    <div class="sum-card"><div class="val">{{ audit_summary.total_workdays }}</div><div class="lbl">Working Days</div></div>
  </div>
  <div class="scroll">
    <table class="stats-table">
      <tr><th>Staff Member</th><th>Days Assigned</th><th>Conducted</th><th>Missed</th><th>Completion %</th></tr>
      {% for st in staff_summary %}
      <tr>
        <td><span class="staff-dot" style="background:{{ st.color }}; display:inline-block; margin-right:6px;"></span><b>{{ st.name }}</b></td>
        <td>{{ st.assigned }}</td>
        <td style="color:#27ae60; font-weight:700;">{{ st.conducted }}</td>
        <td style="color:#e74c3c; font-weight:700;">{{ st.missed }}</td>
        <td style="min-width:140px;">
          <div style="display:flex; align-items:center; gap:8px;">
            <div class="progress-bar-bg"><div class="progress-bar-fill" style="width:{{ st.pct }}%; background:{{ st.color }};"></div></div>
            <span style="font-size:12px; font-weight:700;">{{ st.pct }}%</span>
          </div>
        </td>
      </tr>
      {% endfor %}
    </table>
  </div>
</section>

<!-- Day Assignment Popup (per-staff area dropdown) -->
<div id="dayModal" class="assign-popover">
  <div class="assign-box">
    <h4 id="dayModalTitle">Assign Staff &amp; Department</h4>
    <form method="post" action="{{ url_for('main.assign_validation_day') }}">
      <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
      <input type="hidden" name="assign_date" id="assign_date_input">
      <input type="hidden" name="month" value="{{ sel_month }}">

      <div class="assign-list">
        {% for s in staff %}
        <div class="assign-item">
          <input type="checkbox" name="staff_ids" value="{{ s.id }}" id="chk-staff-{{ s.id }}"
                 onchange="toggleArea('{{ s.id }}')">
          <div class="assign-staff-col">
            <label for="chk-staff-{{ s.id }}" class="assign-staff-row" style="cursor:pointer;">
              <span class="staff-dot" style="background:{{ s.color }};"></span>
              <span>{{ s.name }}</span>
            </label>
            <select name="area_{{ s.id }}" id="area-{{ s.id }}" class="assign-area-sel" disabled>
              <option value="">— Select Department / Area —</option>
              {% for a in areas %}
                <option value="{{ a }}">{{ a }}</option>
              {% endfor %}
            </select>
          </div>
        </div>
        {% endfor %}
      </div>

      <div class="assign-actions">
        <button type="button" class="btn-outline" onclick="closeDayModal()">Cancel</button>
        <button type="submit" class="btn-blue">Save Assignments</button>
      </div>
    </form>
  </div>
</div>

<!-- Add Staff Modal -->
<div id="staffModal" class="assign-popover">
  <div class="assign-box">
    <h4>➕ Add Validation Staff Member</h4>
    <form method="post" action="{{ url_for('main.add_validation_staff') }}">
      <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
      <input type="hidden" name="month" value="{{ sel_month }}">
      <div style="margin-bottom:10px;">
        <label style="font-size:12px; font-weight:600; color:#475569;">Full Name</label>
        <input name="name" required placeholder="e.g. Dr. Ali Raza"
               style="width:100%; padding:8px; border:1px solid #cbd5e1; border-radius:6px; margin-top:4px;">
      </div>
      <div style="margin-bottom:14px;">
        <label style="font-size:12px; font-weight:600; color:#475569;">Badge Color</label>
        <select name="color" style="width:100%; padding:8px; border:1px solid #cbd5e1; border-radius:6px; margin-top:4px;">
          <option value="#27ae60">Green</option>
          <option value="#3498db">Blue</option>
          <option value="#84cc16">Lime Green</option>
          <option value="#ec4899">Pink</option>
          <option value="#f39c12">Amber</option>
          <option value="#8e44ad">Purple</option>
          <option value="#e74c3c">Red</option>
        </select>
      </div>
      <div class="assign-actions">
        <button type="button" class="btn-outline" onclick="closeStaffModal()">Cancel</button>
        <button type="submit" class="btn-green">Add Staff</button>
      </div>
    </form>
  </div>
</div>

<script>
  const dayStaffArea = {{ day_staff_area_json | tojson | safe }};

  function toggleArea(sid) {
    const chk = document.getElementById('chk-staff-' + sid);
    const sel = document.getElementById('area-' + sid);
    sel.disabled = !chk.checked;
    if (!chk.checked) sel.value = '';
  }

  function openDayModal(isoDate, label) {
    document.getElementById('assign_date_input').value = isoDate;
    document.getElementById('dayModalTitle').innerText = 'Assign Staff & Department – ' + label;

    // Reset all checkboxes and dropdowns
    document.querySelectorAll('#dayModal input[name="staff_ids"]').forEach(chk => chk.checked = false);
    document.querySelectorAll('#dayModal .assign-area-sel').forEach(sel => {
      sel.value = '';
      sel.disabled = true;
    });

    // Populate from saved data
    const saved = dayStaffArea[isoDate] || {};
    Object.keys(saved).forEach(sid => {
      const chk = document.getElementById('chk-staff-' + sid);
      if (chk) {
        chk.checked = true;
        const sel = document.getElementById('area-' + sid);
        if (sel) {
          sel.disabled = false;
          sel.value = saved[sid] || '';
        }
      }
    });

    document.getElementById('dayModal').classList.add('show');
  }

  function closeDayModal() { document.getElementById('dayModal').classList.remove('show'); }
  function openStaffModal() { document.getElementById('staffModal').classList.add('show'); }
  function closeStaffModal() { document.getElementById('staffModal').classList.remove('show'); }

  window.addEventListener('click', function (e) {
    if (e.target.id === 'dayModal') closeDayModal();
    if (e.target.id === 'staffModal') closeStaffModal();
  });
</script>
{% endblock %}