"""
db.py
-------------------------------------------------------------------------
All MySQL database access lives in this one file. Keeping every SQL
query in a single module (rather than scattered across app.py) makes it
much easier to:
    1. Explain the data layer in one place during a viva.
    (Version 2 adds the ADMIN functions at the bottom of this file.)
    2. Change database libraries later without touching the UI code.
    3. Reuse the same query functions from multiple pages/screens.

We use `mysql-connector-python` directly (not an ORM like SQLAlchemy)
because for a college project with only 4 tables, raw SQL with
parameterised queries (the %s placeholders below) is simpler to read
and just as safe against SQL-injection as an ORM would be.

CONNECTION STRATEGY:
    We open a brand-new connection for every function call and close it
    immediately after (see the `_get_connection()` / `finally: conn.close()`
    pattern below). For a small Streamlit app this is perfectly fine --
    Streamlit re-runs the whole script on every user interaction anyway,
    so long-lived connections would just add complexity for no benefit.
-------------------------------------------------------------------------
"""

import os
from contextlib import contextmanager
from datetime import datetime

import mysql.connector
from mysql.connector import Error as MySQLError
from dotenv import load_dotenv

# Load DB_HOST / DB_USER / DB_PASSWORD / DB_NAME from the .env file.
load_dotenv()


class DatabaseError(Exception):
    """
    Raised for any database problem we want the UI layer (app.py) to
    catch and show as a friendly message instead of a raw traceback.
    """
    pass


def _get_connection():
    """
    Open and return a new MySQL connection using credentials from the
    environment (.env file). Centralising this means every function
    below connects the exact same way.
    """
    try:
        return mysql.connector.connect(
            host=os.getenv("DB_HOST", "localhost"),
            user=os.getenv("DB_USER", "root"),
            password=os.getenv("DB_PASSWORD", ""),
            database=os.getenv("DB_NAME", "pathology_db"),
            autocommit=False,
        )
    except MySQLError as exc:
        # We wrap the low-level driver error in our own exception type so
        # app.py only ever needs to catch one kind of error from this module.
        raise DatabaseError(f"Could not connect to the database: {exc}") from exc


@contextmanager
def _cursor(dictionary: bool = True):
    """
    A small context manager that gives us a (connection, cursor) pair,
    commits on success, rolls back on error, and always closes both --
    so every function below can use:

        with _cursor() as (conn, cur):
            cur.execute(...)

    without repeating try/finally boilerplate everywhere.
    """
    conn = _get_connection()
    cur = conn.cursor(dictionary=dictionary)
    try:
        yield conn, cur
        conn.commit()
    except MySQLError as exc:
        conn.rollback()
        raise DatabaseError(str(exc)) from exc
    finally:
        cur.close()
        conn.close()


def test_connection() -> bool:
    """Quick health check used on app startup to fail fast with a clear message."""
    try:
        conn = _get_connection()
        conn.close()
        return True
    except DatabaseError:
        return False


# ============================================================================
# USER ACCOUNT FUNCTIONS
# ============================================================================

def register_user(full_name: str, email: str, password_hash: str,
                  sex: str, date_of_birth, policy_version: str = "1.0") -> int:
    """Insert a new user. The Male/Female choice from the form is stored in
    the `gender` column ('male' / 'female'), which the My Profile page reads."""
    query = (
        "INSERT INTO users (full_name, email, password_hash, gender, date_of_birth, "
        "age_confirmed, health_data_consent, consent_given_at, policy_version) "
        "VALUES (%s, %s, %s, %s, %s, 1, 1, %s, %s)"
    )
    try:
        with _cursor() as (conn, cur):
            cur.execute(query, (full_name, email, password_hash,
                                (sex or "").lower() or None, date_of_birth,
                                datetime.now(), policy_version))
            return cur.lastrowid
    except DatabaseError as exc:
        if "Duplicate entry" in str(exc):
            raise DatabaseError("An account with this email already exists.") from exc
        raise


def delete_own_account(user_id: int) -> None:
    """Permanently delete a user. ON DELETE CASCADE removes their reports,
    markers and AI summaries automatically."""
    with _cursor() as (conn, cur):
        cur.execute("DELETE FROM users WHERE user_id = %s", (user_id,))


