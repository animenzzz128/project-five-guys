"""City, SAT, degree type, out-of-state tuition, debt and retention filters on /colleges/ (#104)."""

from decimal import Decimal

from django.test import TestCase

from core.colleges import CollegeFilters, filter_form, must_reasons
from core.models import Institution

B, A, C = (Institution.PredominantDegree.BACHELOR, Institution.PredominantDegree.ASSOCIATE,
           Institution.PredominantDegree.CERTIFICATE)
# unitid, name, city, state, degree, sat, out-of-state tuition, debt, retention
ROWS = [
    (1, "Elm University", "New Haven", "CT", B, 1500, 65000, 13000, "0.9900"),
    (2, "Harbor State", "New Haven", "CT", B, 1050, 25000, 22000, "0.7500"),
    (3, "Gateway Community College", "New Haven", "CT", A, None, 9000, 8000, "0.6000"),
    (4, "Bay College", "Boston", "MA", B, 1350, 60000, 18000, "0.9500"),
    (5, "Cape Institute", "Hartford", "CT", C, None, None, None, None),  # reports almost nothing
    (6, "Lake University", "Portland", "OR", B, 1250, 45000, 25000, "0.8500"),
    (7, "Pine College", "Portland", "ME", B, 1200, 50000, 27000, "0.8000"),  # same city name, other state
    (8, "River College", "Saint Louis", "MO", B, None, None, None, None),
    (9, "Arch University", "St. Louis", "MO", B, None, None, None, None),  # the data spells it both ways
]


class MoreFilterTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        for unit, name, city, state, degree, sat, oos, debt, retention in ROWS:
            Institution.objects.create(
                unitid=unit, name=name, city=city, state=state, ownership=1, enrollment_undergrad=1000 * unit,
                predominant_degree=degree, sat_average=sat, tuition_out_of_state=oos, median_debt=debt,
                retention_rate=retention and Decimal(retention), data_release="Federal",
            )

    def ids(self, params):
        response = self.client.get("/colleges/", params)
        self.assertEqual(response.status_code, 200)
        return {school.unitid for school in response.context["page"]}

    def chips(self, params):
        response = self.client.get("/colleges/", params)
        return [chip["label"] for chip in response.context["form"].active_filters()]

    def test_city_needs_its_state(self):
        self.assertEqual(self.ids({"city": "New Haven, CT"}), {1, 2, 3})
        self.assertEqual(self.ids({"city": "portland, me"}), {7})  # case is ignored, the state still counts

    def test_saint_and_st_spellings_match_each_other(self):
        self.assertEqual(self.ids({"city": "St Louis, MO"}), {8, 9})
        self.assertEqual(self.ids({"city": "Saint Louis, MO"}), {8, 9})

    def test_several_cities_and_states_are_any_of(self):
        self.assertEqual(self.ids({"city": ["Boston, MA", "Portland, OR"]}), {4, 6})
        # A place list: a state or a city, like "Boston or anywhere in Maine".
        self.assertEqual(self.ids({"city": "Boston, MA", "state": "ME"}), {4, 7})

    def test_a_city_without_a_state_is_an_error(self):
        response = self.client.get("/colleges/", {"city": "New Haven"})
        self.assertEqual(list(response.context["page"]), [])
        self.assertContains(response, "City, ST")

    def test_sat_range_skips_schools_without_an_average(self):
        self.assertEqual(self.ids({"sat_min": "1250", "sat_max": "1450"}), {4, 6})
        self.assertEqual(self.ids({"sat_max": "1100"}), {2})

    def test_sat_min_above_max_is_an_error(self):
        response = self.client.get("/colleges/", {"sat_min": "1400", "sat_max": "1200"})
        self.assertEqual(list(response.context["page"]), [])
        self.assertContains(response, "at least as large")

    def test_sat_outside_the_scale_is_an_error(self):
        self.assertFalse(CollegeFilters({"sat_min": "300"}).is_valid())
        self.assertFalse(CollegeFilters({"sat_max": "1700"}).is_valid())

    def test_degree_type(self):
        self.assertEqual(self.ids({"degree": "bachelor"}), {1, 2, 4, 6, 7, 8, 9})
        self.assertEqual(self.ids({"degree": "associate"}), {3})
        self.assertFalse(CollegeFilters({"degree": "phd"}).is_valid())

    def test_out_of_state_tuition_debt_and_retention(self):
        self.assertEqual(self.ids({"max_tuition_oos": "30000"}), {2, 3})
        self.assertEqual(self.ids({"max_debt": "15000"}), {1, 3})
        self.assertEqual(self.ids({"min_retention": "0.9"}), {1, 4})
        self.assertNotIn(5, self.ids({"max_debt": "1000000"}))  # missing debt is never treated as 0

    def test_each_filter_has_a_removable_chip(self):
        params = {"city": ["New Haven, CT", "Boston, MA"], "sat_min": "1250", "sat_max": "1450",
                  "degree": "bachelor", "max_tuition_oos": "70000", "max_debt": "30000", "min_retention": "0.5"}
        self.assertEqual(self.chips(params), [
            "City: New Haven, CT", "City: Boston, MA", "Mainly bachelor's degrees",
            "SAT ≥ 1,250 (schools reporting SAT)",
            "SAT ≤ 1,450 (schools reporting SAT)", "Out-of-state tuition ≤ $70,000", "Median debt ≤ $30,000",
            "Retention ≥ 50%",
        ])
        response = self.client.get("/colleges/", params)
        city_chip = response.context["form"].active_filters()[0]
        self.assertIn("city=Boston%2C+MA", city_chip["query"])
        self.assertNotIn("New+Haven", city_chip["query"])

    def test_reasons_name_the_city_and_figures(self):
        school = Institution.objects.get(unitid=4)
        form = filter_form({"city": "Boston, MA", "sat_min": "1250", "max_debt": "20000"}, Institution.objects)
        self.assertTrue(form.is_valid())
        self.assertEqual(must_reasons(school, form.cleaned_data),
                         ["In Boston, MA", "SAT average 1,350", "Median debt $18,000 ≤ $20,000"])

    def test_nothing_matches_offers_dropping_the_city(self):
        response = self.client.get("/colleges/", {"city": "New Haven, CT", "sat_min": "1550"})
        self.assertEqual(list(response.context["page"]), [])
        labels = [suggestion["label"] for suggestion in response.context["relax"]]
        self.assertIn("SAT ≥ 1,550 (schools reporting SAT)", labels)
