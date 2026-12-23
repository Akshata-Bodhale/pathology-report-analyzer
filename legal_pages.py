"""
legal_pages.py
-------------------------------------------------------------------------
Everything legal / consent related lives in this one file:

    1. POLICY_VERSION         -- bump this whenever you edit the text below,
                                 so the DB records WHICH version each user
                                 agreed to.
    2. PRIVACY_POLICY_MD      -- the Privacy Policy text.
    3. TERMS_MD               -- Terms of Use + Medical Disclaimer text.
    4. render_policy_expanders()  -- small expanders used on the Register tab
                                 so users can read the text BEFORE agreeing.
    5. render_legal_page()    -- full page shown in the sidebar after login.
    6. render_my_data_section()   -- "Download my data" and "Delete my account"
                                 (the user rights the Privacy Policy promises).

IMPORTANT: This is a template, not legal advice. Replace
the [PLACEHOLDERS] with your real details before submitting.
-------------------------------------------------------------------------
"""

import json

import streamlit as st

import db

POLICY_VERSION = "1.0"
LAST_UPDATED = "22 October 2026"
CONTACT_EMAIL = "[your-email@example.com]"      # <-- put your real email here
PROJECT_NAME = "Pathology Report Analysis"


# ============================================================================
# PRIVACY POLICY
# ============================================================================
PRIVACY_POLICY_MD = f"""
### Privacy Policy
**Version {POLICY_VERSION} · Last updated {LAST_UPDATED}**

**{PROJECT_NAME}** is an informational tool. It is **not** a certified medical product. This policy
explains what data we handle and why. It is written with the principles of
India's *Digital Personal Data Protection Act, 2023* and the
*IT Act, 2000 (Section 43A and the SPDI Rules, 2011)* in mind.

#### 1. What data we collect
- **Account data:** your full name, email address, and a *hashed* password
  (we never store your actual password).
- **Health data (sensitive):** the PDF blood-test reports you upload, the text
  extracted from them, and the marker values we detect (for example
  Hemoglobin or Glucose) with their Low / Normal / High status.
- **AI output:** the plain-language explanations generated for your report
  and your follow-up chat questions during a session.
- **Consent record:** the date/time you agreed and the policy version you accepted.
- **Basic activity data:** login and usage events used for the admin
  dashboard (for example, "a report was uploaded").

#### 2. Why we collect it
- To create and secure your account.
- To extract and check the blood markers in your report.
- To show your results and trends over time.
- To generate educational AI explanations of your results.

We do **not** sell your data, show advertisements, or use it for marketing.

#### 3. Who can see your data
- **You.** Only you can see your reports and results when logged in.
- **Administrators of this project** can see **counts and metadata only**
  (for example, number of uploads, file names, dates). The admin panel is
  not designed to display the text of your reports.
- **Third-party AI service (Groq).** To generate explanations and answer
  your questions, the **text of your report and your flagged markers are sent
  to Groq's servers** for processing. Groq may process data on servers
  outside India. Please do not upload a report if you are not comfortable
  with this. See Groq's own privacy policy for how they handle data.

#### 4. How we protect your data
- Passwords are stored using a one-way salted hash (PBKDF2-SHA256).
- Each user can only query their own reports in the database.
- No system is 100% secure. You should not
  treat it as a secure medical vault.

#### 5. How long we keep your data
We keep your data until you delete your account or ask us to delete it.
When you delete your account, your reports, markers and AI summaries are
deleted with it.

#### 6. Your rights
You can, at any time:
- **Access / download** your data (Privacy & Terms page → *My Data*).
- **Correct** inaccurate account details by contacting us.
- **Erase** your account and all linked data (Privacy & Terms page → *My Data*).
- **Withdraw consent.** Deleting your account withdraws your consent. Because
  the app cannot work without processing your reports, we will stop all
  processing once you delete.
- **Raise a grievance** by emailing {CONTACT_EMAIL}.

#### 7. Children
This app is for users who are **18 years or older**. If you are under 18,
do not register.

#### 8. Changes to this policy
If we change this policy we will update the version number and date above.

#### 9. Contact / Grievance

Email: {CONTACT_EMAIL}
"""


