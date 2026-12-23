"""
auth.py
-------------------------------------------------------------------------
Helpers for password hashing, password/email validation, and basic
login-attempt throttling. This module has no Streamlit code in it, so it
can be tested on its own.

WHY HASHING (viva talking point):
    We never store or compare plain-text passwords. We store a one-way
    hash made by a slow, salted algorithm (PBKDF2-SHA256 via Werkzeug).
    Each password gets its own random salt, so two users with the same
    password end up with different hashes.

    Werkzeug is listed in requirements.txt, so it is installed with the
    project. (Do not claim it "comes with Streamlit" -- that is not
    guaranteed.)
-------------------------------------------------------------------------
"""

import math
import re
import threading
import time
from typing import Optional

from werkzeug.security import generate_password_hash, check_password_hash

# ----------------------------------------------------------------------------
# Settings (change here, not in app.py)
# ----------------------------------------------------------------------------
MIN_PASSWORD_LENGTH = 8
MAX_PASSWORD_LENGTH = 128      # stops someone sending a huge string to the hasher
MAX_FAILED_ATTEMPTS = 5        # wrong passwords allowed before lockout
LOCKOUT_SECONDS = 300          # 5 minutes

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

# A hash of a throwaway password. When a login uses an email that does not
# exist, we still run one hash check against this, so the response time looks
# the same as for a real account. This makes it harder to discover which
# emails are registered by measuring timing.
_DUMMY_HASH = generate_password_hash("not-a-real-password", method="pbkdf2:sha256")


# ============================================================================
# EMAIL + PASSWORD VALIDATION
# ============================================================================
def normalize_email(email: str) -> str:
    """Trim spaces and lowercase, so 'A@x.com ' and 'a@x.com' are the same account."""
    return (email or "").strip().lower()


def is_valid_email(email: str) -> bool:
    """Basic shape check (something@something.tld). Column limit is 150 chars."""
    return bool(email) and len(email) <= 150 and bool(_EMAIL_RE.match(email))


def validate_password_strength(password: str) -> Optional[str]:
    """
    Return an error message if the password is too weak, or None if it is OK.

    Rules: 8-128 characters, with at least one letter and one number.
    """
    if not password or len(password) < MIN_PASSWORD_LENGTH:
        return f"Password must be at least {MIN_PASSWORD_LENGTH} characters long."
    if len(password) > MAX_PASSWORD_LENGTH:
        return f"Password must be at most {MAX_PASSWORD_LENGTH} characters long."
    if not re.search(r"[A-Za-z]", password) or not re.search(r"\d", password):
        return "Password must contain at least one letter and one number."
    return None


# ============================================================================
# HASHING + VERIFYING
# ============================================================================
def hash_password(plain_password: str) -> str:
    """
    Turn a plain-text password into a salted PBKDF2-SHA256 hash for storage
    in the `password_hash` column (VARCHAR(255) is large enough).
    """
    return generate_password_hash(plain_password, method="pbkdf2:sha256")


def verify_password(stored_hash: Optional[str], provided_password: str) -> bool:
    """
    Check a login attempt against the stored hash. Returns True or False and
    never raises, so a bad row in the database cannot crash the login page.
    """
    if not provided_password or len(provided_password) > MAX_PASSWORD_LENGTH:
        return False

    if not stored_hash:
        # Unknown user: do the same amount of work, then fail.
        check_password_hash(_DUMMY_HASH, provided_password)
        return False

    try:
        return check_password_hash(stored_hash, provided_password)
    except ValueError:
        # Malformed or unsupported hash string in the database.
        return False


# ============================================================================
# LOGIN THROTTLING
# ----------------------------------------------------------------------------
# Kept in memory, per email. Streamlit runs one Python process and caches
# imported modules, so this dict survives page reruns and is shared by all
# sessions. It resets if the server restarts, which is fine for a demo.
# ============================================================================
_attempts = {}                 # email -> {"count": int, "locked_until": float}
_attempts_lock = threading.Lock()


def seconds_until_unlocked(email: str) -> int:
    """0 if the email may try to log in now, otherwise seconds left on the lockout."""
    email = normalize_email(email)
    now = time.time()
    with _attempts_lock:
        entry = _attempts.get(email)
        if not entry or not entry["locked_until"]:
            return 0
        if entry["locked_until"] > now:
            return math.ceil(entry["locked_until"] - now)
        del _attempts[email]   # lockout expired
        return 0


def record_failed_login(email: str) -> None:
    """Call after every wrong password / unknown email."""
    email = normalize_email(email)
    with _attempts_lock:
        entry = _attempts.setdefault(email, {"count": 0, "locked_until": 0.0})
        entry["count"] += 1
        if entry["count"] >= MAX_FAILED_ATTEMPTS:
            entry["locked_until"] = time.time() + LOCKOUT_SECONDS
            entry["count"] = 0


def clear_failed_logins(email: str) -> None:
    """Call after a successful login."""
    with _attempts_lock:
        _attempts.pop(normalize_email(email), None)