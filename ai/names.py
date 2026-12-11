"""Which college a name means: one shared matcher for Ask AI and the one-sentence search (#109).

Moved from `ai/rag.py` so both features use the same rules; `ai.rag` still re-exports these names.
"""

import re
from dataclasses import dataclass, field

from django.db.models import F

from core.models import Institution


def shown_schools():
    """The rows `/colleges/` lists: real federal data once imported, else the demo seed."""
    schools = Institution.objects.exclude(data_release=Institution.SAMPLE)
    return schools if schools.exists() else Institution.objects.all()


listed_schools = shown_schools  # the name Ask AI used for it

# Common short names the catalog spells out. Keys are lower case.
ALIASES = {
    "ucla": "University of California-Los Angeles",
    "ucsd": "University of California-San Diego",
    "uc san diego": "University of California-San Diego",
    "uc berkeley": "University of California-Berkeley",
    "berkeley": "University of California-Berkeley",
    "uc davis": "University of California-Davis",
    "uc irvine": "University of California-Irvine",
    "uci": "University of California-Irvine",
    "ucsb": "University of California-Santa Barbara",
    "uc santa barbara": "University of California-Santa Barbara",
    "mit": "Massachusetts Institute of Technology",
    "caltech": "California Institute of Technology",
    "usc": "University of Southern California",
    "nyu": "New York University",
    "cmu": "Carnegie Mellon University",
    "upenn": "University of Pennsylvania",
    "penn": "University of Pennsylvania",
    "columbia": "Columbia University in the City of New York",
    "cornell": "Cornell University",
    "jhu": "Johns Hopkins University",
    "georgia tech": "Georgia Institute of Technology-Main Campus",
    "unc": "University of North Carolina at Chapel Hill",
    "unc chapel hill": "University of North Carolina at Chapel Hill",
    "uiuc": "University of Illinois Urbana-Champaign",
    "ut austin": "The University of Texas at Austin",
    "umich": "University of Michigan-Ann Arbor",
    "university of michigan": "University of Michigan-Ann Arbor",
    "uw": "University of Washington-Seattle Campus",
    "university of washington": "University of Washington-Seattle Campus",
    "uva": "University of Virginia-Main Campus",
    "university of virginia": "University of Virginia-Main Campus",
    "uw madison": "University of Wisconsin-Madison",
}
NAME_STOPWORDS = {"the", "of", "at", "and", "in", "university", "college", "campus", "main"}


MAX_CANDIDATES = 4  # colleges listed when a name is ambiguous


def _name_words(text):
    """The distinctive words of a college name: "University of Miami" -> {"miami"}."""
    return {w for w in re.split(r"[^\w&']+", text.lower()) if len(w) > 1 and w not in NAME_STOPWORDS}


@dataclass
class Match:
    """What a college name in a question refers to.

    `school` is set when one college is meant; `others` are other colleges with that name in them, shown to the
    student so a pick is never silent. With no `school`, `others` are the candidates to choose from (maybe none).
    """
    school: Institution | None
    others: list = field(default_factory=list)


def match_school(name, schools=None):
    """Which listed college `name` means. Never picks by size between colleges that share a name.

    1. A known short name (UCLA, MIT) or the exact name, any case: that college.
    2. Otherwise the colleges whose names contain every distinctive word of `name`:
       one: that college; else the one whose distinctive words are exactly the student's ("Rice" ->
       Rice University, not Luther Rice College), with the rest named as `others`; else no pick, and up to
       MAX_CANDIDATES largest are offered to choose from ("Michigan").
    """
    schools = listed_schools() if schools is None else schools
    name = " ".join(name.split())[:120]
    if not name:
        return Match(None)
    alias = ALIASES.get(name.lower())
    for candidate in ([alias] if alias else []) + [name]:
        exact = schools.filter(name__iexact=candidate).first()
        if exact:
            return Match(exact)
    words = _name_words(name)
    if not words:
        return Match(None)
    partial = schools
    for word in words:
        partial = partial.filter(name__icontains=word)
    found = list(partial.order_by(F("enrollment_undergrad").desc(nulls_last=True), "name")[:50])
    if len(found) == 1:
        return Match(found[0])
    same = [school for school in found if _name_words(school.name) == words]
    if len(same) == 1:
        return Match(same[0], [school for school in found if school != same[0]][:MAX_CANDIDATES])
    return Match(None, (same or found)[:MAX_CANDIDATES])
