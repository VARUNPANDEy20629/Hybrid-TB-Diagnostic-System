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
PASSWORD_RESETS_FILE = STATE_DIR / "password_resets.json"
SECRET_KEY_FILE = STATE_DIR / ".auth_secret"

TOKEN_TTL_SECONDS = 60 * 60 * 24 * 7  # 7 days
RESET_TTL_SECONDS = 60 * 15  # 15 minutes
VALID_ACCOUNT_TYPES = {"user", "doctor"}


def normalize_account_type(account_type: Optional[str], role: str = "") -> str:
    clean = (account_type or "").strip().lower()
    if clean in VALID_ACCOUNT_TYPES:
        return clean
    role_lower = (role or "").lower()
    if any(tok in role_lower for tok in ("doctor", "pulmon", "clinician", "physician", "researcher", "analyst")):
        return "doctor"
    return "user"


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


def _default_demo_records(now: int) -> Dict[str, Dict[str, Any]]:
    return {
        "user@tb-lab.org": {
            "email": "user@tb-lab.org",
            "full_name": "Aarav Sharma",
            "role": "Patient / User",
            "department": "Self-Screening Portal",
            "account_type": "user",
            "theme": "system",
            "password_hash": hash_password("User@2026"),
            "created_at": now,
            "last_login": None,
        },
        "doctor@tb-lab.org": {
            "email": "doctor@tb-lab.org",
            "full_name": "Dr. Elena Vance",
            "role": "Pulmonologist / Doctor",
            "department": "Pulmonary Diagnostics",
            "account_type": "doctor",
            "theme": "system",
            "password_hash": hash_password("Doctor@2026"),
            "created_at": now,
            "last_login": None,
        },
        "researcher@tb-lab.org": {
            "email": "researcher@tb-lab.org",
            "full_name": "Dr. Elena Vance",
            "role": "Principal Researcher",
            "department": "Pulmonary AI Lab",
            "account_type": "doctor",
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
            "account_type": "doctor",
            "theme": "system",
            "password_hash": hash_password("Analyst@2026"),
            "created_at": now,
            "last_login": None,
        },
    }


def _seed_default_users() -> Dict[str, Dict[str, Any]]:
    users = _default_demo_records(int(time.time()))
    _save_json(USERS_FILE, users)
    return users


def _load_users() -> Dict[str, Dict[str, Any]]:
    users = _load_json(USERS_FILE, None)
    if not isinstance(users, dict) or not users:
        return _seed_default_users()
    defaults = _default_demo_records(int(time.time()))
    changed = False
    for key in ("user@tb-lab.org", "doctor@tb-lab.org"):
        if key not in users:
            users[key] = defaults[key]
            changed = True
    if changed:
        _save_json(USERS_FILE, users)
    return users


def sanitize_user(user: Dict[str, Any]) -> Dict[str, Any]:
    role = user.get("role", "Patient / User")
    return {
        "email": user["email"],
        "full_name": user.get("full_name", "User"),
        "role": role,
        "department": user.get("department", "Pulmonary Screening Portal"),
        "account_type": normalize_account_type(user.get("account_type"), role),
        "auth_provider": user.get("auth_provider", "password"),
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
    role: str = "",
    department: str = "",
    account_type: str = "user",
) -> Dict[str, Any]:
    clean_email = email.strip().lower()
    if "@" not in clean_email or "." not in clean_email.split("@")[-1]:
        raise ValueError("Please enter a valid email address.")
    clean_name = full_name.strip()
    if len(clean_name) < 2:
        raise ValueError("Full name must be at least 2 characters.")

    clean_type = (account_type or "user").strip().lower()
    if clean_type not in VALID_ACCOUNT_TYPES:
        raise ValueError("Account type must be 'user' or 'doctor'.")

    users = _load_users()
    if clean_email in users:
        raise ValueError("An account with this email already exists.")

    default_role = "Pulmonologist / Doctor" if clean_type == "doctor" else "Patient / User"
    default_dept = "Pulmonary Diagnostics" if clean_type == "doctor" else "Self-Screening Portal"

    now = int(time.time())
    user = {
        "email": clean_email,
        "full_name": clean_name,
        "role": role.strip() or default_role,
        "department": department.strip() or default_dept,
        "account_type": clean_type,
        "theme": "system",
        "password_hash": hash_password(password),
        "created_at": now,
        "last_login": now,
    }
    users[clean_email] = user
    _save_json(USERS_FILE, users)
    token = _issue_token(clean_email)
    return {"token": token, "user": sanitize_user(user)}


def login_user(
    email: str,
    password: str,
    expected_account_type: Optional[str] = None,
) -> Dict[str, Any]:
    clean_email = email.strip().lower()
    users = _load_users()
    user = users.get(clean_email)
    if not user or not verify_password(password, user.get("password_hash", "")):
        raise ValueError("Invalid email or password.")

    actual_type = normalize_account_type(user.get("account_type"), user.get("role", ""))
    if expected_account_type:
        expected_clean = expected_account_type.strip().lower()
        if expected_clean in VALID_ACCOUNT_TYPES and actual_type != expected_clean:
            portal_name = "Doctor Login" if actual_type == "doctor" else "User Login"
            raise ValueError(f"This account is registered for the {portal_name} portal. Please switch login tab.")

    user["account_type"] = actual_type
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


