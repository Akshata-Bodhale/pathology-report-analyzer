"""
app.py  (version 4)
-------------------------------------------------------------------------
Streamlit entry point. Run with:  streamlit run app.py

Thin on logic by design: it manages page routing, st.session_state, and
wires the other modules together:

    db / auth / pdf_utils / analysis / conditions / llm_service
    admin / alerts / chat_history / legal_pages / theme

All the visual styling lives in theme.py (and .streamlit/config.toml).
-------------------------------------------------------------------------
"""

import hashlib
import json
import re
from datetime import datetime, date

import pandas as pd
import streamlit as st

import admin
import alerts
import analysis
import auth
import chat_history
import conditions
import help_page
import legal_pages
import llm_service
import pdf_utils
import theme

import db
print("DB FILE:", db.__file__)
print("HAS FN:", hasattr(db, "save_chat_message"))
print([n for n in dir(db) if "chat" in n.lower()])


# ============================================================================
# PAGE CONFIG (must be the first Streamlit call) + global styling
# ============================================================================
st.set_page_config(page_title="Pathology Report Analysis", page_icon="🩸", layout="wide")
theme.inject_css()

MAX_UPLOAD_MB = 5


# ============================================================================
# SESSION STATE
# ----------------------------------------------------------------------------
# Streamlit re-runs this whole script on every click. st.session_state is the
# only thing that survives those re-runs, so anything we must "remember" lives
# there (who is logged in, chat messages, the report currently on screen).
# ============================================================================
def init_session_state():
    defaults = {
        "user_id": None,
        "full_name": None,
        "role": "user",              # 'user' or 'admin' (set at login)
        "chat_history": [],          # follow-up chat about the report on screen
        "general_chat_history": [],  # general health questions (no report)
        "current_report_id": None,
        "current_markers": [],       # ALL parsed markers
        "current_flagged": [],       # only out-of-range markers
        "current_summary": None,     # dict from llm_service.generate_summary()
        "current_raw_text": "",
        "current_file_name": "",
        "current_gender": None,      # gender used for the report on screen
        "upload_notice": None,       # (kind, text) shown under the uploader
    }
    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value


init_session_state()


# ============================================================================
# SMALL HELPERS
# ============================================================================
def is_logged_in() -> bool:
    return st.session_state.user_id is not None


def reset_current_report_state():
    """Forget the report on screen (used on logout / new upload)."""
    st.session_state.current_report_id = None
    st.session_state.current_markers = []
    st.session_state.current_flagged = []
    st.session_state.current_summary = None
    st.session_state.current_raw_text = ""
    st.session_state.current_file_name = ""
    st.session_state.current_gender = None
    st.session_state.chat_history = []
    st.session_state.upload_notice = None


def calc_age(dob) -> int:
    today = date.today()
    return today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))


def password_problem(pw: str):
    """Return an error message if the password is weak, else None."""
    if len(pw) < 8:
        return "Password must be at least 8 characters long."
    if not re.search(r"[A-Za-z]", pw) or not re.search(r"\d", pw):
        return "Password must contain at least one letter and one number."
    return None


def fmt_time(ts, pattern: str = "%Y-%m-%d %H:%M") -> str:
    """Date/time to text, tolerating a missing value."""
    return ts.strftime(pattern) if ts else ""


def show_saved_summary(summary_text):
    """Render a previously saved AI summary (stored as the model's raw JSON text)."""
    if not summary_text:
        st.info("No AI explanation was saved for this report.")
        return
    try:
        data = json.loads(llm_service._strip_code_fences(summary_text))
        for item in data.get("markers", []):
            title = f"{item.get('marker', 'Marker')} — {item.get('status', '')} ({item.get('severity', '')})"
            with st.expander(title):
                st.write(item.get("explanation", ""))
                if item.get("suggestion"):
                    st.markdown(f"**Suggestion:** {item['suggestion']}")
        if data.get("disclaimer"):
            st.caption(f"ℹ️ {data['disclaimer']}")
    except (json.JSONDecodeError, AttributeError):
        st.write(summary_text)


# ============================================================================
# LOGIN / REGISTER SCREEN
# ============================================================================
HERO_HTML = """
<div class="hero">
  <span class="pill">🩺 Informational only · not medical advice</span>
  <h1>Understand your blood report in plain language</h1>
  <p>Upload a pathology PDF and get instant checks against normal ranges,
     a friendly AI explanation, and trends across all your reports.</p>
  <ul>
    <li><span class="ic">🔍</span><div><b>35+ key markers</b><br>Hemoglobin, glucose, cholesterol, liver, thyroid and more.</div></li>
    <li><span class="ic">🤖</span><div><b>AI explanations</b><br>Short, plain-language notes for every flagged value.</div></li>
    <li><span class="ic">📈</span><div><b>Track over time</b><br>See how each marker changes from report to report.</div></li>
  </ul>
</div>
"""


