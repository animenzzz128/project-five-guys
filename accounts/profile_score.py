"""Turn an academic profile into one profile strength score, 0 to 100 (#112). Owner: E.

The score is a descriptive index of what the student entered. It is NOT an
admission probability and is not fitted to admission outcomes; the case-backed
admission model lives in core (#101, #102, #105). Teammates can combine this
score with school data (admit rates and so on) in later work:

    from accounts.profile_score import score_profile
    result = score_profile(request.user.academic_profile)
    result.score       # 0-100, or None when nothing scorable was entered
    result.coverage    # 0-1, share of the applicable weight that had data
    result.factors     # one Factor per item in WEIGHTS, with its 0-1 score

How it works

    total = 100 * sum(weight * factor score) / sum(weight of factors that have data)

Each factor scores 0 to 1. A factor with no data is MISSING and a factor the
student cannot supply by policy is EXCLUDED (test-optional, school does not
rank); neither counts as zero. Their weight is left out and the rest rescale.
`coverage` is the share of the weight the student could supply (excluded
factors don't count against it) that actually had data.

Activities and honors are different: "none listed" is an answer, not a gap,
once the student has filled in most of the rest. So when GPA, tests, rigor and
rank already cover at least half of their applicable weight, an empty activity
or honor list scores 0 (otherwise leaving it blank would score higher than
listing one). Before that point an empty list is still MISSING, so a profile
that has just been started is not marked down.

Activities and honors also have diminishing returns: the strongest one counts
most, so a first activity is worth something and every extra one can only
raise the score. They use structured fields only (years, hours, level), never
text length or keyword counts.
"""

from dataclasses import dataclass, field
from decimal import Decimal

from .profile_choices import HonorLevel

# Share of the total, by factor. Must sum to 100. Change them here only.
WEIGHTS = {
    "gpa": 30,
    "tests": 20,
    "rigor": 15,
    "rank": 10,
    "activities": 15,
    "honors": 10,
}

LABELS = {
    "gpa": "GPA",
    "tests": "SAT / ACT",
    "rigor": "Course rigor",
    "rank": "Class rank",
    "activities": "Activities",
    "honors": "Honors",
}

# A coverage below this means most of the weight had no data; show the score as provisional.
MIN_COVERAGE = 0.5
# Empty activities / honors count as 0 once these factors cover this share of their applicable weight.
CORE_FACTORS = ("gpa", "tests", "rigor", "rank")
CORE_FILLED = 0.5

GPA_FLOOR = 0.5  # a GPA at half of its scale or lower scores 0; the top of the scale scores 1
RIGOR_FULL = 12  # AP + IB + honors + dual-enrollment courses that earn the full rigor score
# The strongest activity counts 35%, the next 25%, and so on; anything past the fifth adds nothing.
ACTIVITY_SLOT_WEIGHTS = (0.35, 0.25, 0.20, 0.12, 0.08)
ACTIVITY_SLOTS = len(ACTIVITY_SLOT_WEIGHTS)
ACTIVITY_YEARS_FULL = 4
ACTIVITY_HOURS_FULL = 10
HONOR_SLOT_WEIGHTS = (0.5, 0.3, 0.2)  # best honor 50%, second 30%, third 20%
HONOR_POINTS = {
    HonorLevel.SCHOOL: 0.2,
    HonorLevel.REGIONAL: 0.4,
    HonorLevel.STATE: 0.6,
    HonorLevel.NATIONAL: 0.85,
    HonorLevel.INTERNATIONAL: 1.0,
}

SCORED, MISSING, EXCLUDED = "scored", "missing", "excluded"


@dataclass(frozen=True)
class Factor:
    key: str
    label: str
    weight: int
    status: str  # SCORED, MISSING or EXCLUDED
    score: float | None  # 0-1 when SCORED, else None
    detail: str

    @property
    def percent(self):
        return None if self.score is None else round(self.score * 100)


@dataclass(frozen=True)
class ProfileScore:
    score: int | None
    coverage: float
    factors: list[Factor] = field(default_factory=list)

    @property
    def is_provisional(self):
        return self.score is not None and self.coverage < MIN_COVERAGE

    @property
    def missing(self):
        return [f for f in self.factors if f.status == MISSING]

    def as_dict(self):
        """Plain data for JSON responses or other apps."""
        return {
            "score": self.score,
            "coverage": self.coverage,
            "factors": {f.key: {"score": f.score, "weight": f.weight, "status": f.status} for f in self.factors},
        }


def _clamp(x):
    return max(0.0, min(1.0, float(x)))


def _num(value):
    return float(value) if isinstance(value, Decimal) else value


# ---------- factors: each returns (status, score, detail) ----------

def _gpa(p):
    scale = float(p.gpa_scale or 4.0)
    if p.gpa_unweighted is not None:
        value, kind = _num(p.gpa_unweighted), "unweighted"
    elif p.gpa_weighted is not None:
        value, kind = _num(p.gpa_weighted), "weighted, capped at the scale"
    else:
        return MISSING, None, "No GPA yet"
    ratio = min(value / scale, 1.0)
    return SCORED, _clamp((ratio - GPA_FLOOR) / (1 - GPA_FLOOR)), f"{value:g} / {p.gpa_scale} ({kind})"


