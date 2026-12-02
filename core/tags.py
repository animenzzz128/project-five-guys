"""Searchable school traits ("tags") from College Scorecard fields (Sprint 3).

The one-sentence search can now turn "in a city", "a liberal arts college",
"a Christian school" or "an HBCU" into a hard requirement instead of a
"can't filter by" note. Each tag is a fixed query over a federal field, so the
LLM only picks tag names and never decides which school qualifies.

| tag            | Scorecard field | rule                                             |
| city           | LOCALE          | 11-13 (city: large, midsize, small)              |
| suburb         | LOCALE          | 21-23                                            |
| town           | LOCALE          | 31-33                                            |
| rural          | LOCALE          | 41-43                                            |
| liberal_arts   | CCBASIC         | 21: Baccalaureate Colleges, Arts & Sciences Focus |
| religious      | RELAFFIL        | any religious affiliation reported               |
| not_religious  | RELAFFIL        | none reported, for a school that reports locale  |
| hbcu           | HBCU            | 1                                                |

A school that does not report the field never matches (it is not counted as
"no"), except `not_religious`, which requires the school to be in the trait
data at all (a known locale) so the demo seed never matches by accident.
"""

from dataclasses import dataclass

from django.db.models import Q


@dataclass(frozen=True)
class Tag:
    label: str  # chip and "why it matches" text
    query: Q
    test: object = None  # school -> bool, the same rule as `query` for one loaded row

    def matches(self, school):
        return bool(self.test and self.test(school))


def _locale(low, high):
    return lambda school: school.locale is not None and low <= school.locale <= high


TAGS = {
    "city": Tag("In a city", Q(locale__gte=11, locale__lte=13), _locale(11, 13)),
    "suburb": Tag("In a suburb", Q(locale__gte=21, locale__lte=23), _locale(21, 23)),
    "town": Tag("In a town", Q(locale__gte=31, locale__lte=33), _locale(31, 33)),
    "rural": Tag("Rural campus", Q(locale__gte=41, locale__lte=43), _locale(41, 43)),
    "liberal_arts": Tag("Liberal arts college", Q(carnegie_basic=21)),
    "religious": Tag("Religious affiliation", Q(religious_affiliation__isnull=False)),
    # Scorecard RELAFFIL -1/-2 ("not applicable" / not reported) are stored as empty, so this also includes
    # schools that simply did not report an affiliation. A school must at least be in the trait data.
    "not_religious": Tag("No religious affiliation", Q(religious_affiliation__isnull=True, locale__isnull=False)),
    "hbcu": Tag("HBCU", Q(hbcu=True)),
}
EXCLUSIVE = ({"city", "suburb", "town", "rural"}, {"religious", "not_religious"})


def tag_query(names):
    """One Q requiring every tag in `names`; the four place types are OR-ed (a "city or suburb" wish)."""
    places = [TAGS[name].query for name in names if name in EXCLUSIVE[0]]
    query = Q()
    if places:
        either = Q()
        for place in places:
            either |= place
        query &= either
    for name in names:
        if name in TAGS and name not in EXCLUSIVE[0]:
            query &= TAGS[name].query
    return query
