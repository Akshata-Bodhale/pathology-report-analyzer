"""
analysis.py  (v4)
-------------------------------------------------------------------------
The "no AI" part of the pipeline: regex + arithmetic only.

 * finds 37 common blood markers inside the text extracted from a PDF
 * decides Normal / Low / High, and Mild / Significant severity
 * NEW: flags "critical" values (far outside the range -> see a doctor soon)
 * NEW: sex-specific reference ranges for markers that differ for women
 * NEW: looks_like_blood_report() to reject non-medical PDFs

Critical limits are simplified teaching thresholds, not clinical rules.
-------------------------------------------------------------------------
"""

import re
from dataclasses import dataclass


# ============================================================================
# 1. REFERENCE RANGES  (general adult values; labs vary slightly)
#    canonical_name -> (normal_low, normal_high, unit)
# ============================================================================
NORMAL_RANGES = {
    # --- original 15 -------------------------------------------------------
    "Hemoglobin":        (13.0,    17.0,     "g/dL"),
    "RBC Count":         (4.5,     5.5,      "million/uL"),
    "WBC Count":         (4000,    11000,    "cells/uL"),
    "Platelet Count":    (150000,  450000,   "cells/uL"),
    "Hematocrit":        (38.0,    50.0,     "%"),
    "Glucose":           (70,      100,      "mg/dL"),
    "Total Cholesterol": (0,       200,      "mg/dL"),
    "HDL Cholesterol":   (40,      60,       "mg/dL"),
    "LDL Cholesterol":   (0,       100,      "mg/dL"),
    "Triglycerides":     (0,       150,      "mg/dL"),
    "Creatinine":        (0.6,     1.3,      "mg/dL"),
    "Urea":              (7,       20,       "mg/dL"),
    "ALT (SGPT)":        (7,       56,       "U/L"),
    "AST (SGOT)":        (10,      40,       "U/L"),
    "TSH":               (0.4,     4.0,      "mIU/L"),
    # --- blood count details ----------------------------------------------
    "MCV":               (80,      100,      "fL"),
    "MCH":               (27,      33,       "pg"),
    "MCHC":              (32,      36,       "g/dL"),
    "RDW":               (11.5,    14.5,     "%"),
    "MPV":               (7.5,     11.5,     "fL"),
    "ESR":               (0,       20,       "mm/hr"),
    # --- diabetes ----------------------------------------------------------
    "HbA1c":             (4.0,     5.6,      "%"),
    # --- electrolytes and minerals ----------------------------------------
    "Sodium":            (135,     145,      "mmol/L"),
    "Potassium":         (3.5,     5.1,      "mmol/L"),
    "Chloride":          (98,      107,      "mmol/L"),
    "Calcium":           (8.5,     10.5,     "mg/dL"),
    # --- liver ------------------------------------------------------------
    "Total Bilirubin":   (0.1,     1.2,      "mg/dL"),
    "ALP":               (44,      147,      "U/L"),
    "GGT":               (9,       48,       "U/L"),
    "Total Protein":     (6.0,     8.3,      "g/dL"),
    "Albumin":           (3.5,     5.0,      "g/dL"),
    # --- kidney / gout ----------------------------------------------------
    "Uric Acid":         (3.5,     7.2,      "mg/dL"),
    # --- thyroid ----------------------------------------------------------
    "Free T4":           (0.8,     1.8,      "ng/dL"),
    # --- vitamins and iron ------------------------------------------------
    "Vitamin D":         (30,      100,      "ng/mL"),
    "Vitamin B12":       (200,     900,      "pg/mL"),
    "Ferritin":          (30,      400,      "ng/mL"),
    "Serum Iron":        (60,      170,      "ug/dL"),
    # --- inflammation -----------------------------------------------------
    "CRP":               (0,       5,        "mg/L"),
}

# Female-specific adult ranges (anything not listed uses the general range).
FEMALE_RANGES = {
    "Hemoglobin":        (12.0,    15.5,     "g/dL"),
    "RBC Count":         (4.1,     5.1,      "million/uL"),
    "Hematocrit":        (36.0,    46.0,     "%"),
    "Creatinine":        (0.5,     1.1,      "mg/dL"),
    "HDL Cholesterol":   (50,      60,       "mg/dL"),
    "Ferritin":          (13,      150,      "ng/mL"),
    "Uric Acid":         (2.6,     6.0,      "mg/dL"),
    "Serum Iron":        (50,      170,      "ug/dL"),
    "GGT":               (9,       32,       "U/L"),
}

