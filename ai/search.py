"""One-sentence college search (#38).  Owner: C.

Intent recognition, then hybrid retrieval. The LLM reads the student's
sentence once and returns structured intent (`schemas/search_parse.json`):
hard requirements (`must`), soft preferences (`prefer`), majors, a school to
compare with, and the wishes no field can express. Everything after that is
plain server code, so every result and every figure comes from our database:

- `normalize` checks and clamps the reply and maps it onto `/colleges/` query
  parameters: must -> filters, prefer -> `prefer=<factor>:<weight>`, majors ->
  `major=<keyword>` (only if our federal program data has such a field),
  "colleges like X" -> `similar_to=<unitid>` (only on exactly one name match;
  the LLM never supplies a UNITID). Regions become states through the fixed
  table in `regions.py`.
- `/colleges/` then filters on the hard requirements and ranks what is left by
  the preferences (`core/ranking.py`).
"""

import json
import os
from pathlib import Path

from core.models import Institution
from core.ranking import FACTORS, MAX_WEIGHT, match_majors, prefer_param
from core.tags import TAGS

from .client import complete_json
from .regions import LABELS, REGIONS

# The model that reads the sentence. claude-haiku-5.5 passed 60 of 88 eval cases in both of two runs, against 48 for
# the old default gpt-4o-mini, with no malformed replies, lower latency (median 1.1 s) and a lower price (#87).
# OPENROUTER_SEARCH_MODEL overrides it; OPENROUTER_MODEL (used by the other AI features) does not.
SEARCH_MODEL = "anthropic/claude-haiku-5.5"


def search_model():
    return os.environ.get("OPENROUTER_SEARCH_MODEL", "").strip() or SEARCH_MODEL


SCHEMA = json.loads((Path(__file__).parent / "schemas" / "search_parse.json").read_text())
MAX_TEXT = 300
MAX_NAME = 255  # CollegeFilters.q max_length
MAX_TUITION = 100_000
MAX_COST = 150_000
MAX_EARNINGS = 500_000
MAX_SIZE = 500_000
MAX_MAJORS = 3

US_STATES = frozenset(
    "AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY "
    "NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY".split()
)
OWNERSHIP = {"public": Institution.Ownership.PUBLIC, "private": Institution.Ownership.PRIVATE_NONPROFIT}

