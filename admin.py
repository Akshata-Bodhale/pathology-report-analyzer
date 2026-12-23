"""
admin.py
-------------------------------------------------------------------------
The whole ADMIN PANEL lives in this one file. app.py only does:

        import admin
        ...
        admin.render_admin_page()      # when the admin picks "Admin Panel"

TABS INSIDE THE PANEL
    1. Dashboard       KPI cards + 4 charts
    2. Users           search, activate/deactivate, promote/demote, delete
    3. Uploads         every uploaded report (metadata only) + delete
    4. Activity Log    filterable audit trail
    5. Reports         the 5 admin reports (table + chart + CSV download)
    6. System Health   DB status, Groq key, model name, recent AI errors

SECURITY DESIGN (viva talking points)
    * ROLE-BASED ACCESS CONTROL (RBAC): users.role is 'user' or 'admin'.
    * require_admin() asks the DATABASE every time the page renders. We do
      not trust st.session_state alone, because a session can be stale: if
      an admin is demoted or deactivated, they lose access immediately.
    * PRIVACY: nothing here ever reads reports.raw_text. Admins see counts
      and file names, never a user's medical text.
    * SELF-PROTECTION: an admin cannot deactivate, demote or delete their
      own account, and the last active admin can never be removed. This
      stops anyone locking everybody out by accident.
    * AUDIT TRAIL: every admin action is written to activity_logs.
-------------------------------------------------------------------------
"""

import os

import pandas as pd
import streamlit as st

import db
import llm_service


# ============================================================================
# SMALL HELPERS
# ============================================================================
def require_admin() -> bool:
    """
    True only if the logged-in user is CURRENTLY an active admin according
    to the database (not just according to session_state).
    """
    user_id = st.session_state.get("user_id")
    if user_id is None:
        return False
    try:
        return db.get_user_role(user_id) == "admin"
    except db.DatabaseError:
        return False


def _df(rows: list) -> pd.DataFrame:
    """List of dicts (from db.py) -> DataFrame (empty DataFrame if no rows)."""
    return pd.DataFrame(rows) if rows else pd.DataFrame()


def _csv_button(df: pd.DataFrame, filename: str, key: str, label: str = "⬇️ Download CSV"):
    """One-line CSV download button for any table."""
    if df is None or df.empty:
        return
    st.download_button(
        label=label,
        data=df.to_csv(index=False).encode("utf-8"),
        file_name=filename,
        mime="text/csv",
        key=key,
    )


def _fmt_dates(df: pd.DataFrame, cols: list) -> pd.DataFrame:
    """Make datetime columns look tidy (YYYY-MM-DD HH:MM) in tables."""
    df = df.copy()
    for c in cols:
        if c in df.columns:
            df[c] = pd.to_datetime(df[c]).dt.strftime("%Y-%m-%d %H:%M").fillna("—")
    return df


def _day_index(df: pd.DataFrame, col: str = "day") -> pd.DataFrame:
    """Use the 'day' column as a proper date index so charts show dates."""
    df = df.copy()
    df[col] = pd.to_datetime(df[col])
    return df.set_index(col)


# ============================================================================
# MAIN ENTRY POINT (called from app.py)
# ============================================================================
def render_admin_page():
    if not require_admin():
        st.error("🚫 You do not have permission to view this page.")
        return

    st.header("🛠️ Admin Panel")
    st.caption("Counts and metadata only — admins cannot read users' report text.")

    tabs = st.tabs([
        "📊 Dashboard", "👥 Users", "📄 Uploads",
        "🧾 Activity Log", "📑 Reports", "🩺 System Health",
    ])

    # Each tab is wrapped so one failing query shows a friendly message
    # instead of taking down the whole panel.
    renderers = [
        render_dashboard_tab, render_users_tab, render_uploads_tab,
        render_activity_tab, render_reports_tab, render_health_tab,
    ]
    for tab, renderer in zip(tabs, renderers):
        with tab:
            try:
                renderer()
            except db.DatabaseError as exc:
                st.error(f"⚠️ Database problem: {exc}")


