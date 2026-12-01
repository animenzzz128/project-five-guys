import math

from django.conf import settings
from django.db import models

from .profile_choices import (
    DEFAULT_GPA_SCALE,
    GPA_SCALES,
    US_STATES,
    ActivityCategory,
    Citizenship,
    EnglishTest,
    GradeLevel,
    HonorLevel,
    SchoolType,
    YesNoUnsure,
)


class ApplicantType(models.TextChoices):
    """Who is using the app. Picked at sign-up ("I am a ...")."""

    HIGH_SCHOOL = "high_school", "High school student"
    COLLEGE = "college", "College student"
    PROFESSIONAL = "professional", "Working professional"
    SUPPORTER = "supporter", "Parent or counselor"


# One short line under each option on the sign-up page.
APPLICANT_TYPE_HINTS = {
    ApplicantType.HIGH_SCHOOL: "Applying to college",
    ApplicantType.COLLEGE: "Transfer or grad school",
    ApplicantType.PROFESSIONAL: "Grad school, MBA, and more",
    ApplicantType.SUPPORTER: "Helping someone apply",
}


class Profile(models.Model):
    """Account-level facts about a person, kept next to Django's built-in User.

    Accounts created outside sign-up (createsuperuser, the seed command) may
    have no Profile; use Profile.for_user(user) to read one safely.
    """

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="profile")
    applicant_type = models.CharField(max_length=20, choices=ApplicantType.choices)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.user} ({self.get_applicant_type_display()})"

    @classmethod
    def for_user(cls, user):
        """The user's Profile, or None (never raises) for anonymous or profile-less users."""
        if not getattr(user, "is_authenticated", False):
            return None
        return cls.objects.filter(user=user).first()


# ---------- Academic profile (#55). Owner: E. ----------
#
# One row per user, created the first time they save /profile/edit/. Every
# field is optional: students fill in what they know and come back later.
# Deliberately not collected: race, ethnicity, gender, family income, address
# and phone. Most users are minors, and the product does not use them.


class AcademicProfile(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="academic_profile")

    # Basics
    preferred_name = models.CharField(max_length=60, blank=True)
    graduation_year = models.PositiveSmallIntegerField(null=True, blank=True)
    country = models.CharField(max_length=60, blank=True)
    state = models.CharField(max_length=2, blank=True, choices=US_STATES, help_text="U.S. state or territory")
    citizenship = models.CharField(max_length=20, blank=True, choices=Citizenship.choices)
    first_generation = models.CharField(
        max_length=10, blank=True, choices=YesNoUnsure.choices,
        help_text="Neither parent finished a four-year degree.",
    )

    # High school
    high_school_name = models.CharField(max_length=150, blank=True)
    high_school_type = models.CharField(max_length=20, blank=True, choices=SchoolType.choices)

    # Grades
    gpa_unweighted = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    gpa_weighted = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    gpa_scale = models.CharField(max_length=4, choices=GPA_SCALES, default=DEFAULT_GPA_SCALE)
    class_rank = models.PositiveIntegerField(null=True, blank=True)
    class_size = models.PositiveIntegerField(null=True, blank=True)
    school_does_not_rank = models.BooleanField(default=False)

    # Course rigor: how many of each, over all of high school
    ap_courses = models.PositiveSmallIntegerField(null=True, blank=True)
    ib_courses = models.PositiveSmallIntegerField(null=True, blank=True)
    honors_courses = models.PositiveSmallIntegerField(null=True, blank=True)
    dual_enrollment_courses = models.PositiveSmallIntegerField(null=True, blank=True)

    # Tests
    sat_total = models.PositiveSmallIntegerField(null=True, blank=True)
    sat_ebrw = models.PositiveSmallIntegerField(null=True, blank=True)
    sat_math = models.PositiveSmallIntegerField(null=True, blank=True)
    act_composite = models.PositiveSmallIntegerField(null=True, blank=True)
    test_optional = models.BooleanField(default=False)
    english_test = models.CharField(max_length=10, blank=True, choices=EnglishTest.choices)
    english_test_score = models.DecimalField(max_digits=4, decimal_places=1, null=True, blank=True)

    # Goals. Majors are free-text keywords, the same vocabulary as /colleges/?major=…
    intended_majors = models.JSONField(default=list, blank=True)
    undecided = models.BooleanField(default=False)
    career_interests = models.CharField(max_length=500, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Academic profile of {self.user}"

    @classmethod
    def for_user(cls, user):
        """The user's academic profile, or None (never raises) for anonymous users or no profile yet."""
        if not getattr(user, "is_authenticated", False):
            return None
        return cls.objects.filter(user=user).first()

    @property
    def rank_top_percent(self):
        """Class rank as "top N%" (rounded up, at least 1), or None without both numbers."""
        if not self.class_rank or not self.class_size:
            return None
        return max(1, math.ceil(100 * self.class_rank / self.class_size))

    def sections(self):
        """(key, title, done) for each section the completeness meter counts."""
        return [
            ("basics", "Basics", bool(self.graduation_year and (self.state or self.country))),
            ("school", "High school", bool(self.high_school_name)),
            ("grades", "Grades", self.gpa_unweighted is not None or self.gpa_weighted is not None),
            ("tests", "Tests", bool(self.sat_total or self.act_composite or self.test_optional)),
            ("goals", "Goals", bool(self.intended_majors or self.undecided)),
            ("activities", "Activities", self.activities.exists() if self.pk else False),
        ]

    @property
    def completeness(self):
        """Share of sections done, 0 to 1."""
        sections = self.sections()
        return round(sum(done for _, _, done in sections) / len(sections), 2)


class Activity(models.Model):
    profile = models.ForeignKey(AcademicProfile, on_delete=models.CASCADE, related_name="activities")
    name = models.CharField(max_length=100)
    role = models.CharField(max_length=100, blank=True, help_text="Your position, e.g. Captain or Founder")
    category = models.CharField(max_length=20, choices=ActivityCategory.choices, default=ActivityCategory.OTHER)
    years = models.PositiveSmallIntegerField(null=True, blank=True)
    hours_per_week = models.PositiveSmallIntegerField(null=True, blank=True)
    description = models.CharField(max_length=150, blank=True)

    class Meta:
        ordering = ["id"]
        verbose_name_plural = "activities"

    def __str__(self):
        return self.name


class Honor(models.Model):
    profile = models.ForeignKey(AcademicProfile, on_delete=models.CASCADE, related_name="honors")
    title = models.CharField(max_length=100)
    level = models.CharField(max_length=20, choices=HonorLevel.choices, default=HonorLevel.SCHOOL)
    grade_level = models.CharField(max_length=4, blank=True, choices=GradeLevel.choices)

    class Meta:
        ordering = ["id"]

    def __str__(self):
        return self.title