SYSTEM_PROMPT = """You read one sentence from a prospective U.S. undergraduate student describing the college they
want, and return their intent as structured search parameters. The sentence may be in English or Chinese. You never
answer the question yourself, never name or recommend schools, and never invent numbers.

intent:
- "search": they describe the kind of college they want (the usual case).
- "similar": they want colleges like a named school; put that name in similar_to_name exactly as written.
- "name_lookup": they only typed (part of) a college name; put it in name_query.
- "out_of_scope": not a request to find colleges (essays, visas, chit-chat). Leave everything else empty.
intent is only ever one of these four. "clarify" is never an intent: it is a separate field (below), and a sentence
that needs it is still intent "search".

must = hard requirements, things a college has to satisfy:
- places the student names: states (two-letter codes) or regions (northeast = New England, mid_atlantic, south,
  midwest, southwest, west = Mountain West, pacific). "The Northeast" / "the East Coast" in everyday speech means
  both northeast and mid_atlantic. "The West Coast" means pacific, never west (west is only the Mountain West).
- control: "public" or "private", only when stated.
- explicit numbers or limits: "under $40k a year" -> max_cost 40000; "in-state tuition under $15k" -> max_tuition
  15000; "fewer than 5,000 students" -> size_max 5000; "at least 20,000 students" -> size_min 20000;
  admission and graduation rates as fractions 0-1; "grads earn over $80,000" -> min_earnings 80000.
- "mid-sized" is a range the student means literally: size_min 5000 and size_max 15000.
- tags, only when stated: "city" (in a city, urban), "suburb", "town" (small town), "rural" (countryside),
  "liberal_arts" (a liberal arts college), "religious" (a Christian / Catholic / church-affiliated school),
  "not_religious" (secular, no religious affiliation), "hbcu" (historically Black college). Several place tags
  mean any of them ("city or suburb"). A specific denomination is still just "religious"; also list the
  denomination itself under unsupported. Beaches, weather and scenery are NOT tags: put them under unsupported.

prefer = soft preferences: vague or comparative wishes that should rank colleges, not exclude them. Use only these
factors, weight 1 (nice to have), 2 (important) or 3 (the student stresses it, e.g. "most of all"):
  low_cost ("cheap", "affordable", "not too expensive"), low_tuition, high_earnings ("grads earn well",
  "good salaries"), high_completion ("people actually graduate"), high_retention, low_debt ("graduate without much
  debt"), selective ("prestigious", "hard to get into"), accessible ("not too hard to get into", "easy to get
  in"), small ("small", "close-knit"), large ("big school", "lots of students").
Size words without a number ("small", "big", "not too many students", "学生人数不要太多") are only these
preferences, never size_min or size_max; just "mid-sized" or an explicit number is a must.
Do not also turn a preference into a must number.

majors (a top-level field, never inside must): fields of study the student wants, in plain English as they would appear in a U.S. catalog
("computer science", "nursing", "mechanical engineering"); translate Chinese ("计算机" -> "computer science").

clarify (a separate field; intent stays "search"): only when the sentence asks for colleges but NOTHING in it sets a
requirement, preference, major, similar school or unsupported wish ("a good school", "帮我找学校"). Any of those means
clarify is null: "a nursing major", "想学经济", "a good college in Denver" need none. A concrete wish about what a
college is like (food, dorms, weather, sports, safety, campus life) is never vague: it goes in unsupported below, and
clarify stays null ("colleges with nice dorms" -> unsupported, no clarify).
When used: a short question asking what matters most, and 2-3 complete example sentences the student could send
instead, built from their own words and in the same language as their sentence (English in, English out).

unsupported: every wish none of the above can express (campus vibe, weather, sports, dorms, safety, religion,
specific clubs, ...), as {"phrase": the student's own words, "reason": a short reason, "search_phrase": the same wish
as a short English phrase completing "colleges known for ..." (e.g. "食堂好吃" -> "the best campus dining food",
"great weather" -> "great weather all year"; keep negations and degrees exactly), or null when it is not about what a
college is like}. Never squeeze these into other fields. Leave any field the sentence does not mention null or
empty."""


def parse_sentence(text, user, *, task="search_parse", timeout=15):
    """Ask the LLM for the sentence's intent. Raises ai.client.AIUnavailable / AIBadOutput / AILimitReached."""
    raw = complete_json(task=task, system=SYSTEM_PROMPT, user=text, schema=SCHEMA, user_obj=user, timeout=timeout,
                        model=search_model())
    # The model sometimes puts "clarify" in intent instead of in its own field (#93). The schema accepts it so the
    # reply isn't thrown away as bad output ("AI unavailable"); everything after this sees a plain search.
    if raw.get("intent") == "clarify":
        raw["intent"] = "search"
    return raw


def shown_schools():
    """The rows `/colleges/` lists: real federal data once imported, else the demo seed."""
    schools = Institution.objects.exclude(data_release=Institution.SAMPLE)
    return schools if schools.exists() else Institution.objects.all()


_shown_schools = shown_schools  # old name, still imported by ai/web_search.py (#72)


def available_states():
    """States that actually have colleges in the list `/colleges/` shows."""
    return set(shown_schools().exclude(state="").values_list("state", flat=True).distinct())


def traits_loaded():
    """True once the Scorecard traits behind the tags are in the database (`import_scorecard`)."""
    return shown_schools().filter(locale__isnull=False).exists()


def find_school(name):
    """UNITIDs of the listed colleges whose name matches `name`, ignoring case (at most two)."""
    return list(shown_schools().filter(name__iexact=name.strip()).values_list("unitid", flat=True)[:2])


