"""The visual identity of a school: its shape and its colour.

Every school gets a five-cornered outline drawn from its own Scorecard figures:
one corner per question, further out when the school stands higher among all
schools. Fine rings mark each fifth, and a dashed ring marks where a typical
school reaches. Two schools that look alike are alike in the data. The colour is the school's region, so colour always
means "where".

    shape  = selectivity, earnings, graduation, size, cost  (clockwise from top),
             each one the school's standing among all schools, not a raw number
    colour = region

Nothing here touches the network or the database; it only reads fields.
"""

import math
from bisect import bisect_left, bisect_right

# Clockwise from the top. (key, label)
AXES = (
    ("selective", "Selective"),
    ("earnings", "Earnings"),
    ("graduation", "Graduation"),
    ("size", "Size"),
    ("cost", "Cost"),
)

R_MIN, R_MAX = 10.0, 46.0  # in a -50..50 viewBox
R_TYPICAL = (R_MIN + R_MAX) / 2  # where a school right in the middle of all schools would reach

# College Scorecard REGION codes, by state, for schools that have no code.
STATE_REGION = {
    **dict.fromkeys(("CT", "ME", "MA", "NH", "RI", "VT"), 1),
    **dict.fromkeys(("DE", "DC", "MD", "NJ", "NY", "PA"), 2),
    **dict.fromkeys(("IL", "IN", "MI", "OH", "WI"), 3),
    **dict.fromkeys(("IA", "KS", "MN", "MO", "NE", "ND", "SD"), 4),
    **dict.fromkeys(("AL", "AR", "FL", "GA", "KY", "LA", "MS", "NC", "SC", "TN", "VA", "WV"), 5),
    **dict.fromkeys(("AZ", "NM", "OK", "TX"), 6),
    **dict.fromkeys(("CO", "ID", "MT", "UT", "WY"), 7),
    **dict.fromkeys(("AK", "CA", "HI", "NV", "OR", "WA"), 8),
}
REGION_NAMES = {
    1: "New England", 2: "Mid-Atlantic", 3: "Great Lakes", 4: "Plains",
    5: "Southeast", 6: "Southwest", 7: "Rocky Mountains", 8: "Far West",
}

# Tile-grid map of the U.S.: (column, row) per state, 11 columns by 8 rows.
TILE_GRID = {
    "AK": (0, 0), "ME": (10, 0),
    "VT": (9, 1), "NH": (10, 1),
    "WA": (0, 2), "ID": (1, 2), "MT": (2, 2), "ND": (3, 2), "MN": (4, 2), "IL": (5, 2), "WI": (6, 2),
    "MI": (7, 2), "NY": (8, 2), "RI": (9, 2), "MA": (10, 2),
    "OR": (0, 3), "NV": (1, 3), "WY": (2, 3), "SD": (3, 3), "IA": (4, 3), "IN": (5, 3), "OH": (6, 3),
    "PA": (7, 3), "NJ": (8, 3), "CT": (9, 3),
    "CA": (0, 4), "UT": (1, 4), "CO": (2, 4), "NE": (3, 4), "MO": (4, 4), "KY": (5, 4), "WV": (6, 4),
    "VA": (7, 4), "MD": (8, 4), "DE": (9, 4),
    "AZ": (1, 5), "NM": (2, 5), "KS": (3, 5), "AR": (4, 5), "TN": (5, 5), "NC": (6, 5), "SC": (7, 5),
    "DC": (8, 5),
    "OK": (3, 6), "LA": (4, 6), "MS": (5, 6), "AL": (6, 6), "GA": (7, 6),
    "HI": (0, 7), "TX": (3, 7), "FL": (8, 7),
}


def _clip(value):
    return max(0.0, min(1.0, value))


# ---------- Where a school stands among all schools ----------
# "Admits 19%" means little on its own. "Harder to get into than 9 in 10
# colleges" does. So every figure is placed among all schools in the database.

METRICS = {
    # axis key: (model field, True when a HIGHER value puts the school further along the axis)
    "selective": ("admission_rate", False),
    "earnings": ("median_earnings_10yr", True),
    "graduation": ("completion_rate_150", True),
    "size": ("enrollment_undergrad", True),
    "cost": ("cost_attendance", True),
}

