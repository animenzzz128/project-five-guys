from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.views import redirect_to_login
from django.shortcuts import redirect
from django.urls import reverse
from django.views.decorators.http import require_POST

from core.colleges import count_matches
from core.models import Institution

from .client import AIBadOutput, AILimitReached, AIUnavailable
from .models import SearchInterpretation
from .names import ALIASES
from .search import MAX_NAME, MAX_TEXT, available_states, normalize, parse_sentence, readings, relax, shown_schools
from .usage import daily_limit

SESSION_TEXT = "ai_search_text"  # keeps the box filled after any outcome
UNAVAILABLE = "AI search is unavailable right now, showing a plain name search."
UNAVAILABLE_SENTENCE = ("AI search is unavailable right now. Your sentence is still in the box; "
                        "meanwhile the filters below work without it.")


NO_LIST = {"list": "none"}  # the sentence set nothing to filter by: show no colleges, not all of them (#109)


def _colleges(params=None):
    query = urlencode(params, doseq=True) if params else ""
    return redirect(f"{reverse('colleges')}?{query}" if query else reverse("colleges"))


@require_POST
def ask(request):
    """Turn one sentence into `/colleges/` filters (#38).  Owner: C."""
    if not request.user.is_authenticated:
        return redirect_to_login(reverse("colleges"))
    text = (request.POST.get("example") or request.POST.get("text") or "").replace("\x00", "").strip()
    request.session[SESSION_TEXT] = text[:MAX_TEXT]
    if not text:
        messages.error(request, "Describe your ideal college first.")
        return _colleges()
    if len(text) > MAX_TEXT:
        messages.error(request, f"Keep it to {MAX_TEXT} characters or fewer.")
        return _colleges()

    try:
        raw = parse_sentence(text, request.user)
    except AILimitReached:
        if daily_limit("search_parse") == 0:
            messages.info(request, "AI search is turned off right now; the filters below still work.")
        else:
            messages.warning(request, "You've used today's AI searches. They reset at midnight UTC; the filters below still work.")
        return _colleges()
    except (AIUnavailable, AIBadOutput):
        # Fall back to a name search only when the words really are part of a
        # college's name ("Michigan"). A whole sentence is not a name, and
        # searching for it would just come back empty.
        name = ALIASES.get(" ".join(text.split()).lower(), text)[:MAX_NAME]
        if Institution.objects.filter(name__icontains=name).exists():
            messages.info(request, UNAVAILABLE)
            return _colleges({"q": name})
        messages.info(request, UNAVAILABLE_SENTENCE)
        return _colleges(NO_LIST)

    if raw.get("intent") == "out_of_scope":
        messages.info(request, "That doesn't look like a college search. Describe the kind of college you want.")
        return _colleges(NO_LIST)

    if raw.get("intent") == "similar":
        # "Colleges like X" is too vague for a filter list (#109): the page offers Ask AI instead of results.
        interpretation = SearchInterpretation.objects.create(user=request.user, text=text, raw_json=raw)
        return _colleges({**NO_LIST, "interp": interpretation.pk})

    params, notes = normalize(raw, available_states())
    if params:
        schools = shown_schools()
        count = lambda candidate: count_matches(candidate, schools)  # noqa: E731
        params, relaxed = relax(params, count)
        notes = relaxed + notes
        # A place that is also a college name, or a city name several states share: offer the other readings.
        notes += [{"phrase": option["label"], "reason": "", "reading": True, "params": option["params"],
                   "count": option["count"]} for option in readings(text, params, count)]
    interpretation = SearchInterpretation.objects.create(
        user=request.user, text=text, raw_json=raw, params=params, notes=notes,
        **_web_fallback(raw, params, request.user),
    )
    query = {**params, "interp": interpretation.pk}
    # Found colleges limit the list. With nothing else to filter by, an empty web result limits it too,
    # so "colleges with great food" never falls back to every college (#70).
    if interpretation.web_status == "found" or (interpretation.web_status and not params):
        query["web"] = interpretation.pk
    if not params and "web" not in query:
        query.update(NO_LIST)
    return _colleges(query)


def _web_fallback(raw, params, user):
    """Look up the wishes no filter could express on the web (#69): {web_status, web_results} to store."""
    from . import web_search

    phrases = web_search.phrases_from(raw)
    if not phrases or raw.get("intent") not in ("search", "similar", None):
        return {"web_status": "", "web_results": []}
    try:
        results = web_search.lookup(phrases, params, user)
    except AILimitReached:
        return {"web_status": "limit", "web_results": []}
    except (AIUnavailable, AIBadOutput):
        return {"web_status": "unavailable", "web_results": []}
    return {"web_status": "found" if results else "none", "web_results": results}
