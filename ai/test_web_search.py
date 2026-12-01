"""Web-search fallback (#69). No test reaches the network: replies come from `fake_ai`."""

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase
from django.utils import timezone

from ai import web_search
from ai.client import AIBadOutput, AIUnavailable
from ai.models import SearchInterpretation, WebSearchCache
from ai.testing import cited, fake_ai
from core.models import Institution

UCLA = {"unitid": 1, "name": "University of California-Los Angeles", "school_url": "https://www.ucla.edu/",
        "state": "CA", "ownership": 1}
CSULA = {"unitid": 2, "name": "California State University-Los Angeles", "school_url": "www.calstatela.edu",
         "state": "CA", "ownership": 1}
STOLAF = {"unitid": 3, "name": "St Olaf College", "school_url": "", "state": "MN", "ownership": 2}
ASU = {"unitid": 4, "name": "Arizona State University Campus Immersion", "school_url": "https://www.asu.edu/",
       "state": "AZ", "ownership": 1}
ASU_ONLINE = {"unitid": 5, "name": "Arizona State University Digital Immersion", "school_url": "https://asu.edu",
              "state": "AZ", "ownership": 1}
USD = {"unitid": 6, "name": "University of San Diego", "school_url": "https://www.sandiego.edu/", "state": "CA",
       "ownership": 2}
SCHOOLS = [UCLA, CSULA, STOLAF, ASU, ASU_ONLINE, USD]
SRC = "https://www.niche.com/colleges/search/best-college-food/"


def school(name, domain=None, url=SRC, reason="Ranked highly for food."):
    return {"name": name, "domain": domain, "reason": reason, "source_url": url}


def resolve(*items, cited_urls=(SRC,), params=None):
    return web_search.resolve({"schools": list(items)}, list(cited_urls), params or {}, SCHOOLS)


def unitids(results):
    return [row["unitid"] for row in results]


class ResolveTests(SimpleTestCase):
    def test_domain_match_wins_over_a_differently_written_name(self):
        rows = resolve(school("University of California, Los Angeles", "ucla.edu"))
        self.assertEqual(rows, [{"unitid": 1, "reason": "Ranked highly for food.", "source_url": SRC}])

    def test_subdomain_and_url_forms_resolve_to_the_college(self):
        self.assertEqual(unitids(resolve(school("UCLA", "https://dining.ucla.edu/menus"))), [1])
        self.assertEqual(unitids(resolve(school("Cal State LA", "calstatela.edu"))), [2])

    def test_name_match_ignores_punctuation_and_saint(self):
        self.assertEqual(unitids(resolve(school("Saint Olaf College", None))), [3])
        self.assertEqual(unitids(resolve(school("University of California, Los Angeles", "nope.example"))), [1])

    def test_no_fuzzy_name_matching(self):
        self.assertEqual(resolve(school("University of California Los Angeles Extension", None)), [])
        self.assertEqual(resolve(school("Los Angeles", None)), [])

    def test_domain_shared_by_several_colleges_is_dropped_unless_the_name_is_exact(self):
        self.assertEqual(resolve(school("Arizona State University", "asu.edu")), [])
        self.assertEqual(unitids(resolve(school("Arizona State University Campus Immersion", "asu.edu"))), [4])

    def test_unknown_college_is_dropped(self):
        self.assertEqual(resolve(school("Hogwarts School", "hogwarts.edu")), [])

    def test_source_must_be_a_retrieved_url(self):
        self.assertEqual(resolve(school("UCLA", "ucla.edu", url="https://made-up.example/ucla")), [])
        # www., a trailing slash and the query string don't matter
        rows = resolve(school("UCLA", "ucla.edu", url="https://niche.com/colleges/search/best-college-food?x=1"))
        self.assertEqual(unitids(rows), [1])

    def test_non_http_source_is_dropped_even_if_cited(self):
        bad = "javascript:alert(1)"
        self.assertEqual(resolve(school("UCLA", "ucla.edu", url=bad), cited_urls=[bad]), [])

    def test_filters_are_rechecked_with_our_data(self):
        items = (school("UCLA", "ucla.edu"), school("St Olaf College"), school("USD", "sandiego.edu"))
        self.assertEqual(unitids(resolve(*items, params={"state": ["CA"]})), [1, 6])
        self.assertEqual(unitids(resolve(*items, params={"state": ["CA"], "ownership": "1"})), [1])

    def test_duplicates_are_dropped_and_results_capped(self):
        self.assertEqual(unitids(resolve(school("UCLA", "ucla.edu"), school("UCLA again", "ucla.edu"))), [1])
        many = [school("UCLA", "ucla.edu")] * 3 + [school("USD", "sandiego.edu")]
        self.assertEqual(unitids(resolve(*many)), [1, 6])

    def test_reason_is_trimmed(self):
        row = resolve(school("UCLA", "ucla.edu", reason="  Great\n food " + "x" * 400))[0]
        self.assertTrue(row["reason"].startswith("Great food "))
        self.assertEqual(len(row["reason"]), web_search.MAX_REASON)


