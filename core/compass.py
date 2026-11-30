"""The visual identity of a school: its shape and its colour.

Every school gets a five-point shape drawn from its own Scorecard figures, so
two schools that look alike on screen are alike in the data, and no school is
ever a grey placeholder. The colour is the school's region, so colour always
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

R_MIN, R_MAX = 13.0, 46.0  # in a -50..50 viewBox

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
        percent = round(share * 100)
        if percent >= 50:
            compare = f"{MORE_WORDS[key]} {min(percent, 99)}% of colleges"
        else:
            compare = f"{MORE_WORDS[key]} only {max(percent, 1)}% of colleges"
        rows.append({"key": key, "label": label, "level": level, "word": LEVEL_WORDS[key][level - 1],
                     "compare": compare, "figure": _figure(school, key), "levels": "1" * level + "0" * (5 - level)})
    return rows


def answers(school):
    """profile() reordered as the questions a student asks, each with its question."""
    rows = {row["key"]: row for row in profile(school)}
    return [{**rows[key], "question": question} for key, question in QUESTIONS]


def shape_points(school):
    """The five corners of a school's shape, as [(x, y)], plus which are missing."""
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
