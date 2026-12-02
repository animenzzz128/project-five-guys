import logging
import re
from urllib.parse import urlencode

from django.db import connection
from django.db.models import Count
from django.http import JsonResponse, QueryDict
from django.shortcuts import redirect, render
from django.urls import reverse

from . import compass
from .models import Institution, Program

logger = logging.getLogger(__name__)


# Schools shown on the landing page when the federal data is loaded: Yale,
# Michigan, UC Berkeley and Arizona State. Without them (demo seed) the first
# four schools by name stand in.
HOME_PICKS = (130794, 170976, 110635, 104151)


def home(request):
    # Landing page. The template extends templates/base.html; its layout is B's.
    real = Institution.objects.exclude(data_release=Institution.SAMPLE)
    demo = not real.exists()
    schools = Institution.objects.all() if demo else real
    picks = list(schools.filter(unitid__in=HOME_PICKS).order_by("name")) or list(schools.order_by("name")[:4])
    counts = dict(schools.exclude(state="").values_list("state").annotate(n=Count("pk")))
    tiles = compass.state_tiles(counts)
    who = compass.viewer(request)
    return render(request, "core/home.html", {
        "states": sorted((tile for tile in tiles if tile["count"]), key=lambda tile: tile["name"]),
        "school_count": schools.count(), "picks": picks, "demo": demo,
        "tiles": tiles, "regions": compass.REGION_NAMES.items(),
        "home_states": sorted(compass.STATE_NAMES.items(), key=lambda item: item[1]),
        "viewer": who, "INTERNATIONAL": compass.INTERNATIONAL,
        "compare": compass.comparison(picks, who) if len(picks) >= 2 else None,
    })


ADMIT_BANDS = {  # the hero sentence's last blank -> the search filter it sets
    "most": ("min_admit", "0.67"),
    "half": ("min_admit", "0.5"),
    "third": ("max_admit", "0.33"),
    "tenth": ("max_admit", "0.1"),
}


def find(request):
    """The home page sentence: remember where the visitor is from, then open the matching search."""
    home = request.GET.get("home", "")
    if home == compass.INTERNATIONAL or home in compass.STATE_NAMES:
        request.session[compass.SESSION_HOME] = home
    elif "home" in request.GET:
        request.session.pop(compass.SESSION_HOME, None)
    query = QueryDict(mutable=True)
    if request.GET.get("state") in compass.STATE_NAMES:
        query["state"] = request.GET["state"]
    if re.fullmatch(r"[0-9]{1,7}", request.GET.get("max_cost", "")):
        query["max_cost"] = request.GET["max_cost"]
    if request.GET.get("admit") in ADMIT_BANDS:
        name, value = ADMIT_BANDS[request.GET["admit"]]
        query[name] = value
    url = reverse("colleges")
    return redirect(f"{url}?{query.urlencode()}" if query else url)


def about(request):
    """Where the data comes from, how the AI search works, what we do not collect, and a short FAQ."""
    schools = Institution.objects.exclude(data_release=Institution.SAMPLE)
    context = {
        "schools": schools.count(),
        "fields": Program.objects.filter(credential_level=3).count(),
        "release": schools.values_list("data_release", flat=True).first() or "",
    }
    return render(request, "core/about.html", context)


def healthz(request):
    """Liveness + database check, used by Render's health check."""
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
    except Exception:
        logger.exception("Health check failed: database unreachable")
        return JsonResponse({"status": "error", "database": "unreachable"}, status=503)
    return JsonResponse({"status": "ok", "database": connection.vendor})


def programs(request):
    """The old standalone programs list. Majors now live on each college page
    and in the college search, so this keeps old links working by sending
    them to the search (with the query as a major, when there is one)."""
    query = request.GET.get("q", "").replace("\x00", "").strip()[:60]
    url = reverse("colleges")
    return redirect(f"{url}?{urlencode({'major': query})}" if query else url)
