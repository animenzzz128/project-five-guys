import jsonschema
from django.test import SimpleTestCase

from ai.search import MAX_SIZE, MAX_TUITION, SCHEMA, find_school, normalize, relax
from ai.test_rag import Schools

ALL = {"CT", "MA", "NY", "CA", "MI"}
NO_SCHOOL = {"find_school": lambda name: [], "find_majors": lambda keyword: [], "traits_loaded": lambda: True}


def reasons(notes):
    return {note["phrase"]: note["reason"] for note in notes}


def must(**fields):
    return {"intent": "search", "must": fields}


def run(reply, **lookups):
    return normalize(reply, ALL, **{**NO_SCHOOL, **lookups})


class MustTests(SimpleTestCase):
    def test_maps_must_fields_to_college_list_params(self):
        params, notes = run({
            "intent": "search", "name_query": " Michigan ",
            "must": {"states": ["mi", "CT"], "control": "public", "max_tuition": 30000, "size_min": 2000,
                     "size_max": 15000, "max_cost": 40000, "min_earnings": 70000, "min_admit": 0.3,
                     "max_admit": 1.7, "min_completion": 0.65},
            "unsupported": [],
        })
        self.assertEqual(params, {"q": "Michigan", "state": ["MI", "CT"], "ownership": "1", "tuition_max": "30000",
                                  "max_cost": "40000", "min_earnings": "70000", "size_min": "2000",
                                  "size_max": "15000", "min_admit": "0.3", "max_admit": "1", "min_completion": "0.65"})
        self.assertEqual(notes, [])

    def test_private_means_private_nonprofit(self):
        self.assertEqual(run(must(control="private"))[0], {"ownership": "2"})

    def test_empty_and_null_values_are_dropped(self):
        empty = {"intent": "search", "name_query": "  ", "must": {"states": [], "control": None, "max_tuition": None},
                 "prefer": None, "majors": None}
        self.assertEqual(run(empty), ({}, []))
        self.assertEqual(run({"must": None}), ({}, []))

    def test_invalid_state_codes_are_dropped(self):
        self.assertEqual(run(must(states=["CT", "ZZ", "PR", "ct"])), ({"state": ["CT"]}, []))

    def test_valid_state_without_colleges_in_our_data_is_noted(self):
        params, notes = run(must(states=["CT", "TX"]))
        self.assertEqual(params, {"state": ["CT"]})
        self.assertIn("TX", reasons(notes))

    def test_regions_expand_to_states_with_colleges(self):
        params, notes = run(must(regions=["northeast", "pacific"], states=["NY"]))
        self.assertEqual((params, notes), ({"state": ["NY", "CT", "MA", "CA"]}, []))

    def test_numbers_are_clamped(self):
        params, _ = run(must(max_tuition=900000, size_min=-5, size_max=10 ** 9))
        self.assertEqual(params, {"tuition_max": str(MAX_TUITION), "size_min": "0", "size_max": str(MAX_SIZE)})

    def test_float_numbers_become_whole_dollars(self):
        self.assertEqual(run(must(max_tuition=45000.0))[0], {"tuition_max": "45000"})

    def test_min_above_max_drops_both_with_a_note(self):
        params, notes = run(must(size_min=20000, size_max=5000, max_tuition=10000))
        self.assertEqual(params, {"tuition_max": "10000"})
        self.assertIn("size", notes[0]["reason"])
        params, notes = run(must(min_admit=0.6, max_admit=0.2))
        self.assertEqual(params, {})
        self.assertIn("admission rate", notes[0]["reason"])

    def test_name_query_is_truncated_to_the_form_limit(self):
        self.assertEqual(len(run({"name_query": "x" * 400})[0]["q"]), 255)


class PreferTests(SimpleTestCase):
    def test_preferences_become_weighted_params_not_filters(self):
        params, notes = run({"prefer": [{"factor": "low_cost", "weight": 2}, {"factor": "high_earnings"},
                                        {"factor": "small", "weight": 7}, {"factor": "low_cost", "weight": 1}]})
        self.assertEqual(params, {"prefer": ["low_cost:2", "high_earnings:1", "small:3"]})
        self.assertEqual(notes, [])


