"""Academic profile pages (#55). Owner: E, in B's accounts app.

/profile/       read my profile, by section, with a completeness meter and strength score (#112)
/profile/edit/  edit it: one form plus activity and honor rows
/profile/import/ upload a resume; the AI pre-fills the edit form to review (#56)

Both pages only ever touch request.user's own profile; no URL carries an id.
"""

from urllib.parse import urlencode

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.shortcuts import redirect, render
from django.urls import reverse

from ai.client import AIBadOutput, AILimitReached, AIUnavailable
from ai.resume import extract_resume

from .models import AcademicProfile
from .profile_choices import MAX_ACTIVITIES, MAX_HONORS
from .profile_forms import AcademicProfileForm, ActivityFormSet, HonorFormSet
from .profile_score import score_profile
from .resume_import import ResumeError, prefill, read_resume_text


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
        activities, honors = list(academic.activities.all()), list(academic.honors.all())
        context.update(
            sections=academic.sections(),
            completeness=academic.completeness,
            activities=activities,
            honors=honors,
            strength=score_profile(academic, activities, honors),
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

    return _render_edit(request, form, activities, honors, has_errors=data is not None)


def _render_edit(request, form, activities, honors, **extra):
    return render(request, "accounts/profile_edit.html", {
        "form": form,
        "activities": activities,
        "honors": honors,
        "max_activities": MAX_ACTIVITIES,
        "max_honors": MAX_HONORS,
        **extra,
    })


class ResumeUploadForm(forms.Form):
    resume = forms.FileField(
        label="Your resume",
        help_text="PDF or plain text, up to 2 MB.",
        widget=forms.ClearableFileInput(attrs={"accept": ".pdf,.txt,application/pdf,text/plain"}),
        error_messages={"required": "Choose a file to upload."},
    )


@login_required
def profile_import(request):
    upload = ResumeUploadForm(request.POST, request.FILES) if request.method == "POST" else ResumeUploadForm()
    if request.method == "POST" and upload.is_valid():
        try:
            text = read_resume_text(upload.cleaned_data["resume"])
            extracted = extract_resume(text, request.user)
        except ResumeError as error:
            upload.add_error("resume", str(error))
        except AILimitReached:
            upload.add_error(None, "You've used today's AI allowance. You can still fill in your profile by hand.")
        except (AIUnavailable, AIBadOutput):
            upload.add_error(None, "We couldn't read your resume just now. Try again in a minute, "
                                   "or fill in your profile by hand.")
        else:
            academic = AcademicProfile.for_user(request.user) or AcademicProfile(user=request.user)
            form, activities, honors, summary = prefill(academic, extracted)
            if summary["imported"] or summary["new_activities"] or summary["new_honors"]:
                # Rendered, not saved: the student reviews and presses Save on the edit form.
                return _render_edit(request, form, activities, honors, imported=summary)
            upload.add_error(None, "We read your resume but found nothing new for your profile.")
    return render(request, "accounts/profile_import.html", {"upload": upload})
