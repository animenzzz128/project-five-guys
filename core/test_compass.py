"""A school's shape, colour and plain-language answers (core/compass.py, #57)."""

from django.contrib.auth import get_user_model
from django.test import RequestFactory, TestCase
from django.urls import reverse

from accounts.models import AcademicProfile
from core import compass
from core.models import Institution

RELEASE = "2026"


def school(unitid, **fields):
    fields.setdefault("name", f"School {unitid}")
    return Institution.objects.create(unitid=unitid, data_release=RELEASE, **fields)


class StandingTests(TestCase):
    def setUp(self):
        self.schools = [school(i, state="CT", admission_rate=rate, cost_attendance=cost, enrollment_undergrad=size)
                        for i, (rate, cost, size) in enumerate(
                            [("0.05", 90000, 6000), ("0.30", 60000, 900), ("0.50", 40000, 12000),
                             ("0.70", 30000, 30000), ("0.95", 15000, 2500)], start=1)]

    def test_a_figure_is_placed_among_all_schools(self):
        hardest, easiest = self.schools[0], self.schools[-1]
        self.assertEqual(compass.standing(hardest, "selective"), 1.0)  # lower admit rate = harder
        self.assertEqual(compass.standing(easiest, "selective"), 0.0)
        self.assertEqual(compass.standing(hardest, "cost"), 1.0)
        self.assertEqual(compass.standing(self.schools[2], "cost"), 0.5)

    def test_words_come_before_numbers(self):
        rows = {row["key"]: row for row in compass.profile(self.schools[0])}
        self.assertEqual(rows["selective"]["word"], "Very hard to get in")
        self.assertEqual(rows["selective"]["compare"], "Harder to get into than 99% of colleges")
        self.assertEqual(rows["selective"]["figure"], "admits 5%")
        self.assertEqual(rows["cost"]["word"], "Very expensive")

    def test_size_words_describe_the_school_not_its_rank(self):
        words = [next(r for r in compass.profile(s) if r["key"] == "size")["word"] for s in self.schools]
        self.assertEqual(words, ["Mid-sized", "Tiny", "Large", "Very large", "Small"])

    def test_missing_figure_says_not_reported_and_never_zero(self):
        rows = {row["key"]: row for row in compass.profile(self.schools[0])}
        self.assertEqual(rows["earnings"]["word"], "Not reported")
        self.assertEqual(rows["earnings"]["level"], 0)
        self.assertEqual(rows["graduation"]["figure"], "")

    def test_shape_has_five_corners_and_marks_missing_ones(self):
        points, missing = compass.shape_points(self.schools[0])
        self.assertEqual(len(points), 5)
        self.assertEqual(missing, ["earnings", "graduation"])
        self.assertEqual(points[0], (0.0, -46.0))  # most selective: the top corner is fully out

    def test_benchmarks_follow_the_data(self):
        self.assertEqual(compass.standing(self.schools[2], "selective"), 0.5)
        school(99, admission_rate="0.01")
        self.assertLess(compass.standing(self.schools[2], "selective"), 0.5)


class BenchmarksPerRequestTests(TestCase):
    """The "has the data changed?" check runs once per request, not once per card (#86)."""

    def stamp_checks(self, url):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        with CaptureQueriesContext(connection) as queries:
            self.assertEqual(self.client.get(url).status_code, 200)
        return sum("MAX(" in q["sql"] and "COUNT(" in q["sql"] for q in queries.captured_queries)

    def test_one_check_per_page_however_many_cards(self):
        for i in range(30):
            school(i + 1, state="CT", admission_rate="0.5", enrollment_undergrad=1000 + i)
        self.assertEqual(self.stamp_checks(reverse("colleges")), 1)
        self.assertEqual(self.stamp_checks(reverse("home")), 1)

    def test_next_request_still_sees_new_data(self):
        school(1, admission_rate="0.50", enrollment_undergrad=1000)
        school(2, admission_rate="0.90", enrollment_undergrad=1000)
        self.client.get(reverse("colleges"))
        self.assertEqual(compass.benchmarks()["selective"], [0.5, 0.9])
        school(3, admission_rate="0.10", enrollment_undergrad=1000)
        self.client.get(reverse("colleges"))
        self.assertEqual(compass.benchmarks()["selective"], [0.1, 0.5, 0.9])


