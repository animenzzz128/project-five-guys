import re

from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import redirect_to_login
from django.db import transaction
from django.db.models import F, OuterRef, Subquery
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from . import compass
from .models import Institution, Shortlist, ShortlistItem


_ID = re.compile(r"[0-9]{1,9}")  # ascii digits only, and small enough for an integer column


def _ints(values):
    """The values that are plain ids, as ints. "²" or a 20-digit number is skipped, not a crash."""
    return [int(value) for value in values if _ID.fullmatch(value.strip())]


def with_saved_item(schools, user):
    if not user.is_authenticated:
        return schools
    items = ShortlistItem.objects.filter(shortlist__user=user, institution=OuterRef("pk")).order_by("pk")
    return schools.annotate(saved_item_id=Subquery(items.values("pk")[:1]))


def _from_script(request):
    return request.headers.get("X-Requested-With") == "fetch"


def return_page(request):
    target = request.POST.get("next", "")
    if target.startswith("/") and url_has_allowed_host_and_scheme(target, allowed_hosts={request.get_host()},
                                                                  require_https=request.is_secure()):
        return target
    return reverse("shortlist")


SORTS = {  # ?sort= on /shortlist/ -> label, in the order students reach for them. "" is their own ranking.
    "": "My ranking",
    "chance": "Best chance",
    "cost": "Lowest cost",
    "earnings": "Highest pay after",
    "graduation": "Most graduate",
    "recent": "Newest",
}
SESSION_SORT = "shortlist_sort"


def _ranked(shortlist_id, user):
    """One shortlist's items in the user's order. Positions start out all 0, so ties fall back to when added."""
    return list(ShortlistItem.objects.filter(shortlist_id=shortlist_id, shortlist__user=user)
                .order_by("position", "added_at", "pk"))


def _save_order(items):
    for index, item in enumerate(items, start=1):
        if item.position != index:
            item.position = index
            item.save(update_fields=["position"])


@login_required
def shortlist(request):
    """The user's saved schools, ranked by them (drag, or the up/down buttons) or sorted another way."""
    sort = request.GET.get("sort")
    if sort is None:
        sort = request.session.get(SESSION_SORT, "")
    if sort not in SORTS:
        sort = ""
    request.session[SESSION_SORT] = sort

    who = compass.viewer(request)
    items = list(ShortlistItem.objects.filter(shortlist__user=request.user)
                 .select_related("institution", "shortlist")
                 .order_by("shortlist__name", "shortlist_id", "position", "added_at", "pk"))
    for item in items:
        item.chance = compass.chances(item.institution, who)
        item.cost = compass.cost(item.institution, who)

    groups = []
    for item in items:
        if not groups or groups[-1]["shortlist"].pk != item.shortlist_id:
            groups.append({"shortlist": item.shortlist, "items": []})
        groups[-1]["items"].append(item)
    for group in groups:
        rows = group["items"]
        if sort == "chance":  # most likely first; schools that don't report an admit rate go last
            rows.sort(key=lambda item: (item.chance["level"] == 0, -item.chance["level"], item.institution.name))
        elif sort == "cost":
            def price(item):
                school = item.institution
                amount = item.cost.get("tuition")
                if amount is None:
                    amount = school.cost_attendance if school.cost_attendance is not None else school.tuition_in_state
                return (amount is None, amount or 0, school.name)
            rows.sort(key=price)
        elif sort == "earnings":  # schools that don't report the figure go last, never counted as 0
            rows.sort(key=lambda item: (item.institution.median_earnings_10yr is None,
                                        -(item.institution.median_earnings_10yr or 0), item.institution.name))
        elif sort == "graduation":
            rows.sort(key=lambda item: (item.institution.completion_rate_150 is None,
                                        -(item.institution.completion_rate_150 or 0), item.institution.name))
        elif sort == "recent":
            rows.sort(key=lambda item: (item.added_at, item.pk), reverse=True)

    return render(request, "core/shortlist.html", {
        "items": items, "groups": groups, "sort": sort, "sorts": SORTS.items(),
        "has_scores": bool(who["sat"]),
    })


def _find_colleges(text, exclude=(), limit=8):
    """Colleges whose name contains `text`, biggest first (the ones people mean), for adding to a comparison."""
    text = text.replace("\x00", "").strip()[:60]
    if len(text) < 2:
        return []
    schools = Institution.objects.all()
    real = schools.exclude(data_release=Institution.SAMPLE)
    if real.exists():
        schools = real
    return list(schools.filter(name__icontains=text).exclude(unitid__in=list(exclude))
                .order_by(F("enrollment_undergrad").desc(nulls_last=True), "name")[:limit])


