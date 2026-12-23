"""
conditions.py
-------------------------------------------------------------------------
Turns out-of-range markers into "areas to discuss with your doctor".

IMPORTANT DESIGN RULE (viva talking point):
    A blood marker pattern can point towards several different conditions,
    so this module NEVER diagnoses. It says "pattern consistent with" and
    tells the user what to ask a doctor. The concern level describes how
    far out of range the MARKERS are, not how severe a disease is.

Concern level of an area:
    High      any marker in it is CRITICAL
    Moderate  any marker is Significant, or 2+ markers are flagged
    Low       a single mildly flagged marker
-------------------------------------------------------------------------
"""

import analysis

_ORDER = {"High": 0, "Moderate": 1, "Low": 2}


# ----------------------------------------------------------------------------
# helpers
# ----------------------------------------------------------------------------
def _prepare(markers: list) -> dict:
    """marker list -> {name: simple dict}; works for fresh AND database rows."""
    by = {}
    for m in markers:
        name = m["marker_name"]
        value = float(m["value"])
        by[name] = {
            "name": name,
            "value": value,
            "unit": m.get("unit") or "",
            "status": m["status"],
            "severity": m["severity"],
            "critical": bool(m.get("critical")) or analysis.is_critical(name, value),
        }
    return by


def _is(by, name, status) -> bool:
    return name in by and by[name]["status"] == status


def _describe(e: dict) -> str:
    tag = f"{e['status']}, {e['severity']}" if e["status"] != "Normal" else "Normal"
    flag = "  CRITICAL" if e["critical"] else ""
    return f"{e['name']}: {e['value']:g} {e['unit']} ({tag}){flag}"


# ----------------------------------------------------------------------------
# hint functions: one short plain-language sentence for the pattern found
# ----------------------------------------------------------------------------
def _h_diabetes(by):
    a1c, g = by.get("HbA1c"), by.get("Glucose")
    if a1c and a1c["value"] >= 6.5:
        return ("HbA1c is in the range doctors use to confirm diabetes (6.5% or higher). "
                "A doctor must confirm this with repeat testing.")
    if a1c and a1c["value"] >= 5.7:
        return "HbA1c is in the 'pre-diabetes' band (5.7 to 6.4%)."
    if g and g["value"] >= 126:
        return ("Glucose is 126 mg/dL or more. If this was a fasting sample, that is in the "
                "diabetic range and is normally repeated to confirm.")
    return ("Glucose is above 100 mg/dL. If this was a fasting sample, 100 to 125 is the "
            "'pre-diabetes' band.")


def _h_low_sugar(by):
    if by["Glucose"]["critical"]:
        return ("Blood sugar this low can be urgent. If you feel shaky, sweaty, confused or "
                "faint, get medical help now.")
    return "Low blood sugar can come from long gaps between meals, some medicines, or other causes."


def _h_anaemia(by):
    hb, mcv = by.get("Hemoglobin"), by.get("MCV")
    if not (hb and hb["status"] == "Low"):
        return ("Iron markers are low even though hemoglobin is normal. This can be an early "
                "sign of iron deficiency.")
    if mcv is None:
        return ("Hemoglobin is low (anaemia pattern). MCV was not found in this report, so "
                "the type of anaemia cannot be narrowed down.")
    if mcv["status"] == "Low":
        return ("Low hemoglobin with small red cells (low MCV) is the classic pattern of "
                "iron-deficiency anaemia. It is also seen in thalassaemia trait.")
    if mcv["status"] == "High":
        return ("Low hemoglobin with large red cells (high MCV) is often linked to vitamin "
                "B12 or folate deficiency.")
    return ("Low hemoglobin with normal-sized red cells has several possible causes, such as "
            "blood loss, long-term illness, early iron deficiency or kidney problems.")


def _h_high_hb(by):
    return ("High hemoglobin or red cell values can be linked to dehydration, smoking, high "
            "altitude or, less often, bone-marrow conditions.")


def _h_lipids(by):
    if by.get("Triglycerides", {}).get("critical"):
        return ("Very high triglycerides (above 500 mg/dL) can also inflame the pancreas. "
                "Please see a doctor soon.")
    return ("These values are modifiable risk factors for heart and blood-vessel disease. "
            "Diet, activity and, if needed, medicines can improve them.")


