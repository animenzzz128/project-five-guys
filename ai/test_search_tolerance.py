"""search_parse replies the model gets slightly wrong, accepted instead of failing the sentence (#44)."""

import jsonschema
from django.test import SimpleTestCase

from ai.search import SCHEMA
from ai.test_search import run


class NestedMajorsTests(SimpleTestCase):
    def test_majors_nested_in_must_are_used_too(self):
        params, notes = run({"must": {"majors": ["nursing"]}, "majors": ["biology"]},
                            find_majors=lambda keyword: [("51.3801", keyword)])
        self.assertEqual((params, notes), ({"major": ["biology", "nursing"]}, []))
        jsonschema.validate({"must": {"majors": ["nursing"]}}, SCHEMA)

    def test_unknown_preference_factor_is_dropped_not_fatal(self):
        reply = {"prefer": [{"factor": "unsupported"}, {"factor": "low_cost", "weight": 2}]}
        jsonschema.validate(reply, SCHEMA)
        self.assertEqual(run(reply), ({"prefer": ["low_cost:2"]}, []))