# ============================================================================
# TAB 1: DASHBOARD
# ============================================================================
def render_dashboard_tab():
    stats = db.get_dashboard_stats()

    c1, c2, c3 = st.columns(3)
    c1.metric("Total users", stats["total_users"])
    c2.metric("Total reports", stats["total_reports"])
    c3.metric("Reports today", stats["reports_today"])

    c4, c5, c6 = st.columns(3)
    c4.metric("Flagged markers (all time)", stats["total_flagged"])
    c5.metric("AI summaries generated", stats["ai_summaries"])
    c6.metric("Active users (7 days)", stats["active_users_7d"])

    st.divider()

    left, right = st.columns(2)
    with left:
        st.subheader("Uploads per day (30 days)")
        uploads = _df(db.report_uploads_per_day(30))
        if uploads.empty:
            st.info("No uploads in the last 30 days.")
        else:
            st.line_chart(_day_index(uploads)["uploads"])
    with right:
        st.subheader("New registrations per day (30 days)")
        regs = _df(db.report_registrations_per_day(30))
        if regs.empty:
            st.info("No new users in the last 30 days.")
        else:
            st.line_chart(_day_index(regs)["new_users"])

    left, right = st.columns(2)
    with left:
        st.subheader("Top abnormal markers")
        ab = _df(db.report_abnormal_markers())
        if ab.empty:
            st.info("No abnormal markers recorded yet.")
        else:
            st.bar_chart(ab.head(8).set_index("marker_name")["total_flagged"])
    with right:
        st.subheader("Severity split")
        sev = _df(db.report_severity_overall())
        if sev.empty:
            st.info("No markers recorded yet.")
        else:
            st.bar_chart(sev.set_index("severity")["count"])


# ============================================================================
# TAB 2: USER MANAGEMENT
# ============================================================================
def render_users_tab():
    me = st.session_state.user_id

    search = st.text_input("Search by name or email", key="admin_user_search")
    users = db.get_all_users(search)
    if not users:
        st.info("No users match that search.")
        return

    df = _fmt_dates(_df(users), ["created_at", "last_login"])
    st.dataframe(df, width="stretch", hide_index=True)
    _csv_button(df, "users.csv", "dl_users")

    st.divider()
    st.subheader("Manage a user")

    by_id = {u["user_id"]: u for u in users}
    chosen_id = st.selectbox(
        "Select user",
        options=list(by_id.keys()),
        format_func=lambda uid: f"{by_id[uid]['full_name']} ({by_id[uid]['email']}) — "
                                f"{by_id[uid]['role']}, "
                                f"{'active' if by_id[uid]['is_active'] else 'DISABLED'}",
        key="admin_user_select",
    )
    target = by_id[chosen_id]
    is_self = chosen_id == me

    if is_self:
        st.info("This is your own account — you can't deactivate, demote or delete yourself.")
        return

    # Guard: never remove the last active admin.
    last_admin = target["role"] == "admin" and target["is_active"] and db.count_admins() <= 1

    col1, col2 = st.columns(2)

    # ---- activate / deactivate -------------------------------------------
    with col1:
        if target["is_active"]:
            if st.button("🚫 Deactivate account", width="stretch", disabled=last_admin):
                db.set_user_active(chosen_id, False)
                db.log_activity(me, "admin_deactivate_user", target["email"])
                st.success(f"{target['email']} deactivated.")
                st.rerun()
        else:
            if st.button("✅ Activate account", width="stretch"):
                db.set_user_active(chosen_id, True)
                db.log_activity(me, "admin_activate_user", target["email"])
                st.success(f"{target['email']} activated.")
                st.rerun()

    # ---- promote / demote -------------------------------------------------
    with col2:
        if target["role"] == "user":
            if st.button("⬆️ Make admin", width="stretch"):
                db.set_user_role(chosen_id, "admin")
                db.log_activity(me, "admin_set_role", f"{target['email']} -> admin")
                st.success(f"{target['email']} is now an admin.")
                st.rerun()
        else:
            if st.button("⬇️ Make regular user", width="stretch", disabled=last_admin):
                db.set_user_role(chosen_id, "user")
                db.log_activity(me, "admin_set_role", f"{target['email']} -> user")
                st.success(f"{target['email']} is now a regular user.")
                st.rerun()

    if last_admin:
        st.caption("⚠️ This is the last active admin, so it can't be disabled or demoted.")

    # ---- delete (with confirmation) --------------------------------------
    with st.expander("🗑️ Delete this user permanently"):
        st.warning(
            "This deletes the user AND all of their reports, markers and AI "
            "summaries. It cannot be undone."
        )
        confirm = st.checkbox(f"Yes, permanently delete {target['email']}", key="admin_del_user_ok")
        if st.button("Delete user", type="primary", disabled=(not confirm or last_admin)):
            db.delete_user(chosen_id)
            db.log_activity(me, "admin_delete_user", target["email"])
            st.success("User deleted.")
            st.rerun()


