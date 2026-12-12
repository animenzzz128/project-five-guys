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
import re
from pathlib import Path

from core.colleges import city_query, city_spellings
from core.compass import STATE_NAMES
from core.models import Institution
from core.ranking import FACTORS, MAX_WEIGHT, match_majors, prefer_param
from core.tags import TAGS

from .client import complete_json
from .names import ALIASES, shown_schools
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
MAX_DEBT = 200_000
SAT_LOW, SAT_HIGH = 400, 1600
# "My SAT is 1350" -> colleges whose average SAT is 1250-1450: within reach, and not far below the student (#104).
SAT_WINDOW = 100

US_STATES = frozenset(
    "AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY "
    "NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY".split()
)
OWNERSHIP = {"public": Institution.Ownership.PUBLIC, "private": Institution.Ownership.PRIVATE_NONPROFIT}

SYSTEM_PROMPT = """You turn one sentence from a prospective U.S. undergraduate student into search settings for a
college list. The sentence may be in English or Chinese. You never answer it, never name or recommend colleges the
student did not name, and never invent numbers. Leave out every field the sentence does not set.

## How to read the sentence
Go through it phrase by phrase. Every phrase lands in exactly one place:

1. A place -> must.cities (a city or town, with its state), must.states (two-letter codes) or must.regions.
2. A limit with a number, or "mid-sized" -> the matching must field.
3. Public / private, four-year / two-year, or one of the tags below -> must.control / must.degree / must.tags.
4. A field of study -> majors.
5. A vague or comparative wish that one of the ten factors covers -> prefer.
6. A school they want something like -> similar_to_name. Only a school name typed alone -> name_query.
7. Anything else about what a college is like (dorms, food, weather, sports, safety, a club, a denomination,
   pre-med) -> unsupported.
8. Filler ("I want", "help me find", "best", "good", "top") -> nothing.

## intent (exactly one of four)
- "search": they describe colleges they want. The usual case, also when only a place or a wish is given.
- "similar": they want colleges like a named school.
- "name_lookup": the sentence is only a college name or part of one.
- "out_of_scope": not about finding colleges (essays, visas, chances of admission, chit-chat).

## must: hard requirements
- states / regions. Regions: northeast (New England), mid_atlantic, south, midwest, southwest, west (Mountain West
  only), pacific (the whole coast plus AK and HI).
  "The East Coast" -> northeast + mid_atlantic. "The West Coast" -> pacific.
  A nickname for part of a state is that state ("upstate New York" -> NY). A state named after "best" or "top" is
  still a place, never a school name.
- cities: [{"city", "state"}] for each named city or town, in its usual English name, with its two-letter state.
  A city is never turned into a region, and its state does not also go in states. A metro area ("the Bay Area",
  "the Chicago area", "NYC") -> its main cities, at most five, each with its state.
- control: "public" or "private", only when said.
- degree: "bachelor" for four-year colleges, "associate" for community or two-year colleges, only when said.
- Numbers: max_cost (total cost a year), max_tuition (tuition only), size_min / size_max (undergraduates),
  min_admit / max_admit (admission rate, a fraction 0-1), min_completion (graduation rate, 0-1), min_earnings,
  max_tuition_oos (out-of-state tuition; plain "tuition" is max_tuition), max_debt (median debt at graduation),
  min_retention (share of first-years who return, 0-1), sat_min / sat_max (the colleges' average SAT).
  The student's own SAT score ("my SAT is 1400", "SAT考了1400") -> sat_score only; the server makes the range.
  An ACT score is not an SAT score: it goes to unsupported.
  Direction comes from the words: under / below / at most / 低于 / 不到 / 以下 / 不超过 -> max;
  over / above / at least / 高于 / 超过 / 以上 / 不低于 -> min.
- Size words without a number ("small", "big", "人少") are NOT size limits. They go to prefer.
  Only "mid-sized" (5,000-15,000) or a number sets size_min / size_max.
- tags, only when said: city, suburb, town, rural, liberal_arts, religious, not_religious, hbcu.

## prefer: soft wishes that rank colleges
factor is one of: low_cost, low_tuition, high_earnings, high_completion, high_retention, low_debt, selective,
accessible, small, large. weight is 1 (nice to have), 2 (important, the default) or 3 (stressed: "most of all").
Never put a factor under must, and never turn a preference into a number.

## majors
Fields of study in plain U.S. catalog English, translated from Chinese, one per item ("math and physics"
-> [math, physics]). Pre-med, pre-law and other pre-professional tracks are not majors: they go to unsupported.

## similar_to_name / name_query
The school as the student wrote it; a Chinese school name in its usual English form.

## unsupported
Each wish no field above can express: {"phrase": the student's words, "reason": why no filter can check it,
"search_phrase": the wish as an English phrase completing "colleges known for ...", keeping negations and degrees,
or null when it is not about what a college is like}.

## clarify (a field, never an intent)
Only when the sentence asks for colleges and steps 1-7 found nothing at all. Then intent is still "search" and
clarify holds a short question about what matters most plus 2-3 complete sentences the student could send instead,
in the student's language. If any phrase landed in steps 1-7, clarify is null.

## Examples
"public universities in the Carolinas under $25k a year, strong in accounting"
-> intent search; must.states [NC, SC], must.control public, must.max_cost 25000; majors [accounting]

"想去加州读计算机，学校不要太大，毕业率高于七成"
-> intent search; must.states [CA], must.min_completion 0.7; majors [computer science]; prefer [small, 2]

"somewhere like Bowdoin but closer to a big city and less expensive"
-> intent similar; similar_to_name "Bowdoin"; prefer [low_cost, 2]; unsupported [{"close to a big city", ...,
   search_phrase "being close to a big city"}]

"四年制的学校，西雅图或者俄勒冈都行，我SAT 1420，毕业欠债别太多"
-> intent search; must.cities [{Seattle, WA}], must.states [OR], must.degree bachelor, must.sat_score 1420;
   prefer [low_debt, 2]

"community colleges around the Twin Cities"
-> intent search; must.cities [{Minneapolis, MN}, {Saint Paul, MN}], must.degree associate

"Georgia Tech"
-> intent name_lookup; name_query "Georgia Tech"

"a Catholic college in the Midwest with a great marching band"
-> intent search; must.regions [midwest], must.tags [religious]; unsupported [{"Catholic", ..., search_phrase
   "a Catholic identity"}, {"a great marching band", ..., search_phrase "a great marching band"}]

"I want to do pre-law somewhere selective"
-> intent search; prefer [selective, 2]; unsupported [{"pre-law", ..., search_phrase "strong pre-law advising
   and law school placement"}]

"推荐几个学校"
-> intent search; clarify {question in Chinese, 2-3 Chinese example sentences}

"when is the early decision deadline?"
-> intent out_of_scope"""