# ============================================================================
# TERMS OF USE + MEDICAL DISCLAIMER
# ============================================================================
TERMS_MD = f"""
### Terms of Use & Medical Disclaimer
**Version {POLICY_VERSION} · Last updated {LAST_UPDATED}**

#### 1. Medical disclaimer (please read carefully)
- **{PROJECT_NAME}is an informational tool.** It is **not** a medical device
  and is **not** approved by any medical or regulatory authority.
- It does **not** provide medical advice, diagnosis, or treatment.
- The AI explanations are automatically generated and **can be wrong or
  incomplete**.
- Reference ranges used by the app are **general adult values**. Your lab's
  own ranges, and ranges for your age, sex or condition, may differ.
- Values are extracted automatically from your PDF and **may be read
  incorrectly**. Always check them against your original report.
- **Never ignore or delay seeking medical advice because of something this
  app showed or did not show.** Always discuss your results with a licensed
  doctor.
- **This app is not for emergencies.** If you feel unwell or think you have
  a medical emergency, contact a doctor or your local emergency services
  immediately (in India, dial **112**).

#### 2. Who may use this app
You must be **18 years or older** and must upload only **your own** reports,
or reports you have clear permission to upload.

#### 3. Your responsibilities
- Keep your password confidential.
- Do not upload illegal, harmful, or malicious files.
- Do not attempt to break, overload, or misuse the application.

#### 4. No warranty
The app is provided "as is" for learning purposes, without any guarantee of
accuracy, availability, or fitness for a particular purpose.

#### 5. Limitation of liability
To the extent permitted by law, the project owner is not responsible for any
loss or harm arising from use of, or reliance on, this app.

#### 6. Account suspension
We may deactivate an account that misuses the app.

#### 7. Governing law
These terms are governed by the laws of India.

#### 8. Contact
{CONTACT_EMAIL}
"""


# ============================================================================
# CHECKBOX LABELS (used by the Register form in app.py)
# ============================================================================
CONSENT_TERMS_LABEL = "I have read and agree to the Terms of Use and Privacy Policy."
CONSENT_HEALTH_LABEL = (
    "I give my explicit consent for my uploaded medical report data to be "
    "processed and stored by this app, and for its text to be sent to a "
    "third-party AI service (Groq) to generate explanations."
)
CONSENT_AGE_LABEL = "I confirm that I am 18 years of age or older."
CONSENT_DISCLAIMER_LABEL = (
    "I understand this app is an informational tool, not medical advice, "
    "and I will consult a doctor about my results."
)


# ============================================================================
# UI HELPERS
# ============================================================================
@st.dialog("📜 Privacy Policy", width="large")
def _privacy_dialog():
    """Pop-up window: the policy scrolls INSIDE the box, the page behind stays short."""
    with st.container(height=480, border=False):
        st.markdown(PRIVACY_POLICY_MD)
    st.caption("Close this window with the ✕ at the top right, then tick the boxes below.")


@st.dialog("⚖️ Terms of Use & Medical Disclaimer", width="large")
def _terms_dialog():
    with st.container(height=480, border=False):
        st.markdown(TERMS_MD)
    st.caption("Close this window with the ✕ at the top right, then tick the boxes below.")


def render_policy_expanders():
    """
    Register tab: two compact buttons side by side. Each opens a pop-up with a
    scrollable box, so the sign-up form never becomes a long scrolling page.
    (Name kept the same so app.py does not need to change.)
    """
    col_a, col_b = st.columns(2)
    if col_a.button("📜 Privacy Policy", key="open_privacy_dialog", width="stretch"):
        _privacy_dialog()
    if col_b.button("⚖️ Terms & Disclaimer", key="open_terms_dialog", width="stretch"):
        _terms_dialog()


def render_legal_page():
    """Full page for logged-in users (sidebar -> 'Privacy & Terms')."""
    st.header("⚖️ Privacy & Terms")
    policy_tab, terms_tab, data_tab = st.tabs(
        ["Privacy Policy", "Terms & Medical Disclaimer", "My Data"]
    )
    with policy_tab:
        st.markdown(PRIVACY_POLICY_MD)
    with terms_tab:
        st.markdown(TERMS_MD)
    with data_tab:
        render_my_data_section()


def render_my_data_section():
    """User rights: download everything we hold, or delete the account."""
    user_id = st.session_state.get("user_id")
    if user_id is None:
        return

    # ---- Download my data -------------------------------------------------
    st.subheader("⬇️ Download my data")
    st.caption("A JSON file with your account details, reports and detected markers.")
    try:
        export = {"account": {"name": st.session_state.get("full_name")}, "reports": []}
        for r in db.get_user_reports(user_id):
            export["reports"].append({
                "file_name": r["file_name"],
                "uploaded_at": r["uploaded_at"],
                "markers": db.get_report_markers(r["report_id"]),
            })
        st.download_button(
            "Download my data (.json)",
            data=json.dumps(export, indent=2, default=str),
            file_name="my_data.json",
            mime="application/json",
        )
    except db.DatabaseError as exc:
        st.error(f"⚠️ Could not prepare your data: {exc}")

    st.divider()

    # ---- Delete my account ------------------------------------------------
    st.subheader("🗑️ Delete my account")
    st.warning(
        "This permanently deletes your account and ALL your reports, markers "
        "and AI summaries. It cannot be undone."
    )
    confirm = st.checkbox("Yes, permanently delete my account and all my data",
                          key="delete_my_account_ok")
    if st.button("Delete my account", type="primary", disabled=not confirm):
        try:
            db.delete_own_account(user_id)
        except db.DatabaseError as exc:
            st.error(f"⚠️ Could not delete your account: {exc}")
            return
        # Log the user out and clear everything held in this session.
        for key in list(st.session_state.keys()):
            del st.session_state[key]
        st.rerun()