LEVEL_WORDS = {
    "selective": ("Open door", "Easy to get in", "Average odds", "Hard to get in", "Very hard to get in"),
    "earnings": ("Low pay after", "Below-average pay", "Average pay after", "Good pay after", "Top pay after"),
    "graduation": ("Few finish", "Fewer finish than usual", "Average share finish", "Most finish", "Nearly all finish"),
    "size": ("Tiny", "Small", "Mid-sized", "Large", "Very large"),
    "cost": ("Low cost", "Below-average cost", "Average cost", "Pricey", "Very expensive"),
}
# What a student is really asking, in the order they tend to ask it.
QUESTIONS = (
    ("selective", "Can I get in?"),
    ("cost", "What does it cost?"),
    ("graduation", "Will I finish?"),
    ("earnings", "What will I earn?"),
    ("size", "How big is it?"),
)
MORE_WORDS = {
    "selective": "Harder to get into than", "earnings": "Graduates earn more than at",
    "graduation": "More students finish than at", "size": "Bigger than", "cost": "Costs more than",
}

_benchmarks = {"stamp": None, "values": {}}


def benchmarks():
    """Sorted values of each metric across real schools (or the demo set), cached until the data changes."""
    from django.db.models import Count, Max

    from .models import Institution

    stamp = tuple(Institution.objects.aggregate(n=Count("pk"), latest=Max("updated_at")).values())
    if _benchmarks["stamp"] != stamp:
        schools = Institution.objects.exclude(data_release=Institution.SAMPLE)
        if not schools.exists():
            schools = Institution.objects.all()
        _benchmarks["values"] = {
            key: sorted(float(v) for v in schools.exclude(**{field: None}).values_list(field, flat=True))
            for key, (field, _up) in METRICS.items()
        }
        _benchmarks["stamp"] = stamp
    return _benchmarks["values"]


def _cost(school):
    return school.cost_attendance if school.cost_attendance is not None else school.tuition_out_of_state


def standing(school, key, values=None):
    """Share of schools this one is "more than" on an axis, 0..1, or None if not reported."""
    field, higher_is_more = METRICS[key]
    value = _cost(school) if key == "cost" else getattr(school, field)
    if value is None or (key == "size" and not value):
        return None
    ranked = (values if values is not None else benchmarks()).get(key) or []
    if len(ranked) < 2:
        return 0.5
    value = float(value)
    below = bisect_left(ranked, value)
    above = len(ranked) - bisect_right(ranked, value)
    share = (below if higher_is_more else above) / (len(ranked) - 1)
    return _clip(share)


def axis_values(school):
    """Each axis as 0..1 (the school's standing among all schools), or None when not reported."""
    values = benchmarks()
    return {key: standing(school, key, values) for key, _label in AXES}


def _figure(school, key):
    """The raw number behind an axis, said briefly."""
    if key == "selective":
        return f"admits {float(school.admission_rate):.0%}"
    if key == "earnings":
        return f"${school.median_earnings_10yr:,} a year, 10 years on"
    if key == "graduation":
        return f"{float(school.completion_rate_150):.0%} graduate"
    if key == "size":
        return f"{school.enrollment_undergrad:,} undergraduates"
    return f"${_cost(school):,} a year before aid"


def profile(school):
    """One entry per axis, in words a person would use.

    level: 1..5 (which fifth of all schools), or 0 when the school does not report it.
    """
    values = benchmarks()
    rows = []
    for key, label in AXES:
        share = standing(school, key, values)
        if share is None:
            rows.append({"key": key, "label": label, "level": 0, "word": "Not reported", "compare": "", "figure": ""})
            continue
        level = min(5, int(share * 5) + 1)
        if key == "size":  # "large" should mean a large school, not "larger than most"
            count = school.enrollment_undergrad
            level = 1 if count < 1000 else 2 if count < 3000 else 3 if count < 10000 else 4 if count < 25000 else 5
        percent = round(share * 100)
        if percent >= 50:
            compare = f"{MORE_WORDS[key]} {min(percent, 99)}% of colleges"
        else:
            compare = f"{MORE_WORDS[key]} only {max(percent, 1)}% of colleges"
        rows.append({"key": key, "label": label, "level": level, "word": LEVEL_WORDS[key][level - 1],
                     "compare": compare, "figure": _figure(school, key), "levels": "1" * level + "0" * (5 - level)})
    return rows


# ---------- Who is looking ----------
# "Can I get in?" and "What does it cost?" depend on the person asking: their
# test score, and whether they'd pay in-state, out-of-state or international
# rates. Where they're from is kept in the session (set on the home page) and
# falls back to their saved profile.