def render_login_form():
    with st.form("login_form"):
        email = st.text_input("Email", placeholder="you@example.com")
        password = st.text_input("Password", type="password")
        submitted = st.form_submit_button("Log in", type="primary", width="stretch")

    if not submitted:
        return
    if not email or not password:
        st.warning("Please enter both an email and a password.")
        return

    try:
        user = db.get_user_by_email(email.strip().lower())
    except db.DatabaseError as exc:
        st.error(f"⚠️ Could not reach the database: {exc}")
        return

    # One generic message, so nobody can discover which emails are registered.
    if user is None or not auth.verify_password(user["password_hash"], password):
        st.error("Invalid email or password.")
    elif not user["is_active"]:
        st.error("🚫 This account has been deactivated. Please contact an administrator.")
    else:
        st.session_state.user_id = user["user_id"]
        st.session_state.full_name = user["full_name"]
        st.session_state.role = user["role"]
        db.update_last_login(user["user_id"])
        db.log_activity(user["user_id"], "login")
        st.rerun()


def render_register_form():
    legal_pages.render_policy_expanders()     # short summary + pop-up with full texts

    with st.form("register_form"):
        full_name = st.text_input("Full name")
        reg_email = st.text_input("Email", key="reg_email")
        sex = st.selectbox("Sex (used to pick the correct reference ranges)", ["Male", "Female"])
        dob = st.date_input("Date of birth", value=date(2000, 1, 1),
                            min_value=date(1900, 1, 1), max_value=date.today())
        reg_password = st.text_input("Password (min 8 characters, letters + numbers)",
                                     type="password", key="reg_password")
        reg_password_confirm = st.text_input("Confirm password", type="password",
                                             key="reg_password_confirm")

        st.markdown("**Consent (all required)**")
        c_age = st.checkbox(legal_pages.CONSENT_AGE_LABEL)
        c_terms = st.checkbox(legal_pages.CONSENT_TERMS_LABEL)
        c_health = st.checkbox(legal_pages.CONSENT_HEALTH_LABEL)
        c_disclaimer = st.checkbox(legal_pages.CONSENT_DISCLAIMER_LABEL)

        reg_submitted = st.form_submit_button("Create account", width="stretch")

    if not reg_submitted:
        return

    pw_issue = password_problem(reg_password) if reg_password else None
    if not full_name or not reg_email or not reg_password:
        st.warning("Please fill in every field.")
    elif reg_password != reg_password_confirm:
        st.warning("Passwords do not match.")
    elif pw_issue:
        st.warning(pw_issue)
    elif calc_age(dob) < 18:
        st.warning("You must be 18 or older to use this app.")
    elif not (c_age and c_terms and c_health and c_disclaimer):
        st.warning("You must tick all four consent boxes to create an account.")
    else:
        try:
            db.register_user(full_name.strip(), reg_email.strip().lower(),
                             auth.hash_password(reg_password), sex, dob,
                             legal_pages.POLICY_VERSION)
            st.success("Account created! Please switch to the Log in tab.")
        except db.DatabaseError as exc:
            st.error(f"⚠️ {exc}")


def render_login_page():
    left, right = st.columns([1.1, 1], gap="large")

    with left:
        st.markdown(HERO_HTML, unsafe_allow_html=True)

    with right:
        st.markdown("<div style='height:1.2rem'></div>", unsafe_allow_html=True)
        with st.container(border=True):
            st.markdown("### Welcome 👋")
            st.caption("Log in to analyze your reports, or create a free account.")
            login_tab, register_tab = st.tabs(["Log in", "Create account"])
            with login_tab:
                render_login_form()
            with register_tab:
                render_register_form()


# ============================================================================
# SIDEBAR
# ============================================================================
PAGE_ICONS = {
    "Upload & Analyze": "📤",
    "History & Trends": "📈",
    "Chat History": "💬",
    "Alerts": "🔔",
    "My Profile": "👤",
    "Help & User Manual": "📘",
    "Admin Panel": "🛠️",
}


