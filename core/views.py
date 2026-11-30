import logging

from django.core.paginator import Paginator
from django.db import connection
from django.db.models import Count, Q
from django.http import JsonResponse
from django.shortcuts import render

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
    return render(request, "core/home.html", {
        "states": sorted((tile for tile in tiles if tile["count"]), key=lambda tile: tile["name"]),
        "school_count": schools.count(), "picks": picks, "demo": demo,
        "tiles": tiles, "regions": compass.REGION_NAMES.items(),
    })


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
    """Browse school-specific degree records and federal fields of study."""
    query = request.GET.get("q", "").replace("\x00", "").strip()
    results = Program.objects.select_related("institution")
    if query:
        results = results.filter(Q(institution__name__icontains=query) | Q(name__icontains=query))
    results = results.order_by("institution__name", "name", "degree", "pk")
    page = Paginator(results, 40).get_page(request.GET.get("page"))
    return render(request, "core/programs.html", {"page": page, "query": query})