def get_user_by_email(email: str):
    """Fetch a single user row (as a dict) by email, or None if not found."""
    query = (
        "SELECT user_id, full_name, email, password_hash, role, is_active, "
        "sex, date_of_birth FROM users WHERE email = %s"
    )
    with _cursor() as (conn, cur):
        cur.execute(query, (email,))
        return cur.fetchone()


# ============================================================================
# REPORT FUNCTIONS
# ============================================================================
def save_report(user_id: int, file_name: str, raw_text: str, file_hash: str = None) -> int:
    """ Insert a new report row and return its report_id."""
    query = "INSERT INTO reports (user_id, file_name, raw_text, file_hash) VALUES (%s, %s, %s, %s)"
    with _cursor() as (conn, cur):
        cur.execute(query, (user_id, file_name, raw_text, file_hash))
        return cur.lastrowid


def get_report_by_hash(user_id: int, file_hash: str):
    """Return the user's earlier report with the same file hash, or None."""
    query = "SELECT report_id, file_name, uploaded_at FROM reports WHERE user_id = %s AND file_hash = %s LIMIT 1"
    with _cursor() as (conn, cur):
        cur.execute(query, (user_id, file_hash))
        return cur.fetchone()


def save_markers(report_id: int, markers: list) -> None:
    """
    Bulk-insert the parsed marker results for a report.

    Args:
        report_id: which report these markers belong to.
        markers: a list of dicts, each shaped like the output of
            analysis.parse_blood_markers(), e.g.
            {
                "marker_name": "Hemoglobin",
                "value": 11.2,
                "unit": "g/dL",
                "normal_low": 13.0,
                "normal_high": 17.0,
                "status": "Low",
                "severity": "Significant",
            }
    """
    if not markers:
        return

    query = """
        INSERT INTO report_markers
            (report_id, marker_name, value, unit, normal_low, normal_high, status, severity)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
    """
    rows = [
        (
            report_id,
            m["marker_name"],
            m["value"],
            m.get("unit"),
            m["normal_low"],
            m["normal_high"],
            m["status"],
            m["severity"],
        )
        for m in markers
    ]
    with _cursor() as (conn, cur):
        cur.executemany(query, rows)


def save_ai_summary(report_id: int, summary_text: str) -> None:
    """Store the raw text returned by the LLM for a given report."""
    query = "INSERT INTO ai_summaries (report_id, summary_text) VALUES (%s, %s)"
    with _cursor() as (conn, cur):
        cur.execute(query, (report_id, summary_text))


def get_user_reports(user_id: int) -> list:
    """
    Return every report a user has uploaded, most recent first.
    Used to populate the "History" section and any "pick a report" dropdown.
    """
    # >>> V3 CHANGE: also return markers_found / flagged_count (used by the
    # History table and the alerts), and a tie-breaker on report_id so two
    # uploads in the same second still sort newest-first.
    query = """
        SELECT report_id, file_name, uploaded_at, markers_found, flagged_count
        FROM reports
        WHERE user_id = %s
        ORDER BY uploaded_at DESC, report_id DESC
    """
    with _cursor() as (conn, cur):
        cur.execute(query, (user_id,))
        return cur.fetchall()


def get_report_markers(report_id: int) -> list:
    """Return all markers stored for one specific report."""
    query = """
        SELECT marker_name, value, unit, normal_low, normal_high, status, severity
        FROM report_markers
        WHERE report_id = %s
        ORDER BY marker_name
    """
    with _cursor() as (conn, cur):
        cur.execute(query, (report_id,))
        return cur.fetchall()


def get_marker_trend(user_id: int, marker_name: str) -> list:
    """
    Return every historical value of ONE marker across ALL of a user's
    reports, ordered by date -- exactly the shape needed to feed a line
    chart (date on the x-axis, value on the y-axis).

    We JOIN reports to report_markers and filter by user_id so a user can
    only ever see their own trend data, never another user's.
    """
    query = """
        SELECT r.uploaded_at AS uploaded_at, rm.value AS value,
               rm.normal_low AS normal_low, rm.normal_high AS normal_high
        FROM report_markers rm
        JOIN reports r ON r.report_id = rm.report_id
        WHERE r.user_id = %s AND rm.marker_name = %s
        ORDER BY r.uploaded_at ASC
    """
    with _cursor() as (conn, cur):
        cur.execute(query, (user_id, marker_name))
        return cur.fetchall()