class MajorTests(SimpleTestCase):
    def test_known_majors_become_params_and_unknown_become_notes(self):
        found = {"computer science": [("1107", "Computer Science")], "nursing": [("5138", "Registered Nursing")]}
        params, notes = run({"majors": ["Computer  Science", "nursing", "computer science", "dragon taming"]},
                            find_majors=lambda keyword: found.get(keyword, []))
        self.assertEqual(params, {"major": ["computer science", "nursing"]})
        self.assertEqual(notes, [{"phrase": "major: dragon taming",
                                  "reason": "No bachelor's program by that name in our data"}])

    def test_at_most_three_majors(self):
        params, _ = run({"majors": ["a", "b", "c", "d"]}, find_majors=lambda keyword: [("1", keyword)])
        self.assertEqual(params, {"major": ["a", "b", "c"]})


class SimilarTests(SimpleTestCase):
    def test_found_once_becomes_a_unitid(self):
        reply = {"intent": "similar", "similar_to_name": "Yale University"}
        self.assertEqual(run(reply, find_school=lambda name: [130794]), ({"similar_to": "130794"}, []))

    def test_not_found_is_a_note(self):
        params, notes = run({"similar_to_name": "Hogwarts"})
        self.assertEqual(params, {})
        self.assertEqual(notes, [{"phrase": "like Hogwarts", "reason": "No college by that name in our data"}])

    def test_ambiguous_is_a_note(self):
        params, notes = run({"similar_to_name": "Westminster College"}, find_school=lambda name: [1, 2])
        self.assertEqual(params, {})
        self.assertEqual(notes[0]["reason"], "Several colleges have that name")


class FindSchoolTests(Schools):
    """The "like X" school is found the way Ask AI finds one (#87), not only by its exact official name."""

    def test_short_names_and_names_without_the_campus_are_found(self):
        self.assertEqual(find_school("UCLA"), [110662])
        self.assertEqual(find_school("University of Michigan"), [500001])
        self.assertEqual(find_school("bowdoin"), [500003])

    def test_a_name_several_colleges_share_is_ambiguous(self):
        self.assertEqual(find_school("Michigan"), [500001, 500002])

    def test_an_unknown_name_finds_nothing(self):
        self.assertEqual(find_school("Hogwarts"), [])


class NameLookupTests(SimpleTestCase):
    def test_a_short_name_searches_the_full_name(self):
        params, _ = run({"intent": "name_lookup", "name_query": "MIT"})
        self.assertEqual(params, {"q": "Massachusetts Institute of Technology"})

    def test_other_names_are_searched_as_typed(self):
        params, _ = run({"intent": "name_lookup", "name_query": "Bowdoin"})
        self.assertEqual(params, {"q": "Bowdoin"})


class UnsupportedTests(SimpleTestCase):
    def test_llm_unsupported_wishes_are_kept(self):
        _, notes = run({"unsupported": [{"phrase": "great dorms", "reason": "No housing data"}]})
        self.assertEqual(notes, [{"phrase": "great dorms", "reason": "No housing data"}])


class SchemaTests(SimpleTestCase):
    def test_null_lists_and_objects_are_valid(self):
        reply = {"intent": None, "must": {"regions": None, "states": None, "control": None}, "prefer": None,
                 "majors": None, "unsupported": None}
        jsonschema.validate(reply, SCHEMA)
        self.assertEqual(run(reply), ({}, []))

    def test_flat_v1_fields_are_rejected(self):
        with self.assertRaises(jsonschema.ValidationError):
            jsonschema.validate({"states": ["CT"]}, SCHEMA)

    def test_schema_factors_match_the_ranking_factors(self):
        from core.ranking import FACTORS

        # Not an enum (#44: one invented factor used to fail the whole sentence); the prompt still lists them.
        described = SCHEMA["properties"]["prefer"]["items"]["properties"]["factor"]["description"]
        listed = described.removeprefix("One of: ").partition(".")[0].split(", ")
        self.assertEqual(set(listed), set(FACTORS))