def _h_kidney(by):
    if _is(by, "Creatinine", "High") and _is(by, "Urea", "High"):
        return ("Creatinine and urea are both raised. This pattern can reflect reduced kidney "
                "filtration, dehydration or a very high-protein diet, and needs a doctor's review.")
    return ("A single raised kidney marker is often temporary (dehydration, heavy exercise, a "
            "protein-rich meal) and is usually rechecked.")


def _h_liver(by):
    if _is(by, "ALT (SGPT)", "High") and _is(by, "AST (SGOT)", "High"):
        return ("ALT and AST are both raised, a pattern of liver-cell irritation. Common causes "
                "include fatty liver, infections, alcohol and some medicines.")
    if _is(by, "Total Bilirubin", "High"):
        return ("Raised bilirubin can cause yellowing of the eyes or skin. Please have this "
                "checked by a doctor.")
    if _is(by, "Albumin", "Low"):
        return "Low albumin can reflect reduced protein production by the liver or poor nutrition."
    return "A raised liver marker has many possible causes and is usually repeated and reviewed."


def _h_thyroid(by):
    tsh, ft4 = by.get("TSH"), by.get("Free T4")
    if _is(by, "TSH", "High") and _is(by, "Free T4", "Low"):
        return "High TSH with low Free T4 is the pattern of an underactive thyroid (hypothyroidism)."
    if _is(by, "TSH", "High"):
        return ("High TSH with a normal or missing Free T4 can be an early or 'subclinical' "
                "underactive thyroid and is usually repeated.")
    if _is(by, "TSH", "Low") and _is(by, "Free T4", "High"):
        return "Low TSH with high Free T4 is the pattern of an overactive thyroid (hyperthyroidism)."
    if _is(by, "TSH", "Low"):
        return ("Low TSH with a normal or missing Free T4 can be an early or 'subclinical' "
                "overactive thyroid and is usually repeated.")
    return "A thyroid hormone is out of range; thyroid problems are usually confirmed with TSH and Free T4 together."


def _h_infection(by):
    if _is(by, "CRP", "High"):
        return "CRP rises with infection or inflammation. It does not show where the problem is."
    return ("Raised white cells or ESR can accompany infection, inflammation, stress or "
            "smoking. A doctor usually reads them together with symptoms.")


def _h_low_wbc(by):
    return ("Low white cells can follow viral infections or relate to medicines, vitamin B12 or "
            "folate deficiency. A persistently low count needs review.")


def _h_platelets(by):
    if _is(by, "Platelet Count", "Low"):
        if by["Platelet Count"]["critical"]:
            return ("Platelets are very low. Watch for bleeding, bruising or black stools and "
                    "contact a doctor promptly.")
        return ("Low platelets can occur with viral fevers such as dengue, some medicines and "
                "other conditions. Watch for unusual bruising or bleeding.")
    return ("High platelets are most often a reaction to infection, inflammation or iron "
            "deficiency, and are usually rechecked.")


def _h_vitamins(by):
    parts = []
    if _is(by, "Vitamin D", "Low"):
        parts.append("Vitamin D deficiency is very common; sunlight exposure and diet matter.")
    if _is(by, "Vitamin B12", "Low"):
        parts.append("Low B12 can cause tiredness or tingling in hands and feet. Vegetarian "
                     "diets and some medicines are common causes.")
    return " ".join(parts)


def _h_electrolytes(by):
    if any(by[n]["critical"] for n in ("Sodium", "Potassium", "Calcium") if n in by):
        return ("One of these is far outside the range, which can be urgent. Contact a doctor "
                "promptly.")
    return ("Electrolytes are affected by hydration, vomiting or diarrhoea, medicines, and "
            "kidney or hormone conditions.")


def _h_uric(by):
    return ("High uric acid can lead to gout (painful joints) or kidney stones in some people. "
            "Diet, fluids and weight all play a role.")