def get_latest_flagged(user_id: int) -> list:
    """
    Return the out-of-range (Low/High) markers from the user's MOST
    RECENT report only. Handy for a "what needs attention right now"
    widget on a dashboard/home view.
    """
    query = """
        SELECT rm.marker_name, rm.value, rm.unit, rm.status, rm.severity,
               r.uploaded_at
        FROM report_markers rm
        JOIN reports r ON r.report_id = rm.report_id
        WHERE r.user_id = %s
          AND rm.status != 'Normal'
          AND r.report_id = (
                SELECT report_id FROM reports
                WHERE user_id = %s
                ORDER BY uploaded_at DESC
                LIMIT 1
          )
        ORDER BY rm.severity DESC
    """
    with _cursor() as (conn, cur):
        cur.execute(query, (user_id, user_id))
        return cur.fetchall()


def get_all_marker_names_for_user(user_id: int) -> list:
    """
    Distinct list of marker names the user has EVER had recorded --
    used to populate the marker-selection dropdown in the Trends section
    (no point listing "TSH" if the user never had a TSH test).
    """
    query = """
        SELECT DISTINCT rm.marker_name
        FROM report_markers rm
        JOIN reports r ON r.report_id = rm.report_id
        WHERE r.user_id = %s
        ORDER BY rm.marker_name
    """
    with _cursor() as (conn, cur):
        cur.execute(query, (user_id,))
        return [row["marker_name"] for row in cur.fetchall()]


# ============================================================================
# ============================================================================
#                         VERSION 2: ADMIN FEATURE
# ============================================================================
# ============================================================================
# Everything below supports the admin panel (admin.py). Design rules:
#   * Admin queries return COUNTS and METADATA only. They never select
#     reports.raw_text, so an admin cannot read a user's medical text
#     (privacy-by-design, a good viva talking point).
#   * Every query is parameterised (%s) -> safe from SQL injection.
#   * Numbers coming back from SUM() are Decimal objects in MySQL, so we
#     convert them to plain int() so pandas/Streamlit charts work smoothly.
# ============================================================================

def _n(value) -> int:
    """Turn None / Decimal / int into a plain int (0 if None)."""
    return int(value or 0)


# ---------------------------------------------------------------------------
# Activity log + login bookkeeping
# ---------------------------------------------------------------------------

def log_activity(user_id, action: str, details: str = "") -> None:
    """
    Record one event in activity_logs.

    IMPORTANT DESIGN CHOICE: logging must NEVER break the real feature. If the
    log insert fails (say the table is missing), we swallow the error. A user
    uploading a report should not see a crash because an audit row failed.
    """
    try:
        query = "INSERT INTO activity_logs (user_id, action, details) VALUES (%s, %s, %s)"
        with _cursor() as (conn, cur):
            cur.execute(query, (user_id, action, (details or "")[:500]))
    except Exception:
        pass


def update_last_login(user_id: int) -> None:
    """Stamp the current time on users.last_login (called after a good login)."""
    try:
        with _cursor() as (conn, cur):
            cur.execute("UPDATE users SET last_login = NOW() WHERE user_id = %s", (user_id,))
    except Exception:
        pass


def get_user_role(user_id: int):
    """
    Return the role ('user' / 'admin') straight from the DATABASE, or None if
    the account is missing or deactivated. The admin page calls this on every
    render instead of trusting st.session_state, so demoting or disabling an
    admin takes effect immediately -- not only after they log out.
    """
    with _cursor() as (conn, cur):
        cur.execute("SELECT role, is_active FROM users WHERE user_id = %s", (user_id,))
        row = cur.fetchone()
    if not row or not row["is_active"]:
        return None
    return row["role"]


# ---------------------------------------------------------------------------
# Dashboard KPI numbers
# ---------------------------------------------------------------------------

