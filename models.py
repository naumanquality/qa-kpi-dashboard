from datetime import datetime
from flask_sqlalchemy import SQLAlchemy
from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash

db = SQLAlchemy()

# ---------- Role constants ----------
ROLE_DIRECTOR_QA  = "Director QA"
ROLE_AD_QA        = "Assistant Director QA"
ROLE_AD_QC        = "Assistant Director Quality Control"
ROLE_DATA_ANALYST = "Data Analyst"
ROLE_FOCAL_PERSON = "Focal Person"

ALL_ROLES = [
    ROLE_DIRECTOR_QA,
    ROLE_AD_QA,
    ROLE_AD_QC,
    ROLE_DATA_ANALYST,
    ROLE_FOCAL_PERSON,
]

FULL_ACCESS_ROLES = {
    ROLE_DIRECTOR_QA,
    ROLE_AD_QA,
    ROLE_AD_QC,
    ROLE_DATA_ANALYST,
}

VIEW_ONLY_ROLES = {ROLE_FOCAL_PERSON}


# =====================================================
#  USER
# =====================================================
class User(UserMixin, db.Model):
    __tablename__ = "users"

    id            = db.Column(db.Integer, primary_key=True)
    username      = db.Column(db.String(80), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    full_name     = db.Column(db.String(120), nullable=False)
    role          = db.Column(db.String(64), nullable=False, default=ROLE_FOCAL_PERSON)
    department    = db.Column(db.String(120), nullable=True)
    profile_image = db.Column(db.String(255), nullable=True)
    is_active     = db.Column(db.Boolean, default=True, nullable=False)
    created_at    = db.Column(db.DateTime, default=datetime.utcnow)

    def set_password(self, pw):
        self.password_hash = generate_password_hash(pw)

    def check_password(self, pw):
        return check_password_hash(self.password_hash, pw)

    @property
    def has_full_access(self):
        return self.role in FULL_ACCESS_ROLES

    @property
    def is_view_only(self):
        return self.role in VIEW_ONLY_ROLES

    def __repr__(self):
        return f"<User {self.username} [{self.role}]>"


# =====================================================
#  DEPARTMENT
# =====================================================
class Department(db.Model):
    __tablename__ = "departments"

    id         = db.Column(db.Integer, primary_key=True)
    name       = db.Column(db.String(120), unique=True, nullable=False, index=True)
    officer    = db.Column(db.String(120), nullable=False)
    status     = db.Column(db.String(20), default="ACTIVE")
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def __repr__(self):
        return f"<Department {self.name}>"


# =====================================================
#  KPI LOG  (Submission Day-based grading)
# =====================================================
class KpiLog(db.Model):
    __tablename__ = "kpi_logs"

    id           = db.Column(db.Integer, primary_key=True)
    department   = db.Column(db.String(120), nullable=False, index=True)
    officer      = db.Column(db.String(120), nullable=False)
    date         = db.Column(db.Date, nullable=False, index=True)
    time         = db.Column(db.String(5), nullable=False)
    score        = db.Column(db.Integer, nullable=False)
    grade_label  = db.Column(db.String(32), nullable=False)
    band         = db.Column(db.String(32), nullable=False)
    action       = db.Column(db.String(255), nullable=False)
    submitted_by = db.Column(db.String(80), nullable=True)
    logged_at    = db.Column(db.DateTime, default=datetime.utcnow)

    @property
    def key(self):
        return f"{self.date.isoformat()} {self.time}"

    def __repr__(self):
        return f"<KpiLog {self.department} {self.date} score={self.score}>"


# =====================================================
#  KPI REGISTER  (Master list of defined KPIs)
# =====================================================
class KpiRegister(db.Model):
    __tablename__ = "kpi_register"

    id          = db.Column(db.Integer, primary_key=True)
    kpi_id      = db.Column(db.String(50), nullable=False)     # e.g. "KPI-01"
    kpi_type    = db.Column(db.String(20), nullable=False)     # "Clinical" or "Non-Clinical"
    category    = db.Column(db.String(120), nullable=False)
    department  = db.Column(db.String(120), nullable=False)
    description = db.Column(db.Text, nullable=False)
    threshold   = db.Column(db.String(120), nullable=False)
    created_at  = db.Column(db.DateTime, default=datetime.utcnow)

    def __repr__(self):
        return f"<KpiRegister {self.kpi_id} - {self.department}>"


# =====================================================
#  KPI MONTHLY RESULT  (Results submitted against each KPI)
# =====================================================
class KpiMonthlyResult(db.Model):
    __tablename__ = "kpi_monthly_results"

    id           = db.Column(db.Integer, primary_key=True)
    kpi_id       = db.Column(db.Integer, db.ForeignKey("kpi_register.id"), nullable=False)
    month        = db.Column(db.String(7), nullable=False)     # "YYYY-MM"
    result_value = db.Column(db.String(120), nullable=True)
    status       = db.Column(db.String(50), nullable=False)
    data_source  = db.Column(db.String(50), nullable=False)    # "Manual" or "HMS"
    remarks      = db.Column(db.String(255), nullable=True)
    submitted_by = db.Column(db.String(80), nullable=True)
    logged_at    = db.Column(db.DateTime, default=datetime.utcnow)

    kpi = db.relationship("KpiRegister", backref="results")

    def __repr__(self):
        return f"<KpiMonthlyResult {self.kpi_id} {self.month}>"


# =====================================================
#  DATA VALIDATION PLANNER MODELS
# =====================================================
class ValidationStaff(db.Model):
    __tablename__ = "validation_staff"

    id         = db.Column(db.Integer, primary_key=True)
    name       = db.Column(db.String(120), nullable=False)
    color      = db.Column(db.String(20), nullable=False, default="#27ae60")
    color_name = db.Column(db.String(40), nullable=False, default="Green")
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def __repr__(self):
        return f"<ValidationStaff {self.name} ({self.color})>"


class ValidationAssignment(db.Model):
    __tablename__ = "validation_assignments"

    id          = db.Column(db.Integer, primary_key=True)
    assign_date = db.Column(db.Date, nullable=False, index=True)
    staff_id    = db.Column(db.Integer, db.ForeignKey("validation_staff.id"), nullable=False)
    area        = db.Column(db.String(120), nullable=True)          # ✅ NEW: Department / Area
    created_at  = db.Column(db.DateTime, default=datetime.utcnow)

    staff = db.relationship("ValidationStaff", backref="assignments")

    def __repr__(self):
        return f"<ValidationAssignment {self.assign_date} -> staff={self.staff_id} area={self.area}>"