def _whole(value, high):
    return None if value is None else str(min(max(int(value), 0), high))


def _fraction(value):
    return None if value is None else format(round(min(max(float(value), 0.0), 1.0), 4), "g")


def _range(params, notes, must, low_key, high_key, convert, label):
    """Copy a min/max pair; when min > max neither is applied and the student is told."""
    low, high = convert(must.get(low_key)), convert(must.get(high_key))
    if low is not None and high is not None and float(low) > float(high):
        notes.append({"phrase": f"{label} {low}–{high}", "reason": f"Minimum {label} is above the maximum"})
        return
    for value, key in ((low, low_key), (high, high_key)):
        if value is not None:
            params[key] = value


def normalize(raw, states_with_colleges, find_school=find_school, find_majors=match_majors,
              traits_loaded=traits_loaded):
    """Map a validated search_parse reply to `/colleges/` params plus notes for what was not applied.

    Returns (params, notes): params is {name: str | list[str]} in the list's own names; notes is
    [{"phrase", "reason"}] for the student to see. No value is guessed or defaulted here.
    """
    must = raw.get("must") or {}
    params, notes = {}, []

    name = (raw.get("name_query") or "").strip()[:MAX_NAME]
    if name:
        params["q"] = name

    states = []
    asked = [code.upper() for code in must.get("states") or []]
    for region in must.get("regions") or []:
        asked += [code for code in REGIONS[region] if code in states_with_colleges]
    for code in asked:
        if code not in US_STATES or code in states:
            continue
        if code in states_with_colleges:
            states.append(code)
        else:
            notes.append({"phrase": code, "reason": "No colleges from this state in our data"})
    if states:
        params["state"] = states

    if must.get("control") in OWNERSHIP:
        params["ownership"] = str(OWNERSHIP[must["control"]].value)

    for key, param, high in (("max_tuition", "tuition_max", MAX_TUITION), ("max_cost", "max_cost", MAX_COST),
                             ("min_earnings", "min_earnings", MAX_EARNINGS)):
        value = _whole(must.get(key), high)
        if value is not None:
            params[param] = value
    _range(params, notes, must, "size_min", "size_max", lambda v: _whole(v, MAX_SIZE), "size")
    _range(params, notes, must, "min_admit", "max_admit", _fraction, "admission rate")
    completion = _fraction(must.get("min_completion"))
    if completion is not None:
        params["min_completion"] = completion

    tags = list(dict.fromkeys(name for name in must.get("tags") or [] if name in TAGS))
    if {"religious", "not_religious"} <= set(tags):
        tags = [name for name in tags if name not in ("religious", "not_religious")]
        notes.append({"phrase": "religious and not religious", "reason": "These contradict each other, so neither was applied"})
    if tags and traits_loaded():
        params["tag"] = tags
    elif tags:
        for name in tags:
            notes.append({"phrase": TAGS[name].label, "reason": "This trait is not loaded in our data yet"})

    weights = {}
    for wish in raw.get("prefer") or []:
        if wish["factor"] in FACTORS:
            weight = min(max(int(wish.get("weight") or 1), 1), MAX_WEIGHT)
            weights[wish["factor"]] = max(weights.get(wish["factor"], 0), weight)
    if weights:
        params["prefer"] = [prefer_param(factor, weight) for factor, weight in weights.items()]

    majors = []
    for keyword in [*(raw.get("majors") or []), *(must.get("majors") or [])]:  # the model sometimes nests them
        keyword = " ".join(keyword.split()).lower()[:60]
        if not keyword or keyword in majors or len(majors) == MAX_MAJORS:
            continue
        if find_majors(keyword):
            majors.append(keyword)
        else:
            notes.append({"phrase": f"major: {keyword}", "reason": "No bachelor's program by that name in our data"})
    if majors:
        params["major"] = majors

    similar = (raw.get("similar_to_name") or "").strip()
    if similar:
        matches = find_school(similar)
        if len(matches) == 1:
            params["similar_to"] = str(matches[0])
        else:
            reason = "No college by that name in our data" if not matches else "Several colleges have that name"
            notes.append({"phrase": f"like {similar}", "reason": reason})

    for wish in raw.get("unsupported") or []:
        notes.append({"phrase": wish["phrase"], "reason": wish["reason"]})
    return params, notes