def _tests(p):
    options = []
    if p.sat_total:
        options.append(((p.sat_total - 400) / 1200, f"SAT {p.sat_total}"))
    if p.act_composite:
        options.append(((p.act_composite - 1) / 35, f"ACT {p.act_composite}"))
    if options:
        best, detail = max(options)
        return SCORED, _clamp(best), detail + (" (higher of SAT and ACT)" if len(options) > 1 else "")
    if p.test_optional:
        return EXCLUDED, None, "Not submitting scores, so tests are left out"
    return MISSING, None, "No SAT or ACT yet"


def _rigor(p):
    counts = [p.ap_courses, p.ib_courses, p.honors_courses, p.dual_enrollment_courses]
    if all(c is None for c in counts):
        return MISSING, None, "No advanced courses entered yet"
    total = sum(c or 0 for c in counts)
    return SCORED, _clamp(total / RIGOR_FULL), f"{total} advanced course{'s' if total != 1 else ''} (full score at {RIGOR_FULL})"


def _rank(p):
    if p.school_does_not_rank:
        return EXCLUDED, None, "School does not rank, so rank is left out"
    if not p.class_rank or not p.class_size:
        return MISSING, None, "No class rank yet"
    score = 1 - (p.class_rank - 1) / p.class_size
    return SCORED, _clamp(score), f"{p.class_rank} of {p.class_size} (top {p.rank_top_percent}%)"


def _activity_depth(a):
    years = min(a.years or 0, ACTIVITY_YEARS_FULL) / ACTIVITY_YEARS_FULL
    hours = min(a.hours_per_week or 0, ACTIVITY_HOURS_FULL) / ACTIVITY_HOURS_FULL
    return 0.4 + 0.3 * years + 0.3 * hours


def _diminishing(values, slot_weights):
    """Best value times the first slot weight, second best times the second, and so on."""
    ranked = sorted(values, reverse=True)
    return sum(w * v for w, v in zip(slot_weights, ranked))


def _activities(activities):
    if not activities:
        return MISSING, None, "No activities listed yet"
    n = len(activities)
    return SCORED, _clamp(_diminishing([_activity_depth(a) for a in activities], ACTIVITY_SLOT_WEIGHTS)), (
        f"{n} activit{'y' if n == 1 else 'ies'}; the strongest counts most, up to {ACTIVITY_SLOTS}"
    )


def _honors(honors):
    if not honors:
        return MISSING, None, "No honors listed yet"
    best = max(honors, key=lambda h: HONOR_POINTS.get(h.level, 0.2))
    n = len(honors)
    score = _diminishing([HONOR_POINTS.get(h.level, 0.2) for h in honors], HONOR_SLOT_WEIGHTS)
    return SCORED, _clamp(score), f"{n} honor{'s' if n != 1 else ''}; highest level {best.get_level_display().lower()}"


def score_profile(profile, activities=None, honors=None):
    """The profile strength score for one AcademicProfile.

    `activities` and `honors` may be passed in to avoid extra queries; otherwise
    they are read from the profile (an unsaved profile has none).
    """
    if activities is None:
        activities = list(profile.activities.all()) if profile.pk else []
    if honors is None:
        honors = list(profile.honors.all()) if profile.pk else []

    results = {
        "gpa": _gpa(profile),
        "tests": _tests(profile),
        "rigor": _rigor(profile),
        "rank": _rank(profile),
        "activities": _activities(activities),
        "honors": _honors(honors),
    }
    # Once most of the core is filled in, an empty activity or honor list means "none": score it 0.
    core = [results[k] for k in CORE_FACTORS]
    core_applicable = sum(WEIGHTS[k] for k, r in zip(CORE_FACTORS, core) if r[0] != EXCLUDED)
    core_scored = sum(WEIGHTS[k] for k, r in zip(CORE_FACTORS, core) if r[0] == SCORED)
    if core_applicable and core_scored >= CORE_FILLED * core_applicable:
        for key, none_detail in (("activities", "None listed, so this counts as 0"),
                                 ("honors", "None listed, so this counts as 0")):
            if results[key][0] == MISSING:
                results[key] = (SCORED, 0.0, none_detail)

    factors = [Factor(key, LABELS[key], WEIGHTS[key], *results[key]) for key in WEIGHTS]
    scored = [f for f in factors if f.status == SCORED]
    weight = sum(f.weight for f in scored)
    if not weight:
        return ProfileScore(score=None, coverage=0.0, factors=factors)
    total = 100 * sum(f.weight * f.score for f in scored) / weight
    # Coverage counts only the weight the student could supply: an excluded factor is not a gap.
    applicable = sum(f.weight for f in factors if f.status != EXCLUDED)
    return ProfileScore(score=round(total), coverage=round(weight / applicable, 2), factors=factors)
