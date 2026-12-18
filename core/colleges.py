from urllib.parse import urlsplit

from django import forms
from django.core.paginator import Paginator
from django.db.models import Case, F, IntegerField, Q, Value, When
from django.http import QueryDict
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from . import compass
from .models import Institution, Program
from .ranking import FACTORS, match_majors, parse_prefer, prefer_param, rank
from .similarity import NotComparable, similar_institutions
from .tags import EXCLUSIVE, TAGS, tag_query
from .shortlists import with_saved_item


# "" is the default: biggest schools first, so the first page is places people
# have heard of rather than whatever comes first in the alphabet.
SORT_CHOICES = [("", "Most students"), ("match", "Best match"), ("cost", "Lowest cost"),
                ("admit_high", "Easiest to get in"), ("admit_rate", "Hardest to get in"),
                ("earnings", "Highest earnings"), ("completion", "Most graduate"),
                ("size", "Most undergraduates")]  # "" also puts your home state first; "size" keeps old links
# What the sort bar above the results offers, in the order people reach for them.
SORT_BAR = [("", "Most students"), ("cost", "Lowest cost"), ("admit_high", "Easiest to get in"),
            ("admit_rate", "Hardest to get in"), ("earnings", "Highest earnings"), ("completion", "Most graduate")]
SORT_ORDER = {  # schools that don't report the figure go last, never counted as 0
    "cost": F("cost_attendance").asc(nulls_last=True),
    "earnings": F("median_earnings_10yr").desc(nulls_last=True),
    "admit_rate": F("admission_rate").asc(nulls_last=True),
    "admit_high": F("admission_rate").desc(nulls_last=True),
    "completion": F("completion_rate_150").desc(nulls_last=True),
    "size": F("enrollment_undergrad").desc(nulls_last=True),
}
DEFAULT_ORDER = [F("enrollment_undergrad").desc(nulls_last=True), "name", "unitid"]
SIMILAR_LIMIT = 50
PAGE_SIZE = 25
MAX_RELAX = 2
LOOKUPS = {"q": "name__icontains", "state": "state__in", "ownership": "ownership",
           "tuition_max": "tuition_in_state__lte", "size_min": "enrollment_undergrad__gte",
           "size_max": "enrollment_undergrad__lte", "max_cost": "cost_attendance__lte",
           "min_earnings": "median_earnings_10yr__gte", "min_admit": "admission_rate__gte",
           "max_admit": "admission_rate__lte", "min_completion": "completion_rate_150__gte",
           # #104: more figures the federal data already has
           "sat_min": "sat_average__gte", "sat_max": "sat_average__lte",
           "max_tuition_oos": "tuition_out_of_state__lte", "max_debt": "median_debt__lte",
           "min_retention": "retention_rate__gte"}
DEGREES = {"bachelor": Institution.PredominantDegree.BACHELOR, "associate": Institution.PredominantDegree.ASSOCIATE}
DEGREE_LABELS = {"bachelor": "Mainly bachelor's degrees", "associate": "Mainly associate degrees"}
MAX_CITIES = 5


class TextListField(forms.Field):
    """A repeated query parameter of short free-text values (major=..., prefer=...), as a hidden list."""

    widget = forms.MultipleHiddenInput

    def to_python(self, value):
        values = value if isinstance(value, (list, tuple)) else ([value] if value else [])
        cleaned = []
        for item in values:
            item = " ".join(str(item).replace("\x00", "").split()).lower()[:60]
            if item and item not in cleaned:
                cleaned.append(item)
        return cleaned[:5]


# The federal data spells the same city both ways ("Saint Louis" and "St. Louis", MO), so a city matches every spelling.
CITY_PREFIXES = (("saint ", "st. ", "st "), ("fort ", "ft. ", "ft "), ("mount ", "mt. ", "mt "))


