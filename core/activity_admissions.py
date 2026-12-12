"""An optional reported-role experiment, separate from the 2019 academic model."""
import json
import logging
import math
import re

from accounts.models import ApplicantType

from .admissions import DATA_DIR, AdmissionDataUnavailable, _finite_number
from .student_admissions import _percentile, _sigmoid

VERSION = "forum-activities-v1"
SOURCE_URL = "https://github.com/shreybirmiwal/college-predictor"
GUIDE_URL = "https://github.com/animenzzz128/project-five-guys/blob/main/docs/admissions-activities.md"
SCHOOLS = frozenset({130794, 217156})
logger = logging.getLogger(__name__)

# Same frozen reported-role vocabulary as the outcome-blinded source coding.
ROLE = re.compile(
    r"\b(?:vice[ -]?president|(?:co[ -]?)?president|(?:co[ -]?)?captain|(?:co[ -]?)?founder|"
    r"editor[ -]in[ -]chief|chief editor|(?:lead|head) organi[sz]er|(?:co[ -]?)?director|"
    r"(?:co[ -]?)?chair(?:person)?|team lead(?:er)?|group leader|section leader|drum major|"
    r"lead developer|treasurer|secretary|primary caregiver)\b", re.I)
ROLE_EXCLUDE = re.compile(r"(?:president['’]?s?\s+(?:volunteer|award|list)|presidential|"
                          r"founder['’]?s?\s+(?:award|scholarship))", re.I)
NEGATED = re.compile(r"\b(?:not|never|no|wasn't|weren't|didn't|wasn’t|didn’t|failed|unsuccessful|applied|"
                     r"hope|hopefully|future|running for|ran for|want to|will be|will become)"
                     r"(?:\W+\w+){0,3}\W*$", re.I)


def reported_role(text):
    """Return 1, 0 (not documented), or None (ambiguous); never a quality rating."""
    found, ambiguous = False, False
    for raw in text.splitlines():
        line = raw.replace("**", "").replace("__", "").strip().lstrip("#>*- ").strip()
        line = re.sub(r"^\d+[.)]?\s*", "", line).strip(" *\\")
        if not line or re.match(r"^List all (?:awards|extracurricular|extracurriculars)", line, re.I):
            continue
        matches = list(ROLE.finditer(line))
        for match in matches:
            context = line[max(0, match.start() - 20):match.end() + 45]
            if ROLE_EXCLUDE.search(context):
                continue
            if NEGATED.search(line[max(0, match.start() - 35):match.start()]):
                ambiguous = True
                continue
            found = True
        if re.search(r"\bI (?:co[ -]?)?founded\b|^(?:co[ -]?)?founded\b", line, re.I):
            found = True
        if not matches and re.search(r"\bleadership\b|\bfounding member\b|"
                                     r"\b(?:head|leader|organizer|coordinator|officer)\b", line, re.I):
            if not re.search(r"\bno leadership\b", line, re.I):
                ambiguous = True
    return 1 if found else None if ambiguous else 0


def profile_role(academic):
    entries = list(academic.activities.all())
    if not entries:
        return None
    # The structured Role field names the student's role; a description may
    # mention somebody else's title or an award named after a president.
    ambiguous_reference = re.compile(r"\b(?:assistant|aide|advisor|adviser)\s+(?:to|for)\b", re.I)
    roles = [a.role for a in entries if not ambiguous_reference.search(a.role)]
    value = reported_role("\n".join(roles))
    # An empty role on a saved item is missing information, not a negative label.
    if value != 1 and (len(roles) != len(entries) or
                       any(not a.role.strip() or not re.search(r"[A-Za-z]", a.role) for a in entries)):
        return None
    documented_nonlead = re.compile(r"\b(?:member|participant|volunteer|intern|assistant|researcher|tutor|employee|"
                                    r"athlete|player|musician|student|developer|coder|programmer|writer|designer)\b|"
                                    r"\bno leadership\b", re.I)
    if value == 0 and not all(documented_nonlead.search(role) for role in roles):
        return None
    return value


