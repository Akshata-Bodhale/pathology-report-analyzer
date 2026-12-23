# Pathology Report Analysis

A college project: a Streamlit web app that reads a blood test PDF, checks the values against adult reference ranges and explains out-of-range results in plain language.

**For information only. It is not medical advice or a diagnosis.**

## Features
- Register and log in with hashed passwords
- PDF upload with detection of 35+ blood markers (Low / Normal / High, severity, critical values)
- AI explanations, follow-up questions and general health questions (Groq)
- History, marker trends, report comparison and alerts
- Chat history, profile and data download / account deletion
- Admin panel and optional reminder emails

## Tech stack
Python, Streamlit, MySQL, Groq API, pdfplumber, pandas, Werkzeug

## Setup
1. Install Python 3.10+ and MySQL.
2. Run `schema.sql` in MySQL Workbench (see Known issues).
3. Create an environment and install packages:
   ```bash
   python -m venv venv
   venv\Scripts\activate        # macOS/Linux: source venv/bin/activate
   pip install -r requirements.txt
   ```
4. Copy `.env.example` to `.env` and fill in your values.

## Run
```bash
streamlit run app.py
python create_admin.py           # create an admin (see Known issues)
python send_reminders.py --dry-run
```

## Privacy
Report text is sent to the Groq API to generate explanations. Do not commit real medical reports.

## Known issues
- `schema.sql` is missing some columns and the `chat_messages` table used by the code, so a fresh install does not fully work yet.
- `create_admin.py` cannot create a brand-new admin (it can promote an existing user).