def get_dashboard_stats() -> dict:
    """The six KPI cards on the admin dashboard, in one connection."""
    queries = {
        "total_users":     "SELECT COUNT(*) AS c FROM users",
        "total_reports":   "SELECT COUNT(*) AS c FROM reports",
        "reports_today":   "SELECT COUNT(*) AS c FROM reports WHERE DATE(uploaded_at) = CURDATE()",
        "total_flagged":   "SELECT COALESCE(SUM(flagged_count), 0) AS c FROM reports",
        "ai_summaries":    "SELECT COUNT(*) AS c FROM ai_summaries",
        "active_users_7d": "SELECT COUNT(*) AS c FROM users WHERE last_login >= NOW() - INTERVAL 7 DAY",
    }
    stats = {}
    with _cursor() as (conn, cur):
        for key, q in queries.items():
            cur.execute(q)
            stats[key] = _n(cur.fetchone()["c"])
    return stats


# ---------------------------------------------------------------------------
# User management
# ---------------------------------------------------------------------------

def get_all_users(search: str = "") -> list:
    """All users with their report count. Optional name/email search."""
    query = """
        SELECT u.user_id, u.full_name, u.email, u.role, u.is_active,
               u.created_at, u.last_login, COUNT(r.report_id) AS report_count
        FROM users u
        LEFT JOIN reports r ON r.user_id = u.user_id
        WHERE (u.full_name LIKE %s OR u.email LIKE %s)
        GROUP BY u.user_id, u.full_name, u.email, u.role, u.is_active,
                 u.created_at, u.last_login
        ORDER BY u.created_at DESC
    """
    like = f"%{search.strip()}%"
    with _cursor() as (conn, cur):
        cur.execute(query, (like, like))
        rows = cur.fetchall()
    for r in rows:
        r["is_active"] = bool(r["is_active"])
        r["report_count"] = _n(r["report_count"])
    return rows


def set_user_active(user_id: int, active: bool) -> None:
    """Activate / deactivate an account (a deactivated user cannot log in)."""
    with _cursor() as (conn, cur):
        cur.execute("UPDATE users SET is_active = %s WHERE user_id = %s",
                    (1 if active else 0, user_id))


def set_user_role(user_id: int, role: str) -> None:
    """Promote to 'admin' or demote to 'user'."""
    if role not in ("user", "admin"):
        raise DatabaseError("Role must be 'user' or 'admin'.")
    with _cursor() as (conn, cur):
        cur.execute("UPDATE users SET role = %s WHERE user_id = %s", (role, user_id))


def delete_user(user_id: int) -> None:
    """
    Permanently delete a user. Their reports, markers and summaries vanish
    too (ON DELETE CASCADE). Their activity_logs rows are KEPT, with user_id
    set to NULL (ON DELETE SET NULL) so the audit trail survives.
    """
    with _cursor() as (conn, cur):
        cur.execute("DELETE FROM users WHERE user_id = %s", (user_id,))


def count_admins() -> int:
    """Number of ACTIVE admins (used to stop the last admin being removed)."""
    with _cursor() as (conn, cur):
        cur.execute("SELECT COUNT(*) AS c FROM users WHERE role = 'admin' AND is_active = 1")
        return _n(cur.fetchone()["c"])


# ---------------------------------------------------------------------------
# Uploads (reports) management -- metadata only, never raw_text
# ---------------------------------------------------------------------------

def get_all_reports(search: str = "", limit: int = 500) -> list:
    """Every uploaded report with its owner, newest first (no raw_text!)."""
    query = """
        SELECT r.report_id, r.file_name, u.full_name, u.email,
               r.uploaded_at, r.markers_found, r.flagged_count
        FROM reports r
        JOIN users u ON u.user_id = r.user_id
        WHERE (r.file_name LIKE %s OR u.email LIKE %s OR u.full_name LIKE %s)
        ORDER BY r.uploaded_at DESC, r.report_id DESC
        LIMIT %s
    """
    like = f"%{search.strip()}%"
    with _cursor() as (conn, cur):
        cur.execute(query, (like, like, like, int(limit)))
        return cur.fetchall()


def delete_report(report_id: int) -> None:
    """Delete one report (markers + summary cascade-delete with it)."""
    with _cursor() as (conn, cur):
        cur.execute("DELETE FROM reports WHERE report_id = %s", (report_id,))


# ---------------------------------------------------------------------------
# Activity log viewer
# ---------------------------------------------------------------------------

