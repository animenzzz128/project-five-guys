"""Web-search fallback for wishes no filter can express (#68, #69).  Owner: C.

`search_parse` turns each such wish into an English `search_phrase`
("the best campus dining food"). `lookup` asks a web-search model
(`perplexity/sonar` through OpenRouter) which U.S. colleges sources say match,
then keeps a school only if all of these hold:

1. it resolves to exactly one college in our list, by its website domain
   (against `school_url`) or else by its exact normalized name - never fuzzily,
   so "Los Angeles" can't turn UCLA into Cal State LA;
2. its source URL is one the model actually retrieved (`url_citation`);
3. it still meets the parsed state / public-private filters by our own data.

The question sent to the model is built here from the phrases and filters,
never the student's raw sentence. Replies are cached per (phrases, filters)
for CACHE_TTL. The web only decides which colleges, a one-line reason and a
link; every figure on the page still comes from our database.
"""

import json
import os
import re
from datetime import timedelta
from pathlib import Path
from urllib.parse import urlsplit

from django.utils import timezone

from .client import complete_json_cited
from .models import WebSearchCache
from .search import OWNERSHIP, _shown_schools

SCHEMA = json.loads((Path(__file__).parent / "schemas" / "web_search.json").read_text())
DEFAULT_MODEL = "perplexity/sonar"
CACHE_TTL = timedelta(days=7)
MAX_RESULTS = 10
MAX_PHRASES = 3
MAX_PHRASE = 80
MAX_REASON = 300

STATE_NAMES = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas", "CA": "California", "CO": "Colorado",
    "CT": "Connecticut", "DE": "Delaware", "DC": "the District of Columbia", "FL": "Florida", "GA": "Georgia",
    "HI": "Hawaii", "ID": "Idaho", "IL": "Illinois", "IN": "Indiana", "IA": "Iowa", "KS": "Kansas",
    "KY": "Kentucky", "LA": "Louisiana", "ME": "Maine", "MD": "Maryland", "MA": "Massachusetts", "MI": "Michigan",
    "MN": "Minnesota", "MS": "Mississippi", "MO": "Missouri", "MT": "Montana", "NE": "Nebraska", "NV": "Nevada",
    "NH": "New Hampshire", "NJ": "New Jersey", "NM": "New Mexico", "NY": "New York", "NC": "North Carolina",
    "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma", "OR": "Oregon", "PA": "Pennsylvania",
    "RI": "Rhode Island", "SC": "South Carolina", "SD": "South Dakota", "TN": "Tennessee", "TX": "Texas",
    "UT": "Utah", "VT": "Vermont", "VA": "Virginia", "WA": "Washington", "WV": "West Virginia",
    "WI": "Wisconsin", "WY": "Wyoming",
}
LEAD_IN = re.compile(r"^(?:(?:u\.?s\.? )?(?:colleges?|schools?|universities)(?: that are)? (?:known for|with|that have) )",
                     re.IGNORECASE)  # the parser sometimes repeats our own "colleges known for"
CONTROL_WORDS = {str(value.value): word for word, value in OWNERSHIP.items()}

SYSTEM_PROMPT = """You help a prospective U.S. undergraduate find colleges. Search the web and return up to 10 U.S.
four-year colleges that your sources say match the question. Use only what your sources say: if no source supports a
college, leave it out, and return an empty list when nothing fits. For each college give its official full name, its
own website domain (such as "ucla.edu"), one short sentence saying what the source says, and the URL of that
source."""


def _model():
    return os.environ.get("OPENROUTER_WEB_MODEL", "").strip() or DEFAULT_MODEL


def phrases_from(raw):
    """The distinct English search phrases of a search_parse reply's unsupported wishes (at most MAX_PHRASES)."""
    phrases = []
    for wish in raw.get("unsupported") or []:
        phrase = " ".join(str(wish.get("search_phrase") or "").split())
        phrase = LEAD_IN.sub("", phrase)[:MAX_PHRASE].strip()
        if phrase and phrase.lower() not in (p.lower() for p in phrases):
            phrases.append(phrase)
    return phrases[:MAX_PHRASES]


def build_question(phrases, params):
    """One plain question from the phrases and the hard filters the model can't otherwise know about."""
    if len(phrases) == 1:
        question = f"Which U.S. four-year colleges are known for {phrases[0]}"
    else:
        question = ("Which U.S. four-year colleges are known for all of these at once: "
                    + "; ".join(phrases) + " (leave out colleges known for only some of them)")
    scope = []
    control = CONTROL_WORDS.get(params.get("ownership") or "")
    if control:
        scope.append(f"{control} colleges")
    states = [STATE_NAMES.get(code, code) for code in params.get("state") or []]
    if states:
        scope.append("in " + ", ".join(states))
    return question + (f" ({' '.join(scope)} only)" if scope else "") + "?"