# ============================================================================
# 2. CRITICAL LIMITS  (low_limit, high_limit)  None = no limit on that side.
#    A value beyond these is shown as CRITICAL: "see a doctor soon".
# ============================================================================
CRITICAL_LIMITS = {
    "Hemoglobin":     (7.0,    None),
    "Glucose":        (54,     250),
    "Potassium":      (3.0,    6.0),
    "Sodium":         (125,    155),
    "Calcium":        (7.0,    12.0),
    "Platelet Count": (50000,  None),
    "WBC Count":      (2000,   30000),
    "Creatinine":     (None,   3.0),
    "Triglycerides":  (None,   500),
}


def is_critical(marker_name: str, value: float) -> bool:
    """True if `value` is beyond the critical limit for that marker."""
    low, high = CRITICAL_LIMITS.get(marker_name, (None, None))
    value = float(value)
    if low is not None and value < low:
        return True
    if high is not None and value > high:
        return True
    return False


# ============================================================================
# 3. NAME VARIANTS a lab report might use for each marker
# ============================================================================
MARKER_ALIASES = {
    "Hemoglobin":        ["Hemoglobin", "Haemoglobin", "Hb"],
    "RBC Count":         ["RBC Count", "Red Blood Cell Count", "Red Blood Cells", "RBC"],
    "WBC Count":         ["WBC Count", "White Blood Cell Count", "White Blood Cells",
                          "Total Leukocyte Count", "TLC", "WBC"],
    "Platelet Count":    ["Platelet Count", "Platelets", "PLT"],
    "Hematocrit":        ["Hematocrit", "Haematocrit", "Packed Cell Volume", "PCV", "HCT"],
    "Glucose":           ["Fasting Blood Glucose", "Fasting Blood Sugar", "Fasting Glucose",
                          "Blood Glucose", "Random Blood Sugar", "FBS", "Glucose"],
    "Total Cholesterol": ["Total Cholesterol", "Cholesterol Total", "Cholesterol, Total"],
    "HDL Cholesterol":   ["HDL Cholesterol", "HDL-C", "HDL"],
    "LDL Cholesterol":   ["LDL Cholesterol", "LDL-C", "LDL"],
    "Triglycerides":     ["Triglycerides", "TG"],
    "Creatinine":        ["Serum Creatinine", "Creatinine"],
    "Urea":              ["Blood Urea", "Urea", "BUN"],
    "ALT (SGPT)":        ["ALT (SGPT)", "ALT/SGPT", "Alanine Aminotransferase",
                          "Alanine Transaminase", "SGPT", "ALT"],
    "AST (SGOT)":        ["AST (SGOT)", "AST/SGOT", "Aspartate Aminotransferase",
                          "Aspartate Transaminase", "SGOT", "AST"],
    "TSH":               ["Thyroid Stimulating Hormone", "TSH"],
    "MCV":               ["Mean Corpuscular Volume", "MCV"],
    "MCH":               ["Mean Corpuscular Hemoglobin", "MCH"],
    "MCHC":              ["Mean Corpuscular Hemoglobin Concentration", "MCHC"],
    "RDW":               ["Red Cell Distribution Width", "RDW-CV", "RDW"],
    "MPV":               ["Mean Platelet Volume", "MPV"],
    "ESR":               ["Erythrocyte Sedimentation Rate", "ESR"],
    "HbA1c":             ["Glycosylated Hemoglobin", "Glycated Hemoglobin",
                          "HbA1c", "HB A1c", "A1c"],
    "Sodium":            ["Sodium", "Na+"],
    "Potassium":         ["Potassium", "K+"],
    "Chloride":          ["Chloride", "Cl-"],
    "Calcium":           ["Serum Calcium", "Calcium"],
    "Total Bilirubin":   ["Total Bilirubin", "Bilirubin Total", "Bilirubin, Total"],
    "ALP":               ["Alkaline Phosphatase", "ALP"],
    "GGT":               ["Gamma Glutamyl Transferase", "Gamma GT", "GGT"],
    "Total Protein":     ["Total Protein", "Protein Total", "Protein, Total"],
    "Albumin":           ["Serum Albumin", "Albumin"],
    "Uric Acid":         ["Uric Acid"],
    "Free T4":           ["Free Thyroxine", "Free T4", "FT4"],
    "Vitamin D":         ["25-Hydroxy Vitamin D", "25(OH) Vitamin D", "25 OH Vitamin D",
                          "Vitamin D Total", "Vitamin D3", "Vitamin D"],
    "Vitamin B12":       ["Vitamin B12", "Vitamin B-12", "Cyanocobalamin"],
    "Ferritin":          ["Ferritin"],
    "Serum Iron":        ["Serum Iron", "Iron"],
    "CRP":               ["C-Reactive Protein", "C Reactive Protein", "CRP"],
}

# ---- guards that stop an alias matching the WRONG line of a report ---------
_CHOLESTEROL_EXCLUDE_PREFIXES = ["HDL ", "LDL ", "VLDL ", "Non-HDL "]