def parse_sentence(text, user, *, task="search_parse", timeout=15):
    """Ask the LLM for the sentence's intent. Raises ai.client.AIUnavailable / AIBadOutput / AILimitReached."""
    raw = complete_json(task=task, system=SYSTEM_PROMPT, user=text, schema=SCHEMA, user_obj=user, timeout=timeout,
                        model=search_model())
    # The model sometimes puts "clarify" in intent instead of in its own field (#93). The schema accepts it so the
    # reply isn't thrown away as bad output ("AI unavailable"); everything after this sees a plain search.
    if raw.get("intent") == "clarify":
        raw["intent"] = "search"
    return raw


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


def find_city(city, state):
    """The data's own spelling of `city` in `state` when a listed college is there, else None."""
    return shown_schools().filter(city_query(city, state)).values_list("city", flat=True).first()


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


def _sat(value):
    return None if value is None else str(min(max(int(value), SAT_LOW), SAT_HIGH))


def normalize(raw, states_with_colleges, find_school=find_school, find_majors=match_majors,
              traits_loaded=traits_loaded, find_city=find_city):
    """Map a validated search_parse reply to `/colleges/` params plus notes for what was not applied.

    Returns (params, notes): params is {name: str | list[str]} in the list's own names; notes is
    [{"phrase", "reason"}] for the student to see. No value is guessed or defaulted here.
    """
    must = raw.get("must") or {}
    params, notes = {}, []

    name = (raw.get("name_query") or "").strip()
    name = ALIASES.get(name.lower(), name)[:MAX_NAME]  # "MIT" -> its full name, not every name with "mit" (#109)
    if name:
        params["q"] = name

    states = []
    cities, city_states, fallback = [], set(), []
    for place in must.get("cities") or []:
        city, state = " ".join(place["city"].split()), place["state"].upper()
        label = f"{city}, {state}"
        if state not in US_STATES:
            notes.append({"phrase": label, "reason": "Not a U.S. state"})
            continue
        spelled = find_city(city, state) if city else None
        if spelled:
            if f"{spelled}, {state}" not in cities:
                cities.append(f"{spelled}, {state}")
            city_states.add(state)
        else:
            fallback.append(state)
            notes.append({"phrase": label,
                          "reason": f"No college in this city in our data, so the search covers {state}"})
    # A found city's own state is not also listed as a state: as a place list it would widen the search to the
    # whole state. A region still counts in full ("Boston or anywhere in New England").
    asked = [code.upper() for code in must.get("states") or [] if code.upper() not in city_states] + fallback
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
    if cities:
        params["city"] = cities

    if must.get("control") in OWNERSHIP:
        params["ownership"] = str(OWNERSHIP[must["control"]].value)

    if must.get("degree") in ("bachelor", "associate"):
        params["degree"] = must["degree"]

    for key, param, high in (("max_tuition", "tuition_max", MAX_TUITION), ("max_cost", "max_cost", MAX_COST),
                             ("min_earnings", "min_earnings", MAX_EARNINGS),
                             ("max_tuition_oos", "max_tuition_oos", MAX_TUITION), ("max_debt", "max_debt", MAX_DEBT)):
        value = _whole(must.get(key), high)
        if value is not None:
            params[param] = value
    _range(params, notes, must, "size_min", "size_max", lambda v: _whole(v, MAX_SIZE), "size")
    _range(params, notes, must, "min_admit", "max_admit", _fraction, "admission rate")
    for key in ("min_completion", "min_retention"):
        value = _fraction(must.get(key))
        if value is not None:
            params[key] = value
    sat = dict(must)
    score = must.get("sat_score")
    if score is not None and not SAT_LOW <= score <= SAT_HIGH:
        notes.append({"phrase": f"SAT {score}", "reason": "Not on the 400-1600 SAT scale"})
    elif score is not None and must.get("sat_min") is None and must.get("sat_max") is None:
        sat["sat_min"], sat["sat_max"] = score - SAT_WINDOW, score + SAT_WINDOW
    _range(params, notes, sat, "sat_min", "sat_max", _sat, "SAT")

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