def render_sidebar() -> str:
    with st.sidebar:
        st.markdown(theme.brand_html(), unsafe_allow_html=True)
        st.markdown(theme.user_chip_html(st.session_state.full_name, st.session_state.role),
                    unsafe_allow_html=True)

        is_admin = st.session_state.role == "admin"

        # Admins see ONLY the Admin Panel. Regular users see the normal pages.
        # (admin.py ALSO checks the database, so hiding links is convenience,
        # not the real security.)
        if is_admin:
            pages = ["Admin Panel"]
            attention = 0
        else:
            pages = ["Upload & Analyze", "History & Trends", "Chat History",
                     "Alerts", "My Profile", "Help & User Manual"]
            # Count badge next to "Alerts" when something needs attention
            try:
                attention = alerts.count_attention(alerts.get_alerts(st.session_state.user_id))
            except db.DatabaseError:
                attention = 0

        def nav_label(p):
            text = f"{PAGE_ICONS[p]}  {p}"
            return f"{text} ({attention})" if (p == "Alerts" and attention) else text

        page = st.radio("Navigate", pages, label_visibility="collapsed", format_func=nav_label)
        st.divider()

        if st.button("↩️  Logout", width="stretch"):
            db.log_activity(st.session_state.user_id, "logout")
            reset_current_report_state()
            st.session_state.general_chat_history = []
            st.session_state.user_id = None
            st.session_state.full_name = None
            st.session_state.role = "user"
            st.rerun()

        st.caption("⚠️ Informational only. Not a substitute for a doctor.")
    return page


# ============================================================================
# PAGE: UPLOAD & ANALYZE
# ============================================================================
def render_upload_page():
    st.header("Report Analysis & Health Assistant")
 
    with st.container(border=True):
        st.subheader("📄 Upload a report or ask a health question")
        st.caption(
            f"Upload a blood test PDF (max {MAX_UPLOAD_MB} MB) to extract markers, flag "
            "out-of-range values and get an AI explanation - or just type a general "
            "health question below. No report needed for questions."
        )
 
        uploaded_file = st.file_uploader("Choose a PDF report", type=["pdf"])
        if uploaded_file is not None:
            if uploaded_file.name != st.session_state.current_file_name:
                process_uploaded_report(uploaded_file)
            notice = st.session_state.get("upload_notice")
            if notice:
                kind, text = notice
                (st.error if kind == "error" else st.warning)(text)
 
        st.markdown("**— or ask a question —**")
        render_general_qa_section(embedded=True)
 
    if st.session_state.current_report_id is not None:
        render_analysis_results()


def process_uploaded_report(uploaded_file):
    """
    Full pipeline for a new PDF: size check -> duplicate check -> extract text
    -> parse markers (+ is it a blood report?) -> save -> AI explanation.
    Every step shows a friendly message and stops if it fails.
    """
    reset_current_report_state()
    st.session_state.current_file_name = uploaded_file.name
    uid = st.session_state.user_id

    # ---- Step 0a: size limit ---------------------------------------------------
    if uploaded_file.size > MAX_UPLOAD_MB * 1024 * 1024:
        st.session_state.upload_notice = (
            "error",
            f"🚫 This file is {uploaded_file.size / (1024 * 1024):.1f} MB. "
            f"Please upload a PDF smaller than {MAX_UPLOAD_MB} MB.",
        )
        return

    # ---- Step 0b: duplicate check (SHA-256 of the file's bytes) ----------------
    file_hash = hashlib.sha256(uploaded_file.getvalue()).hexdigest()
    try:
        existing = db.get_report_by_hash(uid, file_hash)
    except db.DatabaseError as exc:
        st.session_state.upload_notice = ("error", f"⚠️ Database problem: {exc}")
        return
    if existing:
        when = fmt_time(existing["uploaded_at"]) or "earlier"
        st.session_state.upload_notice = (
            "warning",
            f"⚠️ You already uploaded this exact file ('{existing['file_name']}') on {when}. "
            "It was not saved again, so your trends have no duplicate points. "
            "See it under 'History & Trends'.",
        )
        return

    # ---- Step 1: extract text --------------------------------------------------
    with st.spinner("Reading PDF..."):
        try:
            raw_text = pdf_utils.extract_text_from_pdf(uploaded_file)
        except pdf_utils.PDFExtractionError as exc:
            st.session_state.upload_notice = ("error", f"📄 {exc}")
            return

    # ---- Step 2: parse markers + check it's really a blood report --------------
    try:
        gender = db.get_user_profile(uid)["gender"]      # 'male' / 'female' / 'other' / None
    except db.DatabaseError:
        gender = None

    with st.spinner("Scanning for blood markers..."):
        markers = analysis.parse_blood_markers(raw_text, gender)

    if not analysis.looks_like_blood_report(raw_text, markers):
        st.session_state.upload_notice = (
            "error",
            "🚫 This doesn't look like a blood test / pathology report. "
            "Please upload a medical lab report PDF (for example CBC, lipid "
            "profile, liver, kidney, thyroid or glucose test).",
        )
        return

    if not markers:
        st.session_state.upload_notice = (
            "warning",
            "No recognised blood markers were found in this report. This app "
            "looks for 35+ common markers (Hemoglobin, Glucose, Cholesterol "
            "panel, etc.). If your report uses different naming, it may not be picked up.",
        )
        return

    flagged = analysis.get_flagged_markers(markers)

    # ---- Step 3: save report + markers -----------------------------------------
    try:
        report_id = db.save_report(uid, uploaded_file.name, raw_text, file_hash)
        db.save_markers(report_id, markers)
        db.log_activity(uid, "upload", uploaded_file.name)
    except db.DatabaseError as exc:
        st.session_state.upload_notice = ("error", f"⚠️ Could not save this report: {exc}")
        return

    st.session_state.current_report_id = report_id
    st.session_state.current_raw_text = raw_text
    st.session_state.current_markers = markers
    st.session_state.current_flagged = flagged
    st.session_state.current_gender = gender

    # ---- Step 4: AI explanation (only if something was flagged) ----------------
    if flagged:
        with st.spinner("Asking the AI to explain your results..."):
            try:
                patterns = conditions.as_prompt_text(markers)
                summary = llm_service.generate_summary(raw_text, flagged, patterns)
                st.session_state.current_summary = summary
                db.save_ai_summary(report_id, summary["raw_text"])
                db.log_activity(uid, "ai_summary", uploaded_file.name)
            except llm_service.LLMServiceError as exc:
                db.log_activity(uid, "ai_error", str(exc)[:400])
                st.warning(f"🤖 AI explanation unavailable: {exc}")
                st.session_state.current_summary = None
            except db.DatabaseError as exc:
                st.warning(f"⚠️ AI explanation generated but could not be saved: {exc}")
    else:
        st.session_state.current_summary = None

    st.success("Report analyzed successfully!")


