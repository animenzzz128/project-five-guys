from urllib.parse import urlencode, urlsplit

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth import views as auth_views
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.decorators import method_decorator
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import never_cache

from core import compass
from core.models import ShortlistItem

from .forms import EmailAuthenticationForm, SignupForm
from .models import AcademicProfile, ApplicantType, Profile

AUTH_PAGE_NAMES = ("login", "logout", "signup")


def _is_auth_page(url):
    return urlsplit(url).path in {reverse(name) for name in AUTH_PAGE_NAMES}


def _safe_next(request):
    """The ?next= target if it is on this site and not an account page, else the default landing page.

    Account pages are excluded so a signed-in visitor can never be bounced
    between /login/ and /signup/ in a loop.
    """
    target = request.POST.get("next") or request.GET.get("next") or ""
    allowed = url_has_allowed_host_and_scheme(
        target, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    )
    if allowed and not _is_auth_page(target):
        return target
    return settings.LOGIN_REDIRECT_URL


@never_cache  # no-store: Back after logging out fetches a fresh CSRF token (#85)
def signup(request):
    if request.user.is_authenticated:
        return redirect(_safe_next(request))

    form = SignupForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        login(request, user)
        messages.success(request, "Welcome to Admit Compass. Your account is ready.")
        return redirect(_safe_next(request))

    next_url = request.POST.get("next") or request.GET.get("next") or ""
    return render(request, "registration/signup.html", {"form": form, "next": next_url})


@method_decorator(never_cache, name="dispatch")  # same as sign-up (#85)
class LoginView(auth_views.LoginView):
    authentication_form = EmailAuthenticationForm
    redirect_authenticated_user = True

    def get_redirect_url(self):
        # Same rules as sign-up: on-site only, never back to an account page.
        # (Django's own check would raise a 500 on /login/?next=/login/.)
        url = super().get_redirect_url()
        return "" if url and _is_auth_page(url) else url

    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(self.request, "You're logged in.")
        return response


class LogoutView(auth_views.LogoutView):
    """POST only (Django 5): a GET returns 405, so a link or image can't log people out."""

    def post(self, request, *args, **kwargs):
        response = super().post(request, *args, **kwargs)
        messages.info(request, "You're logged out.")
        return response


# ---------- Expired form (#85): settings.CSRF_FAILURE_VIEW ----------

EXPIRED_AGAIN = {"login": "Please log in again.", "signup": "Please sign up again."}


def csrf_failure(request, reason=""):
    """A form posted with an old CSRF token, usually after logging in or out in another tab.

    On /login/ and /signup/: back to the same page (fresh token), keeping ?next=, with a one-line note.
    Anywhere else: a 403 page in our layout instead of Django's bare English one. Nothing is ever saved.
    """
    page = next((name for name in EXPIRED_AGAIN if request.path == reverse(name)), None)
    if page is None:
        return render(request, "403_csrf.html", status=403)
    if not request.user.is_authenticated:  # signed in elsewhere meanwhile: the page itself sends them on
        messages.info(request, f"This page had expired, so nothing was sent. {EXPIRED_AGAIN[page]}")
    target = reverse(page)
    next_url = request.POST.get("next") or request.GET.get("next") or ""
    if _safe_next(request) == next_url:
        target += "?" + urlencode({"next": next_url})
    return redirect(target)


# ---------- Dashboard: where signed-in users land ----------

# One line under the greeting, by the "I am a…" choice made at sign-up.
DASHBOARD_LEDES = {
    ApplicantType.HIGH_SCHOOL: "Let's find colleges that fit who you are and what you can afford.",
    ApplicantType.COLLEGE: "Transferring or heading to grad school? Let's find programs that fit.",
    ApplicantType.PROFESSIONAL: "Grad school, an MBA, or something new: let's find programs that fit your plans.",
    ApplicantType.SUPPORTER: "Helping someone apply? Build and check the shortlist together.",
}
DEFAULT_LEDE = "Here's where your college search stands, and what to do next."


def _next_step(school_count, who, tiers, first_school):
    """The one thing worth doing next. Every button leads to a page that exists."""
    colleges, shortlist, scores = reverse("colleges"), reverse("shortlist"), reverse("profile_edit") + "#section-tests"
    if not school_count:
        actions = [("Search colleges", colleges)]
        if not who["sat"]:
            actions.append(("Add my scores first", scores))
        return {"title": "Find your first college.",
                "text": "Search by place, cost and how hard it is to get in, then bookmark the ones worth a closer look.",
                "actions": actions}
    plural = "s" if school_count != 1 else ""
    if not who["sat"]:
        return {"title": "Add your SAT or ACT.",
                "text": f"Then each of your {school_count} saved school{plural} shows as a reach, a target or likely for you.",
                "actions": [("Add my scores", scores), ("Open my shortlist", shortlist)]}
    counted = ", ".join(f"{tiers[tier]} {label}" for tier, label in (("reach", "reach"), ("target", "target"), ("likely", "likely")) if tiers.get(tier))
    actions = [("Open my shortlist", shortlist)]
    if school_count >= 2:
        actions.append(("Compare my top schools", reverse("shortlist_compare")))
    elif first_school:
        actions.append((f"Find more like {first_school.name}", reverse("similar_colleges", args=[first_school.unitid])))
    balance = ""
    if tiers.get("reach") and not tiers.get("likely"):
        balance = " A balanced list has at least one school you're likely to get into."
    tier_parts = [{"count": tiers[tier], "tier": tier} for tier in ("reach", "target", "likely") if tiers.get(tier)]
    return {"title": f"Your list so far: {counted}." if counted else f"You've saved {school_count} school{plural}.",
            "tiers": tier_parts, "text": "From your test score and each school's admit rate." + balance, "actions": actions}


@login_required
def dashboard(request):
    user = request.user
    profile = Profile.for_user(user)
    items = ShortlistItem.objects.filter(shortlist__user=user)
    school_count = items.values("institution").distinct().count()
    email = user.email or user.get_username()
    academic = AcademicProfile.for_user(user)
    who = compass.viewer(request)

    # The top of their own ranking, as on /shortlist/.
    ranked = list(items.select_related("institution", "shortlist").order_by("shortlist__name", "shortlist_id", "position", "added_at", "pk"))
    tiers = {}
    recent = ranked[:4]
    for item in ranked:
        item.chance = compass.chances(item.institution, who)
        tier = item.chance.get("tier")
        if tier:
            tiers[tier] = tiers.get(tier, 0) + 1

    return render(
        request,
        "accounts/dashboard.html",
        {
            "display_name": (academic.preferred_name if academic and academic.preferred_name else email.split("@")[0]),
            "profile": profile,
            "profile_percent": round(academic.completeness * 100) if academic else 0,
            "lede": DASHBOARD_LEDES.get(profile.applicant_type, DEFAULT_LEDE) if profile else DEFAULT_LEDE,
            "next": _next_step(school_count, who, tiers, recent[0].institution if recent else None),
            "school_count": school_count,
            "shortlist_count": user.shortlists.count(),
            "recent_items": recent,
        },
    )