# ----------------------------------------------------------------------------
# the rules.  signals = ANY of these starts the area.
#             support = shown as extra evidence only if the area was triggered.
# ----------------------------------------------------------------------------
RULES = [
    {"area": "Diabetes / high blood sugar", "icon": "🍬",
     "signals": [("Glucose", "High"), ("HbA1c", "High")], "support": [],
     "hint": _h_diabetes,
     "ask": "a repeat fasting glucose or HbA1c test, and diet and activity changes."},
    {"area": "Low blood sugar", "icon": "🍬",
     "signals": [("Glucose", "Low")], "support": [],
     "hint": _h_low_sugar,
     "ask": "what could be causing the low value and how to respond to symptoms."},
    {"area": "Anaemia / iron status", "icon": "🩸",
     "signals": [("Hemoglobin", "Low"), ("Ferritin", "Low"), ("Serum Iron", "Low")],
     "support": [("MCV", "Low"), ("MCV", "High"), ("MCH", "Low"), ("RBC Count", "Low"),
                 ("Hematocrit", "Low"), ("RDW", "High"), ("Vitamin B12", "Low")],
     "hint": _h_anaemia,
     "ask": "whether iron, B12 or other tests are needed to find the cause."},
    {"area": "Raised hemoglobin / red cells", "icon": "🩸",
     "signals": [("Hemoglobin", "High"), ("RBC Count", "High"), ("Hematocrit", "High")],
     "support": [], "hint": _h_high_hb,
     "ask": "whether hydration, smoking or another cause explains this."},
    {"area": "Cholesterol / heart-disease risk", "icon": "❤️",
     "signals": [("Total Cholesterol", "High"), ("LDL Cholesterol", "High"),
                 ("Triglycerides", "High"), ("HDL Cholesterol", "Low")],
     "support": [], "hint": _h_lipids,
     "ask": "your overall heart-risk, diet, exercise and whether treatment is needed."},
    {"area": "Kidney function", "icon": "🫘",
     "signals": [("Creatinine", "High"), ("Urea", "High")],
     "support": [("Potassium", "High"), ("Uric Acid", "High")], "hint": _h_kidney,
     "ask": "a repeat kidney test and a urine test."},
    {"area": "Liver function", "icon": "🫀",
     "signals": [("ALT (SGPT)", "High"), ("AST (SGOT)", "High"), ("ALP", "High"),
                 ("GGT", "High"), ("Total Bilirubin", "High"), ("Albumin", "Low")],
     "support": [("Total Protein", "Low")], "hint": _h_liver,
     "ask": "alcohol, medicines and a liver ultrasound if advised."},
    {"area": "Thyroid", "icon": "🦋",
     "signals": [("TSH", "High"), ("TSH", "Low"), ("Free T4", "High"), ("Free T4", "Low")],
     "support": [], "hint": _h_thyroid,
     "ask": "a repeat TSH with Free T4 and your symptoms."},
    {"area": "Infection / inflammation", "icon": "🦠",
     "signals": [("WBC Count", "High"), ("ESR", "High"), ("CRP", "High")],
     "support": [], "hint": _h_infection,
     "ask": "whether your symptoms point to an infection that needs treatment."},
    {"area": "Low white blood cells", "icon": "🦠",
     "signals": [("WBC Count", "Low")], "support": [], "hint": _h_low_wbc,
     "ask": "a repeat blood count and any recent illness or medicines."},
    {"area": "Platelets (clotting cells)", "icon": "🩹",
     "signals": [("Platelet Count", "Low"), ("Platelet Count", "High")],
     "support": [("MPV", "Low"), ("MPV", "High")], "hint": _h_platelets,
     "ask": "a repeat count, especially if you have fever, bruising or bleeding."},
    {"area": "Vitamin deficiency", "icon": "💊",
     "signals": [("Vitamin D", "Low"), ("Vitamin B12", "Low")], "support": [],
     "hint": _h_vitamins,
     "ask": "diet, sunlight and whether supplements are appropriate for you."},
    {"area": "Electrolyte balance", "icon": "⚡",
     "signals": [("Sodium", "Low"), ("Sodium", "High"), ("Potassium", "Low"),
                 ("Potassium", "High"), ("Chloride", "Low"), ("Chloride", "High"),
                 ("Calcium", "Low"), ("Calcium", "High")],
     "support": [], "hint": _h_electrolytes,
     "ask": "hydration, medicines and whether a repeat test is needed soon."},
    {"area": "Gout / high uric acid", "icon": "🦶",
     "signals": [("Uric Acid", "High")], "support": [], "hint": _h_uric,
     "ask": "diet, fluids and whether joint pain has been a problem."},
]


