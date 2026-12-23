"""
theme.py
-------------------------------------------------------------------------
All the VISUAL styling lives in this one file, so app.py / admin.py stay
about logic and this file stays about looks.

What it provides:
    inject_css()            -> one <style> block applied to the whole app
    page_header()           -> big page title + subtitle
    brand_html()            -> logo + app name for the sidebar
    user_chip_html()        -> avatar + name + role badge for the sidebar
    kpi_html()              -> a summary tile (label + big number)
    badge_html()            -> coloured pill (Normal / Low / High / Mild ...)
    flag_cards_html()       -> grid of cards for out-of-range markers
    marker_table_html()     -> neat table of all markers with badges
    fmt_num()               -> 12500.0 -> "12,500",  4.8 -> "4.8"

WHY plain HTML/CSS through st.markdown(unsafe_allow_html=True)?
    Streamlit's built-in widgets are great for inputs but can't draw
    coloured status pills or card grids. A little HTML/CSS is the standard
    way to get a polished look without any extra library. Every piece of
    text that could come from outside is passed through html.escape() first
    so nothing typed by a user can inject HTML/JS (basic XSS protection).
-------------------------------------------------------------------------
"""

import html
import streamlit as st

# ----------------------------------------------------------------------------
# GLOBAL CSS
# ----------------------------------------------------------------------------
CSS = """
<style>
/* ---------- page frame ---------- */
.block-container { padding-top: 2rem; padding-bottom: 4rem; max-width: 1180px; }
#MainMenu, footer { visibility: hidden; }
h1, h2, h3 { letter-spacing: -0.01em; }

/* ---------- sidebar ---------- */
[data-testid="stSidebar"] { background: #FFFFFF; border-right: 1px solid #E5E9F2; }
.brand { display:flex; align-items:center; gap:10px; margin: 2px 0 16px; }
.brand .logo { width:36px; height:36px; border-radius:11px; display:flex; align-items:center;
  justify-content:center; font-size:19px; background:linear-gradient(135deg,#2563EB,#7C3AED); }
.brand .name { font-weight:700; font-size:1.02rem; color:#0F172A; line-height:1.15; }
.brand .sub  { font-size:.72rem; color:#64748B; font-weight:500; }
.user-chip { display:flex; align-items:center; gap:10px; padding:10px 12px; margin-bottom:14px;
  border:1px solid #E5E9F2; border-radius:12px; background:#F8FAFF; }
.avatar { width:34px; height:34px; border-radius:50%; background:#2563EB; color:#fff; font-weight:700;
  display:flex; align-items:center; justify-content:center; flex-shrink:0; }
.user-chip .who { font-weight:600; font-size:.88rem; color:#0F172A; line-height:1.2; }
.role { display:inline-block; margin-top:2px; font-size:.64rem; font-weight:700; letter-spacing:.05em;
  text-transform:uppercase; padding:2px 8px; border-radius:999px; }
.role.admin { background:#EDE9FE; color:#6D28D9; }
.role.user  { background:#E0F2FE; color:#0369A1; }

/* ---------- page header ---------- */
.page-head { margin-bottom: 1.2rem; }
.page-head h1 { font-size:1.75rem; font-weight:750; margin:0 0 .15rem; color:#0F172A; }
.page-head p  { margin:0; color:#64748B; font-size:.95rem; }

/* ---------- cards ---------- */
.card { background:#fff; border:1px solid #E5E9F2; border-radius:16px; padding:18px 20px;
  box-shadow: 0 1px 2px rgba(15,23,42,.04), 0 6px 18px rgba(15,23,42,.04); }
.section-title { font-size:1.05rem; font-weight:700; color:#0F172A; margin: 1.4rem 0 .7rem; }

/* ---------- KPI tiles ---------- */
.kpi { background:#fff; border:1px solid #E5E9F2; border-radius:14px; padding:14px 16px;
  box-shadow: 0 1px 2px rgba(15,23,42,.04); border-left:5px solid #94A3B8; }
.kpi .label { font-size:.74rem; font-weight:600; text-transform:uppercase; letter-spacing:.05em; color:#64748B; }
.kpi .value { font-size:1.9rem; font-weight:750; color:#0F172A; line-height:1.15; }
.kpi.blue  { border-left-color:#2563EB; } .kpi.green { border-left-color:#16A34A; }
.kpi.amber { border-left-color:#F59E0B; } .kpi.red   { border-left-color:#DC2626; }

/* ---------- badges ---------- */
.badge { display:inline-block; padding:3px 10px; border-radius:999px; font-size:.74rem; font-weight:700; white-space:nowrap; }
.b-normal { background:#DCFCE7; color:#166534; }
.b-low    { background:#DBEAFE; color:#1E40AF; }
.b-high   { background:#FEE2E2; color:#991B1B; }
.b-mild   { background:#FEF3C7; color:#92400E; }
.b-significant { background:#FECACA; color:#7F1D1D; }
.b-grey   { background:#F1F5F9; color:#475569; }

/* ---------- flagged-marker cards ---------- */
.fgrid { display:grid; grid-template-columns:repeat(auto-fill,minmax(250px,1fr)); gap:14px; }
.fcard { background:#fff; border:1px solid #E5E9F2; border-radius:14px; padding:14px 16px;
  border-left:5px solid #F59E0B; box-shadow:0 1px 2px rgba(15,23,42,.04); }
.fcard.significant { border-left-color:#DC2626; }
.fcard .fname { font-weight:700; color:#0F172A; font-size:.95rem; }
.fcard .fval  { font-size:1.7rem; font-weight:750; color:#0F172A; margin:.2rem 0; }
.fcard .fval small { font-size:.8rem; font-weight:500; color:#64748B; }
.fcard .frange { font-size:.8rem; color:#64748B; margin-bottom:.5rem; }

/* ---------- marker table ---------- */
table.mtable { width:100%; border-collapse:separate; border-spacing:0; background:#fff;
  border:1px solid #E5E9F2; border-radius:14px; overflow:hidden; font-size:.9rem; }
table.mtable th { text-align:left; background:#F8FAFC; color:#64748B; font-size:.72rem; font-weight:700;
  text-transform:uppercase; letter-spacing:.05em; padding:11px 14px; border-bottom:1px solid #E5E9F2; }
table.mtable td { padding:11px 14px; border-bottom:1px solid #F1F5F9; color:#0F172A; }
table.mtable tr:last-child td { border-bottom:none; }
table.mtable tr:hover td { background:#FAFBFF; }
table.mtable td.num { font-variant-numeric: tabular-nums; font-weight:600; }

/* ---------- login hero ---------- */
.hero { background:linear-gradient(135deg,#1E3A8A 0%,#2563EB 55%,#7C3AED 100%); color:#fff;
  border-radius:22px; padding:38px 34px; min-height:430px; }
.hero h1 { color:#fff; font-size:2.05rem; line-height:1.15; margin:.6rem 0 .8rem; font-weight:800; }
.hero p  { color:#DBEAFE; font-size:1rem; margin-bottom:1.4rem; }
.hero .pill { display:inline-block; background:rgba(255,255,255,.16); border-radius:999px;
  padding:4px 12px; font-size:.75rem; font-weight:600; }
.hero ul { list-style:none; padding:0; margin:0; }
.hero li { display:flex; gap:10px; align-items:flex-start; margin:.75rem 0; color:#EFF6FF; font-size:.95rem; }
.hero li span.ic { background:rgba(255,255,255,.18); border-radius:9px; padding:3px 7px; }

/* ---------- native widget polish ---------- */
[data-testid="stMetric"] { background:#fff; border:1px solid #E5E9F2; border-radius:14px;
  padding:14px 16px; box-shadow:0 1px 2px rgba(15,23,42,.04); }
.stButton > button, .stDownloadButton > button, [data-testid="stFormSubmitButton"] > button
  { border-radius:10px; font-weight:600; }
[data-testid="stExpander"] { border:1px solid #E5E9F2; border-radius:12px; background:#fff; }
button[data-baseweb="tab"] { font-weight:600; }
[data-testid="stFileUploader"] section { border-radius:14px; border:2px dashed #BFD0F5; background:#F8FAFF; }
[data-testid="stVerticalBlockBorderWrapper"] { border-radius:16px; }
</style>
"""