def render_analysis_results():
    markers = st.session_state.current_markers
    flagged = st.session_state.current_flagged

    total = len(markers)
    n_flagged = len(flagged)
    n_significant = sum(1 for m in flagged if m["severity"] == "Significant")

    # ---- summary tiles ---------------------------------------------------------
    st.caption(f"📄 {st.session_state.current_file_name}")
    if st.session_state.current_gender == "female":
        st.caption("🔎 Female reference ranges were used for the markers that differ by sex "
                   "(Hemoglobin, RBC Count, Hematocrit, Creatinine, HDL Cholesterol, Ferritin, "
                   "Uric Acid, Serum Iron and GGT).")
    c1, c2, c3, c4 = st.columns(4)
    c1.markdown(theme.kpi_html("Markers found", total, "blue"), unsafe_allow_html=True)
    c2.markdown(theme.kpi_html("Within range", total - n_flagged, "green"), unsafe_allow_html=True)
    c3.markdown(theme.kpi_html("Flagged", n_flagged, "amber"), unsafe_allow_html=True)
    c4.markdown(theme.kpi_html("Significant", n_significant, "red"), unsafe_allow_html=True)

    st.markdown("<div style='height:.6rem'></div>", unsafe_allow_html=True)
    tab_results, tab_ai = st.tabs(["📋 Results", "🤖 AI Explanation"])

    with tab_results:
        conditions.render_critical_banner(markers)

        if not flagged:
            st.success("✅ All detected markers are within their normal ranges.")

        theme.section_title("🩺 Areas to discuss with your doctor")
        conditions.render_condition_cards(markers)

        theme.section_title("All extracted markers")
        st.markdown(theme.marker_table_html(markers), unsafe_allow_html=True)

        st.markdown("<div style='height:.8rem'></div>", unsafe_allow_html=True)
        render_download_button()

    with tab_ai:
        render_ai_summary_section()

    render_chat_section()


def render_ai_summary_section():
    summary = st.session_state.current_summary

    if not st.session_state.current_flagged:
        st.info("No AI explanation was generated because no markers were flagged.")
        return
    if summary is None:
        st.info("No AI explanation is available for this report.")
        return

    if summary["parsed"] and summary["markers"]:
        for item in summary["markers"]:
            status = item.get("status", "")
            severity = item.get("severity", "")
            icon = "🔴" if severity == "Significant" else "🟡"
            with st.expander(f"{icon} {item.get('marker', 'Marker')} — {status} ({severity})"):
                st.write(item.get("explanation", ""))
                suggestion = item.get("suggestion")
                if suggestion:
                    st.markdown(f"💡 **Suggestion:** {suggestion}")
        if summary.get("disclaimer"):
            st.caption(f"ℹ️ {summary['disclaimer']}")
    else:
        st.warning("The AI response could not be split into cards; showing the raw text instead.")
        st.write(summary["raw_text"])


