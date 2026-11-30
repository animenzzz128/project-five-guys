"""Turn an uploaded resume into a pre-filled profile form (#56). Owner: E, in B's accounts app.

Two steps, both in memory:

1. `read_resume_text(upload)` reads a PDF or plain-text upload and returns its
   text. The upload is never written anywhere by us (the course's 12-factor
   rule: no lasting uploads on local disk), and the text is never logged.
2. `prefill(academic, extracted)` merges what the AI found into the student's
   current profile and returns bound forms for the edit page. Nothing is saved:
   the student reviews and presses Save. Any value that fails the profile's own
   validation is dropped and the current value kept.
"""

import io
import logging
from decimal import Decimal

from pypdf import PdfReader
from pypdf.errors import PdfReadError

from .profile_choices import MAX_ACTIVITIES, MAX_HONORS
from .profile_forms import AcademicProfileForm, ActivityForm, ActivityFormSet, HonorForm, HonorFormSet

logger = logging.getLogger(__name__)

MAX_UPLOAD_BYTES = 2 * 1024 * 1024
MAX_PAGES = 4  # a high school resume is one or two pages; this also bounds PDF parsing work
MAX_CHARS = 12_000
MIN_CHARS = 40  # less than this and the PDF is almost certainly a scan with no text layer

PROFILE_FIELDS = (
    "preferred_name", "graduation_year", "country", "state", "high_school_name", "high_school_type",
    "gpa_unweighted", "gpa_weighted", "gpa_scale", "class_rank", "class_size", "ap_courses", "ib_courses",
    "honors_courses", "dual_enrollment_courses", "sat_total", "sat_ebrw", "sat_math", "act_composite",
    "english_test", "english_test_score", "career_interests",
)
ACTIVITY_FIELDS = ("name", "role", "category", "years", "hours_per_week", "description")
HONOR_FIELDS = ("title", "level", "grade_level")

# Rules that compare two fields put the error on one of them. If that one came
# from the profile but its partner came from the resume, the resume value is
# the one to drop.
RELATED = {
    "class_rank": ("class_size",), "class_size": ("class_rank",),
    "english_test": ("english_test_score",), "english_test_score": ("english_test",),
    "sat_ebrw": ("sat_total",), "sat_math": ("sat_total",),
    "gpa_scale": ("gpa_unweighted", "gpa_weighted"),
}


class ResumeError(Exception):
    """The upload could not be read as a resume. The message is safe to show the student."""


# ---------- Step 1: read the file ----------

def read_resume_text(upload):
    if upload.size > MAX_UPLOAD_BYTES:
        raise ResumeError("That file is larger than 2 MB. Try a PDF of just your resume.")
    data = upload.read(MAX_UPLOAD_BYTES + 1)
    if data.startswith(b"%PDF-"):
        text = _pdf_text(data)
    else:
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise ResumeError("We can read PDF and plain-text (.txt) resumes. Save yours as a PDF and try again.")
    text = "\n".join(" ".join(line.split()) for line in text.replace("\x00", "").splitlines())
    text = "\n".join(line for line in text.splitlines() if line)[:MAX_CHARS]
    if len(text) < MIN_CHARS:
        raise ResumeError("We couldn't find any text in that file. If it's a scan or a photo, "
                          "export your resume from Word or Google Docs as a PDF instead.")
    return text


def _pdf_text(data):
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted and not reader.decrypt(""):
            raise ResumeError("That PDF is password-protected. Remove the password and try again.")
        return "\n".join(page.extract_text() or "" for page in reader.pages[:MAX_PAGES])
    except ResumeError:
        raise
    except (PdfReadError, ValueError, KeyError, TypeError, OSError, RecursionError) as error:
        logger.info("resume_import pdf_unreadable error=%s", type(error).__name__)
        raise ResumeError("We couldn't open that PDF. Try exporting it again, or upload a .txt file.")


# ---------- Step 2: merge into the profile form ----------

def _as_post(value):
    """A Python value as the string a browser would submit, or None for "no value"."""
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        return "on" if value else None
    if isinstance(value, float):
        return format(Decimal(str(round(value, 2))).normalize(), "f")
    if isinstance(value, Decimal):
        return format(value.normalize(), "f")
    return " ".join(str(value).split())


def _current_form_data(form):
    """What the unbound edit form would submit, unchanged."""
    data = {}
    for name, field in form.fields.items():
        value = _as_post(form[name].value())
        if value is not None:
            data[name] = value
    return data