@login_required
def compare(request):
    """Two to four schools side by side (#9).

    ?ids=<unitid>&ids=<unitid>  which schools: any college, shortlisted or not
    ?find=<words>               look up a college by name to add (works without JavaScript)
    ?by=<figure>                order the columns by one figure, smallest first
    Without ids, the top of the user's shortlist ranking is compared.
    """
    who = compass.viewer(request)
    saved = []
    for item in (ShortlistItem.objects.filter(shortlist__user=request.user).select_related("institution")
                 .order_by("shortlist__name", "shortlist_id", "position", "added_at", "pk")):
        if item.institution not in saved:
            saved.append(item.institution)

    asked = _ints(request.GET.getlist("ids"))
    found = {school.unitid: school for school in Institution.objects.filter(unitid__in=asked)}
    wanted = []
    for unitid in asked:
        if unitid in found and found[unitid] not in wanted:
            wanted.append(found[unitid])
    chosen = wanted[:compass.MAX_COMPARE] if len(wanted) >= 2 else (wanted + [s for s in saved if s not in wanted])[:3]

    by = request.GET.get("by", "")
    if by in compass.FIGURE_KEYS:
        chosen = compass.order_by_figure(chosen, by)
    else:
        by = ""

    saved_ids = {school.unitid for school in saved}
    for school in chosen:
        school.on_shortlist = school.unitid in saved_ids
    ids_query = "&".join(f"ids={school.unitid}" for school in chosen)
    room = len(chosen) < compass.MAX_COMPARE
    find = request.GET.get("find", "").strip()[:60]
    context = {
        "saved": saved, "chosen": chosen, "by": by, "max_compare": compass.MAX_COMPARE, "room": room,
        "ids_query": ids_query, "find": find, "has_scores": bool(who["sat"]),
        "too_few_picked": bool(asked) and len(wanted) < 2,
        "from_shortlist": [school for school in saved if school not in chosen][:8] if room else [],
        "matches": _find_colleges(find, exclude=[s.unitid for s in chosen]) if find and room else [],
    }
    for school in chosen:  # the link that takes this one school out of the comparison
        school.drop_query = "&".join(f"ids={other.unitid}" for other in chosen if other is not school)
    if len(chosen) >= 2:
        context.update(compass.comparison(chosen, who))
    return render(request, "core/compare.html", context)


@login_required
def compare_lookup(request):
    """Colleges matching ?q=, as JSON, for the compare page's search box."""
    exclude = _ints(request.GET.getlist("not"))
    return JsonResponse({"results": [
        {"unitid": school.unitid, "name": school.name,
         "place": ", ".join(part for part in (school.city, school.state) if part)}
        for school in _find_colleges(request.GET.get("q", ""), exclude=exclude)
    ]})


@require_POST
@login_required
def reorder(request):
    """Save a new ranking for one shortlist: order=<item id>,<item id>,…

    Ids that are not the user's, or belong to another of their lists, are
    ignored, so a tampered request can only ever reorder the user's own list.
    """
    wanted = _ints(request.POST.get("order", "").split(","))[:500]
    first = ShortlistItem.objects.filter(pk__in=wanted[:1], shortlist__user=request.user).first()
    if first is not None:
        current = _ranked(first.shortlist_id, request.user)
        by_id = {item.pk: item for item in current}
        chosen = [by_id[pk] for pk in dict.fromkeys(wanted) if pk in by_id]
        rest = [item for item in current if item not in chosen]
        with transaction.atomic():
            _save_order(chosen + rest)
    if request.headers.get("X-Requested-With") == "fetch":
        return HttpResponse(status=204)
    return redirect("shortlist")


@require_POST
@login_required
def move(request, pk):
    """Move one school up or down its list. This is the no-JavaScript and keyboard way to rank."""
    item = get_object_or_404(ShortlistItem, pk=pk, shortlist__user=request.user)
    current = _ranked(item.shortlist_id, request.user)
    index = next(i for i, other in enumerate(current) if other.pk == item.pk)
    target = index - 1 if request.POST.get("direction") == "up" else index + 1
    if 0 <= target < len(current):
        current[index], current[target] = current[target], current[index]
    with transaction.atomic():
        _save_order(current)
    request.session[SESSION_SORT] = ""
    return redirect(f"{reverse('shortlist')}#item-{item.pk}")


@require_POST
def add(request, unitid):
    destination = return_page(request)
    if not request.user.is_authenticated:
        return redirect_to_login(destination)
    school = get_object_or_404(Institution, unitid=unitid)
    with transaction.atomic():
        if not ShortlistItem.objects.filter(shortlist__user=request.user, institution=school).exists():
            personal, _ = Shortlist.objects.get_or_create(user=request.user, name="My shortlist")
            ShortlistItem.objects.get_or_create(shortlist=personal, institution=school)
    if _from_script(request):  # the bookmark flips in place, so the page keeps its scroll position
        item = ShortlistItem.objects.filter(shortlist__user=request.user, institution=school).order_by("pk").first()
        return JsonResponse({"saved": True, "action": reverse("shortlist_remove", args=[item.pk])})
    return redirect(destination)


@require_POST
def remove(request, pk):
    destination = return_page(request)
    if not request.user.is_authenticated:
        return redirect_to_login(destination)
    item = get_object_or_404(ShortlistItem.objects.select_related("institution", "shortlist"),
                             pk=pk, shortlist__user=request.user)
    if request.POST.get("confirm") != "yes":
        return render(request, "core/confirm_remove.html", {"item": item, "next": destination})
    unitid = item.institution.unitid
    item.delete()
    if _from_script(request):
        return JsonResponse({"saved": False, "action": reverse("shortlist_add", args=[unitid])})
    return redirect(destination)