def city_spellings(city):
    """`city` in lower case plus its Saint / St. / St, Fort / Ft. and Mount / Mt. spellings."""
    city = city.lower()
    for prefixes in CITY_PREFIXES:
        for prefix in prefixes:
            if city.startswith(prefix):
                rest = city[len(prefix):]
                return [other + rest for other in prefixes]
    return [city]


def city_query(city, state):
    """A Q for schools in `city`, `state`, under any spelling of the city."""
    query = Q()
    for spelling in city_spellings(city):
        query |= Q(city__iexact=spelling)
    return query & Q(state=state)


class CityListField(forms.Field):
    """A repeated `city=<City>, <ST>` parameter (#104). Cleans to [(city, ST)]; the state is required because
    many city names exist in several states (Portland, OR and Portland, ME)."""

    widget = forms.MultipleHiddenInput

    def to_python(self, value):
        values = value if isinstance(value, (list, tuple)) else ([value] if value else [])
        cleaned = []
        for item in values:
            city, _, state = " ".join(str(item).replace("\x00", "").split()).rpartition(",")
            city, state = city.strip()[:120], state.strip().upper()
            if not city or len(state) != 2 or not state.isalpha():
                raise forms.ValidationError("Enter each city as City, ST (for example New Haven, CT).")
            if (city.lower(), state) not in [(known.lower(), code) for known, code in cleaned]:
                cleaned.append((city, state))
        return cleaned[:MAX_CITIES]