SESSION_HOME = "home_state"  # "" not said, a two-letter state, or INTERNATIONAL
INTERNATIONAL = "INTL"

# ACT composite to SAT total (College Board / ACT 2018 concordance).
ACT_TO_SAT = {
    36: 1590, 35: 1540, 34: 1500, 33: 1460, 32: 1430, 31: 1400, 30: 1370, 29: 1340, 28: 1310, 27: 1280,
    26: 1240, 25: 1210, 24: 1180, 23: 1140, 22: 1110, 21: 1080, 20: 1040, 19: 1010, 18: 970, 17: 930,
    16: 890, 15: 850, 14: 800, 13: 760, 12: 710, 11: 670, 10: 630, 9: 590,
}


def viewer(request):
    """{"home", "international", "sat", "sat_source", "signed_in"} for the person making this request."""
    cached = getattr(request, "_compass_viewer", None)
    if cached is not None:
        return cached
    home = request.session.get(SESSION_HOME, "") if hasattr(request, "session") else ""
    sat, source = None, ""
    user = getattr(request, "user", None)
    signed_in = bool(getattr(user, "is_authenticated", False))
    if signed_in:
        from accounts.models import AcademicProfile  # accounts imports core, so import late

        academic = AcademicProfile.for_user(user)
        if academic:
            if academic.sat_total:
                sat, source = academic.sat_total, "SAT"
            elif academic.act_composite in ACT_TO_SAT:
                sat, source = ACT_TO_SAT[academic.act_composite], f"ACT {academic.act_composite}"
            if not home:
                home = INTERNATIONAL if academic.citizenship == "international" else academic.state
    result = {"home": home if home == INTERNATIONAL or home in STATE_NAMES else "",
              "international": home == INTERNATIONAL, "sat": sat, "sat_source": source, "signed_in": signed_in}
    try:
        request._compass_viewer = result
    except AttributeError:
        pass
    return result


NOBODY = {"home": "", "international": False, "sat": None, "sat_source": "", "signed_in": False}


def _admit_words(rate):
    if rate >= 0.95:
        return "admits nearly everyone"
    if rate >= 0.45:
        return f"admits about {round(rate * 10)} in 10"
    return f"admits 1 in {max(2, round(1 / rate))}"


def chances(school, who=NOBODY):
    """The answer to "Can I get in?".

    With the viewer's test score: reach, target or likely, and why. Without
    one: how many applicants get in. Never a percentage chance for one person;
    school-level data cannot support that.

    level counts UP with the odds: 1 = very few get in, 5 = nearly everyone.
    """
    row = {"key": "selective", "label": "Selective", "question": "Can I get in?", "personal": False, "hint": ""}
    if school.admission_rate is None:
        return {**row, "level": 0, "word": "Not reported", "compare": "", "figure": "", "levels": ""}
    rate = float(school.admission_rate)
    level = 1 if rate < 0.1 else 2 if rate < 0.33 else 3 if rate < 0.6 else 4 if rate < 0.85 else 5
    word = ("Very few get in", "Few get in", "About half get in", "Most get in", "Nearly everyone gets in")[level - 1]
    share = standing(school, "selective")
    compare = f"Harder to get into than {min(round(share * 100), 99)}% of colleges" if share is not None else ""
    figure = _admit_words(rate)
    sat, average = who["sat"], school.sat_average
    if sat and average:
        gap = sat - average
        where = "right at" if abs(gap) < 20 else f"{abs(gap)} points {'above' if gap > 0 else 'below'}"
        score = "Your SAT" if who["sat_source"] == "SAT" else f"Your {who['sat_source']} (about {sat} on the SAT)"
        basis = f"{score} is {where} the average here ({average}), and it {figure}"
        strong, weak = gap >= 80, gap <= -80
        if rate < 0.15:
            tier, word, level = "reach", "A reach for everyone", 1
            basis = f"It {figure}, so even top scores are no guarantee. {score} is {where} the average here ({average})"
        elif rate < 0.4:
            tier, word, level = ("target", "A target for you", 3) if strong else ("reach", "A reach for you", 2 if not weak else 1)
        elif rate < 0.7:
            tier, word, level = (("likely", "Likely for you", 4) if strong else
                                 ("reach", "A reach for you", 2) if weak else ("target", "A target for you", 3))
        else:
            tier, word, level = ("target", "A target for you", 3) if weak else ("likely", "Likely for you", 5 if strong else 4)
        return {**row, "level": level, "word": word, "compare": basis, "figure": "from test scores and admit rate only",
                "levels": "1" * level + "0" * (5 - level), "personal": True, "tier": tier}
    if not who["sat"]:
        row["hint"] = "profile" if who["signed_in"] else "signup"
    return {**row, "level": level, "word": word, "compare": compare, "figure": figure,
            "levels": "1" * level + "0" * (5 - level)}


