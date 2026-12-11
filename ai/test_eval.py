"""The evaluation harness (#44). Tests never call the real model: runners get `fake_ai` replies."""

import json
import tempfile
from io import StringIO
from pathlib import Path

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase, TestCase

from ai.evals import SUFFIXES, compare
from ai.evals.registry import RUNNERS
from ai.management.commands.ai_eval import EVALS_DIR, load_cases
from ai.models import WebSearchCache
from ai.testing import cited, fake_ai
from core.colleges import LOOKUPS
from core.models import Institution

SRC = "https://www.niche.com/colleges/search/best-college-food/"
OBSERVED = {  # every key a runner can report; case files may only expect these
    "search_parse": {*LOOKUPS, "prefer", "major", "tag", "city", "degree", "similar_to", "intent", "param_count", "note_count",
                     "unsupported_count", "similar_to_name", "search_phrases", "search_phrase_count"},
    "web_search": {"web_status", "result_count", "result_names", "result_states", "result_ownership",
                   "search_phrases"},
}


class CompareTests(SimpleTestCase):
    def test_numbers_allow_fifteen_percent(self):
        self.assertEqual(compare({"max_cost": 60000}, {"max_cost": 52000.0}), [])
        self.assertEqual(len(compare({"max_cost": 60000}, {"max_cost": 50000.0})), 1)
        self.assertEqual(len(compare({"max_cost": 60000}, {})), 1)
        self.assertEqual(compare({"param_count": 0}, {"param_count": 0}), [])
        self.assertEqual(len(compare({"param_count": 0}, {"param_count": 1})), 1)

    def test_lists_compare_as_sets_ignoring_case(self):
        self.assertEqual(compare({"state": ["MA", "CT"]}, {"state": ["ct", "MA"]}), [])
        self.assertEqual(len(compare({"state": ["MA"]}, {"state": ["MA", "CT"]})), 1)

    def test_suffixes(self):
        observed = {"prefer": ["small", "low_cost"], "result_count": 4}
        self.assertEqual(compare({"prefer_includes": ["small"], "prefer_any": ["large", "low_cost"],
                                  "prefer_excludes": ["large"], "result_count_at_least": 4,
                                  "result_count_at_most": 4}, observed), [])
        failures = compare({"prefer_includes": ["large"], "prefer_any": ["selective"], "prefer_excludes": ["small"],
                            "result_count_at_least": 5, "result_count_at_most": 3}, observed)
        self.assertEqual(len(failures), 5)

    def test_absent_means_missing_or_empty(self):
        self.assertEqual(compare({"absent": ["size_min", "prefer"]}, {"prefer": [], "q": "x"}), [])
        self.assertIn("size_min", compare({"absent": ["size_min"]}, {"size_min": 5000.0})[0])

    def test_strings_ignore_case(self):
        self.assertEqual(compare({"intent": "Search", "ownership": "1"}, {"intent": "search", "ownership": "1"}), [])


class CaseFileTests(SimpleTestCase):
    def test_every_task_has_a_valid_case_file_using_known_keys(self):
        self.assertEqual(set(RUNNERS), set(OBSERVED))
        for task in RUNNERS:
            cases = load_cases(EVALS_DIR / f"{task}.jsonl")
            self.assertGreaterEqual(len(cases), 20 if task == "search_parse" else 5, task)
            for case in cases:
                for key, value in case["expect"].items():
                    names = value if key == "absent" else [key]
                    for name in names:
                        base = next((name[: -len(s)] for s in SUFFIXES if name.endswith(s)), name)
                        self.assertIn(base, OBSERVED[task], f"{task}: {case['input']!r} expects unknown key {name}")

    def test_bad_lines_are_reported_with_their_line_number(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "bad.jsonl"
            path.write_text('// a comment\n\n{"input": "x", "expect": {}}\n{"input": 1}\n', encoding="utf-8")
            with self.assertRaisesMessage(CommandError, "bad.jsonl:4"):
                load_cases(path)
            path.write_text("{not json\n", encoding="utf-8")
            with self.assertRaisesMessage(CommandError, "bad.jsonl:1"):
                load_cases(path)


class CommandTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        Institution.objects.create(unitid=1, name="University of California-Los Angeles",
                                   school_url="https://www.ucla.edu/", state="CA", ownership=1,
                                   data_release="Federal")

    def run_eval(self, task, cases, replies, *args):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "cases.jsonl"
            path.write_text("".join(json.dumps(case) + "\n" for case in cases), encoding="utf-8")
            out = StringIO()
            with fake_ai(replies):
                call_command("ai_eval", task, "--file", str(path), *args, stdout=out)
            return out.getvalue()

    CASES = [{"input": "public colleges in California", "expect": {"state": ["CA"], "ownership": "1"}},
             {"input": "cheap colleges", "expect": {"prefer_includes": ["low_cost"]}}]
    REPLIES = [{"intent": "search", "must": {"states": ["CA"], "control": "public"}},
               {"intent": "search", "prefer": [{"factor": "selective"}]}]

    def test_prints_each_case_and_the_score(self):
        out = self.run_eval("search_parse", self.CASES, self.REPLIES, "--min-score", "0.5")
        self.assertIn("PASS  1. public colleges in California", out)
        self.assertIn("FAIL  2. cheap colleges", out)
        self.assertIn("prefer_includes: expected ['low_cost'], got ['selective']", out)
        self.assertIn("search_parse: 1/2 passed, score 0.50", out)

    def test_exits_non_zero_below_the_minimum_score(self):
        with self.assertRaisesMessage(CommandError, "1/2 passed"):
            self.run_eval("search_parse", self.CASES, self.REPLIES)

    def test_a_failed_model_call_fails_only_that_case(self):
        from ai.client import AIUnavailable
        out = self.run_eval("search_parse", self.CASES, [AIUnavailable("down"), {"prefer": [{"factor": "low_cost"}]}],
                            "--min-score", "0.5")
        self.assertIn("model call failed: AIUnavailable", out)

    def test_case_filter_and_unknown_task(self):
        out = self.run_eval("search_parse", self.CASES, [self.REPLIES[1]], "--case", "CHEAP", "--min-score", "0")
        self.assertIn("1. cheap colleges", out)
        self.assertNotIn("California", out)
        with self.assertRaisesMessage(CommandError, "Unknown task"):
            call_command("ai_eval", "nope")

    def test_web_search_runner_reports_kept_colleges_without_caching(self):
        parse = {"intent": "search", "must": {"states": ["CA"]},
                 "unsupported": [{"phrase": "food", "reason": "r", "search_phrase": "the best campus dining food"}]}
        web = cited({"schools": [{"name": "UCLA", "domain": "ucla.edu", "reason": "Ranked #1.", "source_url": SRC}]},
                    [SRC])
        case = {"input": "California colleges with great food",
                "expect": {"web_status": "found", "result_names": ["University of California-Los Angeles"],
                           "result_states": ["CA"]}}
        out = self.run_eval("web_search", [case], [parse, web])
        self.assertIn("1/1 passed", out)
        self.assertFalse(WebSearchCache.objects.exists())