class CollegeFilters(forms.Form):
    q = forms.CharField(label="College name", max_length=255, required=False,
                        widget=forms.TextInput(attrs={"placeholder": "e.g. Michigan", "type": "search"}))
    state = forms.MultipleChoiceField(label="States and territories", required=False,
                                      widget=forms.CheckboxSelectMultiple)
    ownership = forms.TypedChoiceField(label="School type", required=False, coerce=int,
                                       choices=[("", "Any type"), *Institution.Ownership.choices])
    tuition_max = forms.IntegerField(label="Maximum in-state tuition ($)", required=False, min_value=0,
                                     max_value=2147483647)
    size_min = forms.IntegerField(label="Minimum undergraduates", required=False, min_value=0, max_value=2147483647)
    size_max = forms.IntegerField(label="Maximum undergraduates", required=False, min_value=0, max_value=2147483647)
    # Added for the one-sentence AI search (#38, owner C). Fractions, majors,
    # preferences and similar_to are hidden fields: they arrive from the AI
    # search and leave through their chips; Apply filters and paging keep them.
    max_cost = forms.IntegerField(label="Maximum cost of attendance ($)", required=False, min_value=0,
                                  max_value=2147483647)
    min_earnings = forms.IntegerField(label="Minimum earnings after 10 years ($)", required=False, min_value=0,
                                      max_value=2147483647)
    min_admit = forms.DecimalField(required=False, min_value=0, max_value=1, max_digits=5, decimal_places=4,
                                   widget=forms.HiddenInput)
    max_admit = forms.DecimalField(required=False, min_value=0, max_value=1, max_digits=5, decimal_places=4,
                                   widget=forms.HiddenInput)
    min_completion = forms.DecimalField(required=False, min_value=0, max_value=1, max_digits=5, decimal_places=4,
                                        widget=forms.HiddenInput)
    major = TextListField(required=False)
    prefer = TextListField(required=False)
    # Web-search fallback (#70): the viewer's own SearchInterpretation whose web results limit the list.
    web = forms.IntegerField(required=False, min_value=1, max_value=2**63 - 1, widget=forms.HiddenInput)
    similar_to = forms.IntegerField(required=False, min_value=0, max_value=2147483647, widget=forms.HiddenInput)
    tag = forms.MultipleChoiceField(required=False, choices=[(name, tag.label) for name, tag in TAGS.items()],
                                    widget=forms.MultipleHiddenInput)
    # #104: also hidden; they arrive from the AI search and leave through their chips.
    city = CityListField(required=False)
    degree = forms.ChoiceField(required=False, choices=[("", "Any"), *DEGREE_LABELS.items()],
                               widget=forms.HiddenInput)
    sat_min = forms.IntegerField(required=False, min_value=400, max_value=1600, widget=forms.HiddenInput)
    sat_max = forms.IntegerField(required=False, min_value=400, max_value=1600, widget=forms.HiddenInput)
    max_tuition_oos = forms.IntegerField(required=False, min_value=0, max_value=2147483647, widget=forms.HiddenInput)
    max_debt = forms.IntegerField(required=False, min_value=0, max_value=2147483647, widget=forms.HiddenInput)
    min_retention = forms.DecimalField(required=False, min_value=0, max_value=1, max_digits=5, decimal_places=4,
                                       widget=forms.HiddenInput)
    sort = forms.ChoiceField(label="Sort by", required=False, choices=SORT_CHOICES)

    web_interp = None  # set by the view: the viewer's SearchInterpretation named by `web`

    def clean_q(self):
        # Normalize aliases before substring filtering, including direct/sidebar
        # requests and the unavailable-AI fallback (#109).
        from ai.names import ALIASES

        name = self.cleaned_data["q"]
        return ALIASES.get(" ".join(name.split()).lower(), name)

    def clean_prefer(self):
        return [prefer_param(name, weight) for name, weight in parse_prefer(self.cleaned_data["prefer"])]

    def clean(self):
        values = super().clean()
        for low_key, high_key in (("size_min", "size_max"), ("min_admit", "max_admit"), ("sat_min", "sat_max")):
            low, high = values.get(low_key), values.get(high_key)
            if low is not None and high is not None and low > high:
                self.add_error(high_key, "Enter a maximum at least as large as the minimum.")
        return values

    def active_filters(self):
        """One chip per applied value: {"label", "query" without it, "kind": must | prefer | sort}."""
        if not self.is_valid():
            return []
        values = self.cleaned_data
        chips = []

        def add(field, label, value=None, kind="must"):
            query = self.data.copy()
            query.pop("page", None)
            if field == "state":
                query.setlist(field, [state for state in values[field] if state != value])
            elif field in ("major", "tag"):
                query.setlist(field, [item for item in values[field] if item != value])
            elif field == "city":
                query.setlist(field, [f"{city}, {state}" for city, state in values[field] if (city, state) != value])
            elif field == "prefer":
                query.setlist(field, [wish for wish in values[field] if wish.partition(":")[0] != value])
            else:
                query.pop(field, None)
            chips.append({"label": label, "query": query.urlencode(), "kind": kind})

        if values["q"]:
            add("q", values["q"])
        for state in values["state"]:
            add("state", compass.STATE_NAMES.get(state, state), state)
        for city, state in values["city"]:
            add("city", f"City: {city}, {state}", (city, state))
        if values["ownership"]:
            add("ownership", Institution.Ownership(values["ownership"]).label)
        if values["degree"]:
            add("degree", DEGREE_LABELS[values["degree"]])
        for field, label in (("tuition_max", "Tuition ≤ ${:,}"), ("size_min", "Students ≥ {:,}"),
                             ("size_max", "Students ≤ {:,}"), ("max_cost", "Cost ≤ ${:,}"),
                             ("min_earnings", "Earnings ≥ ${:,}"), ("min_admit", "Admission ≥ {:.0%}"),
                             ("max_admit", "Admission ≤ {:.0%}"), ("min_completion", "Graduation ≥ {:.0%}"),
                             # fewer than half the schools report an SAT average, so the chip says who is left
                             ("sat_min", "SAT ≥ {:,} (schools reporting SAT)"),
                             ("sat_max", "SAT ≤ {:,} (schools reporting SAT)"),
                             ("max_tuition_oos", "Out-of-state tuition ≤ ${:,}"),
                             ("max_debt", "Median debt ≤ ${:,}"),
                             ("min_retention", "Retention ≥ {:.0%}")):
            if values[field] is not None:
                add(field, label.format(values[field]))
        for major in values["major"]:
            add("major", f"Major: {major}", major)
        for name in values["tag"]:
            add("tag", TAGS[name].label, name)
        if values["similar_to"] is not None:
            name = Institution.objects.filter(unitid=values["similar_to"]).values_list("name", flat=True).first()
            add("similar_to", f"Like {name or values['similar_to']}")
        if values["web"] is not None and self.web_interp is not None:
            phrases = self.web_interp.web_phrases
            add("web", "Web: " + "; ".join(phrases) if phrases else "Web search results")
        for name, _ in parse_prefer(values["prefer"]):
            add("prefer", f"Prefers: {FACTORS[name].label}", name, kind="prefer")
        if values["sort"]:
            add("sort", f"Sorted by {dict(SORT_CHOICES)[values['sort']].lower()}", kind="sort")
        return chips