def _keys(phrases, params):
    phrase_key = " | ".join(sorted(p.lower() for p in phrases))
    filters_key = json.dumps({"ownership": params.get("ownership") or "", "state": sorted(params.get("state") or [])},
                             sort_keys=True)
    return phrase_key, filters_key


def lookup(phrases, params, user, *, use_cache=True, task="web_search", timeout=30):
    """Colleges in our list that web sources say match `phrases`, as [{unitid, reason, source_url}].

    Raises ai.client.AIUnavailable / AIBadOutput / AILimitReached when the model is needed and fails.
    `use_cache=False` (the evaluation set, #44) always asks the model and stores nothing.
    """
    phrase_key, filters_key = _keys(phrases, params)
    cached = use_cache and (
        WebSearchCache.objects
        .filter(phrase_key=phrase_key, filters_key=filters_key, created_at__gte=timezone.now() - CACHE_TTL)
        .first())
    if cached:
        raw, cited = cached.raw, cached.citations
    else:
        raw, cited = complete_json_cited(task=task, system=SYSTEM_PROMPT, user=build_question(phrases, params),
                                         schema=SCHEMA, user_obj=user, model=_model(), timeout=timeout)
        if use_cache:
            WebSearchCache.objects.create(phrase_key=phrase_key, filters_key=filters_key, raw=raw, citations=cited)
    schools = _shown_schools().values("unitid", "name", "school_url", "state", "ownership")
    return resolve(raw, cited, params, schools)


def resolve(raw, cited, params, schools):
    """Keep the reply's schools that pass the three checks in the module docstring, in reply order."""
    index = _Index(schools)
    retrieved = {_url_key(url) for url in cited} - {None}
    kept, seen = [], set()
    for item in raw.get("schools") or []:
        school = index.match(item.get("domain"), item.get("name"))
        source = str(item.get("source_url") or "").strip()
        if school is None or school["unitid"] in seen or _url_key(source) not in retrieved:
            continue
        if not _within(school, params):
            continue
        seen.add(school["unitid"])
        kept.append({"unitid": school["unitid"], "reason": " ".join(str(item.get("reason") or "").split())[:MAX_REASON],
                     "source_url": source})
        if len(kept) == MAX_RESULTS:
            break
    return kept


def _within(school, params):
    states = params.get("state") or []
    if states and school["state"] not in states:
        return False
    ownership = params.get("ownership")
    return not ownership or str(school["ownership"]) == ownership


class _Index:
    """Lookups of our colleges by website host, registrable domain and normalized name."""

    def __init__(self, schools):
        self.by_host, self.by_domain, self.by_name = {}, {}, {}
        for school in schools:
            host = _host(school["school_url"] or "")
            if host:
                self.by_host.setdefault(host, []).append(school)
                self.by_domain.setdefault(_domain(host), []).append(school)
            self.by_name.setdefault(_name_key(school["name"]), []).append(school)

    def match(self, domain, name):
        """The one college this (domain, name) names, or None when there are none or several."""
        host = _host(domain or "")
        for table, key in ((self.by_host, host), (self.by_domain, _domain(host)),
                           (self.by_name, _name_key(name or ""))):
            hits = table.get(key, []) if key else []
            if len(hits) == 1:
                return hits[0]
        return None


def _host(url):
    """'https://www.UCLA.edu/x' or 'ucla.edu' -> 'ucla.edu'; '' when there is no usable host."""
    url = url.strip()
    try:
        host = (urlsplit(url if "//" in url else "//" + url).hostname or "").lower()
    except ValueError:
        return ""
    return host.removeprefix("www.")


def _domain(host):
    """Registrable part of a U.S. college host: 'adminvc.ucla.edu' -> 'ucla.edu'."""
    return ".".join(host.split(".")[-2:]) if host.count(".") >= 1 else ""


def _url_key(url):
    """(host, path) for an http(s) URL, ignoring www., a trailing slash, query and fragment; None otherwise."""
    try:
        parts = urlsplit(url.strip())
    except ValueError:
        return None
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return None
    return parts.hostname.lower().removeprefix("www."), parts.path.rstrip("/")


def _name_key(name):
    """'University of California, Los Angeles' and 'University of California-Los Angeles' -> same key."""
    name = name.lower().replace("&", " and ")
    name = re.sub(r"\bsaint\b", "st", name)
    name = re.sub(r"\bthe\b", " ", name)
    return " ".join(re.sub(r"[^a-z0-9]+", " ", name).split())
