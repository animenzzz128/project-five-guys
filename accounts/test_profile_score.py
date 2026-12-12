"""Tests for the profile strength score (#112)."""

from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from . import profile_score as ps
from .models import AcademicProfile, Activity, Honor
from .profile_choices import HonorLevel
from .profile_score import EXCLUDED, MISSING, SCORED, WEIGHTS, score_profile

User = get_user_model()


def profile(**fields):
    return AcademicProfile(**fields)  # unsaved: no queries, no activities or honors


def factor(result, key):
    return next(f for f in result.factors if f.key == key)


class WeightTests(SimpleTestCase):
    def test_weights_sum_to_100_and_cover_every_factor(self):
        self.assertEqual(sum(WEIGHTS.values()), 100)
        self.assertEqual(set(WEIGHTS), set(ps.LABELS))
        self.assertEqual([f.key for f in score_profile(profile()).factors], list(WEIGHTS))


class GpaTests(SimpleTestCase):
    def test_gpa_on_its_own_scale(self):
        cases = [("4.0", "4.00", 1.0), ("4.0", "3.00", 0.5), ("4.0", "2.00", 0.0), ("4.0", "1.50", 0.0),
                 ("5.0", "5.00", 1.0), ("100", "75", 0.5), ("4.3", "4.30", 1.0)]
        for scale, gpa, expected in cases:
            with self.subTest(scale=scale, gpa=gpa):
                f = factor(score_profile(profile(gpa_scale=scale, gpa_unweighted=Decimal(gpa))), "gpa")
                self.assertEqual(f.status, SCORED)
                self.assertAlmostEqual(f.score, expected)

    def test_unweighted_preferred_and_weighted_capped(self):
        f = factor(score_profile(profile(gpa_unweighted=Decimal("3.50"), gpa_weighted=Decimal("4.40"))), "gpa")
        self.assertAlmostEqual(f.score, 0.75)
        f = factor(score_profile(profile(gpa_weighted=Decimal("4.60"))), "gpa")
        self.assertEqual(f.score, 1.0)
        self.assertIn("weighted", f.detail)

    def test_no_gpa_is_missing(self):
        self.assertEqual(factor(score_profile(profile()), "gpa").status, MISSING)


class TestScoreTests(SimpleTestCase):
    def test_sat_and_act_and_the_higher_wins(self):
        self.assertEqual(factor(score_profile(profile(sat_total=1600)), "tests").score, 1.0)
        self.assertAlmostEqual(factor(score_profile(profile(sat_total=1000)), "tests").score, 0.5)
        self.assertEqual(factor(score_profile(profile(act_composite=36)), "tests").score, 1.0)
        both = factor(score_profile(profile(sat_total=1000, act_composite=36)), "tests")
        self.assertEqual(both.score, 1.0)
        self.assertIn("ACT 36", both.detail)

    def test_test_optional_is_excluded_not_zero(self):
        acts = [Activity(name=f"A{i}", years=4, hours_per_week=10) for i in range(5)]
        hons = [Honor(title=str(i), level=HonorLevel.INTERNATIONAL) for i in range(3)]
        p = profile(test_optional=True, gpa_unweighted=Decimal("4.00"), ap_courses=12, class_rank=1, class_size=100)
        result = score_profile(p, acts, hons)
        self.assertEqual(factor(result, "tests").status, EXCLUDED)
        self.assertEqual(result.score, 100)  # everything else is perfect; no tests is not a penalty
        self.assertEqual(result.coverage, 1.0)

    def test_scores_win_over_test_optional_flag(self):
        self.assertEqual(factor(score_profile(profile(test_optional=True, sat_total=1600)), "tests").status, SCORED)


class RigorAndRankTests(SimpleTestCase):
    def test_rigor_counts_all_course_types_and_caps(self):
        f = factor(score_profile(profile(ap_courses=3, ib_courses=0, honors_courses=3)), "rigor")
        self.assertAlmostEqual(f.score, 0.5)
        self.assertEqual(factor(score_profile(profile(ap_courses=20)), "rigor").score, 1.0)
        self.assertEqual(factor(score_profile(profile(ap_courses=0)), "rigor").score, 0.0)  # entered 0 is real
        self.assertEqual(factor(score_profile(profile()), "rigor").status, MISSING)

    def test_rank(self):
        self.assertEqual(factor(score_profile(profile(class_rank=1, class_size=300)), "rank").score, 1.0)
        self.assertAlmostEqual(factor(score_profile(profile(class_rank=151, class_size=300)), "rank").score, 0.5)
        self.assertEqual(factor(score_profile(profile(class_rank=5)), "rank").status, MISSING)
        self.assertEqual(factor(score_profile(profile(school_does_not_rank=True)), "rank").status, EXCLUDED)