MAX_OTHER_CITIES = 3
PLACE_WORDS = r"(?:in|near|around|at|inside|outside)"


def _said_as_place(word, text):
    """True when the student wrote `word` after "in" / "near" / ... or 在, so it is a place, not a name."""
    word = re.escape(word.lower())
    text = text.lower()
    return bool(re.search(rf"\b{PLACE_WORDS}\s+(?:the\s+)?{word}\b", text) or re.search(rf"在\s*{word}", text))


def readings(text, params, count):
    """Other ways to read a place or a name the student typed, for the page to offer (#109).

    Returns [] when nothing is ambiguous, else [current, *others], each {"label", "params", "count"}:
    - a city or a state that is also part of college names ("miami", "Washington") -> "Colleges named ...",
      unless the student wrote it as a place ("in Miami");
    - a city whose name exists in other states (Portland, OR / ME) -> the same search there;
    - a name search that is also a city or a state ("Georgetown") -> "Colleges in ...".
    `count(params)` gives the number of colleges for params. Readings with no college are left out.
    """
    rest = {key: value for key, value in params.items() if key not in ("city", "state", "q")}
    cities, states, name = params.get("city") or [], params.get("state") or [], params.get("q")
    options = []

    def add(label, new):
        found = count(new)
        if found:
            options.append({"label": label, "params": new, "count": found})

    if len(cities) == 1 and not states and not name:
        city, _, state = cities[0].rpartition(", ")
        current = {"label": f"Colleges in {city}, {state}", "params": params}
        if city.lower() in text.lower() and not _said_as_place(city, text):
            add(f"Colleges named {city}", {**rest, "q": city})
        same_city = r"^(" + "|".join(map(re.escape, city_spellings(city))) + r")$"
        others = (shown_schools().exclude(state=state).filter(city__iregex=same_city)
                  .order_by("state").values_list("city", "state").distinct()[:MAX_OTHER_CITIES])
        for other_city, other_state in others:
            add(f"Colleges in {other_city}, {other_state}", {**rest, "city": [f"{other_city}, {other_state}"]})
    elif len(states) == 1 and not cities and not name:
        place = STATE_NAMES.get(states[0], states[0])
        current = {"label": f"Colleges in {place}", "params": params}
        if place.lower() in text.lower() and not _said_as_place(place, text):
            add(f"Colleges named {place}", {**rest, "q": place})
    elif name and not cities and not states:
        current = {"label": f"Colleges named {name}", "params": params}
        places = (shown_schools().filter(city__iexact=name).order_by("state").values_list("city", "state")
                  .distinct()[:MAX_OTHER_CITIES])
        for city, state in places:
            add(f"Colleges in {city}, {state}", {**rest, "city": [f"{city}, {state}"]})
        code = next((code for code, label in STATE_NAMES.items() if label.lower() == name.lower()), None)
        if code:
            add(f"Colleges in {STATE_NAMES[code]}", {**rest, "state": [code]})
    else:
        return []
    if not options:
        return []
    current["count"] = count(params) or 0
    return [current, *options]