def cost(school, who=NOBODY):
    """The answer to "What does it cost?", at the rate this viewer would pay."""
    row = next(r for r in profile(school) if r["key"] == "cost")
    row = {**row, "question": "What does it cost?"}
    in_state, out_state = school.tuition_in_state, school.tuition_out_of_state
    if in_state is None and out_state is None:
        return row
    home = who["home"]
    if who["international"]:
        tuition, rate = out_state if out_state is not None else in_state, "as an international student"
        note = "International students usually can't get U.S. federal aid"
    elif home and home == school.state:
        tuition, rate, note = (in_state if in_state is not None else out_state), "at the in-state rate", ""
    elif home:
        tuition, rate, note = (out_state if out_state is not None else in_state), "at the out-of-state rate", ""
    else:
        tuition, rate, note = None, "", ""
    if tuition is not None:
        figure = f"${tuition:,} tuition a year {rate}"
    elif in_state == out_state or out_state is None or in_state is None:
        figure = f"${(in_state if in_state is not None else out_state):,} tuition a year"
    else:
        figure = f"${in_state:,} tuition a year in-state, ${out_state:,} out-of-state"
    if row["level"] == 0:
        row = {**row, "level": 0, "word": "Tuition only", "levels": ""}
    return {**row, "figure": figure, "note": note, "tuition": tuition}


def answers(school, who=NOBODY):
    """The five questions a student asks, in their order, answered for this viewer."""
    rows = {row["key"]: row for row in profile(school)}
    rest = [{**rows[key], "question": question} for key, question in QUESTIONS[2:]]
    return [chances(school, who), cost(school, who), *rest]


def shape_points(school):
    """The five corners of a school's outline, as [(x, y)], plus which figures are missing.

    A missing figure sits on the innermost ring and is drawn hollow, so it is
    never mistaken for "the lowest of all schools".
    """
    values = axis_values(school)
    points, missing = [], []
    for i, (key, _label) in enumerate(AXES):
        value = values[key]
        radius = R_MIN if value is None else R_MIN + (R_MAX - R_MIN) * value
        angle = math.radians(-90 + i * 72)
        points.append((round(radius * math.cos(angle), 1), round(radius * math.sin(angle), 1)))
        if value is None:
            missing.append(key)
    return points, missing


def region_of(school):
    """1..8, or 0 when the school is outside the eight regions or has no state."""
    if school.region in REGION_NAMES:
        return school.region
    return STATE_REGION.get(school.state, 0)


STATE_NAMES = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas", "CA": "California", "CO": "Colorado",
    "CT": "Connecticut", "DE": "Delaware", "DC": "Washington, D.C.", "FL": "Florida", "GA": "Georgia",
    "HI": "Hawaii", "ID": "Idaho", "IL": "Illinois", "IN": "Indiana", "IA": "Iowa", "KS": "Kansas",
    "KY": "Kentucky", "LA": "Louisiana", "ME": "Maine", "MD": "Maryland", "MA": "Massachusetts",
    "MI": "Michigan", "MN": "Minnesota", "MS": "Mississippi", "MO": "Missouri", "MT": "Montana",
    "NE": "Nebraska", "NV": "Nevada", "NH": "New Hampshire", "NJ": "New Jersey", "NM": "New Mexico",
    "NY": "New York", "NC": "North Carolina", "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma",
    "OR": "Oregon", "PA": "Pennsylvania", "RI": "Rhode Island", "SC": "South Carolina", "SD": "South Dakota",
    "TN": "Tennessee", "TX": "Texas", "UT": "Utah", "VT": "Vermont", "VA": "Virginia", "WA": "Washington",
    "WV": "West Virginia", "WI": "Wisconsin", "WY": "Wyoming",
}


def state_tiles(counts):
    """Tiles for the U.S. map: one per state, with how many schools it has."""
    return [
        {"abbr": abbr, "col": col + 1, "row": row + 1, "count": counts.get(abbr, 0), "name": STATE_NAMES[abbr],
         "region": STATE_REGION.get(abbr, 0)}
        for abbr, (col, row) in TILE_GRID.items()
    ]
