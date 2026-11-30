"""Academic profile pages (#55). Owner: E, in B's accounts app.

/profile/       read my profile, by section, with a completeness meter
/profile/edit/  edit it: one form plus activity and honor rows

Both pages only ever touch request.user's own profile; no URL carries an id.
"""

from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.shortcuts import redirect, render
from django.urls import reverse

from .models import AcademicProfile
from .profile_choices import MAX_ACTIVITIES, MAX_HONORS
from .profile_forms import AcademicProfileForm, ActivityFormSet, HonorFormSet


def majors_search_url(majors):
    """/colleges/ filtered to any of these majors, or "" when there are none."""
    if not majors:
        return ""
    return f"{reverse('colleges')}?{urlencode([('major', major) for major in majors])}"


@login_required
def profile(request):
    academic = AcademicProfile.for_user(request.user)
    context = {"academic": academic}
    if academic:
        majors = academic.intended_majors or []
        context.update(
            sections=academic.sections(),
            completeness=academic.completeness,
            activities=list(academic.activities.all()),
            honors=list(academic.honors.all()),
            majors=[(major, majors_search_url([major])) for major in majors],
            all_majors_url=majors_search_url(majors),
        )
    return render(request, "accounts/profile.html", context)


@login_required
def profile_edit(request):
    academic = AcademicProfile.for_user(request.user) or AcademicProfile(user=request.user)
    data = request.POST if request.method == "POST" else None
    form = AcademicProfileForm(data, instance=academic)
    activities = ActivityFormSet(data, instance=academic, prefix="activities")
    honors = HonorFormSet(data, instance=academic, prefix="honors")

    # A list, not a generator, so every part is validated and shows its errors.
    if data is not None and all([form.is_valid(), activities.is_valid(), honors.is_valid()]):
        with transaction.atomic():
            academic = form.save()
            for formset in (activities, honors):
                formset.instance = academic
                formset.save()
        messages.success(request, "Profile saved.")
        return redirect("profile")

    return render(request, "accounts/profile_edit.html", {
        "form": form,
        "activities": activities,
        "honors": honors,
        "max_activities": MAX_ACTIVITIES,
        "max_honors": MAX_HONORS,
        "has_errors": data is not None,
    })
