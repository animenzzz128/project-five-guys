"""Student-accessible historical sample experiment, not current admission odds.

Inference is deterministic and local. Profiles are never training observations;
only a separately reviewed, versioned artifact supplies the coefficients.
"""

import json
import logging
import math

from accounts.models import ApplicantType

from .admissions import DATA_DIR, AdmissionDataUnavailable, _finite_number, test_blind

VERSION = "a2c2019-sat1600-v1"
SOURCE_URL = "https://www.reddit.com/r/ApplyingToCollege/comments/bigth3/"
GUIDE_URL = "https://github.com/animenzzz128/project-five-guys/blob/main/docs/admissions-sat1600.md"
SCHOOL_IDS = frozenset({130794, 123961, 217156})
logger = logging.getLogger(__name__)


def load_model():
    """Fail closed for missing/partial/unreviewed artifacts; never impute weights."""
    try:
        data = json.loads((DATA_DIR / "sat1600-v1.json").read_text())
        if (data["version"] != VERSION or data["source_year"] != 2019 or
                data["probability_kind"] != "historical_source_sample" or data["source_url"] != SOURCE_URL or
                data["reference"] != {"sat": 1500, "gpa": 3.9} or
                data["units"] != {"sat": 100, "gpa": .1}):
            raise ValueError("Unreviewed scope")
        slopes = data["slopes"]
        if not isinstance(slopes, list) or len(slopes) != 2 or not all(
                _finite_number(v) and 0 < v < 100 for v in slopes):
            raise ValueError("Invalid slopes")
        if not isinstance(data["schools"], dict) or set(data["schools"]) != {str(i) for i in SCHOOL_IDS}:
            raise ValueError("Incomplete school registry")
        for school in data["schools"].values():
            if (school["screen_passed"] is not True or not isinstance(school["name"], str) or
                    not school["name"].strip() or not _finite_number(school["intercept"]) or
                    abs(school["intercept"]) > 100):
                raise ValueError("Invalid school parameters")
            n, accepted, rejected = school["n"], school["accepted"], school["rejected"]
            if (not all(type(v) is int for v in (n, accepted, rejected)) or
                    n < 80 or min(accepted, rejected) < 20 or n != accepted + rejected):
                raise ValueError("Invalid evidence counts")
            for key, minimum, maximum in (("sat", 400, 1600), ("gpa", 0, 4)):
                low, high = school["ranges"][key]
                if not all(_finite_number(v) for v in (low, high)) or not minimum <= low < high <= maximum:
                    raise ValueError("Invalid supported range")
            bootstrap = school["bootstrap"]
            if not isinstance(bootstrap, list) or len(bootstrap) != 200 or any(
                    not isinstance(row, list) or len(row) != 3 or
                    not all(_finite_number(v) and abs(v) < 100 for v in row) for row in bootstrap):
                raise ValueError("Incomplete uncertainty artifact")
    except (OSError, ValueError, KeyError, TypeError, OverflowError) as error:
        raise AdmissionDataUnavailable("Student experiment unavailable") from error
    return data


def _sigmoid(z):
    return 1 / (1 + math.exp(-z)) if z >= 0 else math.exp(z) / (1 + math.exp(z))


def _percentile(values, fraction):
    values = sorted(values)
    position = (len(values) - 1) * fraction
    lo, hi = math.floor(position), math.ceil(position)
    return values[lo] + (values[hi] - values[lo]) * (position - lo)


def student_estimate(school, academic, applicant_type=None, *, model=None):
    """Use only the viewer's saved scores. Reasons describe associations, not causes."""
    result = {"status": "unavailable", "sample_percent": None, "personal_probability": None,
              "version": VERSION, "guide_url": GUIDE_URL, "source_url": SOURCE_URL}

    def blocked(status, reason):
        return {**result, "status": status, "reason": reason}

    if school.is_sample:
        return blocked("demo", "Demo schools are not covered by the experiment.")
    if test_blind(school):
        return blocked("test_blind", "UC does not use SAT or ACT in admission; no SAT model is applied.")
    if school.unitid not in SCHOOL_IDS:
        return blocked("unsupported", "This school does not yet have enough screened, usable cases in this experiment.")
    if academic is None:
        return blocked("missing_profile", "Save your own unweighted GPA and SAT1600 in Profile to try the experiment.")
    if applicant_type in (ApplicantType.COLLEGE, ApplicantType.PROFESSIONAL, ApplicantType.SUPPORTER):
        return blocked("applicant_type", "This experiment is for high-school profiles, not transfer, graduate or parent profiles.")
    if academic.test_optional:
        return blocked("not_submitting", "You chose not to submit test scores. We do not substitute a SAT estimate.")
    if academic.gpa_scale != "4.0" or academic.gpa_unweighted is None:
        return blocked("gpa_scale", "This experiment needs an unweighted GPA on a 4.0 scale. No scale conversion is inferred.")
    if academic.sat_total is None:
        return blocked("missing_sat", "Add an actual SAT1600 total. ACT conversions and missing scores are not modeled.")
    sat, gpa = float(academic.sat_total), float(academic.gpa_unweighted)
    if not math.isfinite(sat) or not math.isfinite(gpa) or sat % 10 or not 400 <= sat <= 1600 or not 0 < gpa <= 4:
        return blocked("invalid_scores", "Check the saved SAT1600 and unweighted 4.0 GPA values before calculating.")
    try:
        model = load_model() if model is None else model
    except AdmissionDataUnavailable:
        logger.error("Student admissions artifact unavailable or invalid")
        return blocked("unavailable", "The experiment is temporarily unavailable. No estimate has been substituted.")
    entry = model["schools"][str(school.unitid)]
    for key, value in (("sat", sat), ("gpa", gpa)):
        low, high = entry["ranges"][key]
        if not low <= value <= high:
            label = "SAT" if key == "sat" else "unweighted GPA"
            return blocked("outside_range", f"Your {label} is outside this school's observed range ({low:g}–{high:g}). "
                           "We do not extrapolate a percentage.")
    x_sat, x_gpa = (sat - 1500) / 100, (gpa - 3.9) / .1
    sat_effect, gpa_effect = model["slopes"][0] * x_sat, model["slopes"][1] * x_gpa
    z = entry["intercept"] + sat_effect + gpa_effect
    draws = [100 * _sigmoid(a + b * x_sat + c * x_gpa) for a, b, c in entry["bootstrap"]]
    factors = []
    for label, value, reference, effect in (("SAT1600", int(sat), 1500, sat_effect),
                                            ("Unweighted GPA", f"{gpa:.2f}", "3.90", gpa_effect)):
        direction = "higher" if effect > 1e-10 else "lower" if effect < -1e-10 else "unchanged"
        factors.append({"label": label, "value": value, "reference": reference, "direction": direction})
    return {**result, "status": "ready", "sample_percent": 100 * _sigmoid(z),
            "range_low": _percentile(draws, .025), "range_high": _percentile(draws, .975),
            "n": entry["n"], "accepted": entry["accepted"], "rejected": entry["rejected"],
            "sample_rate": 100 * entry["accepted"] / entry["n"], "factors": factors,
            "reference_percent": 100 * _sigmoid(entry["intercept"]),
            "ranges": entry["ranges"], "profile_updated": academic.updated_at}
