"""
help_page.py
-------------------------------------------------------------------------
"Help & User Manual" page: a step-by-step guide for people using the app.
Replaces the old "Privacy & Terms" sidebar page. (The Privacy Policy and
Terms are still shown on the Create account form, and the "My Data" tools
-- download / delete account -- live in the last tab of this page.)
-------------------------------------------------------------------------
"""

import streamlit as st

import legal_pages
import theme


def _getting_started():
    st.markdown("""
**Pathology Report Analysis** reads your blood test PDF, checks each value against
normal ranges, explains the results in plain language, and keeps your history so you can
see how things change over time.

#### Quick start (5 steps)
1. **Create an account** on the login screen (*Create account* tab). Use a password of at
   least 8 characters with a letter and a number, and tick the consent boxes.
2. **Open My Profile** and set your **gender** and **date of birth**. Some markers
   (hemoglobin, RBC, hematocrit, creatinine, HDL, ferritin and a few more) have different
   normal ranges for women, so this makes your results more accurate.
3. **Go to Upload & Analyze** and choose your blood test PDF.
4. **Read your results** on the *Results* tab, then the *AI Explanation* tab.
5. **Come back after your next test.** Upload the new report and use *History & Trends*
   and *Alerts & Compare* to see what changed.
""")
    st.info("This app is for information only. It does not diagnose anything. "
            "Always discuss your results with a doctor.")


def _pages_guide():
    with st.expander("📤 Upload & Analyze", expanded=True):
        st.markdown("""
- Click **Upload** and pick a PDF (maximum **5 MB**).
- The PDF must contain **real, selectable text**. Scanned photos of reports do not work,
  because the app does not read images.
- **Results tab:** summary tiles, a warning if any value is critical, the list of values to
  discuss with your doctor, a table of every marker found, and a download button.
- **AI Explanation tab:** a plain-language explanation of each out-of-range marker, with
  gentle, non-prescriptive suggestions.
- **Ask a question:** you can ask about the report you uploaded, or ask a general health
  question without uploading anything.
- Markers that are not in your PDF are simply skipped. The app never guesses a value.
""")
    with st.expander("📈 History & Trends"):
        st.markdown("""
- See all your past reports in one place.
- Pick a marker (for example Glucose) to see how it changed from report to report.
- Open or delete an old report you no longer need.
""")
    with st.expander("💬 Chat History"):
        st.markdown("""
- Every question you asked and every answer you received, oldest first, grouped by day.
- Each question is labelled with the report it was about, or *General question*.
- Use **Download** to save the whole history as a text file, or **Clear my chat history**
  to delete it. Your uploaded reports are not deleted when you clear chats.
""")
    with st.expander("🔔 Alerts & Compare"):
        st.markdown("""
**Alerts** are simple rules applied to your saved numbers (no AI):
- 🔴 **Red:** a value in your latest report is far outside the normal range.
- 🟠 **Orange:** the same marker was out of range in several reports in a row, is newly out
  of range, or your re-test reminder is due. Under-18 profiles also get a note, because the
  app uses adult ranges.
- 🔵 **Blue:** information, such as "complete your profile" or an upcoming re-test.
- 🟢 **Green:** good news, such as a marker back within range.

The number next to *Alerts* in the sidebar counts the red and orange ones.

**Compare Two Reports:** choose an earlier and a later report. Each marker is labelled
*Improved*, *Worse*, *No change* or *Normal in both*, based on whether it moved closer to or
further from its normal range.
""")
    with st.expander("👤 My Profile"):
        st.markdown("""
- Set **gender** and **date of birth** (used for the right reference ranges).
- Choose how often you want a **re-test reminder** (30, 60, 90 or 180 days, or off).
- Only you can see your gender and date of birth.
""")
    with st.expander("↩️ Logout"):
        st.markdown("Use the **Logout** button at the bottom of the sidebar, especially on a shared computer.")


def _understanding_results():
    st.markdown("""
#### Status
| Label | Meaning |
|---|---|
| **Normal** | The value is inside the reference range. |
| **Low** | The value is below the reference range. |
| **High** | The value is above the reference range. |

#### Severity (only for out-of-range values)
| Label | Meaning |
|---|---|
| **Mild** | Slightly outside the range (within about 10% of the range's width). |
| **Significant** | Clearly outside the range. Worth discussing with a doctor. |

#### Critical
A few markers (for example hemoglobin, glucose, potassium, sodium, platelets) are also
checked against much stricter limits. A **critical** value means *please see a doctor soon*.

#### Things to remember
- The ranges are **general adult values**. Your lab's own printed range, your age, or a
  health condition can make your personal range different.
- Values are read automatically from the PDF. **Check them against your original report.**
- A value outside the range does **not** automatically mean illness, and a value inside the
  range does not guarantee good health.
- The AI explanation can be wrong or incomplete. It never diagnoses or prescribes.
""")


def _faq():
    qa = [
        ("My PDF says \"No readable text\".",
         "It is probably a scanned image. Download the digital version of the report from your "
         "lab's website or app and upload that."),
        ("My PDF says it does not look like a blood report.",
         "The app needs to recognise at least a couple of known markers or lab keywords. "
         "Make sure you uploaded a blood test report and not a bill or a prescription."),
        ("A marker I expected is missing.",
         "The app only reads markers it knows, written in a common way (for example \"Hemoglobin 13.5\"). "
         "If your lab uses an unusual name, that marker is skipped."),
        ("Why is my result different from my lab's \"normal\" range?",
         "Labs use slightly different ranges. Trust your lab's printed range and your doctor over this app."),
        ("I forgot my password / my account is locked.",
         "After 5 wrong passwords the login is locked for 5 minutes. Wait and try again. "
         "Ask the administrator if you still cannot get in."),
        ("The AI is not answering.",
         "The AI service may be busy or offline. Your extracted values and alerts still work. Try again in a few minutes."),
        ("Who can see my reports?",
         "Only you. Administrators see counts and file names only. To create explanations, the text "
         "of your report is sent to the Groq AI service. Please do not upload a report if you are "
         "not comfortable with that."),
        ("Is this an emergency tool?",
         "No. If you feel very unwell, contact a doctor or emergency services immediately "
         "(in India, dial **112**)."),
    ]
    for q, a in qa:
        with st.expander(q):
            st.write(a)


def render_help_page():
    theme.page_header("Help & User Manual",
                      "A short guide to using Pathology Report Analysis.", "📘")
    t1, t2, t3, t4, t5 = st.tabs(
        ["🚀 Getting started", "🧭 Page guide", "📊 Understanding results", "❓ FAQ", "🔐 My Data"])
    with t1:
        _getting_started()
    with t2:
        _pages_guide()
    with t3:
        _understanding_results()
    with t4:
        _faq()
    with t5:
        legal_pages.render_my_data_section()