class QuestionTests(SimpleTestCase):
    def test_question_names_phrases_and_filters_not_the_raw_sentence(self):
        question = web_search.build_question(["the best campus dining food"], {"state": ["CA", "OR"], "ownership": "1"})
        self.assertEqual(question, "Which U.S. four-year colleges are known for the best campus dining food "
                                   "(public colleges in California, Oregon only)?")

    def test_phrases_are_cleaned_deduplicated_and_capped(self):
        raw = {"unsupported": [{"phrase": "a", "reason": "r", "search_phrase": "  Great   weather "},
                               {"phrase": "b", "reason": "r", "search_phrase": "great weather"},
                               {"phrase": "c", "reason": "r", "search_phrase": None},
                               {"phrase": "d", "reason": "r"},
                               *({"phrase": "e", "reason": "r", "search_phrase": f"p{i}"} for i in range(5))]}
        self.assertEqual(web_search.phrases_from(raw), ["Great weather", "p0", "p1"])

    def test_repeated_lead_in_is_removed(self):
        raw = {"unsupported": [{"phrase": "a", "reason": "r", "search_phrase": "Colleges known for the best food"},
                               {"phrase": "b", "reason": "r", "search_phrase": "colleges with surfing nearby"}]}
        self.assertEqual(web_search.phrases_from(raw), ["the best food", "surfing nearby"])

    def test_several_phrases_ask_for_all_of_them(self):
        question = web_search.build_question(["great weather", "big football"], {})
        self.assertIn("all of these at once: great weather; big football", question)


class LookupTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(username="sam", email="sam@example.com", password="x")
        for row in SCHOOLS:
            Institution.objects.create(data_release="Federal", **row)

    def reply(self):
        return cited({"schools": [school("University of California, Los Angeles", "ucla.edu")]}, [SRC])

    def test_calls_the_web_model_and_caches_the_reply(self):
        with fake_ai([self.reply()]) as calls:
            rows = web_search.lookup(["the best campus dining food"], {"state": ["CA"]}, self.user)
        self.assertEqual(unitids(rows), [1])
        payload = calls.call_args.args[0]
        self.assertEqual(payload["model"], web_search.DEFAULT_MODEL)
        self.assertNotIn("response_format", payload)
        self.assertIn("(in California only)", payload["messages"][-1]["content"])
        self.assertEqual(WebSearchCache.objects.get().citations, [SRC])

    def test_same_phrases_and_filters_use_the_cache(self):
        with fake_ai([self.reply()]):
            web_search.lookup(["Best campus dining food"], {"state": ["CA"]}, self.user)
        with fake_ai([]):  # any model call would fail the test
            rows = web_search.lookup(["best campus dining food"], {"state": ["CA"]}, self.user)
        self.assertEqual(unitids(rows), [1])

    def test_different_filters_or_expired_entries_miss_the_cache(self):
        with fake_ai([self.reply()]):
            web_search.lookup(["food"], {"state": ["CA"]}, self.user)
        with fake_ai([self.reply()]) as calls:
            web_search.lookup(["food"], {"state": ["CA"], "ownership": "1"}, self.user)
        self.assertEqual(calls.call_count, 1)
        WebSearchCache.objects.update(created_at=timezone.now() - web_search.CACHE_TTL - timedelta(minutes=1))
        with fake_ai([self.reply()]) as calls:
            web_search.lookup(["food"], {"state": ["CA"]}, self.user)
        self.assertEqual(calls.call_count, 1)

    def test_empty_reply_finds_nothing(self):
        with fake_ai([cited({"schools": []}, [])]):
            self.assertEqual(web_search.lookup(["a quidditch team on the moon"], {}, self.user), [])

    def test_bad_json_twice_raises_bad_output_and_caches_nothing(self):
        with fake_ai(["Here are some colleges!", "still not json"]), self.assertRaises(AIBadOutput):
            web_search.lookup(["food"], {}, self.user)
        self.assertFalse(WebSearchCache.objects.exists())

    def test_timeout_raises_unavailable(self):
        with fake_ai([AIUnavailable("OpenRouter timed out")]), self.assertRaises(AIUnavailable):
            web_search.lookup(["food"], {}, self.user)


class AskViewWebTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(username="sam", email="sam@example.com", password="x")
        for row in SCHOOLS:
            Institution.objects.create(data_release="Federal", **row)

    def setUp(self):
        self.client.force_login(self.user)

    def ask(self, parse_reply, *web_replies):
        with fake_ai([parse_reply, *web_replies]) as calls:
            self.client.post("/colleges/ask/", {"text": "public colleges in California with great food"})
        return SearchInterpretation.objects.get(), calls

    def parse(self, search_phrase="the best campus dining food", intent="search"):
        return {"intent": intent, "must": {"states": ["CA"], "control": "public"},
                "unsupported": [{"phrase": "great food", "reason": "No dining data", "search_phrase": search_phrase}]}

    def test_unsupported_wish_is_looked_up_and_stored(self):
        web = cited({"schools": [school("UCLA", "ucla.edu"), school("USD", "sandiego.edu")]}, [SRC])
        interp, calls = self.ask(self.parse(), web)
        self.assertEqual(calls.call_count, 2)
        self.assertEqual(interp.web_status, "found")
        self.assertEqual(unitids(interp.web_results), [1])  # USD is private: dropped by our own data
        self.assertEqual(interp.notes, [{"phrase": "great food", "reason": "No dining data"}])

    def test_no_search_phrase_means_no_web_call(self):
        interp, calls = self.ask(self.parse(search_phrase=None))
        self.assertEqual((calls.call_count, interp.web_status, interp.web_results), (1, "", []))

    def test_nothing_found(self):
        interp, _ = self.ask(self.parse(), cited({"schools": []}, []))
        self.assertEqual((interp.web_status, interp.web_results), ("none", []))

    def test_web_failure_keeps_the_structured_search(self):
        interp, _ = self.ask(self.parse(), AIUnavailable("down"))
        self.assertEqual((interp.web_status, interp.params), ("unavailable", {"state": ["CA"], "ownership": "1"}))

    def test_web_bad_output_is_unavailable(self):
        interp, _ = self.ask(self.parse(), "nope", "still nope")
        self.assertEqual(interp.web_status, "unavailable")


class SendCitationTests(SimpleTestCase):
    def test_send_returns_url_citations_from_the_openrouter_reply(self):
        from unittest import mock

        from ai.client import _send
        body = {"choices": [{"finish_reason": "stop", "message": {"content": "{}", "annotations": [
            {"type": "url_citation", "url_citation": {"url": SRC, "title": "Niche"}},
            {"type": "url_citation", "url_citation": {"url": SRC}},
            {"type": "file", "file": {}},
            {"type": "url_citation", "url_citation": {"url": None}},
        ]}}]}
        response = mock.Mock(status_code=200, json=mock.Mock(return_value=body))
        with mock.patch("ai.client.requests.post", return_value=response):
            reply = _send({}, api_key="k", timeout=1)
        self.assertEqual((reply, reply.citations), ("{}", (SRC,)))