class ActivityHonorTests(SimpleTestCase):
    def test_activity_depth_uses_years_and_hours_only(self):
        deep = Activity(name="Robotics", years=4, hours_per_week=10)
        light = Activity(name="Robotics", description="x" * 150, role="President of everything")
        self.assertEqual(ps._activity_depth(deep), 1.0)
        self.assertAlmostEqual(ps._activity_depth(light), 0.4)  # text and titles add nothing

    def test_activities_have_diminishing_returns(self):
        deep = [Activity(name=f"A{i}", years=4, hours_per_week=10) for i in range(6)]
        expected = [0.35, 0.60, 0.80, 0.92, 1.0, 1.0]  # a sixth adds nothing
        for n, want in enumerate(expected, start=1):
            with self.subTest(n=n):
                f = factor(score_profile(profile(), activities=deep[:n], honors=[]), "activities")
                self.assertAlmostEqual(f.score, want)

    def test_strongest_activity_takes_the_biggest_slot(self):
        acts = [Activity(name="light"), Activity(name="deep", years=4, hours_per_week=10)]
        f = factor(score_profile(profile(), activities=acts, honors=[]), "activities")
        self.assertAlmostEqual(f.score, 0.35 * 1.0 + 0.25 * 0.4)

    def test_honors_by_level(self):
        honors = [Honor(title="a", level=HonorLevel.NATIONAL), Honor(title="b", level=HonorLevel.STATE),
                  Honor(title="c", level=HonorLevel.SCHOOL), Honor(title="d", level=HonorLevel.SCHOOL)]
        f = factor(score_profile(profile(), activities=[], honors=honors), "honors")
        self.assertAlmostEqual(f.score, 0.5 * 0.85 + 0.3 * 0.6 + 0.2 * 0.2)  # best three only
        self.assertIn("national", f.detail)
        top = [Honor(title=str(i), level=HonorLevel.INTERNATIONAL) for i in range(3)]
        self.assertEqual(factor(score_profile(profile(), activities=[], honors=top), "honors").score, 1.0)
        one = factor(score_profile(profile(), activities=[], honors=top[:1]), "honors")
        self.assertAlmostEqual(one.score, 0.5)
        self.assertEqual(factor(score_profile(profile(), activities=[], honors=[]), "honors").status, MISSING)


