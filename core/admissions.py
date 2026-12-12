"""Versioned, deterministic admissions evidence; never a current personal probability.

The historical experiment is deliberately separate from AcademicProfile. Its
mixed GPA scale and legacy SAT cannot be substituted with today's profile data.
"""

import json
import logging
import math
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent / "data" / "admissions"
VERSION = "admissions-evidence-v1"
METHOD_URL = "https://github.com/animenzzz128/project-five-guys/blob/main/docs/admissions-model.md"
UC_POLICY_URL = (
    "https://admission.universityofcalifornia.edu/how-to-apply/"
    "applying-as-a-first-year/filling-out-the-application.html"
)
# Exact IPEDS IDs, not name matching; UCSF is not a first-year undergraduate campus.
UC_UNITIDS = frozenset({110635, 110644, 110653, 110662, 445188, 110671, 110680, 110705, 110714})
UCLA_UNITID = 110662
logger = logging.getLogger(__name__)


class AdmissionDataUnavailable(ValueError):
    """A bundled artifact is absent or invalid; no partial estimate should be used."""


def _finite_number(value):
    return type(value) in (int, float) and math.isfinite(value)


def test_blind(school):
    return not school.is_sample and school.unitid in UC_UNITIDS


def historical_groups(school):
    if school.is_sample or school.unitid != UCLA_UNITID:
        return []
    try:
        data = json.loads((DATA_DIR / "ucla-2025.json").read_text())
        if (data["unitid"] != UCLA_UNITID or data["year"] != 2025 or
                data["source_url"] != "https://admission.ucla.edu/apply/first-year/first-year-profile/2025" or
                not isinstance(data["groups"], list) or len(data["groups"]) != 6):
            raise ValueError("Unexpected cohort scope")
        for row in data["groups"]:
            if (not isinstance(row["name"], str) or not row["name"].strip() or
                    type(row["applicants"]) is not int or type(row["admits"]) is not int or
                    not 0 <= row["admits"] <= row["applicants"] or row["applicants"] == 0):
                raise ValueError("Invalid cohort counts")
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise AdmissionDataUnavailable("Detailed cohort data unavailable") from error
    return [{**row, "year": data["year"], "source_url": data["source_url"],
             "percent": 100 * row["admits"] / row["applicants"]} for row in data["groups"]]


def assess(school, academic=None):
    """Only facts and missing-evidence reasons. No network, writes or LLM scoring."""
    groups_unavailable = False
    try:
        groups = historical_groups(school)
    except AdmissionDataUnavailable:
        groups, groups_unavailable = [], True
        logger.error("Historical cohort artifact unavailable or invalid")
    evidence = {
        "version": VERSION, "personal_probability": None,
        "probability_status": "not_validated", "method_url": METHOD_URL,
        "school_percent": float(school.admission_rate) * 100 if school.admission_rate is not None else None,
        "groups": groups, "groups_unavailable": groups_unavailable, "has_profile": academic is not None,
        "test_blind": test_blind(school), "policy_url": UC_POLICY_URL,
        "academic_rows": [], "context_rows": [], "sat_gap": None,
    }
    if academic is None:
        return evidence

    rows = evidence["academic_rows"]
    for label, value in [("Unweighted GPA", academic.gpa_unweighted), ("Weighted GPA", academic.gpa_weighted)]:
        rows.append({"label": label, "value": str(value) if value is not None else "Not provided",
                     "note": f"Reported grading scale: {academic.gpa_scale}. No school-specific GPA conversion applied."})

    from .compass import ACT_TO_SAT

    sat = academic.sat_total or ACT_TO_SAT.get(academic.act_composite)
    label = "SAT" if academic.sat_total else "ACT converted to SAT-equivalent"
    if evidence["test_blind"]:
        note = "UC does not consider SAT/ACT for admission; no score comparison is used here."
    elif academic.test_optional:
        note = "You chose not to submit scores; saved SAT/ACT scores are excluded."
    elif sat is None:
        note = "No submitted SAT/ACT score is available."
    elif school.is_sample:
        note = "Demo school data cannot provide an admissions benchmark."
    elif school.sat_average is None:
        note = "This school has no reported SAT benchmark."
    else:
        gap = sat - school.sat_average
        evidence["sat_gap"] = gap
        note = (f"{label} {sat}; reported school average {school.sat_average}; difference {gap:+d}. "
                "This is a score comparison, not an admissions effect. Check the school's current testing policy.")
    rows.append({"label": "Test-score comparison", "value": note, "note": ""})

    course_fields = [academic.ap_courses, academic.ib_courses, academic.honors_courses, academic.dual_enrollment_courses]
    evidence["context_rows"] = [
        {"label": "Coursework", "value": f"{sum(v is not None for v in course_fields)} of 4 course-count fields supplied",
         "note": "Counts alone do not establish rigor; course choices, grades and school opportunities need review."},
        {"label": "Activities", "value": f"{academic.activities.count()} entries saved",
         "note": "Review sustained contribution, responsibility and impact. More entries do not mean a higher chance."},
        {"label": "Honors", "value": f"{academic.honors.count()} entries saved",
         "note": "Review level, selectivity and context; no validated coefficient is available."},
        {"label": "Essays and recommendations", "value": "Not assessed",
         "note": "No verified outcomes or consistent assessment rubric support a numerical adjustment."},
    ]
    return evidence