def get_distinct_actions() -> list:
    """Action names that exist in the log (fills the filter dropdown)."""
    with _cursor() as (conn, cur):
        cur.execute("SELECT DISTINCT action FROM activity_logs ORDER BY action")
        return [r["action"] for r in cur.fetchall()]


def get_activity_logs(action: str = "", email_search: str = "", limit: int = 500) -> list:
    """Filterable activity log, newest first."""
    query = """
        SELECT a.created_at, a.action,
               COALESCE(u.email, '(deleted user)') AS email,
               a.details
        FROM activity_logs a
        LEFT JOIN users u ON u.user_id = a.user_id
        WHERE 1 = 1
    """
    params = []
    if action:
        query += " AND a.action = %s"
        params.append(action)
    if email_search.strip():
        query += " AND u.email LIKE %s"
        params.append(f"%{email_search.strip()}%")
    query += " ORDER BY a.created_at DESC, a.log_id DESC LIMIT %s"
    params.append(int(limit))
    with _cursor() as (conn, cur):
        cur.execute(query, tuple(params))
        return cur.fetchall()


# ---------------------------------------------------------------------------
# DATA FOR THE 5 ADMIN REPORTS (and the dashboard charts)
# ---------------------------------------------------------------------------

def report_registrations_per_day(days: int = 30) -> list:
    """Report 1: new user sign-ups per day."""
    query = """
        SELECT DATE(created_at) AS day, COUNT(*) AS new_users
        FROM users
        WHERE created_at >= CURDATE() - INTERVAL %s DAY
        GROUP BY DATE(created_at)
        ORDER BY day
    """
    with _cursor() as (conn, cur):
        cur.execute(query, (int(days),))
        rows = cur.fetchall()
    for r in rows:
        r["new_users"] = _n(r["new_users"])
    return rows


def report_uploads_per_day(days: int = 30) -> list:
    """Report 2: report uploads per day."""
    query = """
        SELECT DATE(uploaded_at) AS day, COUNT(*) AS uploads
        FROM reports
        WHERE uploaded_at >= CURDATE() - INTERVAL %s DAY
        GROUP BY DATE(uploaded_at)
        ORDER BY day
    """
    with _cursor() as (conn, cur):
        cur.execute(query, (int(days),))
        rows = cur.fetchall()
    for r in rows:
        r["uploads"] = _n(r["uploads"])
    return rows


def report_uploads_per_user() -> list:
    """Report 2: how many reports each user uploaded (most active first)."""
    query = """
        SELECT u.full_name, u.email, COUNT(r.report_id) AS uploads,
               MAX(r.uploaded_at) AS last_upload
        FROM users u
        LEFT JOIN reports r ON r.user_id = u.user_id
        GROUP BY u.user_id, u.full_name, u.email
        ORDER BY uploads DESC, u.full_name
    """
    with _cursor() as (conn, cur):
        cur.execute(query)
        rows = cur.fetchall()
    for r in rows:
        r["uploads"] = _n(r["uploads"])
    return rows


def report_abnormal_markers() -> list:
    """Report 3: which markers are flagged most, split into High vs Low."""
    query = """
        SELECT marker_name,
               SUM(status = 'High') AS high_count,
               SUM(status = 'Low')  AS low_count,
               COUNT(*)             AS total_flagged
        FROM report_markers
        WHERE status <> 'Normal'
        GROUP BY marker_name
        ORDER BY total_flagged DESC, marker_name
    """
    with _cursor() as (conn, cur):
        cur.execute(query)
        rows = cur.fetchall()
    for r in rows:
        for k in ("high_count", "low_count", "total_flagged"):
            r[k] = _n(r[k])
    return rows


def report_severity_overall() -> list:
    """Report 4: Normal / Mild / Significant totals across every marker."""
    query = """
        SELECT severity, COUNT(*) AS count
        FROM report_markers
        GROUP BY severity
    """
    with _cursor() as (conn, cur):
        cur.execute(query)
        rows = cur.fetchall()
    order = {"Normal": 0, "Mild": 1, "Significant": 2}
    rows.sort(key=lambda r: order.get(r["severity"], 9))
    for r in rows:
        r["count"] = _n(r["count"])
    return rows


