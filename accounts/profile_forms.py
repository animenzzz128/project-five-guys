"""Forms for the academic profile (#55). Owner: E, in B's accounts app.

Every field is optional. The rules below only stop numbers that cannot be
right (a 38.5 GPA on a 4.0 scale, rank 400 of 350); they never force a
student to fill in more than they want to.
"""

from decimal import Decimal

from django import forms
from django.forms import BaseInlineFormSet, inlineformset_factory
from django.utils import timezone

from .models import AcademicProfile, Activity, Honor
from .profile_choices import (
    ENGLISH_TEST_RANGES,
    MAJOR_MAX_LENGTH,
    MAX_ACTIVITIES,
    MAX_HONORS,
    MAX_MAJORS,
    EnglishTest,
)

NUMERIC = {"inputmode": "numeric"}
DECIMAL = {"inputmode": "decimal"}


def clean_majors(values):
    """Trim, squash spaces, drop blanks and case-insensitive repeats, keep the first MAX_MAJORS."""
    majors, seen = [], set()
    for value in values:
        major = " ".join(str(value or "").split())[:MAJOR_MAX_LENGTH]
        if major and major.lower() not in seen:
            seen.add(major.lower())
            majors.append(major)
    return majors[:MAX_MAJORS]


class AcademicProfileForm(forms.ModelForm):
    # Intended majors are stored as one list but edited as three boxes.
    major_1 = forms.CharField(label="First choice", max_length=MAJOR_MAX_LENGTH, required=False)
    major_2 = forms.CharField(label="Second choice", max_length=MAJOR_MAX_LENGTH, required=False)
    major_3 = forms.CharField(label="Third choice", max_length=MAJOR_MAX_LENGTH, required=False)
    major_fields = ("major_1", "major_2", "major_3")

    class Meta:
        model = AcademicProfile
        exclude = ("user", "intended_majors", "created_at", "updated_at")
        labels = {
            "preferred_name": "Preferred name",
            "graduation_year": "High school graduation year",
            "state": "State",
            "citizenship": "Citizenship status",
            "first_generation": "First-generation college student?",
            "high_school_name": "High school name",
            "high_school_type": "School type",
            "gpa_unweighted": "Unweighted GPA",
            "gpa_weighted": "Weighted GPA",
            "gpa_scale": "GPA scale",
            "class_rank": "Class rank",
            "class_size": "Class size",
            "school_does_not_rank": "My school does not rank students",
            "ap_courses": "AP courses",
            "ib_courses": "IB courses",
            "honors_courses": "Honors courses",
            "dual_enrollment_courses": "Dual-enrollment courses",
            "sat_total": "SAT total",
            "sat_ebrw": "SAT Reading and Writing",
            "sat_math": "SAT Math",
            "act_composite": "ACT composite",
            "test_optional": "I'm not planning to submit test scores",
            "english_test": "English proficiency test",
            "english_test_score": "English test score",
            "undecided": "I'm still undecided",
            "career_interests": "Career interests",
        }
        help_texts = {
            "first_generation": "Neither parent finished a four-year degree.",
            "gpa_unweighted": "As on your transcript.",
            "class_rank": "e.g. 12, if you are 12th in your class.",
            "sat_total": "Your best total. Leave blank to add up the two sections.",
            "career_interests": "A sentence or two, e.g. product design or public health.",
        }
        widgets = {
            "graduation_year": forms.NumberInput(attrs=NUMERIC),
            "gpa_unweighted": forms.NumberInput(attrs={**DECIMAL, "step": "0.01"}),
            "gpa_weighted": forms.NumberInput(attrs={**DECIMAL, "step": "0.01"}),
            "class_rank": forms.NumberInput(attrs=NUMERIC),
            "class_size": forms.NumberInput(attrs=NUMERIC),
            "ap_courses": forms.NumberInput(attrs=NUMERIC),
            "ib_courses": forms.NumberInput(attrs=NUMERIC),
            "honors_courses": forms.NumberInput(attrs=NUMERIC),
            "dual_enrollment_courses": forms.NumberInput(attrs=NUMERIC),
            "sat_total": forms.NumberInput(attrs={**NUMERIC, "step": "10"}),
            "sat_ebrw": forms.NumberInput(attrs={**NUMERIC, "step": "10"}),
            "sat_math": forms.NumberInput(attrs={**NUMERIC, "step": "10"}),
            "act_composite": forms.NumberInput(attrs=NUMERIC),
            "english_test_score": forms.NumberInput(attrs={**DECIMAL, "step": "0.5"}),
            "career_interests": forms.Textarea(attrs={"rows": 2}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        year = timezone.now().year
        bounds = {
            "graduation_year": (year - 10, year + 6),
            "gpa_unweighted": (0, None),
            "gpa_weighted": (0, None),
            "class_rank": (1, None),
            "class_size": (1, 100_000),
            "ap_courses": (0, 40),
            "ib_courses": (0, 40),
            "honors_courses": (0, 40),
            "dual_enrollment_courses": (0, 40),
            "sat_total": (400, 1600),
            "sat_ebrw": (200, 800),
            "sat_math": (200, 800),
            "act_composite": (1, 36),
            "english_test_score": (0, None),
        }
        for name, (low, high) in bounds.items():
            field = self.fields[name]
            field.min_value, field.max_value = low, high
            field.widget.attrs["min"] = low
            if high is not None:
                field.widget.attrs["max"] = high
            field.validators += [v for v in forms.IntegerField(min_value=low, max_value=high).validators]
        self.fields["preferred_name"].widget.attrs["autocomplete"] = "nickname"
        self.fields["country"].widget.attrs["autocomplete"] = "country-name"
        for name in ("state", "citizenship", "first_generation", "high_school_type", "english_test"):
            self.fields[name].choices = [("", "Choose…"), *self.fields[name].choices[1:]]
        majors = list(self.instance.intended_majors or []) if self.instance else []
        for name, major in zip(self.major_fields, majors):
            self.initial.setdefault(name, major)

    # ---- grouped access for the template ----
    SECTIONS = (
        ("basics", "Basics", ("preferred_name", "graduation_year", "country", "state", "citizenship", "first_generation")),
        ("school", "High school", ("high_school_name", "high_school_type")),
        ("grades", "Grades", ("gpa_unweighted", "gpa_weighted", "gpa_scale", "class_rank", "class_size")),
        ("rigor", "Course rigor", ("ap_courses", "ib_courses", "honors_courses", "dual_enrollment_courses")),
        ("tests", "Tests", ("sat_total", "sat_ebrw", "sat_math", "act_composite", "english_test", "english_test_score")),
        ("goals", "Goals", ("major_1", "major_2", "major_3", "career_interests")),
    )
    CHECKBOXES = {"grades": "school_does_not_rank", "tests": "test_optional", "goals": "undecided"}

    def sections(self):
        for key, title, names in self.SECTIONS:
            check = self.CHECKBOXES.get(key)
            yield {"key": key, "title": title, "fields": [self[name] for name in names],
                   "check": self[check] if check else None}

    # ---- validation ----
    def clean(self):
        data = super().clean()
        self._clean_gpa(data)
        self._clean_rank(data)
        self._clean_sat(data)
        self._clean_english(data)
        data["intended_majors"] = clean_majors(data.get(name) for name in self.major_fields)
        return data

    def _clean_gpa(self, data):
        scale = Decimal(data.get("gpa_scale") or "4.0")
        unweighted, weighted = data.get("gpa_unweighted"), data.get("gpa_weighted")
        if unweighted is not None and unweighted > scale:
            self.add_error("gpa_unweighted", f"An unweighted GPA can't be above the {scale:g} scale.")
        # Weighted GPAs run above the scale (an A in an AP class can count as 5.0
        # on a 4.0 scale), so allow headroom but still catch typos like 38.5.
        if weighted is not None and weighted > scale * Decimal("1.5"):
            self.add_error("gpa_weighted", f"That's too high for a {scale:g} scale. Check for a typo.")

    def _clean_rank(self, data):
        rank, size = data.get("class_rank"), data.get("class_size")
        if data.get("school_does_not_rank"):
            if rank or size:
                self.add_error("class_rank", "Leave rank and class size blank if your school does not rank.")
            return
        if rank and not size:
            self.add_error("class_size", "Add your class size so the rank means something.")
        elif size and not rank:
            self.add_error("class_rank", "Add your rank, or clear class size.")
        elif rank and size and rank > size:
            self.add_error("class_rank", "Your rank can't be larger than your class size.")

    def _clean_sat(self, data):
        total, ebrw, math = data.get("sat_total"), data.get("sat_ebrw"), data.get("sat_math")
        for name, value in (("sat_total", total), ("sat_ebrw", ebrw), ("sat_math", math)):
            if value is not None and value % 10:
                self.add_error(name, "SAT scores are in steps of 10.")
        if self.errors.get("sat_total") or self.errors.get("sat_ebrw") or self.errors.get("sat_math"):
            return
        if ebrw is not None and math is not None:
            if total is None:
                data["sat_total"] = ebrw + math
            elif total != ebrw + math:
                self.add_error("sat_total", f"Your sections add up to {ebrw + math}. Fix the total or a section.")

    def _clean_english(self, data):
        test, score = data.get("english_test"), data.get("english_test_score")
        if score is not None and not test:
            self.add_error("english_test", "Choose which test this score is from.")
            return
        if test and score is not None:
            low, high = ENGLISH_TEST_RANGES[EnglishTest(test)]
            if not low <= score <= high:
                self.add_error("english_test_score", f"{EnglishTest(test).label} scores run from {low} to {high}.")
            elif test == EnglishTest.IELTS and score * 2 != int(score * 2):
                self.add_error("english_test_score", "IELTS scores are in steps of 0.5.")
            elif test != EnglishTest.IELTS and score != int(score):
                self.add_error("english_test_score", "This test reports whole numbers.")

    def save(self, commit=True):
        self.instance.intended_majors = self.cleaned_data["intended_majors"]
        return super().save(commit=commit)


class ActivityForm(forms.ModelForm):
    class Meta:
        model = Activity
        fields = ("name", "role", "category", "years", "hours_per_week", "description")
        labels = {"name": "Activity", "years": "Years", "hours_per_week": "Hours a week",
                  "description": "What you did"}
        help_texts = {"description": "Up to 150 characters, like the Common App."}
        widgets = {
            "years": forms.NumberInput(attrs={**NUMERIC, "min": 1, "max": 6}),
            "hours_per_week": forms.NumberInput(attrs={**NUMERIC, "min": 0, "max": 80}),
            "description": forms.TextInput(attrs={"maxlength": 150}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["years"].widget.attrs.update(min=1, max=6)

    def clean_years(self):
        years = self.cleaned_data.get("years")
        if years is not None and not 1 <= years <= 6:
            raise forms.ValidationError("Between 1 and 6 years.")
        return years

    def clean_hours_per_week(self):
        hours = self.cleaned_data.get("hours_per_week")
        if hours is not None and hours > 80:
            raise forms.ValidationError("At most 80 hours a week.")
        return hours


class HonorForm(forms.ModelForm):
    class Meta:
        model = Honor
        fields = ("title", "level", "grade_level")
        labels = {"title": "Honor or award", "grade_level": "When"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["grade_level"].choices = [("", "Choose…"), *self.fields["grade_level"].choices[1:]]


class LimitedInlineFormSet(BaseInlineFormSet):
    """An inline formset whose "too many" message names the thing being counted."""

    noun = "items"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.error_messages = {**self.error_messages,
                               "too_many_forms": f"You can list up to {self.max_num} {self.noun}."}


class ActivityFormSet(LimitedInlineFormSet):
    noun = "activities"


class HonorFormSet(LimitedInlineFormSet):
    noun = "honors"


ActivityFormSet = inlineformset_factory(
    AcademicProfile, Activity, form=ActivityForm, formset=ActivityFormSet,
    extra=1, max_num=MAX_ACTIVITIES, validate_max=True, can_delete=True,
)
HonorFormSet = inlineformset_factory(
    AcademicProfile, Honor, form=HonorForm, formset=HonorFormSet,
    extra=1, max_num=MAX_HONORS, validate_max=True, can_delete=True,
)