def google_login_user(
    email: str,
    full_name: str = "",
    account_type: str = "user",
) -> Dict[str, Any]:
    """Sign in or register an account authenticated via Google."""
    clean_email = email.strip().lower()
    if "@" not in clean_email or "." not in clean_email.split("@")[-1]:
        raise ValueError("Please enter a valid Google email address.")

    clean_type = (account_type or "user").strip().lower()
    if clean_type not in VALID_ACCOUNT_TYPES:
        raise ValueError("Account type must be 'user' or 'doctor'.")

    users = _load_users()
    now = int(time.time())
    existing = users.get(clean_email)
    if existing:
        actual_type = normalize_account_type(existing.get("account_type"), existing.get("role", ""))
        if actual_type != clean_type:
            portal_name = "Doctor Portal" if actual_type == "doctor" else "Patient Portal"
            raise ValueError(f"This Google email is already registered under the {portal_name}. Please switch portal.")
        existing["last_login"] = now
        existing["auth_provider"] = "google"
        if full_name.strip():
            existing["full_name"] = full_name.strip()
        users[clean_email] = existing
        _save_json(USERS_FILE, users)
        token = _issue_token(clean_email)
        return {"token": token, "user": sanitize_user(existing)}

    inferred_name = full_name.strip() or clean_email.split("@")[0].replace(".", " ").replace("_", " ").title()
    if len(inferred_name) < 2:
        inferred_name = "Google User"
    default_role = "Pulmonologist / Doctor" if clean_type == "doctor" else "Patient / User"
    default_dept = "Pulmonary Diagnostics" if clean_type == "doctor" else "Self-Screening Portal"

    user = {
        "email": clean_email,
        "full_name": inferred_name,
        "role": default_role,
        "department": default_dept,
        "account_type": clean_type,
        "auth_provider": "google",
        "theme": "system",
        "password_hash": hash_password(secrets.token_urlsafe(24)),
        "created_at": now,
        "last_login": now,
    }
    users[clean_email] = user
    _save_json(USERS_FILE, users)
    token = _issue_token(clean_email)
    return {"token": token, "user": sanitize_user(user)}


def create_password_reset_token(email: str) -> Dict[str, Any]:
    """Issue a short-lived password reset token for an existing account."""
    clean_email = email.strip().lower()
    if "@" not in clean_email or "." not in clean_email.split("@")[-1]:
        raise ValueError("Please enter a valid email address.")
    users = _load_users()
    user = users.get(clean_email)
    if not user:
        raise ValueError("No account found with this email address.")

    now = int(time.time())
    resets = _load_json(PASSWORD_RESETS_FILE, {})
    if not isinstance(resets, dict):
        resets = {}
    resets = {k: v for k, v in resets.items() if v.get("exp", 0) > now}

    raw_token = secrets.token_urlsafe(24)
    token_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
    resets[token_hash] = {
        "email": clean_email,
        "exp": now + RESET_TTL_SECONDS,
        "created_at": now,
    }
    _save_json(PASSWORD_RESETS_FILE, resets)
    return {
        "email": clean_email,
        "token": raw_token,
        "expires_in_minutes": RESET_TTL_SECONDS // 60,
        "account_type": normalize_account_type(user.get("account_type"), user.get("role", "")),
    }


def reset_password_with_token(token: str, new_password: str) -> Dict[str, Any]:
    """Validate a reset token, update the user's password, and consume the token."""
    clean_token = (token or "").strip()
    if not clean_token:
        raise ValueError("Password reset token is required.")
    new_hash = hash_password(new_password)

    now = int(time.time())
    resets = _load_json(PASSWORD_RESETS_FILE, {})
    if not isinstance(resets, dict):
        raise ValueError("Reset link is invalid or has expired.")

    token_hash = hashlib.sha256(clean_token.encode("utf-8")).hexdigest()
    entry = resets.get(token_hash)
    if not entry or entry.get("exp", 0) <= now:
        if token_hash in resets:
            del resets[token_hash]
            _save_json(PASSWORD_RESETS_FILE, resets)
        raise ValueError("Password reset link is invalid or has expired.")

    email = entry["email"]
    users = _load_users()
    user = users.get(email)
    if not user:
        raise ValueError("Associated account no longer exists.")

    user["password_hash"] = new_hash
    users[email] = user
    _save_json(USERS_FILE, users)

    del resets[token_hash]
    _save_json(PASSWORD_RESETS_FILE, resets)

    return {
        "email": email,
        "account_type": normalize_account_type(user.get("account_type"), user.get("role", "")),
    }


def list_demo_accounts() -> List[Dict[str, str]]:
    return [
        {
            "email": "user@tb-lab.org",
            "password": "User@2026",
            "role": "Patient Self-Screening",
            "name": "Aarav Sharma",
            "account_type": "user",
        },
        {
            "email": "doctor@tb-lab.org",
            "password": "Doctor@2026",
            "role": "Doctor Clinical Review",
            "name": "Dr. Elena Vance",
            "account_type": "doctor",
        },
    ]