# ============================================================================
# TAB 3: UPLOADS
# ============================================================================
def render_uploads_tab():
    search = st.text_input("Search by file name, user name or email", key="admin_upload_search")
    reports = db.get_all_reports(search)
    if not reports:
        st.info("No reports found.")
        return

    df = _fmt_dates(_df(reports), ["uploaded_at"])
    st.dataframe(df, width="stretch", hide_index=True)
    _csv_button(df, "uploads.csv", "dl_uploads")

    with st.expander("🗑️ Delete a report"):
        by_id = {r["report_id"]: r for r in reports}
        rid = st.selectbox(
            "Select report",
            options=list(by_id.keys()),
            format_func=lambda i: f"#{i} — {by_id[i]['file_name']} ({by_id[i]['email']})",
            key="admin_report_select",
        )
        confirm = st.checkbox("Yes, permanently delete this report", key="admin_del_report_ok")
        if st.button("Delete report", type="primary", disabled=not confirm):
            db.delete_report(rid)
            db.log_activity(st.session_state.user_id, "admin_delete_report",
                            f"report #{rid} ({by_id[rid]['file_name']})")
            st.success("Report deleted.")
            st.rerun()


# ============================================================================
# TAB 4: ACTIVITY LOG
# ============================================================================
def render_activity_tab():
    c1, c2, c3 = st.columns([2, 2, 1])
    with c1:
        action = st.selectbox("Action", ["All"] + db.get_distinct_actions(), key="admin_log_action")
    with c2:
        email = st.text_input("User email contains", key="admin_log_email")
    with c3:
        limit = st.selectbox("Rows", [100, 250, 500, 1000], index=1, key="admin_log_limit")

    rows = db.get_activity_logs("" if action == "All" else action, email, limit)
    if not rows:
        st.info("No activity matches these filters.")
        return
    df = _fmt_dates(_df(rows), ["created_at"])
    st.dataframe(df, width="stretch", hide_index=True)
    _csv_button(df, "activity_log.csv", "dl_log")


# ============================================================================
# TAB 5: THE 5 ADMIN REPORTS
# ============================================================================
REPORT_NAMES = [
    "1. User Registration & Activity",
    "2. Report Upload Summary",
    "3. Abnormal Markers",
    "4. Severity Distribution",
    "5. AI Usage & Errors",
]


def render_reports_tab():
    choice = st.selectbox("Choose a report", REPORT_NAMES, key="admin_report_choice")
    st.divider()
    {
        REPORT_NAMES[0]: report_1_users,
        REPORT_NAMES[1]: report_2_uploads,
        REPORT_NAMES[2]: report_3_abnormal,
        REPORT_NAMES[3]: report_4_severity,
        REPORT_NAMES[4]: report_5_ai,
    }[choice]()


def report_1_users():
    st.subheader("User Registration & Activity Report")
    days = st.slider("Registration window (days)", 7, 180, 30, key="r1_days")

    users = db.get_all_users("")
    udf = _df(users)
    if udf.empty:
        st.info("No users yet.")
        return

    active = int(udf["is_active"].sum())
    c1, c2, c3 = st.columns(3)
    c1.metric("Total users", len(udf))
    c2.metric("Active accounts", active)
    c3.metric("Inactive accounts", len(udf) - active)

    regs = _df(db.report_registrations_per_day(days))
    st.markdown("**New users over time**")
    if regs.empty:
        st.info("No registrations in this window.")
    else:
        st.line_chart(_day_index(regs)["new_users"])

    st.markdown("**All users — last login & activity**")
    table = _fmt_dates(udf, ["created_at", "last_login"])
    st.dataframe(table, width="stretch", hide_index=True)
    _csv_button(table, "report1_user_activity.csv", "dl_r1")


def report_2_uploads():
    st.subheader("Report Upload Summary")
    view = st.radio("Group by", ["Per day", "Per week", "Per user"], horizontal=True, key="r2_view")

    if view == "Per user":
        df = _df(db.report_uploads_per_user())
        if df.empty:
            st.info("No users yet.")
            return
        st.bar_chart(df.set_index("full_name")["uploads"])
        table = _fmt_dates(df, ["last_upload"])
        st.dataframe(table, width="stretch", hide_index=True)
        _csv_button(table, "report2_uploads_per_user.csv", "dl_r2u")
        return

    days = st.slider("Window (days)", 7, 365, 60, key="r2_days")
    df = _df(db.report_uploads_per_day(days))
    if df.empty:
        st.info("No uploads in this window.")
        return
    df = _day_index(df)
    if view == "Per week":
        df = df.resample("W").sum()          # add up each week's uploads
        df.index.name = "week_ending"
    st.bar_chart(df["uploads"])
    out = df.reset_index()
    out.iloc[:, 0] = out.iloc[:, 0].dt.strftime("%Y-%m-%d")
    st.dataframe(out, width="stretch", hide_index=True)
    _csv_button(out, f"report2_uploads_{view.lower().replace(' ', '_')}.csv", "dl_r2")