def _similar_ids(unitid, schools):
    """PKs of up to SIMILAR_LIMIT schools in `schools` most like `unitid`, closest first (#16)."""
    try:
        results = similar_institutions(unitid, k=SIMILAR_LIMIT, filters=Q(pk__in=schools.values("pk")))
    except (Institution.DoesNotExist, NotComparable):
        return []
    return [result.institution.pk for result in results]


def _web_interpretation(request, values):
    """The viewer's own SearchInterpretation named by `web`, else None (another user's id is ignored)."""
    from ai.models import SearchInterpretation

    if values.get("web") is None or not request.user.is_authenticated:
        return None
    return SearchInterpretation.objects.filter(pk=values["web"], user=request.user).first()


def _web_rows(schools, interp):
    """{pk: {"rank", "reason", "source_url", "host"}} for the interpretation's web results, in their order."""
    results = interp.web_results if interp is not None else []
    pks = dict(schools.filter(unitid__in=[row["unitid"] for row in results]).values_list("unitid", "pk"))
    rows = {}
    for row in results:
        if row["unitid"] in pks and pks[row["unitid"]] not in rows:
            rows[pks[row["unitid"]]] = {"rank": len(rows), "reason": row["reason"], "source_url": row["source_url"],
                                        "host": urlsplit(row["source_url"]).hostname.removeprefix("www.")}
    return rows


def _candidates(schools, values):
    """Apply the hard requirements. Returns (queryset, similarity-ordered pks or None).

    `values["web_rows"]` ({pk: ...} from `_web_rows`, set by the view) limits the list to the colleges
    the web search found (#70).
    """
    if values.get("web_rows") is not None:
        schools = schools.filter(pk__in=list(values["web_rows"]))
    lookups = {key: lookup for key, lookup in LOOKUPS.items() if values[key] not in (None, "", [])}
    if values["city"]:  # a place list: any named city or any named state ("Boston or anywhere in Maine")
        place = Q()
        for city, state in values["city"]:
            place |= city_query(city, state)
        if lookups.pop("state", None):
            place |= Q(state__in=values["state"])
        schools = schools.filter(place)
    schools = schools.filter(**{lookup: values[key] for key, lookup in lookups.items()})
    if values["degree"]:
        schools = schools.filter(predominant_degree=DEGREES[values["degree"]])
    if values["tag"]:
        schools = schools.filter(tag_query(values["tag"]))
    if values["major"]:  # any of the named fields, as a federal bachelor's program
        codes = {code for keyword in values["major"] for code, _ in match_majors(keyword)}
        offering = Program.objects.filter(credential_level=3, cip_code__in=codes).values("institution")
        schools = schools.filter(pk__in=offering)
    similar = None
    if values["similar_to"] is not None:
        similar = _similar_ids(values["similar_to"], schools)
        schools = schools.filter(pk__in=similar)
    return schools, similar