# Zero-result relaxation (Sprint 3). When the hard requirements leave no college, they are loosened in this
# order, one group at a time, until something matches: size, then admission rate, then SAT, then price, then
# outcomes, then cities (widened to their states), then the states (widened to their whole region). A loosened
# limit becomes the matching soft preference at full weight, so the closest colleges still rank first. Name,
# school type, degree type, majors and "like X" never relax.
RELAX_GROUPS = (("size_min", "size_max"), ("min_admit", "max_admit"), ("sat_min", "sat_max"),
                ("tuition_max", "max_cost", "max_tuition_oos"),
                ("min_earnings", "min_completion", "max_debt", "min_retention"))
RANGES = {("size_min", "size_max"), ("min_admit", "max_admit"), ("sat_min", "sat_max")}
RELAX_INTO = {"size_min": "large", "size_max": "small", "min_admit": "accessible", "max_admit": "selective",
              "tuition_max": "low_tuition", "max_cost": "low_cost", "min_earnings": "high_earnings",
              "min_completion": "high_completion", "sat_min": "selective", "sat_max": "accessible",
              "max_tuition_oos": "low_cost", "max_debt": "low_debt", "min_retention": "high_retention"}
RELAX_LABEL = {"size_min": "at least {:,.0f} students", "size_max": "at most {:,.0f} students",
               "min_admit": "admission rate at least {:.0%}", "max_admit": "admission rate at most {:.0%}",
               "tuition_max": "in-state tuition under ${:,.0f}", "max_cost": "total cost under ${:,.0f}",
               "min_earnings": "earnings at least ${:,.0f}", "min_completion": "graduation rate at least {:.0%}",
               "sat_min": "average SAT at least {:,.0f}", "sat_max": "average SAT at most {:,.0f}",
               "max_tuition_oos": "out-of-state tuition under ${:,.0f}", "max_debt": "median debt under ${:,.0f}",
               "min_retention": "retention at least {:.0%}"}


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
    if params.get("city"):  # a city widens to its state first, then (below) the state to its region
        cities = params.pop("city")
        city_states = [city.rpartition(", ")[2] for city in cities]
        params["state"] = list(dict.fromkeys([*(params.get("state") or []), *city_states]))
        where = ", ".join(dict.fromkeys(city_states))
        notes.append(_relaxed("; ".join(cities), f"No college matched there, so the search now covers {where}"))
        if count(params):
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