# text that must NOT come right BEFORE the alias
_NOT_BEFORE = {
    # "Mean Corpuscular Hemoglobin 28" is MCH, "Glycated Hemoglobin 6.8" is HbA1c
    "Hemoglobin": r"(?<!Corpuscular )(?<!Glycosylated )(?<!Glycated )",
    # "Estimated Average Glucose 117" is not a fasting glucose
    "Glucose": r"(?<!Average )(?<!Urine )",
    "Total Cholesterol": "".join(f"(?<!{re.escape(p)})" for p in _CHOLESTEROL_EXCLUDE_PREFIXES),
}
# text that must NOT come right AFTER the alias
_NOT_AFTER = {
    "Hemoglobin": r"(?!\s*\(?\s*(?:Hb\s*)?A1c)",   # "HbA1c" / "Hemoglobin A1c" is not Hemoglobin
    "Creatinine": r"(?!\s*Clearance)",    # "Creatinine Clearance" is not Creatinine
    "Vitamin D": r"(?!\d)",               # "Vitamin D3 25" must not capture "3"
}


def _build_pattern(marker_name: str) -> re.Pattern:
    aliases = sorted(MARKER_ALIASES[marker_name], key=len, reverse=True)
    alias_group = "|".join(re.escape(a) for a in aliases)
    before = _NOT_BEFORE.get(marker_name, "")
    after = _NOT_AFTER.get(marker_name, "")
    # alias, optional "(abbreviation)", optional separator, then a number
    # that STARTS with a digit.  e.g. "Glycated Hemoglobin (HbA1c)  6.8"
    pattern = (rf"{before}\b(?:{alias_group}){after}"
               rf"(?:\s*\([^)]{{1,20}}\))?\s*[:\-]?\s*(\d[\d,]*\.?\d*)")
    return re.compile(pattern, re.IGNORECASE)


_COMPILED_PATTERNS = {name: _build_pattern(name) for name in NORMAL_RANGES}
MARKER_PATTERNS = _COMPILED_PATTERNS


# ============================================================================
# 4. SEVERITY
# ============================================================================
@dataclass
class SeverityResult:
    status: str     # "Normal" | "Low" | "High"
    severity: str   # "Normal" | "Mild" | "Significant"


def calculate_severity(value: float, low: float, high: float) -> SeverityResult:
    """Normal / Low / High, and Mild (<=10% of range width outside) or Significant."""
    range_width = high - low
    if range_width <= 0:
        range_width = 1

    if low <= value <= high:
        return SeverityResult(status="Normal", severity="Normal")

    distance = (low - value) if value < low else (value - high)
    percent_outside = (distance / range_width) * 100
    severity = "Mild" if percent_outside <= 10 else "Significant"
    status = "Low" if value < low else "High"
    return SeverityResult(status=status, severity=severity)


def _parse_number(raw: str) -> float:
    return float(raw.replace(",", ""))


def _is_female(gender) -> bool:
    return str(gender or "").strip().lower() == "female"


def get_ranges(gender=None) -> dict:
    """Range table for this person ('female'/'Female' -> female ranges)."""
    ranges = dict(NORMAL_RANGES)
    if _is_female(gender):
        ranges.update(FEMALE_RANGES)
    return ranges


# ============================================================================
# 5. PARSING
# ============================================================================
def parse_blood_markers(text: str, gender=None) -> list:
    """
    Scan the report text for every known marker. Markers not found are
    skipped (we never invent a value).

    Each result dict:
        marker_name, value, unit, normal_low, normal_high,
        status, severity, critical (bool)
    """
    results = []
    for marker_name, (low, high, unit) in get_ranges(gender).items():
        match = _COMPILED_PATTERNS[marker_name].search(text)
        if not match:
            continue
        try:
            value = _parse_number(match.group(1))
        except ValueError:
            continue

        result = calculate_severity(value, low, high)
        results.append({
            "marker_name": marker_name,
            "value": value,
            "unit": unit,
            "normal_low": low,
            "normal_high": high,
            "status": result.status,
            "severity": result.severity,
            "critical": is_critical(marker_name, value),
        })
    return results


def get_flagged_markers(markers: list) -> list:
    """Only the markers that are out of range."""
    return [m for m in markers if m["status"] != "Normal"]


def get_critical_markers(markers: list) -> list:
    """Only the markers beyond their critical limit."""
    return [m for m in markers if is_critical(m["marker_name"], m["value"])]


# ============================================================================
# 6. "IS THIS EVEN A BLOOD REPORT?" CHECK
# ============================================================================
_MEDICAL_KEYWORDS = [
    "hemoglobin", "haemoglobin", "complete blood count", "cbc", "lipid profile",
    "reference range", "reference interval", "specimen", "pathology", "laboratory",
    "serum", "plasma", "platelet", "leukocyte", "cholesterol", "glucose",
    "creatinine", "thyroid", "liver function", "kidney function", "blood test",
    "units", "sample collected", "patient name",
]