def report_severity_per_marker() -> list:
    """Report 4: severity breakdown for each individual marker."""
    query = """
        SELECT marker_name,
               SUM(severity = 'Normal')      AS normal,
               SUM(severity = 'Mild')        AS mild,
               SUM(severity = 'Significant') AS significant
        FROM report_markers
        GROUP BY marker_name
        ORDER BY significant DESC, mild DESC, marker_name
    """
    with _cursor() as (conn, cur):
        cur.execute(query)
        rows = cur.fetchall()
    for r in rows:
        for k in ("normal", "mild", "significant"):
            r[k] = _n(r[k])
    return rows


def report_ai_usage_per_day(days: int = 30) -> list:
    """Report 5: AI summaries / errors / chat questions per day (from the log)."""
    query = """
        SELECT DATE(created_at) AS day, action, COUNT(*) AS count
        FROM activity_logs
        WHERE action IN ('ai_summary', 'ai_error', 'chat')
          AND created_at >= CURDATE() - INTERVAL %s DAY
        GROUP BY DATE(created_at), action
        ORDER BY day
    """
    with _cursor() as (conn, cur):
        cur.execute(query, (int(days),))
        rows = cur.fetchall()
    for r in rows:
        r["count"] = _n(r["count"])
    return rows


def report_recent_ai_errors(limit: int = 20) -> list:
    """Report 5 / System health: the latest failed AI calls."""
    query = """
        SELECT a.created_at, COALESCE(u.email, '(deleted user)') AS email, a.details
        FROM activity_logs a
        LEFT JOIN users u ON u.user_id = a.user_id
        WHERE a.action = 'ai_error'
        ORDER BY a.created_at DESC, a.log_id DESC
        LIMIT %s
    """
    with _cursor() as (conn, cur):
        cur.execute(query, (int(limit),))
        return cur.fetchall()


# ============================================================================
# ============================================================================
#              VERSION 3: PROFILE, DELETE MY REPORT, ALERTS, REMINDERS
# ============================================================================
# ============================================================================
# PRIVACY NOTE (viva talking point): gender and date_of_birth are personal
# data. The admin functions above select explicit column lists that do NOT
# include them, so an admin can never see them. Only the owner reads them,
# through get_user_profile() with their own user_id.
# ============================================================================

# ---------------------------------------------------------------------------
# Profile (gender, date of birth, reminder interval)
# ---------------------------------------------------------------------------

def get_user_profile(user_id: int) -> dict:
    """
    Return {"gender": "male"/"female"/"other"/None,
            "date_of_birth": date/None,
            "reminder_days": int}  for one user.
    """
    query = "SELECT gender, date_of_birth, reminder_days FROM users WHERE user_id = %s"
    with _cursor() as (conn, cur):
        cur.execute(query, (user_id,))
        row = cur.fetchone()
    if not row:
        return {"gender": None, "date_of_birth": None, "reminder_days": 90}
    return {
        "gender": row["gender"],
        "date_of_birth": row["date_of_birth"],
        "reminder_days": _n(row["reminder_days"]),
    }


def update_user_profile(user_id: int, gender, date_of_birth, reminder_days: int) -> None:
    """
    Save the profile page. `gender` may be None (= "prefer not to say"),
    `date_of_birth` may be None, and reminder_days 0 switches reminders off.
    Values are validated here as well as in the UI, because the database
    layer should never trust the caller.
    """
    if gender not in (None, "male", "female", "other"):
        raise DatabaseError("Gender must be male, female, other, or left empty.")
    if int(reminder_days) < 0 or int(reminder_days) > 730:
        raise DatabaseError("Reminder interval must be between 0 and 730 days.")
    query = """
        UPDATE users
        SET gender = %s, date_of_birth = %s, reminder_days = %s
        WHERE user_id = %s
    """
    with _cursor() as (conn, cur):
        cur.execute(query, (gender, date_of_birth, int(reminder_days), user_id))


# ---------------------------------------------------------------------------
# Delete MY report
# ---------------------------------------------------------------------------

