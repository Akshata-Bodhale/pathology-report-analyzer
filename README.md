<div align="center">

# 🩸 Pathology Report Analyzer

**Upload a blood test PDF and understand your results in plain language**

![Python](https://img.shields.io/badge/Python-3.10+-3776AB?logo=python&logoColor=white)
![Streamlit](https://img.shields.io/badge/Streamlit-App-FF4B4B?logo=streamlit&logoColor=white)
![MySQL](https://img.shields.io/badge/MySQL-Database-4479A1?logo=mysql&logoColor=white)
![Groq](https://img.shields.io/badge/Groq-LLM-F55036)

</div>

> ⚠️ **For information only.** This project does not provide medical advice or a diagnosis. Always consult a doctor.

## ✨ Features

| | Feature | Description |
|---|---|---|
| 🔐 | Secure accounts | Passwords stored as salted hashes |
| 📄 | PDF analysis | Detects 35+ common blood markers |
| 🚦 | Smart flagging | Low / Normal / High, severity and critical values |
| 🤖 | AI explanations | Plain-language notes and follow-up questions |
| 📈 | Trends | Track markers and compare two reports |
| 🔔 | Alerts | Out-of-range values and re-test reminders |
| 💬 | Chat history | Review and download past questions |
| 🛠️ | Admin panel | Users, uploads, logs and reports |

## 🔄 How It Works

```mermaid
flowchart LR
    A[Upload PDF] --> B[Extract text]
    B --> C[Find markers]
    C --> D[Check ranges]
    D --> E[AI explanation]
    D --> F[(MySQL)]
```

## 🧰 Tech Stack

**Python · Streamlit · MySQL · Groq API · pdfplumber · pandas · Werkzeug**

## 🚀 Getting Started

### 1. Clone the repository

```bash
git clone https://github.com/Akshata-Bodhale/pathology-report-analyzer.git
cd pathology-report-analyzer
```

### 2. Install dependencies

```bash
python -m venv venv
venv\Scripts\activate        # macOS/Linux: source venv/bin/activate
pip install -r requirements.txt
```

### 3. Set up the database

Run `schema.sql` in MySQL Workbench.

### 4. Add your settings

Copy `.env.example` to `.env`, then add your [Groq API key](https://console.groq.com/keys) and MySQL password.

### 5. Run the app

```bash
streamlit run app.py
```

## 📁 Project Structure

| File | Purpose |
|---|---|
| `app.py` | Main app and pages |
| `db.py` | Database queries |
| `analysis.py` | Marker detection and ranges |
| `conditions.py` | Areas to discuss with a doctor |
| `llm_service.py` | AI explanations and chat |
| `pdf_utils.py` | PDF text extraction |
| `auth.py` | Password security |
| `alerts.py` | Alerts and report comparison |
| `admin.py` | Admin panel |

## 🔒 Privacy

Report text is sent to the Groq API to generate explanations. Never commit real medical reports or your `.env` file.

## 🚧 Known Issues

- `schema.sql` is not yet updated to match the code, so a fresh setup will not fully work.
- `create_admin.py` can promote an existing user but cannot create a new admin.

## 👩‍💻 Author

**Akshata Bodhale** · [GitHub](https://github.com/Akshata-Bodhale)