# ----------------------------------------------------------------------------
# main function
# ----------------------------------------------------------------------------
def detect_conditions(markers: list) -> list:
    """
    markers: list of marker dicts (fresh from analysis, or rows from the DB).
    Returns a list of dicts sorted most-concerning first:
        {area, icon, concern, evidence[list of str], hint, ask, critical}
    """
    by = _prepare(markers)
    found = []

    for rule in RULES:
        triggered = [by[n] for n, s in rule["signals"] if _is(by, n, s)]
        if not triggered:
            continue
        # unique evidence, signals first, then supporting markers
        evidence = list({e["name"]: e for e in triggered}.values())
        names = {e["name"] for e in evidence}
        for n, s in rule["support"]:
            if _is(by, n, s) and n not in names:
                evidence.append(by[n])
                names.add(n)

        critical = any(e["critical"] for e in evidence)
        if critical:
            concern = "High"
        elif len(evidence) >= 2 or any(e["severity"] == "Significant" for e in evidence):
            concern = "Moderate"
        else:
            concern = "Low"

        found.append({
            "area": rule["area"],
            "icon": rule["icon"],
            "concern": concern,
            "evidence": [_describe(e) for e in evidence],
            "hint": rule["hint"](by),
            "ask": rule["ask"],
            "critical": critical,
        })

    found.sort(key=lambda c: _ORDER[c["concern"]])
    return found


# ----------------------------------------------------------------------------
# text versions (for the AI prompt and the .txt download)
# ----------------------------------------------------------------------------
def as_prompt_text(markers: list) -> str:
    """Compact text for the LLM prompt (context only, no diagnosis)."""
    items = detect_conditions(markers)
    if not items:
        return "None"
    return "\n".join(f"- {c['area']} ({c['concern']} concern): " + "; ".join(c["evidence"])
                     for c in items)


def as_text_lines(markers: list) -> list:
    """Lines for the downloadable summary."""
    items = detect_conditions(markers)
    if not items:
        return ["No condition patterns were noticed."]
    lines = []
    for c in items:
        lines.append(f"{c['area']} - concern level: {c['concern']}")
        for e in c["evidence"]:
            lines.append(f"  * {e}")
        if c["hint"]:
            lines.append(f"  {c['hint']}")
        lines.append(f"  Ask your doctor about: {c['ask']}")
        lines.append("")
    return lines


# ----------------------------------------------------------------------------
# Streamlit UI (imported lazily so this file can be tested without Streamlit)
# ----------------------------------------------------------------------------
def render_critical_banner(markers: list):
    import streamlit as st
    crit = [m for m in markers
            if analysis.is_critical(m["marker_name"], m["value"])]
    if crit:
        names = ", ".join(f"{m['marker_name']} ({float(m['value']):g} {m.get('unit') or ''})"
                          for m in crit)
        st.error(f"🚨 **Please see a doctor soon.** These values are far outside the normal "
                 f"range: {names}.")


def render_condition_cards(markers: list):
    import streamlit as st
    items = detect_conditions(markers)
    if not items:
        st.success("✅ No condition patterns were noticed in the detected markers.")
        return

    colour = {"High": "🔴", "Moderate": "🟠", "Low": "🟡"}
    for c in items:
        with st.container(border=True):
            st.markdown(f"**{c['icon']} {c['area']}**  ·  {colour[c['concern']]} "
                        f"concern level: **{c['concern']}**")
            for e in c["evidence"]:
                st.markdown(f"- {e}")
            if c["hint"]:
                st.write(c["hint"])
            st.caption(f"💬 Ask your doctor about: {c['ask']}")

    st.caption("These are patterns in your numbers, not a diagnosis. The concern level shows how "
               "far the markers are from normal, not how serious a disease is. Only a doctor "
               "can diagnose a condition.")