def render_chat_section():
    """Follow-up questions about the report on screen (saved to Chat History)."""
    theme.section_title("💬 Ask a follow-up question")
    st.caption("Ask anything about this report. The assistant only knows what's in it.")

    for msg in st.session_state.chat_history:
        with st.chat_message(msg["role"]):
            st.write(msg["content"])

    question = st.chat_input("e.g. What does a high LDL mean for my diet?")
    if not question:
        return

    uid = st.session_state.user_id
    st.session_state.chat_history.append({"role": "user", "content": question})
    with st.chat_message("user"):
        st.write(question)

    with st.chat_message("assistant"):
        with st.spinner("Thinking..."):
            try:
                answer = llm_service.ask_followup(
                    raw_text=st.session_state.current_raw_text,
                    flagged_markers=st.session_state.current_flagged,
                    chat_history=st.session_state.chat_history[:-1],
                    question=question,
                )
                st.write(answer)
                st.session_state.chat_history.append({"role": "assistant", "content": answer})
                db.log_activity(uid, "chat")

                # Save the pair so it shows up on the Chat History page.
                rid = st.session_state.current_report_id
                db.save_chat_message(uid, "user", question, rid)
                db.save_chat_message(uid, "assistant", answer, rid)
            except llm_service.LLMServiceError as exc:
                db.log_activity(uid, "ai_error", str(exc)[:400])
                st.error(f"🤖 {exc}")
            except db.DatabaseError:
                # The answer is already on screen; only the saved copy failed.
                st.caption("⚠️ This answer could not be saved to your chat history.")


def render_download_button():
    lines = [
        "PATHOLOGY REPORT ANALYSIS SUMMARY",
        f"File: {st.session_state.current_file_name}",
        f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M')}",
        "",
        "FLAGGED VALUES",
        "-" * 40,
    ]
    if st.session_state.current_flagged:
        for m in st.session_state.current_flagged:
            lines.append(
                f"{m['marker_name']}: {m['value']} {m['unit']} "
                f"({m['status']}, {m['severity']}) "
                f"- normal range {m['normal_low']}-{m['normal_high']} {m['unit']}"
            )
    else:
        lines.append("None - all markers were within normal range.")

    lines += ["", "AREAS TO DISCUSS WITH YOUR DOCTOR", "-" * 40]
    lines += conditions.as_text_lines(st.session_state.current_markers)

    lines += ["", "AI EXPLANATION", "-" * 40]
    summary = st.session_state.current_summary
    if summary and summary.get("parsed") and summary["markers"]:
        for item in summary["markers"]:
            lines.append(f"{item.get('marker')} ({item.get('status')}, {item.get('severity')})")
            lines.append(f"  Explanation: {item.get('explanation', '')}")
            lines.append(f"  Suggestion: {item.get('suggestion', '')}")
            lines.append("")
        if summary.get("disclaimer"):
            lines.append(summary["disclaimer"])
    elif summary and summary.get("raw_text"):
        lines.append(summary["raw_text"])
    else:
        lines.append("No AI explanation was generated for this report.")

    st.download_button(
        label="⬇️ Download summary (.txt)",
        data="\n".join(lines),
        file_name=f"summary_{st.session_state.current_file_name.rsplit('.', 1)[0]}.txt",
        mime="text/plain",
    )


def render_general_qa_section(embedded: bool = False):
    """ChatGPT-style box for general medical questions (no report needed)."""
    if not embedded:                      # old standalone look
        st.divider()
        st.subheader("🩺 Ask a general health question")
    st.caption("Educational only, not medical advice. For emergencies call 112 or visit a hospital.")
 
    # ---- everything below this line is UNCHANGED from your current function ----
    if "general_chat_history" not in st.session_state:
        st.session_state.general_chat_history = []
 
    for msg in st.session_state.general_chat_history:
        with st.chat_message(msg["role"]):
            st.write(msg["content"])
 
    with st.form("general_qa_form", clear_on_submit=True):
        question = st.text_area(
            "Your question",
            placeholder="e.g. What foods help lower cholesterol? What causes low hemoglobin?",
            height=100,
        )
        asked = st.form_submit_button("Ask", use_container_width=True)
 
    if asked:
        if not question.strip():
            st.warning("Please type a question first.")
            return
        history = list(st.session_state.general_chat_history)
        with st.spinner("Thinking..."):
            try:
                answer = llm_service.ask_general(history, question.strip())
            except llm_service.LLMServiceError as exc:
                db.log_activity(st.session_state.user_id, "ai_error", str(exc)[:400])
                st.error(f"🤖 {exc}")
                return
        uid = st.session_state.user_id
        db.log_activity(uid, "chat")

        # Save to Chat History. report_id=None means "general question, no PDF".
        try:
            db.save_chat_message(uid, "user", question.strip(), None)
            db.save_chat_message(uid, "assistant", answer, None)
        except db.DatabaseError:
            st.session_state.flash = "Answer shown, but it could not be saved to Chat History."

        st.session_state.general_chat_history.append({"role": "user", "content": question.strip()})
        st.session_state.general_chat_history.append({"role": "assistant", "content": answer})
        st.rerun()


