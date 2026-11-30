from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import redirect_to_login
from django.db import transaction
from django.db.models import OuterRef, Subquery
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from . import compass
from .models import Institution, Shortlist, ShortlistItem


def with_saved_item(schools, user):
    if not user.is_authenticated:
        return schools
    items = ShortlistItem.objects.filter(shortlist__user=user, institution=OuterRef("pk")).order_by("pk")
    return schools.annotate(saved_item_id=Subquery(items.values("pk")[:1]))


def return_page(request):
    target = request.POST.get("next", "")
    if target.startswith("/") and url_has_allowed_host_and_scheme(target, allowed_hosts={request.get_host()},
                                                                  require_https=request.is_secure()):
        return target
    return reverse("shortlist")


SORTS = {  # ?sort= on /shortlist/ -> label. "" is the user's own ranking.
    "": "My ranking",
    "chance": "Best chance first",
    "cost": "Lowest cost first",
    "name": "Name",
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
        elif sort == "name":
            rows.sort(key=lambda item: item.institution.name)

    return render(request, "core/shortlist.html", {
        "items": items, "groups": groups, "sort": sort, "sorts": SORTS.items(),
        "has_scores": bool(who["sat"]),
    })


@require_POST
@login_required
def reorder(request):
    """Save a new ranking for one shortlist: order=<item id>,<item id>,…

    Ids that are not the user's, or belong to another of their lists, are
    ignored, so a tampered request can only ever reorder the user's own list.
    """
    wanted = [int(value) for value in request.POST.get("order", "").split(",") if value.strip().isdigit()][:500]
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
    item.delete()
    return redirect(destination)
