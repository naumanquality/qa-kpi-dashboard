import os
from functools import wraps

from flask import (
    Blueprint, render_template, request, redirect, url_for,
    flash, current_app
)
from flask_login import (
    login_user, logout_user, login_required, current_user
)
from werkzeug.utils import secure_filename
from PIL import Image

from models import db, User

auth_bp = Blueprint("auth", __name__)


# ---------- Helpers ----------
def allowed_file(filename: str) -> bool:
    return (
        "." in filename
        and filename.rsplit(".", 1)[1].lower()
        in current_app.config["ALLOWED_EXTENSIONS"]
    )


def save_profile_image(file_storage, username):
    # Force a standard filename so we don't build up junk files
    filename = f"{username}_profile.jpg"
    dest_dir = current_app.config["UPLOAD_FOLDER"]
    os.makedirs(dest_dir, exist_ok=True)
    dest = os.path.join(dest_dir, filename)
    
    # Open, convert to RGB (fixes PNG transparency issues), crop to square, resize
    img = Image.open(file_storage.stream).convert("RGB")
    
    # Crop to square (center crop)
    width, height = img.size
    if width != height:
        min_dim = min(width, height)
        left = (width - min_dim) / 2
        top = (height - min_dim) / 2
        right = (width + min_dim) / 2
        bottom = (height + min_dim) / 2
        img = img.crop((left, top, right, bottom))
        
    img.thumbnail((256, 256), Image.LANCZOS)
    img.save(dest, "JPEG", quality=90)
    
    return filename


# ---------- Routes ----------
@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("main.dashboard"))

    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")

        user = User.query.filter_by(username=username).first()
        if user is None or not user.check_password(password):
            flash("Invalid username or password.", "error")
            return render_template("login.html"), 401

        if not user.is_active:
            flash("Account is disabled. Contact the QA Administrator.", "error")
            return render_template("login.html"), 403

        login_user(user, remember=bool(request.form.get("remember")))

        nxt = request.args.get("next") or url_for("main.dashboard")
        if not nxt.startswith("/"):
            nxt = url_for("main.dashboard")
        return redirect(nxt)

    return render_template("login.html")


@auth_bp.route("/logout")
@login_required
def logout():
    logout_user()
    flash("You have been logged out.", "info")
    return redirect(url_for("auth.login"))


@auth_bp.route("/profile", methods=["GET", "POST"])
@login_required
def profile():
    if request.method == "POST":
        file = request.files.get("photo")
        if file and file.filename and allowed_file(file.filename):
            try:
                fname = save_profile_image(file, current_user.username)
                current_user.profile_image = fname
                db.session.commit()
                flash("Profile photo updated.", "success")
            except Exception as exc:
                flash(f"Upload failed: {exc}", "error")
        else:
            flash("Please choose a PNG / JPG / GIF file (max 4 MB).", "error")
        return redirect(url_for("auth.profile"))

    return render_template("profile.html")


# ---------- Decorators ----------
def role_required(*roles):
    """Restrict route to any of the given roles."""
    def decorator(fn):
        @wraps(fn)
        @login_required
        def wrapper(*a, **kw):
            if current_user.role not in roles:
                flash("You do not have permission to access that page.", "error")
                return redirect(url_for("main.dashboard"))
            return fn(*a, **kw)
        return wrapper
    return decorator


def full_access_required(fn):
    """Restrict route to full-access roles only."""
    @wraps(fn)
    @login_required
    def wrapper(*a, **kw):
        if not current_user.has_full_access:
            flash("This action requires full access (read-only account).", "error")
            return redirect(url_for("main.dashboard"))
        return fn(*a, **kw)
    return wrapper