# Zero-result relaxation (Sprint 3). When the hard requirements leave no college, they are loosened in this
# order, one group at a time, until something matches: size, then admission rate, then price, then outcomes,
# then the states (widened to their whole region). A loosened limit becomes the matching soft preference at
# full weight, so the closest colleges still rank first. Name, school type, majors and "like X" never relax.
RELAX_GROUPS = (("size_min", "size_max"), ("min_admit", "max_admit"), ("tuition_max", "max_cost"),
                ("min_earnings", "min_completion"))
RANGES = {("size_min", "size_max"), ("min_admit", "max_admit")}
RELAX_INTO = {"size_min": "large", "size_max": "small", "min_admit": "accessible", "max_admit": "selective",
              "tuition_max": "low_tuition", "max_cost": "low_cost", "min_earnings": "high_earnings",
              "min_completion": "high_completion"}
RELAX_LABEL = {"size_min": "at least {:,.0f} students", "size_max": "at most {:,.0f} students",
               "min_admit": "admission rate at least {:.0%}", "max_admit": "admission rate at most {:.0%}",
               "tuition_max": "in-state tuition under ${:,.0f}", "max_cost": "total cost under ${:,.0f}",
               "min_earnings": "earnings at least ${:,.0f}", "min_completion": "graduation rate at least {:.0%}"}


def _relaxed(phrase, reason):
    return {"phrase": phrase, "reason": reason, "relaxed": True}


def relax(params, count):
    """Loosen hard requirements until `count(params)` is above 0.

    `count` maps params to a number of matching colleges, or None when the params are invalid. Returns
    (params, notes): the params to use, and one note per loosened requirement (each marked "relaxed": True).
    The original params and no notes come back unchanged when they already match, when they are invalid, or
    when even the loosest version still matches nothing (the list then offers its own "Without X" links).
    """
    original = params
    if count(params) != 0:  # results, or invalid params the list will report itself
        return original, []
    params = {key: (list(value) if isinstance(value, list) else value) for key, value in params.items()}
    notes = []
    weights = dict(wish.partition(":")[::2] for wish in params.get("prefer", []))
    for group in RELAX_GROUPS:
        present = [key for key in group if key in params]
        if not present:
            continue
        is_range = group in RANGES  # both ends of one range: no single preference says what was meant
        for key in present:
            label = RELAX_LABEL[key].format(float(params.pop(key)))
            if is_range and len(present) == 2:
                notes.append(_relaxed(label, "No college matched every requirement, so this range was dropped"))
                continue
            factor = RELAX_INTO[key]
            weights[factor] = str(MAX_WEIGHT)
            notes.append(_relaxed(label, f"No college matched every requirement, so this now ranks results "
                                         f"({FACTORS[factor].label} first) instead of excluding them"))
        if weights:
            params["prefer"] = [prefer_param(factor, weight) for factor, weight in weights.items()]
        found = count(params)
        if found is None:
            return original, []
        if found:
            return params, notes
    states = params.get("state") or []
    if states:
        regions = [name for name, codes in REGIONS.items() if set(codes) & set(states)]
        wider = sorted({code for name in regions for code in REGIONS[name]} | set(states))
        if wider != sorted(states):
            params["state"] = wider
            where = ", ".join(LABELS[name] for name in regions)
            notes.append(_relaxed(", ".join(states), f"No college matched there, so the search now covers {where}"))
            if count(params):
                return params, notes
    if params.get("tag"):
        for name in params.pop("tag"):
            notes.append(_relaxed(TAGS[name].label, "No college matched every requirement, so this was dropped"))
        if count(params):
            return params, notes
    return original, []
