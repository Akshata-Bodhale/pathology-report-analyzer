"""
alerts.py   (NEW in v3)
-------------------------------------------------------------------------
Works out which ALERTS and REMINDERS to show a user. It reads their saved
data and applies plain, explainable rules -- no AI involved, so the same
data always gives the same alerts.

    get_alerts(user_id)  ->  list of alert dicts, most important first:
        {"level": "error" | "warning" | "info" | "success",
         "title": "...", "message": "..."}

THE RULES (each is easy to explain)
    1. No reports yet                      -> info:    upload your first one
    2. Re-test reminder overdue / due soon -> warning / info
    3. Latest report has Significant flags -> error:   discuss with a doctor
    4. Same marker out of range in 2+ reports in a row (streak)
                                           -> warning, saying whether it is
                                              moving closer to or further from
                                              the normal range
    5. Newly out of range                  -> warning
    6. Was out of range, now normal        -> success (good news too!)
    7. Profile incomplete                  -> info:    add gender / birth date
    8. Under 18                            -> warning: adult ranges don't apply

WORDING RULE: alerts only describe the numbers ("Glucose has been High in
your last 3 reports"). They never diagnose and never name a disease.
-------------------------------------------------------------------------
"""

from datetime import date, datetime

import db

LEVEL_ORDER = {"error": 0, "warning": 1, "info": 2, "success": 3}
DUE_SOON_DAYS = 7          # "re-test due soon" window before the reminder date
STREAK_REPORTS = 3         # how many recent reports we look back through


# ----------------------------------------------------------------------------
# helpers
# ----------------------------------------------------------------------------
def calculate_age(date_of_birth, today=None):
    """Whole years between date_of_birth and today (None if no birth date)."""
    if not date_of_birth:
        return None
    today = today or date.today()
    years = today.year - date_of_birth.year
    # not had this year's birthday yet -> one year less
    if (today.month, today.day) < (date_of_birth.month, date_of_birth.day):
        years -= 1
    return years


def _alert(level, title, message):
    return {"level": level, "title": title, "message": message}


def _distance_outside_range(row) -> float:
    """How far a value sits outside its normal range (0 if it is inside)."""
    value, low, high = float(row["value"]), float(row["normal_low"]), float(row["normal_high"])
    if row["status"] == "High":
        return value - high
    if row["status"] == "Low":
        return low - value
    return 0.0


def _num(x) -> str:
    """12500.0 -> '12,500', 4.80 -> '4.8'."""
    v = float(x)
    return f"{int(v):,}" if v == int(v) else f"{v:,.2f}".rstrip("0").rstrip(".")


def _days_since(moment, now=None) -> int:
    now = now or datetime.now()
    return max((now - moment).days, 0)


# ----------------------------------------------------------------------------
# the rules
# ----------------------------------------------------------------------------
def _reminder_alerts(reports, profile, now):
    if not reports:
        return [_alert("info", "Upload your first report",
                       "Once you upload a blood test report, you'll see your results, "
                       "AI explanations and trends here.")]

    interval = profile["reminder_days"]
    if interval <= 0:                      # reminders switched off
        return []

    last_upload = reports[0]["uploaded_at"]
    days = _days_since(last_upload, now)
    if days >= interval:
        return [_alert("warning", "Time for a new blood test?",
                       f"Your last report was uploaded {days} days ago, and your reminder "
                       f"is set to every {interval} days. Ask your doctor when to re-test, "
                       f"then upload the new report to keep your trends up to date.")]
    if interval - days <= DUE_SOON_DAYS:
        return [_alert("info", "Re-test coming up",
                       f"Your next re-test reminder is in {interval - days} day(s) "
                       f"(your last report was {days} days ago).")]
    return []