def delete_user_report(user_id: int, report_id: int) -> bool:
    """
    Let a user delete ONE of THEIR OWN reports.

    SECURITY (important viva point): the WHERE clause checks BOTH report_id
    AND user_id. Without the user_id check, a user could type someone else's
    report number and delete it -- a classic "insecure direct object
    reference" bug. Because of this check, a stranger's report simply matches
    zero rows.

    The report's markers and AI summary disappear with it (ON DELETE CASCADE).

    Returns:
        True if a report was deleted, False if nothing matched.
    """
    with _cursor() as (conn, cur):
        cur.execute("DELETE FROM reports WHERE report_id = %s AND user_id = %s",
                    (report_id, user_id))
        return cur.rowcount > 0


# ---------------------------------------------------------------------------
# Data for the alerts engine (alerts.py)
# ---------------------------------------------------------------------------

def get_recent_marker_history(user_id: int, report_limit: int = 3) -> list:
    """
    Markers from the user's most recent `report_limit` reports, newest first.
    Each row also carries report_id and uploaded_at, so alerts.py can compare
    one report with the previous one.
    """
    ids = [r["report_id"] for r in get_user_reports(user_id)[: int(report_limit)]]
    if not ids:
        return []
    placeholders = ", ".join(["%s"] * len(ids))
    query = f"""
        SELECT r.report_id, r.uploaded_at, rm.marker_name, rm.value,
               rm.normal_low, rm.normal_high, rm.status, rm.severity
        FROM report_markers rm
        JOIN reports r ON r.report_id = rm.report_id
        WHERE r.report_id IN ({placeholders})
        ORDER BY r.uploaded_at DESC, r.report_id DESC, rm.marker_name
    """
    with _cursor() as (conn, cur):
        cur.execute(query, tuple(ids))
        return cur.fetchall()


# ---------------------------------------------------------------------------
# Email reminders (used by send_reminders.py)
# ---------------------------------------------------------------------------

def get_users_due_for_reminder() -> list:
    """
    Active users whose last report is older than THEIR OWN reminder_days
    setting, and who have not already been emailed within that same period.
    Users with reminders switched off (0) or with no reports are skipped.
    """
    query = """
        SELECT u.user_id, u.full_name, u.email, u.reminder_days,
               MAX(r.uploaded_at) AS last_upload
        FROM users u
        JOIN reports r ON r.user_id = u.user_id
        WHERE u.is_active = 1 AND u.reminder_days > 0
        GROUP BY u.user_id, u.full_name, u.email, u.reminder_days, u.last_reminder_sent
        HAVING MAX(r.uploaded_at) <= NOW() - INTERVAL u.reminder_days DAY
           AND (u.last_reminder_sent IS NULL
                OR u.last_reminder_sent <= NOW() - INTERVAL u.reminder_days DAY)
        ORDER BY last_upload
    """
    with _cursor() as (conn, cur):
        cur.execute(query)
        return cur.fetchall()


def mark_reminder_sent(user_id: int) -> None:
    """Remember that we just emailed this user (prevents daily repeats)."""
    with _cursor() as (conn, cur):
        cur.execute("UPDATE users SET last_reminder_sent = NOW() WHERE user_id = %s", (user_id,))


def update_user_profile(user_id: int, gender, date_of_birth, reminder_days: int) -> None:
    query = "UPDATE users SET gender = %s, date_of_birth = %s, reminder_days = %s WHERE user_id = %s"
    with _cursor() as (conn, cur):
        cur.execute(query, (gender, date_of_birth, reminder_days, user_id))


def get_user_report_markers(user_id: int, report_id: int) -> list:
    """Markers of one report, only if it belongs to this user."""
    query = """
        SELECT rm.marker_name, rm.value, rm.unit, rm.normal_low, rm.normal_high,
               rm.status, rm.severity
        FROM report_markers rm
        JOIN reports r ON r.report_id = rm.report_id
        WHERE r.report_id = %s AND r.user_id = %s
        ORDER BY rm.marker_name
    """
    with _cursor() as (conn, cur):
        cur.execute(query, (report_id, user_id))
        return cur.fetchall()


def get_user_report_summary(user_id: int, report_id: int):
    """Saved AI summary text for one report (owner only), or None."""
    query = """
        SELECT s.summary_text
        FROM ai_summaries s
        JOIN reports r ON r.report_id = s.report_id
        WHERE s.report_id = %s AND r.user_id = %s
        ORDER BY s.summary_id DESC
        LIMIT 1
    """
    with _cursor() as (conn, cur):
        cur.execute(query, (report_id, user_id))
        row = cur.fetchone()
        return row["summary_text"] if row else None