def report_3_abnormal():
    st.subheader("Abnormal Markers Report")
    df = _df(db.report_abnormal_markers())
    if df.empty:
        st.info("No abnormal markers recorded yet.")
        return
    c1, c2, c3 = st.columns(3)
    c1.metric("Total flagged values", int(df["total_flagged"].sum()))
    c2.metric("High", int(df["high_count"].sum()))
    c3.metric("Low", int(df["low_count"].sum()))
    st.bar_chart(df.set_index("marker_name")[["high_count", "low_count"]])
    st.dataframe(df, width="stretch", hide_index=True)
    _csv_button(df, "report3_abnormal_markers.csv", "dl_r3")


def report_4_severity():
    st.subheader("Severity Distribution Report")
    overall = _df(db.report_severity_overall())
    if overall.empty:
        st.info("No markers recorded yet.")
        return

    st.markdown("**Overall (every marker ever recorded)**")
    st.bar_chart(overall.set_index("severity")["count"])
    st.dataframe(overall, width="stretch", hide_index=True)

    st.markdown("**Per marker**")
    per = _df(db.report_severity_per_marker())
    st.bar_chart(per.set_index("marker_name")[["normal", "mild", "significant"]])
    st.dataframe(per, width="stretch", hide_index=True)
    _csv_button(per, "report4_severity_per_marker.csv", "dl_r4")


def report_5_ai():
    st.subheader("AI Usage & Error Report")
    days = st.slider("Window (days)", 7, 180, 30, key="r5_days")
    rows = db.report_ai_usage_per_day(days)
    if not rows:
        st.info("No AI activity in this window yet.")
        return

    df = _df(rows)
    pivot = df.pivot_table(index="day", columns="action", values="count",
                           aggfunc="sum", fill_value=0)
    for col in ("ai_summary", "ai_error", "chat"):
        if col not in pivot.columns:
            pivot[col] = 0
    pivot.index = pd.to_datetime(pivot.index)

    summaries, errors, chats = (int(pivot[c].sum()) for c in ("ai_summary", "ai_error", "chat"))
    attempts = summaries + errors
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Summaries generated", summaries)
    c2.metric("Failed AI calls", errors)
    c3.metric("Chat questions", chats)
    c4.metric("Error rate", f"{(errors / attempts * 100):.0f}%" if attempts else "0%")

    st.line_chart(pivot[["ai_summary", "ai_error", "chat"]])

    out = pivot.reset_index()
    out["day"] = out["day"].dt.strftime("%Y-%m-%d")
    out.columns.name = None
    st.dataframe(out, width="stretch", hide_index=True)
    _csv_button(out, "report5_ai_usage.csv", "dl_r5")

    st.markdown("**Recent AI errors**")
    errs = db.report_recent_ai_errors(20)
    if errs:
        st.dataframe(_fmt_dates(_df(errs), ["created_at"]), width="stretch", hide_index=True)
    else:
        st.success("No AI errors recorded.")


# ============================================================================
# TAB 6: SYSTEM HEALTH
# ============================================================================
def render_health_tab():
    c1, c2, c3 = st.columns(3)

    db_ok = db.test_connection()
    c1.metric("Database", "Connected ✅" if db_ok else "DOWN ❌")

    # We only show whether the key EXISTS. The key itself is never displayed.
    key_ok = bool(os.getenv("GROQ_API_KEY"))
    c2.metric("Groq API key", "Set ✅" if key_ok else "Missing ❌")

    c3.metric("AI model", llm_service.GROQ_MODEL)

    st.markdown("**Recent AI failures**")
    errs = db.report_recent_ai_errors(10)
    if errs:
        st.dataframe(_fmt_dates(_df(errs), ["created_at"]), width="stretch", hide_index=True)
        st.caption(
            "A 'model_not_found' error means Groq retired the model — change "
            "GROQ_MODEL in your .env file."
        )
    else:
        st.success("No AI failures recorded.")