# ============================================================================
# PAGE: HISTORY & TRENDS
# ============================================================================
def render_history_page():
    st.header("📈 History & Trends")

    try:
        reports = db.get_user_reports(st.session_state.user_id)
    except db.DatabaseError as exc:
        st.error(f"⚠️ Could not load your report history: {exc}")
        return

    if not reports:
        st.info("You haven't uploaded any reports yet. Go to 'Upload & Analyze' to get started.")
        return

    # ---- list of past reports --------------------------------------------------
    st.subheader("Your Past Reports")
    render_past_reports_table(reports)
    render_delete_confirmation(reports)
    

    # ---- view an old report ----------------------------------------------------
    st.subheader("🔍 View a past report")
    by_id = {r["report_id"]: r for r in reports}
    chosen = st.selectbox(
        "Select a report",
        options=list(by_id.keys()),
        format_func=lambda i: f"{by_id[i]['file_name']} — {fmt_time(by_id[i]['uploaded_at'])}",
    )
    try:
        old_markers = db.get_user_report_markers(st.session_state.user_id, chosen)
        old_summary = db.get_user_report_summary(st.session_state.user_id, chosen)
    except db.DatabaseError as exc:
        st.error(f"⚠️ Could not load that report: {exc}")
        return

    st.dataframe(
        [
            {
                "Marker": m["marker_name"],
                "Value": float(m["value"]),
                "Unit": m["unit"],
                "Normal Range": f"{float(m['normal_low'])} - {float(m['normal_high'])}",
                "Status": m["status"],
                "Severity": m["severity"],
            }
            for m in old_markers
        ],
        width="stretch",
        hide_index=True,
    )
    with st.expander("🩺 Areas to discuss with your doctor"):
        conditions.render_condition_cards(old_markers)
    with st.expander("🤖 Saved AI explanation"):
        show_saved_summary(old_summary)

    # ---- trends ----------------------------------------------------------------
    st.divider()
    st.subheader("Marker Trend Over Time")

    try:
        marker_options = db.get_all_marker_names_for_user(st.session_state.user_id)
    except db.DatabaseError as exc:
        st.error(f"⚠️ Could not load marker list: {exc}")
        return

    if not marker_options:
        st.info("No markers have been recorded yet.")
        return

    selected_marker = st.selectbox("Choose a marker to view its trend:", marker_options)

    try:
        trend_rows = db.get_marker_trend(st.session_state.user_id, selected_marker)
    except db.DatabaseError as exc:
        st.error(f"⚠️ Could not load trend data: {exc}")
        return

    if not trend_rows:
        st.info("Not enough data points yet for this marker.")
        return

    # Full timestamps (date + time) so two uploads on the same day stay separate.
    chart_df = pd.DataFrame(
        {"Value": [float(r["value"]) for r in trend_rows]},
        index=pd.to_datetime([r["uploaded_at"] for r in trend_rows]),
    )
    st.line_chart(chart_df)

    low = trend_rows[-1]["normal_low"]
    high = trend_rows[-1]["normal_high"]
    st.caption(f"Normal range for {selected_marker}: {low} – {high}")

# ============================================================================
# DELETE A REPORT - row button + warning + checkbox  (replaces
# render_delete_report_box in app.py)
# ============================================================================
def render_past_reports_table(reports: list):
    """Past-reports list with a 🗑️ Delete button at the right end of every row."""
    widths = [5, 2.6, 1.6]
    with st.container(border=True):
        h1, h2, h3 = st.columns(widths)
        h1.markdown("**File**")
        h2.markdown("**Uploaded**")
        h3.markdown("**Delete**")
        st.divider()
        for r in reports:
            c1, c2, c3 = st.columns(widths, vertical_alignment="center")
            c1.write(r["file_name"])
            c2.write(r["uploaded_at"].strftime("%Y-%m-%d %H:%M") if r["uploaded_at"] else "")
            if c3.button("🗑️ Delete", key=f"del_row_{r['report_id']}"):
                st.session_state.pending_delete_id = r["report_id"]
                st.session_state.pop("del_report_confirm", None)   # start unticked
                st.rerun()


