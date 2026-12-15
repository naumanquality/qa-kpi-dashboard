import os
from dotenv import load_dotenv

# Load .env for local development (harmless on Vercel — file doesn't exist)
load_dotenv()

class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY") or "dev-only-change-me"

    # Read DATABASE_URL from env; fall back to local SQLite only if missing
    SQLALCHEMY_DATABASE_URI = (
        os.environ.get("DATABASE_URL")
        or "sqlite:///instance/kpi.db"
    )

    # Normalize legacy/malformed Postgres prefixes to what SQLAlchemy 2.x expects
    if SQLALCHEMY_DATABASE_URI.startswith("postgres://"):
        SQLALCHEMY_DATABASE_URI = SQLALCHEMY_DATABASE_URI.replace(
            "postgres://", "postgresql://", 1
        )
    elif SQLALCHEMY_DATABASE_URI.startswith("postgre://"):
        SQLALCHEMY_DATABASE_URI = SQLALCHEMY_DATABASE_URI.replace(
            "postgre://", "postgresql://", 1
        )

    SQLALCHEMY_TRACK_MODIFICATIONS = False
    UPLOAD_FOLDER = os.environ.get("UPLOAD_FOLDER", "static/uploads/profiles")
    ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "gif"}
    MAX_CONTENT_LENGTH = 4 * 1024 * 1024
    WTF_CSRF_TIME_LIMIT = None

    # Pool settings for serverless (prevents stale connections on Vercel)
    SQLALCHEMY_ENGINE_OPTIONS = {
        "pool_pre_ping": True,
        "pool_recycle": 300,
    }