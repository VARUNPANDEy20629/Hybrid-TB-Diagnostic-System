import hashlib
import hmac
import json
import secrets
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from config import PROJECT_ROOT

STATE_DIR = PROJECT_ROOT / "data" / "processed"
USERS_FILE = STATE_DIR / "users.json"
SESSIONS_FILE = STATE_DIR / "sessions.json"
SECRET_KEY_FILE = STATE_DIR / ".auth_secret"

TOKEN_TTL_SECONDS = 60 * 60 * 24 * 7  # 7 days


def _ensure_state_dir() -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)


def _get_secret() -> bytes:
    _ensure_state_dir()
    if SECRET_KEY_FILE.exists():
        raw = SECRET_KEY_FILE.read_text(encoding="utf-8").strip()
        if raw:
            return raw.encode("utf-8")
    secret = secrets.token_hex(32)
    SECRET_KEY_FILE.write_text(secret, encoding="utf-8")
    return secret.encode("utf-8")


def hash_password(password: str, salt: Optional[str] = None) -> str:
    if not password or len(password) < 6:
        raise ValueError("Password must be at least 6 characters long.")
    salt_hex = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt_hex.encode("utf-8"),
        120_000,
    ).hex()
    return f"pbkdf2_sha256${salt_hex}${digest}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        scheme, salt_hex, expected_hex = stored_hash.split("$", 2)
    except ValueError:
        return False
    if scheme != "pbkdf2_sha256":
        return False
    actual_hex = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt_hex.encode("utf-8"),
        120_000,
    ).hex()
    return hmac.compare_digest(actual_hex, expected_hex)


def _load_json(path: Path, default: Any) -> Any:
    _ensure_state_dir()
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return default


def _save_json(path: Path, payload: Any) -> None:
    _ensure_state_dir()
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    tmp.replace(path)


def _seed_default_users() -> Dict[str, Dict[str, Any]]:
    now = int(time.time())
    users = {
        "researcher@tb-lab.org": {
            "email": "researcher@tb-lab.org",
            "full_name": "Dr. Elena Vance",
            "role": "Principal Researcher",
            "department": "Pulmonary AI Lab",
            "theme": "system",
            "password_hash": hash_password("Research@2026"),
            "created_at": now,
            "last_login": None,
        },
        "analyst@tb-lab.org": {
            "email": "analyst@tb-lab.org",
            "full_name": "Arjun Mehta",
            "role": "Clinical Data Analyst",
            "department": "Epidemiology Informatics",
            "theme": "system",
            "password_hash": hash_password("Analyst@2026"),
            "created_at": now,
            "last_login": None,
        },
    }
    _save_json(USERS_FILE, users)
    return users


def _load_users() -> Dict[str, Dict[str, Any]]:
    users = _load_json(USERS_FILE, None)
    if not isinstance(users, dict) or not users:
        return _seed_default_users()
    return users


def sanitize_user(user: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "email": user["email"],
        "full_name": user.get("full_name", "Researcher"),
        "role": user.get("role", "Researcher"),
        "department": user.get("department", "Research Prototype Unit"),
        "theme": user.get("theme", "system"),
        "created_at": user.get("created_at"),
        "last_login": user.get("last_login"),
    }


def _issue_token(email: str) -> str:
    jti = secrets.token_urlsafe(18)
    exp = int(time.time()) + TOKEN_TTL_SECONDS
    body = f"{email}|{jti}|{exp}"
    sig = hmac.new(_get_secret(), body.encode("utf-8"), hashlib.sha256).hexdigest()
    token = f"{body}|{sig}"

    sessions = _load_json(SESSIONS_FILE, {})
    # Prune expired sessions
    now = int(time.time())
    sessions = {k: v for k, v in sessions.items() if v.get("exp", 0) > now}
    sessions[jti] = {"email": email, "exp": exp, "created_at": now}
    _save_json(SESSIONS_FILE, sessions)
    return token