def _formset_rows(formset, fields):
    rows = []
    for form in formset.forms:
        if form.instance.pk is None:
            continue
        row = {"id": str(form.instance.pk)}
        for name in fields:
            value = _as_post(form[name].value())
            if value is not None:
                row[name] = value
        rows.append(row)
    return rows


def _formset_data(prefix, rows, initial):
    data = {f"{prefix}-TOTAL_FORMS": str(len(rows)), f"{prefix}-INITIAL_FORMS": str(initial),
            f"{prefix}-MIN_NUM_FORMS": "0", f"{prefix}-MAX_NUM_FORMS": "1000"}
    for i, row in enumerate(rows):
        data.update({f"{prefix}-{i}-{key}": value for key, value in row.items()})
    return data


def _new_rows(extracted_rows, fields, form_class, existing, limit, key):
    """Extracted rows that are valid, new (by `key`, ignoring case) and fit under the limit."""
    seen = {row.get(key, "").lower() for row in existing}
    rows = []
    for item in extracted_rows or []:
        row = {name: v for name in fields if (v := _as_post(item.get(name))) is not None}
        if not row.get(key) or row[key].lower() in seen or not form_class(row).is_valid():
            continue
        seen.add(row[key].lower())
        rows.append(row)
    return rows[: max(0, limit - len(existing))]


def prefill(academic, extracted):
    """Bound edit-page forms with the resume's values merged in, and what changed.

    Returns (form, activities, honors, summary) where summary is a dict:
    imported (field labels filled from the resume), dropped (labels whose
    resume value failed validation), new_activities, new_honors.
    """
    found = extracted.get("profile") or {}
    base_form = AcademicProfileForm(instance=academic)
    data = _current_form_data(base_form)

    imported = []
    for name in PROFILE_FIELDS:
        value = _as_post(found.get(name))
        if value is not None and value != data.get(name):
            data[name] = value
            imported.append(name)
    majors = [m for m in (found.get("intended_majors") or []) if isinstance(m, str) and m.strip()][:3]
    if majors:
        for name in AcademicProfileForm.major_fields:
            data.pop(name, None)
        for name, major in zip(AcademicProfileForm.major_fields, majors):
            data[name] = _as_post(major)
        imported += [name for name, _ in zip(AcademicProfileForm.major_fields, majors)]

    # A value from the resume that breaks a rule is dropped, never saved. Dropping
    # one can clear another's error (rank vs. size), so repeat until stable.
    dropped = []
    original = _current_form_data(base_form)
    for _ in range(len(imported) + 1):
        form = AcademicProfileForm(data, instance=academic)
        bad = [name for name in imported
               if name in form.errors or any(other in form.errors for other in RELATED.get(name, ()))]
        if form.is_valid() or not bad:
            break
        for name in bad:
            imported.remove(name)
            dropped.append(name)
            if name in original:
                data[name] = original[name]
            else:
                data.pop(name, None)

    base_activities = ActivityFormSet(instance=academic, prefix="activities")
    base_honors = HonorFormSet(instance=academic, prefix="honors")
    old_activities = _formset_rows(base_activities, ACTIVITY_FIELDS)
    old_honors = _formset_rows(base_honors, HONOR_FIELDS)
    new_activities = _new_rows(extracted.get("activities"), ACTIVITY_FIELDS, ActivityForm, old_activities,
                               MAX_ACTIVITIES, "name")
    new_honors = _new_rows(extracted.get("honors"), HONOR_FIELDS, HonorForm, old_honors, MAX_HONORS, "title")
    activity_rows, honor_rows = old_activities + new_activities, old_honors + new_honors
    data.update(_formset_data("activities", activity_rows, len(old_activities)))
    data.update(_formset_data("honors", honor_rows, len(old_honors)))

    form = AcademicProfileForm(data, instance=academic)
    activities = ActivityFormSet(data, instance=academic, prefix="activities")
    honors = HonorFormSet(data, instance=academic, prefix="honors")
    for part in (form, activities, honors):
        part.is_valid()  # fills .errors, so the page shows anything still wrong

    # Mark what came from the resume so the student can see what to check.
    for name in imported:
        form.fields[name].widget.attrs["data-imported"] = ""
    for formset, start in ((activities, len(old_activities)), (honors, len(old_honors))):
        for row in formset.forms[start:]:
            for field in row.fields.values():
                field.widget.attrs["data-imported"] = ""

    return form, activities, honors, {
        "imported": [str(form.fields[name].label) for name in imported],
        "dropped": [str(form.fields[name].label) for name in dropped],
        "new_activities": len(new_activities),
        "new_honors": len(new_honors),
    }