def render_delete_confirmation(reports: list):
    """Warning + checkbox shown after a row's Delete button is clicked."""
    pending_id = st.session_state.get("pending_delete_id")
    if pending_id is None:
        return
    report = next((r for r in reports if r["report_id"] == pending_id), None)
    if report is None:                       # already deleted / not this user's
        st.session_state.pop("pending_delete_id", None)
        return

    when = report["uploaded_at"].strftime("%d %b %Y %H:%M") if report["uploaded_at"] else "?"
    with st.container(border=True):
        st.warning(
            f"⚠️ You are about to delete **{report['file_name']}** ({when}). "
            "This permanently deletes the report, its extracted values, its AI "
            "explanation and any chat about it. It cannot be undone."
        )
        confirm = st.checkbox("Yes, delete this report permanently", key="del_report_confirm")
        b1, b2, _ = st.columns([1.3, 1, 5])

        if b2.button("Cancel", key="del_report_cancel"):
            st.session_state.pop("pending_delete_id", None)
            st.session_state.pop("del_report_confirm", None)
            st.rerun()

        if b1.button("Delete report", type="primary", disabled=not confirm, key="del_report_btn"):
            try:
                # db checks the report belongs to THIS user (no deleting others' reports)
                deleted = db.delete_user_report(st.session_state.user_id, pending_id)
            except db.DatabaseError as exc:
                st.error(f"⚠️ Could not delete the report: {exc}")
                return
            if not deleted:
                st.error("That report could not be found.")
                return
            db.log_activity(st.session_state.user_id, "delete_report",
                            f"{report['file_name']} (#{pending_id})")
            if st.session_state.current_report_id == pending_id:
                reset_current_report_state()
            st.session_state.pop("pending_delete_id", None)
            st.session_state.pop("del_report_confirm", None)
            st.session_state.flash = "Report deleted."
            st.rerun()


# ============================================================================
# PAGE: ALERTS & REMINDERS
# ============================================================================
ALERT_ICONS = {"error": "🚨", "warning": "⚠️", "info": "ℹ️", "success": "✅"}
ALERT_WIDGETS = {"error": st.error, "warning": st.warning, "info": st.info, "success": st.success}

def render_alerts_page():
    theme.page_header("Alerts & Compare",
                      "What deserves your attention, and how your reports changed.", "🔔")
    alerts_tab, compare_tab = st.tabs(["🔔 Alerts", "🔄 Compare Two Reports"])
 
    with alerts_tab:
        try:
            items = alerts.get_alerts(st.session_state.user_id)
        except db.DatabaseError as exc:
            st.error(f"⚠️ Could not load your alerts: {exc}")
            items = None
 
        if items is not None:
            if not items:
                st.success("🎉 No alerts right now. Everything looks up to date.")
            for a in items:
                ALERT_WIDGETS[a["level"]](f"**{a['title']}**\n\n{a['message']}",
                                          icon=ALERT_ICONS[a["level"]])
            st.caption("Alerts only describe your numbers. They are not a diagnosis. "
                       "Change how often you are reminded on the My Profile page.")
 
    with compare_tab:
        render_compare_tab()
 
 
def render_compare_tab():
    try:
        reports = db.get_user_reports(st.session_state.user_id)
    except db.DatabaseError as exc:
        st.error(f"⚠️ Could not load your reports: {exc}")
        return
    if len(reports) < 2:
        st.info("Upload at least two reports to compare them.")
        return
 
    by_id = {r["report_id"]: r for r in reports}      # newest first
 
    def label(i):
        r = by_id[i]
        return f"{r['file_name']} — {r['uploaded_at'].strftime('%d %b %Y %H:%M')}"
 
    ids = list(by_id.keys())
    c1, c2 = st.columns(2)
    older_id = c1.selectbox("Earlier report", ids, index=min(1, len(ids) - 1),
                            format_func=label, key="cmp_old")
    newer_id = c2.selectbox("Later report", ids, index=0,
                            format_func=label, key="cmp_new")
 
    if older_id == newer_id:
        st.warning("Please choose two different reports.")
        return
 
    try:
        m_old = db.get_user_report_markers(st.session_state.user_id, older_id)
        m_new = db.get_user_report_markers(st.session_state.user_id, newer_id)
    except db.DatabaseError as exc:
        st.error(f"⚠️ Could not load those reports: {exc}")
        return
 
    result = alerts.compare_reports(m_old, m_new)
    if not result["rows"]:
        st.info("These two reports have no markers in common.")
        return
 
    k1, k2, k3 = st.columns(3)
    k1.metric("✅ Improved", result["improved"])
    k2.metric("⚠️ Worse", result["worse"])
    k3.metric("➖ No change / normal", result["same"])
 
    df = pd.DataFrame(result["rows"])
 
    def colour(v):
        return {"Improved": "background-color:#DCFCE7;color:#166534",
                "Worse": "background-color:#FEE2E2;color:#991B1B",
                "No change": "background-color:#FEF3C7;color:#92400E"}.get(v, "")
 
    st.dataframe(df.style.map(colour, subset=["Result"]),
                 use_container_width=True, hide_index=True)
 
    if result["only_old"] or result["only_new"]:
        st.caption("Not compared (found in only one report): "
                   + ", ".join(result["only_old"] + result["only_new"]))
    st.caption("This only compares numbers between two reports. It is not a diagnosis - "
               "please discuss changes with a doctor.")
 