MAX_NAME_SUGGESTIONS = 4


def _name_suggestions(form, schools):
    """When a name search finds nothing: close college names to try instead, as links (#109)."""
    from ai.names import match_school  # the matcher Ask AI and the AI search share

    typed = form.cleaned_data["q"]
    match = match_school(typed, schools)
    names = [school.name for school in ([match.school] if match.school else []) + match.others]
    suggestions = []
    for name in names[:MAX_NAME_SUGGESTIONS]:
        if name.lower() == typed.lower():
            continue
        query = form.data.copy()
        query.pop("page", None)
        query["q"] = name
        suggestions.append({"name": name, "query": query.urlencode()})
    return suggestions


def _relaxations(form, schools):
    """When nothing matches: the hard requirements whose removal alone would bring results back."""
    suggestions = []
    for chip in form.active_filters():
        if chip["kind"] != "must":
            continue
        relaxed = CollegeFilters(QueryDict(chip["query"]))
        relaxed.fields["state"].choices = form.fields["state"].choices
        if relaxed.is_valid():
            if relaxed.cleaned_data["web"] is not None:  # keep the web limit unless this chip removes it
                relaxed.cleaned_data["web_rows"] = form.cleaned_data.get("web_rows")
            count = _candidates(schools, relaxed.cleaned_data)[0].count()
            if count:
                suggestions.append({"label": chip["label"], "query": chip["query"], "count": count})
    return sorted(suggestions, key=lambda suggestion: -suggestion["count"])[:MAX_RELAX]


def filter_form(params, schools):
    """A bound CollegeFilters for {name: str | list[str]} params, with `schools`' states as choices."""
    data = QueryDict(mutable=True)
    for key, value in params.items():
        data.setlist(key, value if isinstance(value, list) else [value])
    form = CollegeFilters(data)
    form.fields["state"].choices = [(state, state) for state in
                                    schools.exclude(state="").values_list("state", flat=True).distinct()]
    return form


def count_matches(params, schools):
    """How many of `schools` pass the hard requirements in `params` (None if the params are invalid)."""
    form = filter_form(params, schools)
    if not form.is_valid():
        return None
    return _candidates(schools, form.cleaned_data)[0].count()


MAX_MUST_REASONS = 4


def majors_offered(schools, keywords):
    """{school pk: [the requested major keywords that school offers as a bachelor's program]}, request order."""
    pks = [school.pk for school in schools]
    offered = {pk: [] for pk in pks}
    if not keywords or not pks:
        return offered
    for keyword in keywords:
        codes = [code for code, _ in match_majors(keyword)]
        rows = (Program.objects.filter(credential_level=3, cip_code__in=codes, institution__in=pks)
                .values_list("institution", flat=True).distinct())
        for pk in rows:
            offered[pk].append(keyword)
    return offered


