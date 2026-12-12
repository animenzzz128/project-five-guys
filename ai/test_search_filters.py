"""City, SAT, degree type, out-of-state tuition, debt and retention in the one-sentence search (#104).

No real model: replies are written by hand, as the model would send them.
"""

import jsonschema
from django.test import SimpleTestCase

from ai.search import SAT_WINDOW, SCHEMA, normalize, relax

ALL = {"CT", "MA", "NY", "CA", "MN", "TX"}
CITIES = {("new haven", "CT"): "New Haven", ("saint paul", "MN"): "Saint Paul", ("boston", "MA"): "Boston"}
LOOKUPS = {"find_school": lambda name: [], "find_majors": lambda keyword: [], "traits_loaded": lambda: True,
           "find_city": lambda city, state: CITIES.get((city.lower(), state))}


def run(**must):
    reply = {"intent": "search", "must": must}
    jsonschema.validate(reply, SCHEMA)
    return normalize(reply, ALL, **LOOKUPS)


def reasons(notes):
    return {note["phrase"]: note["reason"] for note in notes}


class CityTests(SimpleTestCase):
    def test_a_known_city_becomes_a_city_filter_in_the_datas_spelling(self):
        self.assertEqual(run(cities=[{"city": "new haven", "state": "ct"}]), ({"city": ["New Haven, CT"]}, []))

    def test_the_citys_own_state_is_not_also_a_state_filter(self):
        # "New Haven, CT" plus state CT would widen the list to all of Connecticut.
        params, _ = run(cities=[{"city": "New Haven", "state": "CT"}], states=["CT", "NY"])
        self.assertEqual(params, {"state": ["NY"], "city": ["New Haven, CT"]})

    def test_a_metro_area_is_several_cities(self):
        params, _ = run(cities=[{"city": "Boston", "state": "MA"}, {"city": "Saint Paul", "state": "MN"}])
        self.assertEqual(params["city"], ["Boston, MA", "Saint Paul, MN"])

    def test_a_city_with_no_colleges_in_our_data_falls_back_to_its_state(self):
        params, notes = run(cities=[{"city": "Austin", "state": "TX"}])
        self.assertEqual(params, {"state": ["TX"]})
        self.assertIn("so the search covers TX", reasons(notes)["Austin, TX"])

    def test_a_city_in_an_unknown_state_is_dropped_with_a_note(self):
        params, notes = run(cities=[{"city": "Gotham", "state": "ZZ"}])
        self.assertEqual(params, {})
        self.assertIn("Gotham, ZZ", reasons(notes))


class FigureTests(SimpleTestCase):
    def test_the_students_own_sat_becomes_a_range_around_it(self):
        params, _ = run(sat_score=1350)
        self.assertEqual(params, {"sat_min": str(1350 - SAT_WINDOW), "sat_max": str(1350 + SAT_WINDOW)})

    def test_the_range_stays_on_the_sat_scale(self):
        self.assertEqual(run(sat_score=1580)[0], {"sat_min": str(1580 - SAT_WINDOW), "sat_max": "1600"})

    def test_a_stated_sat_limit_wins_over_the_students_score(self):
        self.assertEqual(run(sat_score=1350, sat_max=1300)[0], {"sat_max": "1300"})

    def test_sat_min_above_max_is_not_applied(self):
        params, notes = run(sat_min=1400, sat_max=1200)
        self.assertEqual(params, {})
        self.assertEqual(len(notes), 1)

    def test_an_act_sized_number_is_not_an_sat_score(self):
        params, notes = run(sat_score=32)
        self.assertEqual(params, {})
        self.assertEqual(len(notes), 1)

    def test_degree_tuition_debt_and_retention(self):
        params, _ = run(degree="associate", max_tuition_oos=30000, max_debt=20000, min_retention=0.85)
        self.assertEqual(params, {"degree": "associate", "max_tuition_oos": "30000", "max_debt": "20000",
                                  "min_retention": "0.85"})


class RelaxTests(SimpleTestCase):
    def test_a_city_widens_to_its_state_before_the_state_widens_to_its_region(self):
        seen = []

        def count(params):
            seen.append(params)
            return 4 if params.get("state") == ["CT"] and "city" not in params else 0

        params, notes = relax({"city": ["New Haven, CT"]}, count)
        self.assertEqual(params, {"state": ["CT"]})
        self.assertIn("New Haven, CT", reasons(notes))

    def test_new_limits_relax_into_their_preferences(self):
        def count(params):
            return 0 if {"max_debt", "min_retention", "max_tuition_oos"} & set(params) else 2

        params, _ = relax({"max_debt": "10000", "min_retention": "0.95", "max_tuition_oos": "20000"}, count)
        self.assertEqual(sorted(params["prefer"]), ["high_retention:3", "low_cost:3", "low_debt:3"])

    def test_degree_type_never_relaxes(self):
        params = {"degree": "associate"}
        self.assertEqual(relax(params, lambda p: 0), (params, []))