def inject_css():
    """Call once, right after st.set_page_config()."""
    st.markdown(CSS, unsafe_allow_html=True)


# ----------------------------------------------------------------------------
# SMALL FORMATTERS
# ----------------------------------------------------------------------------
def fmt_num(value) -> str:
    """12500.0 -> '12,500' ; 4.80 -> '4.8' ; works with float/Decimal/int."""
    try:
        v = float(value)
    except (TypeError, ValueError):
        return str(value)
    if v == int(v):
        return f"{int(v):,}"
    return f"{v:,.2f}".rstrip("0").rstrip(".")


def _e(x) -> str:
    """HTML-escape anything before putting it in markup."""
    return html.escape(str(x))


# ----------------------------------------------------------------------------
# COMPONENTS (each returns an HTML string)
# ----------------------------------------------------------------------------
def page_header(title: str, subtitle: str = "", icon: str = ""):
    st.markdown(
        f'<div class="page-head"><h1>{_e(icon)} {_e(title)}</h1><p>{_e(subtitle)}</p></div>',
        unsafe_allow_html=True,
    )


def section_title(text: str):
    st.markdown(f'<div class="section-title">{_e(text)}</div>', unsafe_allow_html=True)


def brand_html() -> str:
    return ('<div class="brand"><div class="logo">🩸</div><div>'
            '<div class="name">Pathology Report<br>Analysis</div>'
            '<div class="sub">Smart blood report insights</div></div></div>')