def _history_alerts(history):
    """Rules 3-6: look at the last few reports' markers."""
    if not history:
        return []

    # group rows: {report_id: {marker_name: row}}, keeping newest-first order
    order, by_report = [], {}
    for row in history:
        rid = row["report_id"]
        if rid not in by_report:
            by_report[rid] = {}
            order.append(rid)
        by_report[rid][row["marker_name"]] = row

    latest = by_report[order[0]]
    previous = by_report[order[1]] if len(order) > 1 else {}
    alerts = []

    # Rule 3: significant flags in the latest report
    significant = [m for m in latest.values() if m["severity"] == "Significant"]
    if significant:
        names = ", ".join(sorted(m["marker_name"] for m in significant))
        alerts.append(_alert(
            "error", f"{len(significant)} value(s) far outside the normal range",
            f"In your latest report: {names}. These are significantly out of range, so it "
            f"is worth discussing this report with a doctor."))

    for name, row in sorted(latest.items()):
        out_now = row["status"] != "Normal"
        prev = previous.get(name)

        if out_now:
            # count how many reports IN A ROW had this marker with the same status
            streak = 1
            for rid in order[1:]:
                older = by_report[rid].get(name)
                if older and older["status"] == row["status"]:
                    streak += 1
                else:
                    break

            if streak >= 2:                                       # Rule 4
                trend = ""
                if prev and prev["status"] == row["status"]:
                    d_now, d_prev = _distance_outside_range(row), _distance_outside_range(prev)
                    if d_now > d_prev:
                        trend = (f" and it is moving further from the normal range "
                                 f"({_num(prev['value'])} -> {_num(row['value'])}).")
                    elif d_now < d_prev:
                        trend = (f" but it is moving closer to the normal range "
                                 f"({_num(prev['value'])} -> {_num(row['value'])}).")
                    else:
                        trend = "."
                alerts.append(_alert(
                    "warning", f"{name} has been {row['status']} {streak} reports in a row",
                    f"Latest value: {_num(row['value'])} (normal {_num(row['normal_low'])}"
                    f"-{_num(row['normal_high'])}){trend or '.'}"))
            elif prev and prev["status"] == "Normal":             # Rule 5
                alerts.append(_alert(
                    "warning", f"{name} is newly out of range",
                    f"It is {row['status']} in your latest report "
                    f"({_num(row['value'])}) but was within range in the one before."))
        elif prev and prev["status"] != "Normal":                 # Rule 6
            alerts.append(_alert(
                "success", f"{name} is back within range",
                f"It was {prev['status']} ({_num(prev['value'])}) and is now "
                f"{_num(row['value'])}. Nice progress!"))
    return alerts


def _profile_alerts(profile):
    alerts = []
    if profile["gender"] is None or profile["date_of_birth"] is None:
        alerts.append(_alert(
            "info", "Complete your profile",
            "Add your gender and date of birth on the My Profile page. Gender lets the app "
            "use the right reference ranges for some markers."))
    age = calculate_age(profile["date_of_birth"])
    if age is not None and age < 18:
        alerts.append(_alert(
            "warning", "Adult reference ranges are being used",
            "This app's reference ranges are for adults. For anyone under 18 the normal "
            "ranges are different, so please rely on your doctor or the lab's printed ranges."))
    return alerts


# ----------------------------------------------------------------------------
# public entry point
# ----------------------------------------------------------------------------
def get_alerts(user_id: int, now=None) -> list:
    """
    All alerts for one user, sorted error -> warning -> info -> success.
    May raise db.DatabaseError; the caller (app.py) catches it.
    """
    now = now or datetime.now()
    profile = db.get_user_profile(user_id)
    reports = db.get_user_reports(user_id)
    history = db.get_recent_marker_history(user_id, STREAK_REPORTS)

    alerts = []
    alerts += _reminder_alerts(reports, profile, now)
    alerts += _history_alerts(history)
    alerts += _profile_alerts(profile)
    alerts.sort(key=lambda a: LEVEL_ORDER[a["level"]])   # stable: keeps rule order inside a level
    return alerts


def count_attention(alerts: list) -> int:
    """How many alerts deserve a badge in the sidebar (errors + warnings)."""
    return sum(1 for a in alerts if a["level"] in ("error", "warning"))

def compare_reports(markers_old: list, markers_new: list) -> dict:
    """
    Compare two reports marker-by-marker.
 
    Verdict rules (easy to explain in a viva):
      - inside the normal range in BOTH reports      -> "Normal in both"
      - closer to the normal range than before       -> "Improved"
      - further from the normal range than before    -> "Worse"
      - same distance outside the range              -> "No change"
    Only describes numbers - never diagnoses.
 
    Returns {"rows": [...], "only_old": [names], "only_new": [names],
             "improved": n, "worse": n, "same": n}
    """
    old = {m["marker_name"]: m for m in markers_old}
    new = {m["marker_name"]: m for m in markers_new}
 
    rows, improved, worse, same = [], 0, 0, 0
    for name in sorted(set(old) & set(new)):
        a, b = old[name], new[name]
        va, vb = float(a["value"]), float(b["value"])
        da, db_ = _distance_outside_range(a), _distance_outside_range(b)
 
        if da == 0 and db_ == 0:
            verdict = "Normal in both"
            same += 1
        elif db_ < da:
            verdict = "Improved"
            improved += 1
        elif db_ > da:
            verdict = "Worse"
            worse += 1
        else:
            verdict = "No change"
            same += 1
 
        change = vb - va
        pct = (change / va * 100) if va else 0.0
        arrow = "↑" if change > 0 else ("↓" if change < 0 else "→")
        rows.append({
            "Marker": name,
            "Unit": b["unit"],
            "Earlier": _num(va),
            "Later": _num(vb),
            "Change": f"{arrow} {_num(abs(change))} ({pct:+.1f}%)",
            "Status": f"{a['status']} → {b['status']}",
            "Result": verdict,
        })
 
    return {
        "rows": rows,
        "only_old": sorted(set(old) - set(new)),
        "only_new": sorted(set(new) - set(old)),
        "improved": improved, "worse": worse, "same": same,
    }
 