def must_reasons(school, values, majors=None):
    """Short "✓" lines saying how `school` meets each hard requirement in `values` (cleaned filters).

    Only called for schools that passed the filters, so every compared figure is reported.
    """
    reasons = []
    cities = [(spelling, state) for city, state in values["city"] for spelling in city_spellings(city)]
    if cities and ((school.city or "").lower(), school.state) in cities:
        reasons.append(f"In {school.city}, {school.state}")
    elif values["state"] or values["city"]:
        reasons.append(f"In {school.state}")
    if values["ownership"]:
        reasons.append(school.get_ownership_display())
    if values["max_cost"] is not None:
        reasons.append(f"Cost ${school.cost_attendance:,} ≤ ${values['max_cost']:,}")
    if values["tuition_max"] is not None:
        reasons.append(f"In-state tuition ${school.tuition_in_state:,} ≤ ${values['tuition_max']:,}")
    if values["size_min"] is not None or values["size_max"] is not None:
        reasons.append(f"{school.enrollment_undergrad:,} undergraduates")
    if values["min_admit"] is not None or values["max_admit"] is not None:
        reasons.append(f"Admission rate {float(school.admission_rate):.0%}")
    if values["min_earnings"] is not None:
        reasons.append(f"Earnings ${school.median_earnings_10yr:,} ≥ ${values['min_earnings']:,}")
    if values["min_completion"] is not None:
        reasons.append(f"Graduation rate {float(school.completion_rate_150):.0%} ≥ {float(values['min_completion']):.0%}")
    if values["degree"]:
        reasons.append(DEGREE_LABELS[values["degree"]])
    if values["sat_min"] is not None or values["sat_max"] is not None:
        reasons.append(f"SAT average {school.sat_average:,}")
    if values["max_tuition_oos"] is not None:
        reasons.append(f"Out-of-state tuition ${school.tuition_out_of_state:,} ≤ ${values['max_tuition_oos']:,}")
    if values["max_debt"] is not None:
        reasons.append(f"Median debt ${school.median_debt:,} ≤ ${values['max_debt']:,}")
    if values["min_retention"] is not None:
        reasons.append(f"Retention {float(school.retention_rate):.0%} ≥ {float(values['min_retention']):.0%}")
    offered = values["major"] if majors is None else majors.get(school.pk, [])
    if offered:  # only the requested majors this school actually offers (the filter needs any one of them)
        reasons.append("Offers " + " / ".join(offered))
    places = [name for name in values["tag"] if name in EXCLUSIVE[0]]
    for name in values["tag"]:
        if name in places and not TAGS[name].matches(school):
            continue  # several place tags are any-of: only the one(s) this school meets
        reasons.append(TAGS[name].label)
    return reasons[:MAX_MUST_REASONS]


