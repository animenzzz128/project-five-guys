import json
import math
from copy import deepcopy
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from accounts.models import AcademicProfile, Activity, ApplicantType, Honor, Profile

from .activity_admissions import estimate, load_model, profile_role, reported_role
from .admissions import DATA_DIR
from .models import Institution


class ReportedRoleTests(SimpleTestCase):
    def test_roles_negation_award_names_and_ambiguous_titles(self):
        for text, expected in [("Robotics captain", 1), ("Primary caregiver", 1), ("Co-founder", 1),
                               ("Club member", 0), ("President's Volunteer Award", 0),
                               ("Applied to be president", None), ("Not elected president", None),
                               ("Student coordinator", None), ("No leadership", 0)]:
            with self.subTest(text=text):
                self.assertEqual(reported_role(text), expected)


class ActivityAdmissionTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user("activity-student")
        Profile.objects.create(user=self.user, applicant_type=ApplicantType.HIGH_SCHOOL)
        self.profile = AcademicProfile.objects.create(user=self.user, sat_total=1500, gpa_unweighted="3.90")
        self.school = Institution.objects.create(unitid=130794, name="Yale University", data_release="2026")
        self.activity = Activity.objects.create(profile=self.profile, name="Robotics", role="Captain")
        self.url = reverse("activity_outlook", args=[130794])

    def test_fitted_formula_and_no_invented_honor_weight(self):
        result = estimate(self.school, self.profile)
        expected = 100 / (1 + math.exp(2.535939202842967 - 1.0322395094915973))
        self.assertAlmostEqual(result["sample_percent"], expected)
        self.assertIsNone(result["personal_probability"])
        self.assertLess(result["range_low"], result["range_high"])
        Honor.objects.create(profile=self.profile, title="National competition winner", level="national")
        self.assertEqual(estimate(self.school, self.profile)["sample_percent"], result["sample_percent"])
        self.activity.role = "Member"
        self.activity.save()
        self.assertAlmostEqual(estimate(self.school, self.profile)["sample_percent"],
                               100 / (1 + math.exp(2.535939202842967)))

    def test_missing_and_ambiguous_roles_are_not_zero_or_someone_elses_role(self):
        for role in ("", "Coordinator", "学生会主席", "Membre", "Assistant to the president"):
            self.activity.role = role
            self.activity.description = "My mentor is a founder."
            self.activity.save()
            self.assertIsNone(profile_role(self.profile))
            self.assertIsNone(estimate(self.school, self.profile)["sample_percent"])
        self.activity.role = "Member"
        self.activity.save()
        self.assertEqual(profile_role(self.profile), 0)
        self.activity.delete()
        self.assertIsNone(profile_role(self.profile))

    def test_scope_and_scores_fail_closed(self):
        for key, value in [("test_optional", True), ("sat_total", None), ("gpa_scale", "100"),
                           ("gpa_unweighted", None), ("sat_total", 2400), ("sat_total", 1501),
                           ("gpa_unweighted", 1), ("sat_total", 400)]:
            old = getattr(self.profile, key)
            setattr(self.profile, key, value)
            self.assertIsNone(estimate(self.school, self.profile)["sample_percent"])
            setattr(self.profile, key, old)
        for unitid in (123961, 110662, 999):
            self.school.unitid = unitid
            self.assertIsNone(estimate(self.school, self.profile)["sample_percent"])
        self.school.unitid, self.school.data_release = 130794, Institution.SAMPLE
        self.assertIsNone(estimate(self.school, self.profile)["sample_percent"])

    def test_ordinary_student_ownership_and_page_links(self):
        self.assertEqual(self.client.get(self.url).status_code, 302)
        other = get_user_model().objects.create_user("other-activity")
        p = AcademicProfile.objects.create(user=other, sat_total=1600, gpa_unweighted="4.00")
        Activity.objects.create(profile=p, name="Other", role="Founder")
        self.client.force_login(self.user)
        response = self.client.get(self.url, {"user_id": other.pk, "leadership": 0})
        self.assertContains(response, "SAT 1500")
        self.assertContains(response, "indicator E = 1")
        self.assertContains(response, "not your current admission probability")
        self.assertIn("no-store", response.headers["Cache-Control"])
        self.assertContains(self.client.get(reverse("admission_experiments")), self.url)
        self.assertEqual(self.client.post(self.url, {"leadership": 1}).status_code, 405)

    def test_incomplete_artifacts_do_not_crash_or_substitute(self):
        original = load_model()
        artifacts = [[], {}, {**original, "schools": list(original["schools"])},
                     {**original, "slopes": [1, 2]}, {**original, "honor_coefficient": .3}]
        for key, value in [("bootstrap", []), ("intercept", float("nan")), ("leadership_counts", None)]:
            a = deepcopy(original)
            a["schools"]["130794"][key] = value
            artifacts.append(a)
        self.client.force_login(self.user)
        for a in artifacts:
            with self.subTest(artifact=a), patch("pathlib.Path.read_text", return_value=json.dumps(a)):
                self.assertContains(self.client.get(self.url), "temporarily unavailable")

    def test_exact_audit_parameters_and_honor_absence(self):
        model = load_model()
        audit = json.loads((DATA_DIR.parents[2] / "docs/admissions/activity-audit.json").read_text())
        self.assertEqual(model["slopes"], audit["final_coefficients"]["with_nonacademic"][-3:])
        self.assertIsNone(model["honor_coefficient"])
        self.assertEqual(set(model["schools"]), {"130794", "217156"})
        self.assertFalse(audit["per_school"]["123961"]["incremental_screen_passed"])
