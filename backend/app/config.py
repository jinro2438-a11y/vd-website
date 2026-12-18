from __future__ import annotations

import json
import os
import shutil
import tempfile
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
PROJECT_ROOT = BASE_DIR.parent
FRONTEND_DIST_DIR = PROJECT_ROOT / "frontend" / "dist"

APP_DATA_DIR = Path(
    os.getenv("VDPM_APP_DATA_DIR")
    or (Path(tempfile.gettempdir()) / "vdpm_web_data")
)
APP_DATA_DIR.mkdir(parents=True, exist_ok=True)

RUNTIME_CONFIG_PATH = APP_DATA_DIR / "runtime_config.json"
DB_PATH = APP_DATA_DIR / "vdpm_web.db"
LOCAL_RELEASES_DIR = APP_DATA_DIR / "releases"
LOCAL_RELEASES_DIR.mkdir(parents=True, exist_ok=True)

STORAGE_ROOT = Path(os.getenv("VDPM_STORAGE_DIR", Path(tempfile.gettempdir()) / "vdpm_web_storage"))
DOWNLOADS_DIR = STORAGE_ROOT / "downloads"
SESSIONS_DIR = STORAGE_ROOT / "sessions"
CACHE_DIR = STORAGE_ROOT / "cache"

for _dir in (DOWNLOADS_DIR, SESSIONS_DIR, CACHE_DIR):
    _dir.mkdir(parents=True, exist_ok=True)

DEFAULT_USER_SAVE_DIR = STORAGE_ROOT / "browser_exports"
DEFAULT_USER_SAVE_DIR.mkdir(parents=True, exist_ok=True)

FFMPEG_BIN = shutil.which("ffmpeg") or "ffmpeg"
FFPROBE_BIN = shutil.which("ffprobe") or "ffprobe"

APP_VERSION = os.getenv("VDPM_APP_VERSION", "1.0.1")
OWNER_EMAIL = os.getenv("VDPM_OWNER_EMAIL", "jinro404x404@gmail.com").strip().lower()
SESSION_COOKIE_NAME = "vdpm_web_session"

JOB_TTL_SECONDS = int(os.getenv("VDPM_JOB_TTL_SECONDS", "3600"))
MAX_CONCURRENT_JOBS = int(os.getenv("VDPM_MAX_CONCURRENT_JOBS", "4"))
CLEANUP_INTERVAL_SECONDS = int(os.getenv("VDPM_CLEANUP_INTERVAL_SECONDS", "300"))
ENABLE_LOCAL_BROWSER_COOKIES = False

SUPPORTED_PLATFORMS = ("youtube", "facebook", "instagram", "tiktok", "x", "universal")


def _load_dotenv() -> None:
    env_file = BASE_DIR / ".env"
    if not env_file.exists():
        return
    try:
        for line in env_file.read_text(encoding="utf-8").splitlines():
            clean = line.strip()
            if not clean or clean.startswith("#") or "=" not in clean:
                continue
            k, v = clean.split("=", 1)
            k = k.strip()
            v = v.strip().strip('"').strip("'")
            if k and k not in os.environ:
                os.environ[k] = v
    except Exception:
        pass


_load_dotenv()


def load_runtime_config() -> dict[str, str]:
    """Loads runtime OAuth / Admin / Supabase settings from env with local JSON override."""
    _load_dotenv()
    cfg = {
        "google_client_id": os.getenv("VDPM_GOOGLE_CLIENT_ID", ""),
        "google_client_secret": os.getenv("VDPM_GOOGLE_CLIENT_SECRET", ""),
        "admin_emails": os.getenv("VDPM_ADMIN_EMAILS", OWNER_EMAIL) or OWNER_EMAIL,
        "supabase_url": os.getenv("VDPM_SUPABASE_URL", ""),
        "supabase_key": os.getenv("VDPM_SUPABASE_KEY", ""),
        "github_releases_repo": os.getenv("VDPM_GITHUB_RELEASES_REPO", ""),
        "github_token": os.getenv("VDPM_GITHUB_TOKEN", ""),
        "session_secret": os.getenv("VDPM_SESSION_SECRET", ""),
    }
    embedded_path = BASE_DIR / "embedded_config.json"
    for candidate_path in (embedded_path, RUNTIME_CONFIG_PATH):
        if candidate_path.exists():
            try:
                saved = json.loads(candidate_path.read_text(encoding="utf-8"))
                for k, v in saved.items():
                    if k in cfg and isinstance(v, str) and v.strip():
                        cfg[k] = v.strip()
            except Exception:
                pass
    if not cfg["session_secret"]:
        cfg["session_secret"] = f"vdpm-web::{cfg['supabase_key']}::{cfg['google_client_secret']}::{OWNER_EMAIL}"
    return cfg


def save_runtime_config(updates: dict[str, str]) -> dict[str, str]:
    current = load_runtime_config()
    for k, v in updates.items():
        if k in current and isinstance(v, str):
            current[k] = v.strip()
    RUNTIME_CONFIG_PATH.write_text(json.dumps(current, indent=2), encoding="utf-8")
    return current