class TotalTests(SimpleTestCase):
    def test_empty_profile_has_no_score(self):
        result = score_profile(profile())
        self.assertIsNone(result.score)
        self.assertEqual(result.coverage, 0.0)
        self.assertEqual(len(result.missing), len(WEIGHTS))

    def test_weighted_total_and_full_coverage(self):
        acts = [Activity(name=f"A{i}", years=4, hours_per_week=10) for i in range(5)]
        hons = [Honor(title=str(i), level=HonorLevel.INTERNATIONAL) for i in range(3)]
        p = profile(gpa_unweighted=Decimal("3.00"), sat_total=1600, ap_courses=12, class_rank=1, class_size=100)
        result = score_profile(p, acts, hons)
        # GPA 0.5 * 30 = 15, everything else full = 70 -> 85
        self.assertEqual(result.score, 85)
        self.assertEqual(result.coverage, 1.0)
        self.assertFalse(result.is_provisional)

    def test_missing_rescales_instead_of_counting_zero(self):
        result = score_profile(profile(gpa_unweighted=Decimal("4.00"), ap_courses=6))
        # Core covers 45 of 75 (>= half), so empty activities and honors count as 0; tests and rank stay missing.
        # (30 * 1 + 15 * 0.5 + 15 * 0 + 10 * 0) / 70 = 54
        self.assertEqual(result.score, 54)
        self.assertEqual({f.key for f in result.missing}, {"tests", "rank"})
        self.assertEqual(factor(result, "activities").score, 0.0)

    def test_empty_lists_stay_missing_while_the_profile_is_just_started(self):
        result = score_profile(profile(gpa_unweighted=Decimal("4.00")))  # core: 30 of 75, under half
        self.assertEqual(result.score, 100)
        self.assertTrue(result.is_provisional)
        self.assertEqual(factor(result, "activities").status, MISSING)
        self.assertEqual(factor(result, "honors").status, MISSING)

    def test_once_filled_in_adding_activities_or_honors_never_lowers_the_score(self):
        base = profile(gpa_unweighted=Decimal("4.00"), sat_total=1600, ap_courses=12)
        acts = [Activity(name="name only")] + [Activity(name=f"A{i}", years=4, hours_per_week=10) for i in range(5)]
        last = score_profile(base, [], []).score
        for n in range(1, len(acts) + 1):
            now = score_profile(base, acts[:n], []).score
            self.assertGreaterEqual(now, last, f"adding activity {n} lowered the score")
            last = now
        hons = [Honor(title="s", level=HonorLevel.SCHOOL), Honor(title="n", level=HonorLevel.NATIONAL)]
        self.assertGreater(score_profile(base, acts, hons[:1]).score, score_profile(base, acts, []).score)
        self.assertGreater(score_profile(base, acts, hons).score, score_profile(base, acts, hons[:1]).score)

    def test_excluded_core_factors_count_toward_the_filled_in_rule(self):
        p = profile(gpa_unweighted=Decimal("4.00"), test_optional=True, school_does_not_rank=True)
        result = score_profile(p)  # core applicable 45 (GPA + rigor), scored 30 >= 22.5
        self.assertEqual(factor(result, "activities").status, SCORED)
        self.assertEqual(factor(result, "activities").score, 0.0)

    def test_excluded_factors_do_not_lower_coverage(self):
        p = profile(gpa_unweighted=Decimal("4.00"), test_optional=True, school_does_not_rank=True, ap_courses=12)
        result = score_profile(p, [Activity(name="a", years=4, hours_per_week=10)] * 5,
                               [Honor(title="h", level=HonorLevel.INTERNATIONAL)] * 3)
        self.assertEqual(result.coverage, 1.0)
        self.assertEqual(result.score, 100)

    def test_provisional_when_little_is_known(self):
        result = score_profile(profile(sat_total=1600))
        self.assertTrue(result.is_provisional)

    def test_always_between_0_and_100(self):
        low = profile(gpa_unweighted=Decimal("0.00"), sat_total=400, act_composite=1, ap_courses=0,
                      class_rank=500, class_size=500)
        high = profile(gpa_unweighted=Decimal("4.00"), gpa_weighted=Decimal("6.00"), sat_total=1600)
        for p in (low, high):
            s = score_profile(p).score
            self.assertGreaterEqual(s, 0)
            self.assertLessEqual(s, 100)

    def test_as_dict(self):
        d = score_profile(profile(gpa_unweighted=Decimal("4.00"))).as_dict()
        self.assertEqual(d["score"], 100)
        self.assertEqual(d["factors"]["gpa"], {"score": 1.0, "weight": 30, "status": SCORED})
        self.assertEqual(d["factors"]["tests"]["status"], MISSING)


class ProfilePageTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("s@example.com", "s@example.com", "pw-not-used-123")
        self.client.force_login(self.user)

    def test_saved_profile_reads_its_own_rows(self):
        p = AcademicProfile.objects.create(user=self.user, gpa_unweighted=Decimal("3.50"))
        Activity.objects.create(profile=p, name="Robotics", years=4, hours_per_week=10)
        Honor.objects.create(profile=p, title="Prize", level=HonorLevel.NATIONAL)
        result = score_profile(p)
        self.assertEqual(factor(result, "activities").status, SCORED)
        self.assertEqual(factor(result, "honors").status, SCORED)

    def test_profile_page_shows_score_and_breakdown(self):
        AcademicProfile.objects.create(user=self.user, gpa_unweighted=Decimal("4.00"), sat_total=1000)
        response = self.client.get(reverse("profile"))
        # (30 * 1 + 20 * 0.5 + 15 * 0 + 10 * 0) / 75 = 53: core covers 50 of 75, so no activities/honors count as 0
        self.assertContains(response, "Profile strength")
        self.assertContains(response, '<b class="num">53</b>', html=False)
        self.assertContains(response, "not your chance of admission")
        self.assertContains(response, "No class rank yet")
        self.assertContains(response, "None listed, so this counts as 0")
        self.assertEqual(response.context["strength"].score, 53)

    def test_empty_profile_page_explains_how_to_get_a_score(self):
        AcademicProfile.objects.create(user=self.user)
        self.assertContains(self.client.get(reverse("profile")), "Add grades or tests to see a score")
