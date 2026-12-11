import json
import math
from copy import deepcopy
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from accounts.models import AcademicProfile, Activity, ApplicantType, Honor, Profile

from .admissions import DATA_DIR, AdmissionDataUnavailable
from .models import Institution
from .student_admissions import load_model, student_estimate


class StudentAdmissionTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user("applicant", password="local-test-password")
        Profile.objects.create(user=self.user, applicant_type=ApplicantType.HIGH_SCHOOL)
        self.academic = AcademicProfile.objects.create(user=self.user, sat_total=1500, gpa_unweighted="3.90")
        self.school = Institution.objects.create(unitid=130794, name="Yale University", data_release="2026")
        self.url = reverse("admission_outlook", args=[self.school.unitid])
        self.hub = reverse("admission_experiments")

    def test_reference_and_changed_gpa_use_reviewed_formula(self):
        result = student_estimate(self.school, self.academic)
        self.assertEqual(result["status"], "ready")
        self.assertAlmostEqual(result["sample_percent"], 100 / (1 + math.exp(1.3523065999852102)), places=10)
        self.assertIsNone(result["personal_probability"])
        self.assertLess(result["range_low"], result["sample_percent"])
        self.assertGreater(result["range_high"], result["sample_percent"])
        self.academic.gpa_unweighted = Decimal("3.80")
        changed = student_estimate(self.school, self.academic)
        self.assertAlmostEqual(changed["sample_percent"], 100 / (1 + math.exp(1.3523065999852102 + .5418862378664896)))
        self.assertEqual([f["direction"] for f in changed["factors"]], ["unchanged", "lower"])

    def test_no_invented_activity_or_honor_or_demographic_coefficients(self):
        before = student_estimate(self.school, self.academic)["sample_percent"]
        Activity.objects.create(profile=self.academic, name="Research", years=4, role="Founder")
        Honor.objects.create(profile=self.academic, title="National award")
        self.academic.ap_courses, self.academic.country, self.academic.first_generation = 12, "USA", "yes"
        self.assertEqual(student_estimate(self.school, self.academic)["sample_percent"], before)

    def test_absent_incompatible_and_unsubmitted_scores_never_fall_back(self):
        for field, value, status in [
            ("test_optional", True, "not_submitting"), ("gpa_scale", "100", "gpa_scale"),
            ("gpa_unweighted", None, "gpa_scale"), ("sat_total", None, "missing_sat"),
            ("sat_total", 2100, "invalid_scores"), ("sat_total", 1501, "invalid_scores"),
            ("sat_total", 1200, "outside_range"), ("gpa_unweighted", Decimal("3.59"), "outside_range"),
            ("gpa_unweighted", Decimal("NaN"), "invalid_scores"),
        ]:
            with self.subTest(field=field, value=value):
                original = getattr(self.academic, field)
                setattr(self.academic, field, value)
                result = student_estimate(self.school, self.academic)
                self.assertEqual(result["status"], status)
                self.assertIsNone(result["sample_percent"])
                setattr(self.academic, field, original)
        self.academic.sat_total, self.academic.act_composite = None, 36
        self.assertEqual(student_estimate(self.school, self.academic)["status"], "missing_sat")

    def test_exact_observed_boundaries_and_school_scope(self):
        for unitid, entry in load_model()["schools"].items():
            self.school.unitid = int(unitid)
            for index in (0, 1):
                self.academic.sat_total = entry["ranges"]["sat"][index]
                self.academic.gpa_unweighted = Decimal(str(entry["ranges"]["gpa"][index]))
                self.assertEqual(student_estimate(self.school, self.academic)["status"], "ready")
        for unitid, status in [(110662, "test_blind"), (999, "unsupported")]:
            self.school.unitid = unitid
            self.assertEqual(student_estimate(self.school, self.academic)["status"], status)
        self.school.data_release = Institution.SAMPLE
        self.assertEqual(student_estimate(self.school, self.academic)["status"], "demo")
        self.school.data_release, self.school.unitid = "2026", 130794
        self.assertEqual(student_estimate(self.school, None)["status"], "missing_profile")
        self.assertEqual(student_estimate(self.school, self.academic, ApplicantType.COLLEGE)["status"], "applicant_type")

    def test_ordinary_student_access_privacy_updates_and_method_limits(self):
        self.assertEqual(self.client.get(self.hub).status_code, 302)
        anonymous = self.client.get(self.url)
        self.assertIsNone(anonymous.context["experiment"]["sample_percent"])
        other = get_user_model().objects.create_user("other")
        AcademicProfile.objects.create(user=other, sat_total=1600, gpa_unweighted="4.00")
        self.client.force_login(self.user)
        response = self.client.get(self.url, {"user_id": other.pk, "sat_total": 1600, "gpa": 4})
        original = response.context["experiment"]["sample_percent"]
        self.assertContains(response, "21%")
        self.assertContains(response, "not yet validated as your current admission probability")
        self.assertNotContains(response, "Staff: open")
        self.assertIn("no-store", response.headers["Cache-Control"])
        self.assertEqual(response.context["experiment"]["factors"][0]["value"], 1500)
        response = self.client.get(self.hub)
        self.assertEqual(response.status_code, 200)
        self.assertIn("no-store", response.headers["Cache-Control"])
        self.assertContains(response, "Explore Yale University evidence")
        self.assertContains(response, "This school's data is not available yet.", count=2)
        self.assertContains(self.client.get(reverse("profile")), self.hub)
        self.academic.gpa_unweighted = "4.00"
        self.academic.save()
        self.assertGreater(self.client.get(self.url).context["experiment"]["sample_percent"], original)
        self.assertEqual(self.client.post(self.url, {"sat_total": 1600}).status_code, 405)
        self.assertEqual(self.client.post(self.hub).status_code, 405)

    def test_broken_artifacts_fail_closed_without_breaking_student_pages(self):
        original = load_model()
        variants = [[], {}, {**original, "version": "unknown"}, {**original, "slopes": [1]},
                    {**original, "slopes": [float("nan"), 1]}]
        for field, value in [("bootstrap", []), ("intercept", None), ("n", 1), ("screen_passed", False),
                             ("ranges", {"sat": [0, 2000], "gpa": [0, 4]})]:
            artifact = deepcopy(original)
            artifact["schools"]["130794"][field] = value
            variants.append(artifact)
        # Yale has no optional UCLA cohort file; malformed model data must not 500.
        self.client.force_login(self.user)
        for artifact in variants:
            with self.subTest(artifact=artifact), patch("pathlib.Path.read_text", return_value=json.dumps(artifact)):
                with self.assertRaises(AdmissionDataUnavailable):
                    load_model()
                self.assertContains(self.client.get(self.url), "temporarily unavailable")
                self.assertContains(self.client.get(self.hub), "temporarily unavailable")
        with patch("pathlib.Path.read_text", side_effect=FileNotFoundError):
            self.assertIsNone(student_estimate(self.school, self.academic)["sample_percent"])

    def test_runtime_matches_complete_screening_audit(self):
        artifact = load_model()
        audit = json.loads((DATA_DIR.parents[2] / "docs/admissions/sat1600-audit.json").read_text())
        self.assertEqual(audit["applications"], 258)
        self.assertEqual(audit["anonymous_groups"], 185)
        self.assertEqual(audit["final_coefficients"][-2:], artifact["slopes"])
        for index, (unitid, school) in enumerate(artifact["schools"].items()):
            self.assertEqual(school["intercept"], audit["final_coefficients"][index])
            self.assertEqual(school["n"], audit["schools"][unitid]["n"])
            for split in ("holdout", "grouped_oof"):
                for metric in ("brier", "log_loss"):
                    self.assertLess(audit["schools"][unitid][split][metric],
                                    audit["schools"][unitid][split][f"baseline_{metric}"])