def colleges(request):
    schools = Institution.objects.all()
    # Staging can start with only the demo seed. Once imported, show real schools.
    real = schools.exclude(data_release=Institution.SAMPLE)
    demo = not real.exists()
    if not demo:
        schools = real
    states = schools.exclude(state="").order_by("state").values_list("state", flat=True).distinct()
    form = CollegeFilters(request.GET, label_suffix="")
    form.fields["state"].choices = [(state, state) for state in states]
    page_number = request.GET.get("page")
    relax = []
    if not form.is_valid():
        page = Paginator(schools.none(), PAGE_SIZE).get_page(page_number)
        return render(request, "core/colleges.html", {"form": form, "page": page, "demo": demo, "relax": relax,
                                                  "sort_bar": SORT_BAR, "sort": request.GET.get("sort", "")})

    form.web_interp = _web_interpretation(request, form.cleaned_data)
    web = form.cleaned_data["web_rows"] = _web_rows(schools, form.web_interp) if form.web_interp else None
    values = form.cleaned_data
    who = compass.viewer(request)
    home_state = "" if who["international"] else who["home"]
    candidates, similar = _candidates(schools, values)
    prefer = parse_prefer(values["prefer"])
    sort = values["sort"] or ("match" if prefer else "")
    if sort == "match" and (prefer or similar):
        # Hybrid ranking (#38): hard filters above, soft preferences (and similarity) here.
        extra = None
        if similar:
            source = Institution.objects.filter(unitid=values["similar_to"]).values_list("name", flat=True).first()
            extra = {pk: (1 - i / max(len(similar) - 1, 1), f"#{i + 1} most similar to {source}")
                     for i, pk in enumerate(similar)}
        if web:  # web order counts like similarity: earlier = closer to the wish
            extra = {**{pk: (1 - row["rank"] / max(len(web) - 1, 1), "Named by a web source")
                        for pk, row in web.items()}, **(extra or {})}
        ranked = rank(candidates, prefer, extra=extra)
        page = Paginator(ranked, PAGE_SIZE).get_page(page_number)
        reasons = {result.pk: result.reasons for result in page.object_list}
        found = {school.pk: school for school in
                 with_saved_item(Institution.objects.filter(pk__in=list(reasons)), request.user)}
        majors = majors_offered(found.values(), values["major"])
        for school in found.values():
            school.match_reasons = must_reasons(school, values, majors) + reasons[school.pk]
        page.object_list = [found[result.pk] for result in page.object_list]
    else:
        order = list(DEFAULT_ORDER)
        if home_state and not sort:
            # No order chosen: schools in the visitor's own state come first, biggest first.
            candidates = candidates.annotate(near=Case(When(state=home_state, then=Value(0)), default=Value(1),
                                                       output_field=IntegerField()))
            order = ["near", *order]
        if similar:
            rank_order = Case(*[When(pk=pk, then=Value(i)) for i, pk in enumerate(similar)],
                              output_field=IntegerField())
            candidates = candidates.annotate(similar_rank=rank_order)
            order = ["similar_rank", *order]
        if web:  # the web results' own order, unless the student picks a sort
            web_order = Case(*[When(pk=pk, then=Value(row["rank"])) for pk, row in web.items()],
                             output_field=IntegerField())
            candidates = candidates.annotate(web_rank=web_order)
            order = ["web_rank", *order]
        if sort in SORT_ORDER:
            order = [SORT_ORDER[sort], *order]
        page = Paginator(with_saved_item(candidates, request.user).order_by(*order), PAGE_SIZE).get_page(page_number)
        page.object_list = list(page.object_list)
        majors = majors_offered(page.object_list, values["major"])
        for school in page.object_list:
            school.match_reasons = must_reasons(school, values, majors)
    names = []
    blank = request.GET.get("list") == "none"  # an AI search that set nothing to filter by (#109)
    if blank:
        page = Paginator(schools.none(), PAGE_SIZE).get_page(1)
    elif not page.paginator.count:
        relax = _relaxations(form, schools)
        if values["q"]:
            names = _name_suggestions(form, schools)
            # One close college: search for it, like a search engine's "Showing results for" (#109).
            # ?exact=1 ("Search instead for ...") keeps what was typed.
            if len(names) == 1 and not request.GET.get("exact"):
                query = QueryDict(names[0]["query"], mutable=True)
                query["corrected_from"] = values["q"]
                return redirect(f"{reverse('colleges')}?{query.urlencode()}")
    corrected = None
    typed = request.GET.get("corrected_from", "").strip()[:255]
    if typed and values["q"] and typed.lower() != values["q"].lower():
        query = request.GET.copy()
        for key in ("corrected_from", "page"):
            query.pop(key, None)
        query["q"], query["exact"] = typed, "1"
        corrected = {"name": values["q"], "typed": typed, "query": query.urlencode()}
    return render(request, "core/colleges.html", {"form": form, "page": page, "demo": demo, "relax": relax,
                                                  "name_suggestions": names, "corrected": corrected,
                                                  "blank": blank,
                                                  "sort_bar": [("", "Near you first") if home_state else SORT_BAR[0], *SORT_BAR[1:]],
                                                  "sort": request.GET.get("sort", "")})


def college_detail(request, unitid):
    school = get_object_or_404(with_saved_item(Institution.objects.all(), request.user), unitid=unitid)
    return render(request, "core/college_detail.html", {"school": school})


def similar_colleges(request, unitid):
    """Up to ten schools like this one, each with two or three plain reasons (#16).  Owner: B."""
    school = get_object_or_404(with_saved_item(Institution.objects.all(), request.user), unitid=unitid)
    try:
        results = similar_institutions(unitid)
    except NotComparable:
        results = None
    if results and request.user.is_authenticated:
        matches = Institution.objects.filter(pk__in=[result.institution.pk for result in results])
        saved = dict(with_saved_item(matches, request.user).values_list("pk", "saved_item_id"))
        for result in results:
            result.institution.saved_item_id = saved.get(result.institution.pk)
    return render(request, "core/similar.html", {"school": school, "results": results})