def save_chat(user_id: int, report_id, question: str, answer: str) -> None:
    """Save one Q&A. report_id=None means a general question (no PDF)."""
    query = """
        INSERT INTO chat_messages (user_id, report_id, question, answer)
        VALUES (%s, %s, %s, %s)
    """
    with _cursor() as (conn, cur):
        cur.execute(query, (user_id, report_id, question, answer))


def get_user_chat(user_id: int) -> list:
    query = ("SELECT c.message_id, c.report_id, c.role, c.content, c.created_at, r.file_name "
             "FROM chat_messages c LEFT JOIN reports r ON r.report_id = c.report_id "
             "WHERE c.user_id = %s ORDER BY c.created_at ASC, c.message_id ASC")
    with _cursor() as (conn, cur):
        cur.execute(query, (user_id,))
        return cur.fetchall()


def delete_user_chat(user_id: int) -> None:
    with _cursor() as (conn, cur):
        cur.execute("DELETE FROM chat_messages WHERE user_id = %s", (user_id,))

def get_chat_history(user_id: int, report_id=None, general_only: bool = False) -> list:
    """
    Oldest first. No filter -> everything.
    report_id=<id> -> only that report. general_only=True -> only no-PDF chats.
    """
    query = """
        SELECT c.chat_id, c.report_id, c.question, c.answer, c.created_at,
               r.file_name
        FROM chat_messages c
        LEFT JOIN reports r ON r.report_id = c.report_id
        WHERE c.user_id = %s
    """
    params = [user_id]
    if general_only:
        query += " AND c.report_id IS NULL"
    elif report_id is not None:
        query += " AND c.report_id = %s"
        params.append(report_id)
    query += " ORDER BY c.created_at ASC, c.chat_id ASC"
    with _cursor() as (conn, cur):
        cur.execute(query, tuple(params))
        return cur.fetchall()


def get_chat_filter_options(user_id: int) -> dict:
    """Counts used to build the 'Show' dropdown."""
    with _cursor() as (conn, cur):
        cur.execute("SELECT COUNT(*) AS n FROM chat_messages WHERE user_id = %s", (user_id,))
        total = cur.fetchone()["n"]
        cur.execute(
            "SELECT COUNT(*) AS n FROM chat_messages WHERE user_id = %s AND report_id IS NULL",
            (user_id,),
        )
        general = cur.fetchone()["n"]
        cur.execute(
            """SELECT r.report_id, r.file_name, COUNT(*) AS n
               FROM chat_messages c JOIN reports r ON r.report_id = c.report_id
               WHERE c.user_id = %s
               GROUP BY r.report_id, r.file_name
               ORDER BY MAX(c.created_at) DESC""",
            (user_id,),
        )
        per_report = cur.fetchall()
    return {"total": total, "general": general, "per_report": per_report}


# ============================================================================
# CHAT HISTORY
# ============================================================================
def save_chat_message(user_id: int, role: str, content: str, report_id=None) -> None:
    """Save one chat message. report_id=None means a general question (no PDF)."""
    query = """
        INSERT INTO chat_messages (user_id, report_id, role, content)
        VALUES (%s, %s, %s, %s)
    """
    with _cursor() as (conn, cur):
        cur.execute(query, (user_id, report_id, role, content))


def get_chat_messages(user_id: int, report_id=None, general_only: bool = False) -> list:
    """All of a user's chat messages, oldest first, with the report's file name (if any)."""
    query = """
        SELECT c.message_id, c.report_id, c.role, c.content, c.created_at,
               r.file_name
        FROM chat_messages c
        LEFT JOIN reports r ON r.report_id = c.report_id
        WHERE c.user_id = %s
    """
    params = [user_id]
    if general_only:
        query += " AND c.report_id IS NULL"
    elif report_id is not None:
        query += " AND c.report_id = %s"
        params.append(report_id)
    query += " ORDER BY c.created_at ASC, c.message_id ASC"
    with _cursor() as (conn, cur):
        cur.execute(query, tuple(params))
        return cur.fetchall()