def _experimental_model():
    """Reject incomplete parameters instead of silently computing a partial model."""
    try:
        artifact = json.loads((DATA_DIR / "cmu-experiment-v1.json").read_text())
        if (artifact["model_version"] != "cmu-historical-2016-v1" or artifact["status"] != "staff_research_only" or
                artifact["current_personal_probability_supported"] is not False):
            raise ValueError("Unsupported model scope")
        formula, features = artifact["formula"], {"gpa_as_reported", "sat2400_as_reported"}
        terms = formula["terms"]
        if (formula["link"] != "sigmoid" or not _finite_number(formula["intercept"]) or
                not isinstance(terms, list) or len(terms) != 2 or {t["feature"] for t in terms} != features):
            raise ValueError("Incomplete model formula")
        for term in terms:
            if not all(_finite_number(term[k]) for k in ("beta", "center", "unit")) or term["unit"] <= 0:
                raise ValueError("Invalid model parameters")
        for feature in features:
            low, high = artifact["input_ranges"][feature]
            if not _finite_number(low) or not _finite_number(high) or low >= high:
                raise ValueError("Invalid input range")
    except (OSError, ValueError, KeyError, TypeError, OverflowError) as error:
        raise AdmissionDataUnavailable("Historical model unavailable") from error
    return artifact


def experimental_probability(gpa, sat2400):
    """Historical CMU sample calculation only, with strict domain/finite checks.

    Never call from a current student's profile or a school ranking. Input GPA
    is the source's as-reported value, not a normalized modern GPA.
    """
    artifact = _experimental_model()
    values = {"gpa_as_reported": float(gpa), "sat2400_as_reported": float(sat2400)}
    for name, value in values.items():
        low, high = artifact["input_ranges"][name]
        if not math.isfinite(value) or not low <= value <= high:
            raise ValueError(f"{name} must be within the historical sample range {low}–{high}.")
    formula = artifact["formula"]
    z = formula["intercept"] + sum(
        term["beta"] * (values[term["feature"]] - term["center"]) / term["unit"] for term in formula["terms"]
    )
    if not math.isfinite(z):
        raise ValueError("Invalid historical model parameters")
    probability = 1 / (1 + math.exp(-z)) if z >= 0 else math.exp(z) / (1 + math.exp(z))
    return {"model_version": artifact["model_version"], "sample_percent": 100 * probability,
            "personal_probability": None, "status": "historical_experiment_only"}