class ChancesTests(TestCase):
    def who(self, **changes):
        return {**compass.NOBODY, **changes}

    def test_without_a_score_it_says_how_many_get_in(self):
        row = compass.chances(school(1, admission_rate="0.04"))
        self.assertEqual(row["word"], "Very few get in")
        self.assertEqual(row["figure"], "admits 1 in 25")
        self.assertFalse(row["personal"])
        self.assertEqual(row["hint"], "signup")
        self.assertEqual(compass.chances(school(2, admission_rate="0.04"), self.who(signed_in=True))["hint"], "profile")

    def test_with_a_score_it_says_reach_target_or_likely(self):
        who = self.who(sat=1400, sat_source="SAT", signed_in=True)
        cases = [("0.80", 1100, "likely"), ("0.50", 1390, "target"), ("0.50", 1550, "reach"),
                 ("0.30", 1300, "target"), ("0.30", 1400, "reach"), ("0.80", 1500, "target")]
        for i, (rate, average, tier) in enumerate(cases, start=10):
            with self.subTest(rate=rate, average=average):
                row = compass.chances(school(i, admission_rate=rate, sat_average=average), who)
                self.assertEqual(row["tier"], tier)
                self.assertTrue(row["personal"])
                self.assertNotIn("%", row["word"])  # never a percentage chance for one person

    def test_the_most_selective_schools_are_a_reach_for_everyone(self):
        row = compass.chances(school(1, admission_rate="0.05", sat_average=1500), self.who(sat=1600, sat_source="SAT"))
        self.assertEqual(row["word"], "A reach for everyone")
        self.assertIn("even top scores are no guarantee", row["compare"])

    def test_the_reason_names_both_numbers(self):
        row = compass.chances(school(1, admission_rate="0.50", sat_average=1300), self.who(sat=1400, sat_source="SAT"))
        self.assertEqual(row["compare"], "Your SAT is 100 points above the average here (1300), and it admits about 5 in 10")

    def test_no_admission_rate_is_not_reported(self):
        self.assertEqual(compass.chances(school(1))["word"], "Not reported")


class CostTests(TestCase):
    def setUp(self):
        self.school = school(1, state="MI", tuition_in_state=17000, tuition_out_of_state=58000, cost_attendance=35000)
        school(2, cost_attendance=20000)

    def cost(self, home):
        return compass.cost(self.school, {**compass.NOBODY, "home": home, "international": home == compass.INTERNATIONAL})

    def test_rate_depends_on_where_the_viewer_is_from(self):
        self.assertEqual(self.cost("MI")["figure"], "$17,000 tuition a year at the in-state rate")
        self.assertEqual(self.cost("CT")["figure"], "$58,000 tuition a year at the out-of-state rate")
        self.assertEqual(self.cost("")["figure"], "$17,000 tuition a year in-state, $58,000 out-of-state")

    def test_international_students_pay_the_out_of_state_rate_and_are_told_about_aid(self):
        row = self.cost(compass.INTERNATIONAL)
        self.assertEqual(row["figure"], "$58,000 tuition a year as an international student")
        self.assertIn("federal aid", row["note"])


class ViewerTests(TestCase):
    def request(self, user=None, **session):
        request = RequestFactory().get("/")
        request.session = session
        request.user = user or type("Anon", (), {"is_authenticated": False})()
        return request

    def test_session_says_where_an_anonymous_visitor_is_from(self):
        self.assertEqual(compass.viewer(self.request(home_state="CT"))["home"], "CT")
        self.assertEqual(compass.viewer(self.request(home_state="nonsense"))["home"], "")
        self.assertTrue(compass.viewer(self.request(home_state="INTL"))["international"])

    def test_profile_supplies_score_and_home(self):
        user = get_user_model().objects.create_user("a@example.com", "a@example.com", "pw-not-used-elsewhere")
        AcademicProfile.objects.create(user=user, act_composite=30, state="NY")
        who = compass.viewer(self.request(user))
        self.assertEqual((who["sat"], who["sat_source"], who["home"]), (1370, "ACT 30", "NY"))

    def test_international_profile_counts_as_international(self):
        user = get_user_model().objects.create_user("b@example.com", "b@example.com", "pw-not-used-elsewhere")
        AcademicProfile.objects.create(user=user, citizenship="international", sat_total=1500)
        self.assertTrue(compass.viewer(self.request(user))["international"])