def load_model():
    try:
        data = json.loads((DATA_DIR / "activity-v1.json").read_text())
        if (data["version"] != VERSION or data["probability_kind"] != "historical_source_sample" or
                data["source_url"] != SOURCE_URL or data["application_years_verified"] is not False or
                data["posted_years"] != [2020, 2024] or data["feature_rule"] != "reported-evidence-prototype-v3" or
                data["reference"] != {"sat": 1500, "gpa": 3.9, "leadership": 0} or
                data["units"] != {"sat": 100, "gpa": .1, "leadership": 1} or data["honor_coefficient"] is not None or
                not isinstance(data["schools"], dict) or set(data["schools"]) != {str(i) for i in SCHOOLS}):
            raise ValueError("Unreviewed activity scope")
        slopes = data["slopes"]
        if not isinstance(slopes, list) or len(slopes) != 3 or not all(
                _finite_number(v) and 0 < v < 100 for v in slopes):
            raise ValueError("Invalid activity coefficients")
        for s in data["schools"].values():
            if not _finite_number(s["intercept"]) or abs(s["intercept"]) >= 100:
                raise ValueError("Invalid intercept")
            if (not all(type(s[k]) is int for k in ("n", "accepted", "rejected")) or s["n"] < 80 or
                    s["n"] != s["accepted"] + s["rejected"] or min(s["accepted"], s["rejected"]) < 20):
                raise ValueError("Invalid counts")
            counts = s["leadership_counts"]
            if (not isinstance(counts, dict) or set(counts) != {"0", "1"} or
                    not all(type(v) is int and v >= 0 for v in counts.values()) or sum(counts.values()) != s["n"]):
                raise ValueError("Invalid reported-role counts")
            for key, minimum, maximum in (("sat", 400, 1600), ("gpa", 0, 4)):
                lo, hi = s["ranges"][key]
                if not all(_finite_number(v) for v in (lo, hi)) or not minimum <= lo < hi <= maximum:
                    raise ValueError("Invalid input domain")
            if not isinstance(s["bootstrap"], list) or len(s["bootstrap"]) != 200 or any(
                    not isinstance(b, list) or len(b) != 4 or
                    not all(_finite_number(v) and abs(v) < 100 for v in b) for b in s["bootstrap"]):
                raise ValueError("Incomplete uncertainty parameters")
    except (OSError, ValueError, TypeError, KeyError, OverflowError) as error:
        raise AdmissionDataUnavailable("Activity experiment unavailable") from error
    return data


def estimate(school, academic, applicant_type=None):
    result = {"status": "unavailable", "sample_percent": None, "personal_probability": None,
              "version": VERSION, "source_url": SOURCE_URL, "guide_url": GUIDE_URL}

    def blocked(reason):
        return {**result, "reason": reason}

    if school.is_sample or school.unitid not in SCHOOLS:
        return blocked("This activity-aware experiment is available only for Yale and Brown. USC did not pass the same screen.")
    if academic is None:
        return blocked("Save your own SAT1600, unweighted 4.0 GPA and activity roles in Profile first.")
    if applicant_type in (ApplicantType.COLLEGE, ApplicantType.PROFESSIONAL, ApplicantType.SUPPORTER):
        return blocked("This experiment is for high-school profiles, not transfer, graduate or parent profiles.")
    if academic.test_optional:
        return blocked("You chose not to submit scores; this SAT-based experiment is not applied.")
    if academic.sat_total is None or academic.gpa_unweighted is None or academic.gpa_scale != "4.0":
        return blocked("An actual SAT1600 total and unweighted 4.0 GPA are required; ACT and GPA scales are not converted.")
    sat, gpa = float(academic.sat_total), float(academic.gpa_unweighted)
    if not math.isfinite(sat) or not math.isfinite(gpa) or sat % 10 or not 400 <= sat <= 1600 or not 0 < gpa <= 4:
        return blocked("Check your saved SAT1600 and unweighted GPA before calculating.")
    role = profile_role(academic)
    if role is None:
        return blocked("Activity roles are missing or ambiguous. Describe your actual role for each saved activity; missing roles are not scored as zero. This prototype recognizes a limited English role vocabulary.")
    try:
        model = load_model()
    except AdmissionDataUnavailable:
        logger.error("Activity admissions artifact unavailable or invalid")
        return blocked("The activity experiment is temporarily unavailable. No estimate has been substituted.")
    school_data = model["schools"][str(school.unitid)]
    for key, value in (("sat", sat), ("gpa", gpa)):
        lo, hi = school_data["ranges"][key]
        if not lo <= value <= hi:
            return blocked(f"Your {key.upper()} is outside this source's observed range ({lo:g}–{hi:g}); no percentage is extrapolated.")
    xs, xg = (sat - 1500) / 100, (gpa - 3.9) / .1
    b, c, d = model["slopes"]
    z = school_data["intercept"] + b * xs + c * xg + d * role
    samples = [100 * _sigmoid(a + bs * xs + bg * xg + be * role) for a, bs, bg, be in school_data["bootstrap"]]
    return {**result, "status": "ready", "sample_percent": 100 * _sigmoid(z),
            "range_low": _percentile(samples, .025), "range_high": _percentile(samples, .975),
            "sat": int(sat), "gpa": f"{gpa:.2f}", "role": role, "role_beta": d,
            "n": school_data["n"], "accepted": school_data["accepted"], "rejected": school_data["rejected"],
            "role_counts": school_data["leadership_counts"],
            "factors": [{"label": "SAT versus 1500", "term": b * xs},
                        {"label": "GPA versus 3.90", "term": c * xg},
                        {"label": "Reported activity leadership", "term": d * role}]}