def user_chip_html(name: str, role: str) -> str:
    initial = _e((name or "?").strip()[:1].upper())
    role_cls = "admin" if role == "admin" else "user"
    return (f'<div class="user-chip"><div class="avatar">{initial}</div><div>'
            f'<div class="who">{_e(name)}</div>'
            f'<span class="role {role_cls}">{_e(role)}</span></div></div>')


def kpi_html(label: str, value, tone: str = "") -> str:
    return (f'<div class="kpi {tone}"><div class="label">{_e(label)}</div>'
            f'<div class="value">{_e(value)}</div></div>')


def badge_html(text: str) -> str:
    """Coloured pill. Colour is chosen from the word itself."""
    t = str(text)
    cls = {
        "Normal": "b-normal", "Low": "b-low", "High": "b-high",
        "Mild": "b-mild", "Significant": "b-significant",
    }.get(t, "b-grey")
    arrow = {"Low": "↓ ", "High": "↑ "}.get(t, "")
    return f'<span class="badge {cls}">{arrow}{_e(t)}</span>'


def marker_table_html(markers: list) -> str:
    """Full table of every extracted marker, with coloured badges."""
    rows = []
    for m in markers:
        rows.append(
            "<tr>"
            f'<td><b>{_e(m["marker_name"])}</b></td>'
            f'<td class="num">{_e(fmt_num(m["value"]))} <span style="color:#64748B;font-weight:400">{_e(m["unit"])}</span></td>'
            f'<td>{_e(fmt_num(m["normal_low"]))} – {_e(fmt_num(m["normal_high"]))}</td>'
            f'<td>{badge_html(m["status"])}</td>'
            f'<td>{badge_html(m["severity"])}</td>'
            "</tr>"
        )
    head = ("<tr><th>Marker</th><th>Your value</th><th>Normal range</th>"
            "<th>Status</th><th>Severity</th></tr>")
    return f'<table class="mtable"><thead>{head}</thead><tbody>{"".join(rows)}</tbody></table>'