class PageTests(TestCase):
    def setUp(self):
        self.school = school(1, state="CT", city="New Haven", admission_rate="0.05", sat_average=1500,
                             tuition_in_state=60000, tuition_out_of_state=60000, cost_attendance=90000)
        school(2, state="TX", admission_rate="0.90", cost_attendance=20000)

    def test_college_page_answers_the_five_questions(self):
        response = self.client.get(reverse("college_detail", args=[1]))
        for question, _key in (("Can I get in?", 0), ("What does it cost?", 0), ("Will I finish?", 0),
                               ("What will I earn?", 0), ("How big is it?", 0)):
            self.assertContains(response, question)
        self.assertContains(response, "Very few get in")
        self.assertContains(response, "Add your scores to see where you stand")
        self.assertContains(response, 'class="shape-area"', count=1)
        self.assertContains(response, "shape-dot-none")  # figures this school does not report are drawn hollow

    def test_college_page_answers_for_the_signed_in_student(self):
        user = get_user_model().objects.create_user("a@example.com", "a@example.com", "pw-not-used-elsewhere")
        AcademicProfile.objects.create(user=user, sat_total=1450, state="TX")
        self.client.force_login(user)
        response = self.client.get(reverse("college_detail", args=[1]))
        self.assertContains(response, "A reach for everyone")
        self.assertContains(response, "at the out-of-state rate")
        self.assertNotContains(response, "Add your scores")

    def test_list_rows_have_no_placeholder_tile_or_unexplained_shape(self):
        response = self.client.get(reverse("colleges"))
        self.assertContains(response, 'href="/colleges/1/"')
        self.assertNotContains(response, "tile-school")
        self.assertNotContains(response, 'class="shape-area"')


class ScoreboardTests(TestCase):
    """College search results: four fixed columns, and a default order worth a first look (#57)."""

    def setUp(self):
        school(1, name="Aardvark Tiny", state="TX", enrollment_undergrad=200)
        school(2, name="Big State", state="TX", enrollment_undergrad=40000, admission_rate="0.80",
               cost_attendance=30000, completion_rate_150="0.70", median_earnings_10yr=60000)
        school(3, name="Home College", state="CT", enrollment_undergrad=3000, admission_rate="0.50")

    def names(self, response):
        return [s.name for s in response.context["page"]]

    def test_default_order_is_biggest_first_not_alphabetical(self):
        self.assertEqual(self.names(self.client.get(reverse("colleges"))), ["Big State", "Home College", "Aardvark Tiny"])

    def test_schools_in_the_visitors_state_come_first(self):
        self.client.get(reverse("find"), {"home": "CT"})
        response = self.client.get(reverse("colleges"))
        self.assertEqual(self.names(response), ["Home College", "Big State", "Aardvark Tiny"])
        self.assertContains(response, "Near you first")
        # choosing an order replaces it
        self.assertEqual(self.names(self.client.get(reverse("colleges"), {"sort": "size"}))[0], "Big State")

    def test_every_row_has_the_same_four_columns_even_with_missing_figures(self):
        response = self.client.get(reverse("colleges"))
        html = response.content.decode()
        self.assertEqual(html.count('class="board-cell'), 12)  # 3 schools x 4 columns, none dropped
        self.assertContains(response, 'data-label="Who gets in"', count=3)
        self.assertContains(response, "Not reported")
        self.assertContains(response, "8 in 10 get in")
        self.assertContains(response, "$30k a year")

    def test_new_sort_choices(self):
        school(4, name="Selective U", state="NY", enrollment_undergrad=5000, admission_rate="0.10", completion_rate_150="0.95")
        self.assertEqual(self.names(self.client.get(reverse("colleges"), {"sort": "admit_high"}))[0], "Big State")
        self.assertEqual(self.names(self.client.get(reverse("colleges"), {"sort": "completion"}))[0], "Selective U")
        self.assertEqual(self.names(self.client.get(reverse("colleges"), {"sort": "admit_rate"}))[0], "Selective U")

    def test_states_are_picked_on_a_map_with_full_names(self):
        response = self.client.get(reverse("colleges"), {"state": "CT"})
        html = response.content.decode()
        self.assertEqual(html.count('class="state-tile'), 51)  # 50 states and D.C., each in its place
        self.assertContains(response, 'value="CT" data-name="Connecticut" data-region="1" checked')
        self.assertContains(response, 'value="TX" data-name="Texas" data-region="6"')
        self.assertContains(response, 'value="NY" data-name="New York" data-region="2" disabled')  # no colleges there
        self.assertContains(response, 'data-state-summary>Connecticut<')
        self.assertEqual(self.names(response), ["Home College"])  # and it still filters