# ============================================================================
# PAGE: MY PROFILE (gender, date of birth, reminder interval)
# ============================================================================
GENDER_CHOICES = {"Prefer not to say": None, "Male": "male", "Female": "female", "Other": "other"}
REMINDER_CHOICES = {"Off": 0, "Every 30 days": 30, "Every 60 days": 60,
                    "Every 90 days": 90, "Every 180 days": 180}


def render_profile_page():
    theme.page_header("My Profile",
                      "Used to pick the right reference ranges and to time your reminders.", "👤")
    try:
        profile = db.get_user_profile(st.session_state.user_id)
    except db.DatabaseError as exc:
        st.error(f"⚠️ Could not load your profile: {exc}")
        return

    gender_labels = list(GENDER_CHOICES.keys())
    gender_index = list(GENDER_CHOICES.values()).index(profile["gender"])
    reminder_labels = list(REMINDER_CHOICES.keys())
    reminder_values = list(REMINDER_CHOICES.values())
    reminder_index = (reminder_values.index(profile["reminder_days"])
                      if profile["reminder_days"] in reminder_values else 3)   # default 90

    with st.container(border=True):
        with st.form("profile_form"):
            st.text_input("Name", value=st.session_state.full_name, disabled=True)
            gender_label = st.selectbox(
                "Gender", gender_labels, index=gender_index,
                help="Some markers (hemoglobin, RBC, hematocrit, creatinine, HDL and a few more) "
                     "have different normal ranges for women. Other choices use the standard ranges.")
            dob = st.date_input(
                "Date of birth", value=profile["date_of_birth"],
                min_value=date(1900, 1, 1), max_value=date.today(), format="DD/MM/YYYY")
            reminder_label = st.selectbox("Remind me to re-test", reminder_labels, index=reminder_index)
            saved = st.form_submit_button("Save profile", type="primary", width="stretch")

    if saved:
        try:
            db.update_user_profile(st.session_state.user_id, GENDER_CHOICES[gender_label],
                                   dob, REMINDER_CHOICES[reminder_label])
            # The audit log deliberately does NOT record gender or birth date.
            db.log_activity(st.session_state.user_id, "profile_update", "profile saved")
            st.session_state.flash = "Profile saved."
            st.rerun()
        except db.DatabaseError as exc:
            st.error(f"⚠️ Could not save your profile: {exc}")

    age = alerts.calculate_age(profile["date_of_birth"])
    if age is not None:
        st.caption(f"Current age: {age}")
    st.caption("🔒 Only you can see your gender and date of birth. Administrators see "
               "counts and file names only.")


# ============================================================================
# MAIN ENTRY POINT
# ============================================================================
def main():
    if not is_logged_in():
        render_login_page()
        return

    # One clear message if MySQL is down, instead of errors on every page.
    if not db.test_connection():
        st.error(
            "⚠️ Could not connect to the MySQL database. Please check that MySQL "
            "is running and that your .env file has the correct "
            "DB_HOST / DB_USER / DB_PASSWORD / DB_NAME values."
        )
        return

    # One-shot messages set before a st.rerun() (e.g. "Report deleted.")
    if st.session_state.get("flash"):
        st.toast(st.session_state.pop("flash"), icon="✅")

    page = render_sidebar()

    if st.session_state.role == "admin":
        admin.render_admin_page()                 # admins never see user pages
    elif page == "Upload & Analyze":
        render_upload_page()
    elif page == "History & Trends":
        render_history_page()
    elif page == "Chat History":
        chat_history.render_chat_history_page()
    elif page == "Alerts":
        render_alerts_page()
    elif page == "My Profile":
        render_profile_page()
    elif page == "Help & User Manual":
        help_page.render_help_page()


if __name__ == "__main__":
    main()