class RelaxTests(SimpleTestCase):
    """Zero-result relaxation: loosen in a fixed order until something matches."""

    def counter(self, matches_when):
        seen = []

        def count(params):
            seen.append(params)
            return 1 if matches_when(params) else 0
        return count, seen

    def test_params_with_results_are_untouched(self):
        params = {"state": ["CA"], "max_cost": "40000"}
        self.assertEqual(relax(params, lambda p: 3), (params, []))

    def test_size_relaxes_first_and_becomes_a_preference(self):
        count, _ = self.counter(lambda p: "size_max" not in p)
        params, notes = relax({"state": ["CA"], "size_max": "5000", "max_cost": "40000"}, count)
        self.assertEqual(params, {"state": ["CA"], "max_cost": "40000", "prefer": ["small:3"]})
        self.assertEqual(len(notes), 1)
        self.assertTrue(notes[0]["relaxed"])
        self.assertEqual(notes[0]["phrase"], "at most 5,000 students")

    def test_a_range_is_dropped_without_a_preference(self):
        count, _ = self.counter(lambda p: "size_min" not in p)
        params, notes = relax({"size_min": "5000", "size_max": "15000"}, count)
        self.assertEqual(params, {})
        self.assertEqual(len(notes), 2)

    def test_cost_becomes_low_cost_and_keeps_existing_preferences(self):
        count, seen = self.counter(lambda p: "max_cost" not in p)
        params, notes = relax({"max_cost": "40000", "prefer": ["high_earnings:2"]}, count)
        self.assertEqual(params["prefer"], ["high_earnings:2", "low_cost:3"])
        self.assertIn("total cost under $40,000", notes[0]["phrase"])
        self.assertIn("lower cost", notes[0]["reason"])

    def test_states_widen_to_their_region_last(self):
        count, _ = self.counter(lambda p: "MA" in p.get("state", []))
        params, notes = relax({"state": ["VT"], "max_admit": "0.1"}, count)
        self.assertEqual(params["prefer"], ["selective:3"])
        self.assertEqual(params["state"], ["CT", "MA", "ME", "NH", "RI", "VT"])
        self.assertIn("New England", notes[-1]["reason"])

    def test_name_type_and_majors_never_relax(self):
        params = {"q": "Nowhere", "ownership": "1", "major": ["nursing"]}
        self.assertEqual(relax(params, lambda p: 0), (params, []))


class ClarifySchemaTests(SimpleTestCase):
    def test_clarify_is_optional_and_bounded(self):
        jsonschema.validate({"intent": "search", "clarify": None}, SCHEMA)
        jsonschema.validate({"intent": "search", "clarify": {"question": "What matters most?",
                                                              "suggestions": ["a", "b"]}}, SCHEMA)
        with self.assertRaises(jsonschema.ValidationError):
            jsonschema.validate({"clarify": {"question": "?", "suggestions": ["a", "b", "c", "d"]}}, SCHEMA)


class RelaxGivesUpTests(SimpleTestCase):
    def test_nothing_matches_even_loosened_returns_the_original(self):
        params = {"size_min": "5000", "tuition_max": "20000", "state": ["CA"], "major": ["nursing"]}
        self.assertEqual(relax(params, lambda p: 0), (params, []))

    def test_invalid_params_are_left_to_the_list(self):
        params = {"size_max": "abc"}
        self.assertEqual(relax(params, lambda p: None), (params, []))

    def test_invalid_after_loosening_returns_the_original(self):
        params = {"max_cost": "40000"}
        self.assertEqual(relax(params, lambda p: 0 if p is params else None), (params, []))

class TagTests(SimpleTestCase):
    def test_tags_become_a_tag_filter(self):
        params, notes = run(must(tags=["liberal_arts", "rural", "liberal_arts"]))
        self.assertEqual((params, notes), ({"tag": ["liberal_arts", "rural"]}, []))

    def test_tags_are_noted_when_traits_are_not_loaded(self):
        params, notes = run(must(tags=["hbcu"]), traits_loaded=lambda: False)
        self.assertEqual(params, {})
        self.assertEqual(reasons(notes), {"HBCU": "This trait is not loaded in our data yet"})

    def test_schema_rejects_unknown_tags(self):
        jsonschema.validate(must(tags=["city", "hbcu"]), SCHEMA)
        with self.assertRaises(jsonschema.ValidationError):
            jsonschema.validate(must(tags=["beach"]), SCHEMA)


class TagRelaxAndSyncTests(SimpleTestCase):
    def test_schema_tags_match_core_tags(self):
        from core.tags import TAGS
        enum = SCHEMA["properties"]["must"]["properties"]["tags"]["items"]["enum"]
        self.assertEqual(set(enum), set(TAGS))

    def test_contradicting_religion_tags_are_dropped_with_a_note(self):
        params, notes = run(must(tags=["religious", "not_religious", "city"]))
        self.assertEqual(params, {"tag": ["city"]})
        self.assertIn("religious and not religious", reasons(notes))

    def test_tags_relax_last(self):
        params, notes = relax({"state": ["MA"], "tag": ["hbcu"]}, lambda p: 0 if "tag" in p else 2)
        self.assertEqual(params, {"state": ["CT", "MA", "ME", "NH", "RI", "VT"]})
        self.assertEqual(notes[-1]["phrase"], "HBCU")
