import logging
from decimal import Decimal

from django import forms
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_safe

from accounts.models import AcademicProfile, Profile

from .admissions import METHOD_URL, assess, experimental_probability
from .models import Institution
from . import activity_admissions
from .student_admissions import GUIDE_URL, AdmissionDataUnavailable, load_model, student_estimate

logger = logging.getLogger(__name__)


class HistoricalExperimentForm(forms.Form):
    gpa = forms.DecimalField(label="Historical as-reported GPA", min_value=Decimal("3.10"), max_value=Decimal("4.56"),
                             max_digits=3, decimal_places=2,
                             help_text="Source range 3.10–4.56; weighted/unweighted scales were not identified.")
    sat2400 = forms.IntegerField(label="Legacy SAT (2400 scale)", min_value=1720, max_value=2320,
                                help_text="Source range 1720–2320. Do not enter or convert a modern SAT1600 score.")
    acknowledge = forms.BooleanField(
        label="I am exploring a historical sample, not estimating a current applicant's admission probability.")


@never_cache
@require_safe
def admission_outlook(request, unitid):
    school = get_object_or_404(Institution, unitid=unitid)
    academic = AcademicProfile.for_user(request.user)
    account = Profile.for_user(request.user)
    evidence = assess(school, academic)
    experiment = student_estimate(school, academic, account.applicant_type if account else None)
    return render(request, "core/admission_outlook.html",
                  {"school": school, "evidence": evidence, "experiment": experiment})


@never_cache
@login_required
@require_safe
def admission_experiments(request):
    academic, account = AcademicProfile.for_user(request.user), Profile.for_user(request.user)
    rows, unavailable = [], False
    try:
        model = load_model()
        schools = {str(s.unitid): s for s in Institution.objects.filter(unitid__in=model["schools"])}
        for unitid, entry in model["schools"].items():
            school = schools.get(unitid)
            experiment = student_estimate(school, academic, account.applicant_type if account else None,
                                          model=model) if school else None
            rows.append({"name": entry["name"], "school": school, "experiment": experiment, "n": entry["n"]})
    except AdmissionDataUnavailable:
        logger.error("Student admissions artifact unavailable or invalid")
        unavailable = True
    return render(request, "core/admission_experiments.html",
                  {"rows": rows, "unavailable": unavailable, "guide_url": GUIDE_URL})


@never_cache
@login_required
@require_safe
def activity_outlook(request, unitid):
    school = get_object_or_404(Institution, unitid=unitid)
    academic, account = AcademicProfile.for_user(request.user), Profile.for_user(request.user)
    experiment = activity_admissions.estimate(school, academic, account.applicant_type if account else None)
    return render(request, "core/activity_outlook.html", {"school": school, "experiment": experiment})


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def admission_lab(request):
    if not request.user.is_active or not request.user.is_staff:
        return render(request, "core/admission_lab_denied.html", status=403)
    form = HistoricalExperimentForm(request.POST if request.method == "POST" else None)
    result = None
    if request.method == "POST" and form.is_valid():
        try:
            result = experimental_probability(form.cleaned_data["gpa"], form.cleaned_data["sat2400"])
        except (OSError, ValueError, KeyError, TypeError):
            # Do not log submitted scores or silently substitute made-up parameters.
            logger.error("Historical admissions artifact unavailable or invalid")
            form.add_error(None, "The historical model is unavailable. No estimate was calculated.")
    return render(request, "core/admission_lab.html", {"form": form, "result": result, "method_url": METHOD_URL})