def looks_like_blood_report(text: str, markers: list) -> bool:
    """2+ known markers, OR 1 marker + 2 lab keywords, OR 4+ lab keywords."""
    lowered = text.lower()
    keyword_hits = sum(1 for k in _MEDICAL_KEYWORDS if k in lowered)
    if len(markers) >= 2:
        return True
    if len(markers) == 1 and keyword_hits >= 2:
        return True
    return keyword_hits >= 4


# ============================================================================
# EXTRA MARKERS (general adult reference ranges; labs vary slightly)
# ============================================================================
NORMAL_RANGES.update({
    # Blood count details
    "MCV":              (80,    100,   "fL"),
    "MCH":              (27,    33,    "pg"),
    "MCHC":             (32,    36,    "g/dL"),
    "RDW":              (11.5,  14.5,  "%"),
    "MPV":              (7.5,   11.5,  "fL"),
    "ESR":              (0,     20,    "mm/hr"),
    # Diabetes
    "HbA1c":            (4.0,   5.6,   "%"),
    # Electrolytes and minerals
    "Sodium":           (135,   145,   "mmol/L"),
    "Potassium":        (3.5,   5.1,   "mmol/L"),
    "Chloride":         (98,    107,   "mmol/L"),
    "Calcium":          (8.5,   10.5,  "mg/dL"),
    # Liver
    "Total Bilirubin":  (0.1,   1.2,   "mg/dL"),
    "ALP":              (44,    147,   "U/L"),
    "GGT":              (9,     48,    "U/L"),
    "Total Protein":    (6.0,   8.3,   "g/dL"),
    "Albumin":          (3.5,   5.0,   "g/dL"),
    # Kidney
    "Uric Acid":        (3.5,   7.2,   "mg/dL"),
    # Thyroid
    "Free T4":          (0.8,   1.8,   "ng/dL"),
    # Vitamins and iron
    "Vitamin D":        (30,    100,   "ng/mL"),
    "Vitamin B12":      (200,   900,   "pg/mL"),
    "Ferritin":         (30,    400,   "ng/mL"),
    "Serum Iron":       (60,    170,   "ug/dL"),
    # Inflammation
    "CRP":              (0,     5,     "mg/L"),
})

MARKER_ALIASES.update({
    "MCV":             ["Mean Corpuscular Volume", "MCV"],
    "MCH":             ["Mean Corpuscular Hemoglobin", "MCH"],
    "MCHC":            ["Mean Corpuscular Hemoglobin Concentration", "MCHC"],
    "RDW":             ["Red Cell Distribution Width", "RDW-CV", "RDW"],
    "MPV":             ["Mean Platelet Volume", "MPV"],
    "ESR":             ["Erythrocyte Sedimentation Rate", "ESR"],
    "HbA1c":           ["Glycosylated Hemoglobin", "Glycated Hemoglobin",
                        "HbA1c", "HB A1c", "A1c"],
    "Sodium":          ["Sodium", "Na+"],
    "Potassium":       ["Potassium", "K+"],
    "Chloride":        ["Chloride", "Cl-"],
    "Calcium":         ["Serum Calcium", "Calcium"],
    "Total Bilirubin": ["Total Bilirubin", "Bilirubin Total", "Bilirubin, Total"],
    "ALP":             ["Alkaline Phosphatase", "ALP"],
    "GGT":             ["Gamma Glutamyl Transferase", "Gamma GT", "GGT"],
    "Total Protein":   ["Total Protein", "Protein Total", "Protein, Total"],
    "Albumin":         ["Serum Albumin", "Albumin"],
    "Uric Acid":       ["Uric Acid"],
    "Free T4":         ["Free Thyroxine", "Free T4", "FT4"],
    "Vitamin D":       ["25-Hydroxy Vitamin D", "25(OH) Vitamin D", "Vitamin D"],
    "Vitamin B12":     ["Vitamin B12", "Vitamin B-12", "Cyanocobalamin"],
    "Ferritin":        ["Ferritin"],
    "Serum Iron":      ["Serum Iron", "Iron"],
    "CRP":             ["C-Reactive Protein", "C Reactive Protein", "CRP"],
})

# Female-specific ranges for the markers that differ by sex.
# >>> Add these to your existing female-range dictionary (the one that already
# >>> holds Hemoglobin, RBC Count, Hematocrit, Creatinine, HDL Cholesterol).
EXTRA_FEMALE_RANGES = {
    "Ferritin":   (13,   150,  "ng/mL"),
    "Uric Acid":  (2.6,  6.0,  "mg/dL"),
    "Serum Iron": (50,   170,  "ug/dL"),
    "GGT":        (9,    32,   "U/L"),
}