def register_user(
    email: str,
    password: str,
    full_name: str,
    role: str = "Researcher",
    department: str = "Clinical AI Research",
) -> Dict[str, Any]:
    clean_email = email.strip().lower()
    if "@" not in clean_email or "." not in clean_email.split("@")[-1]:
        raise ValueError("Please enter a valid email address.")
    clean_name = full_name.strip()
    if len(clean_name) < 2:
        raise ValueError("Full name must be at least 2 characters.")

    users = _load_users()
    if clean_email in users:
        raise ValueError("An account with this email already exists.")

    now = int(time.time())
    user = {
        "email": clean_email,
        "full_name": clean_name,
        "role": role.strip() or "Researcher",
        "department": department.strip() or "Clinical AI Research",
        "theme": "system",
        "password_hash": hash_password(password),
        "created_at": now,
        "last_login": now,
    }
    users[clean_email] = user
    _save_json(USERS_FILE, users)
    token = _issue_token(clean_email)
    return {"token": token, "user": sanitize_user(user)}


def login_user(email: str, password: str) -> Dict[str, Any]:
    clean_email = email.strip().lower()
    users = _load_users()
    user = users.get(clean_email)
    if not user or not verify_password(password, user.get("password_hash", "")):
        raise ValueError("Invalid email or password.")
    user["last_login"] = int(time.time())
    users[clean_email] = user
    _save_json(USERS_FILE, users)
    token = _issue_token(clean_email)
    return {"token": token, "user": sanitize_user(user)}


def authenticate_token(token: Optional[str]) -> Optional[Dict[str, Any]]:
    if not token:
        return None
    parts = token.split("|")
    if len(parts) != 4:
        return None
    email, jti, exp_str, sig = parts
    try:
        exp = int(exp_str)
    except ValueError:
        return None
    if exp < int(time.time()):
        return None
    body = f"{email}|{jti}|{exp_str}"
    expected_sig = hmac.new(_get_secret(), body.encode("utf-8"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig, expected_sig):
        return None
    sessions = _load_json(SESSIONS_FILE, {})
    if jti not in sessions:
        return None
    users = _load_users()
    user = users.get(email)
    return sanitize_user(user) if user else None


def logout_token(token: Optional[str]) -> bool:
    if not token:
        return False
    parts = token.split("|")
    if len(parts) != 4:
        return False
    jti = parts[1]
    sessions = _load_json(SESSIONS_FILE, {})
    if jti in sessions:
        del sessions[jti]
        _save_json(SESSIONS_FILE, sessions)
        return True
    return False


def update_user_profile(
    email: str,
    full_name: Optional[str] = None,
    role: Optional[str] = None,
    department: Optional[str] = None,
    theme: Optional[str] = None,
) -> Dict[str, Any]:
    users = _load_users()
    user = users.get(email)
    if not user:
        raise ValueError("User not found.")
    if full_name is not None and full_name.strip():
        user["full_name"] = full_name.strip()
    if role is not None and role.strip():
        user["role"] = role.strip()
    if department is not None and department.strip():
        user["department"] = department.strip()
    if theme in {"system", "light", "dark"}:
        user["theme"] = theme
    users[email] = user
    _save_json(USERS_FILE, users)
    return sanitize_user(user)


def change_user_password(email: str, current_password: str, new_password: str) -> None:
    users = _load_users()
    user = users.get(email)
    if not user:
        raise ValueError("User not found.")
    if not verify_password(current_password, user.get("password_hash", "")):
        raise ValueError("Current password is incorrect.")
    user["password_hash"] = hash_password(new_password)
    users[email] = user
    _save_json(USERS_FILE, users)


def list_demo_accounts() -> List[Dict[str, str]]:
    return [
        {
            "email": "researcher@tb-lab.org",
            "password": "Research@2026",
            "role": "Principal Researcher",
            "name": "Dr. Elena Vance",
        },
        {
            "email": "analyst@tb-lab.org",
            "password": "Analyst@2026",
            "role": "Clinical Data Analyst",
            "name": "Arjun Mehta",
        },
    ]
