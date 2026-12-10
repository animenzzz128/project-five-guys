import json
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import Client, RequestFactory, SimpleTestCase, TestCase
from django.urls import reverse

from accounts.models import AcademicProfile

from . import compass
from .admissions import DATA_DIR, assess, experimental_probability, historical_groups, test_blind
from .admission_views import HistoricalExperimentForm
from .models import Institution


class FormulaTests(SimpleTestCase):
    def test_exact_reference_formula_and_no_personal_probability(self):
        result = experimental_probability(4.0, 2100)
        self.assertAlmostEqual(result["sample_percent"], 46.936300817, places=6)
        self.assertIsNone(result["personal_probability"])
        self.assertEqual(result["status"], "historical_experiment_only")
        artifact = json.loads((DATA_DIR / "cmu-experiment-v1.json").read_text())
        self.assertTrue(all(v["beta"] is None for v in artifact["unestimated_features"].values()))

    def test_modern_sat_and_nonfinite_or_out_of_range_inputs_rejected(self):
        for gpa, sat in [(4, 1600), (4, 0), (4, 2400), (3, 2100), (4.6, 2100),
                         (float("nan"), 2100), (4, float("inf"))]:
            with self.subTest(gpa=gpa, sat=sat), self.assertRaises(ValueError):
                experimental_probability(gpa, sat)

    def test_form_requires_explicit_acknowledgement_and_legacy_scale(self):
        self.assertFalse(HistoricalExperimentForm({"gpa": 4, "sat2400": 2100}).is_valid())
        self.assertFalse(HistoricalExperimentForm({"gpa": 4, "sat2400": 1600, "acknowledge": True}).is_valid())
        self.assertTrue(HistoricalExperimentForm({"gpa": 4, "sat2400": 2100, "acknowledge": True}).is_valid())


class EvidenceTests(TestCase):
    def setUp(self):
        self.school = Institution.objects.create(unitid=110662, name="UCLA", data_release="2026", admission_rate="0.09")
        self.user = get_user_model().objects.create_user("student", password="test-only-password")
        self.profile = AcademicProfile.objects.create(user=self.user, sat_total=1500, gpa_unweighted="3.75")

    def test_ucla_group_rates_and_demo_exclusion(self):
        groups = historical_groups(self.school)
        engineering = next(row for row in groups if "Engineering" in row["name"])
        self.assertAlmostEqual(engineering["percent"], 100 * 2241 / 33052)
        self.assertEqual(len(groups), 6)
        self.assertTrue(test_blind(self.school))
        self.school.data_release = Institution.SAMPLE
        self.assertEqual(historical_groups(self.school), [])
        self.assertFalse(test_blind(self.school))

    def test_score_comparison_is_descriptive_and_optional_or_blind_excluded(self):
        self.school.sat_average = 1400
        result = assess(self.school, self.profile)
        self.assertIsNone(result["sat_gap"])
        self.school.unitid = 1
        result = assess(self.school, self.profile)
        self.assertEqual(result["sat_gap"], 100)
        self.assertIsNone(result["personal_probability"])
        self.profile.test_optional = True
        self.assertIsNone(assess(self.school, self.profile)["sat_gap"])

    def test_zero_rate_is_distinct_from_missing(self):
        self.school.admission_rate = Decimal("0")
        self.assertEqual(assess(self.school)["school_percent"], 0)
        self.school.admission_rate = None
        self.assertIsNone(assess(self.school)["school_percent"])

    def test_no_qualitative_merit_inferred_from_counts(self):
        rows = assess(self.school, self.profile)["context_rows"]
        self.assertEqual(rows[1]["value"], "0 entries saved")
        self.assertIn("More entries do not mean", rows[1]["note"])

    def test_existing_meter_excludes_uc_and_non_submitted_scores(self):
        self.school.sat_average = 1400
        who = {**compass.NOBODY, "sat": 1500, "sat_source": "SAT", "signed_in": True}
        self.assertFalse(compass.chances(self.school, who)["personal"])
        self.school.unitid, self.school.data_release = 1, Institution.SAMPLE
        self.assertFalse(compass.chances(self.school, who)["personal"])
        self.profile.test_optional = True
        self.profile.save()
        request = RequestFactory().get("/")
        request.user, request.session = self.user, {}
        self.assertIsNone(compass.viewer(request)["sat"])

    def test_page_only_reads_viewers_profile_and_is_never_cached(self):
        other = get_user_model().objects.create_user("other")
        AcademicProfile.objects.create(user=other, gpa_unweighted="2.11")
        url = reverse("admission_outlook", args=[self.school.unitid])
        response = self.client.get(url)
        self.assertContains(response, "Log in to compare my profile")
        self.assertNotContains(response, "3.75")
        self.client.force_login(self.user)
        response = self.client.get(url, {"user_id": other.pk})
        self.assertContains(response, "3.75")
        self.assertNotContains(response, "2.11")
        self.assertIn("no-store", response.headers["Cache-Control"])
        self.assertContains(response, "Not yet validated")
        self.assertNotContains(response, "open the historical CMU model lab")
        self.assertEqual(self.client.get(reverse("admission_outlook", args=[999])).status_code, 404)

    def test_school_detail_links_to_outlook(self):
        response = self.client.get(reverse("college_detail", args=[self.school.unitid]))
        self.assertContains(response, reverse("admission_outlook", args=[self.school.unitid]))

    def test_staff_lab_isolated_from_profiles_and_handles_unavailable_artifact(self):
        url = reverse("admission_lab")
        self.assertEqual(self.client.get(url).status_code, 302)
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(url).status_code, 302)
        self.user.is_staff = True
        self.user.save()
        response = self.client.get(url)
        self.assertNotContains(response, 'value="1500"')
        payload = {"gpa": "4.00", "sat2400": 2100, "acknowledge": "on"}
        response = self.client.post(url, payload)
        self.assertContains(response, "46.9%")
        self.assertContains(response, "not an individual's admission probability", html=False)
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.gpa_unweighted, Decimal("3.75"))
        with patch("core.admission_views.experimental_probability", side_effect=OSError):
            response = self.client.post(url, payload)
        self.assertContains(response, "No estimate was calculated")
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.user)
        self.assertEqual(csrf_client.post(url, payload).status_code, 403)
