"""The search page and school names (#109): "like X" goes to Ask AI, short names, place-or-name readings,
same-named cities and "Did you mean" on an empty name search. No real model: replies are scripted."""

from urllib.parse import parse_qs, urlsplit

from django.contrib.auth import get_user_model
from django.test import RequestFactory, TestCase

from ai.client import AIUnavailable
from ai.models import SearchInterpretation
from ai.search import normalize, readings, shown_schools
from ai.testing import fake_ai
from core.colleges import colleges, count_matches
from core.models import Institution

# unitid, name, city, state
ROWS = [
    (1, "University of Miami", "Coral Gables", "FL"),
    (2, "Miami Dade College", "Miami", "FL"),
    (3, "Florida Memorial University", "Miami", "FL"),
    (4, "Miami University-Oxford", "Oxford", "OH"),
    (5, "Washington State University", "Pullman", "WA"),
    (6, "University of Washington-Seattle Campus", "Seattle", "WA"),
    (7, "Washington College", "Chestertown", "MD"),
    (8, "Georgetown University", "Washington", "DC"),
    (9, "Georgetown College", "Georgetown", "KY"),
    (10, "Reed College", "Portland", "OR"),
    (11, "University of Southern Maine", "Portland", "ME"),
    (12, "Massachusetts Institute of Technology", "Cambridge", "MA"),
    (13, "Smith College", "Northampton", "MA"),
]


def count(params):
    return count_matches(params, shown_schools())


class Data(TestCase):
    @classmethod
    def setUpTestData(cls):
        for unit, name, city, state in ROWS:
            Institution.objects.create(unitid=unit, name=name, city=city, state=state, ownership=1,
                                       enrollment_undergrad=1000 * unit, data_release="Federal")
        cls.user = get_user_model().objects.create_user(username="sam", email="sam@example.com", password="x")


class ReadingTests(Data):
    def labels(self, text, params):
        return [(option["label"], option["count"]) for option in readings(text, params, count)]

    def test_a_city_that_is_also_in_college_names(self):
        self.assertEqual(self.labels("miami", {"city": ["Miami, FL"]}),
                         [("Colleges in Miami, FL", 2), ("Colleges named Miami", 3)])

    def test_a_state_that_is_also_in_college_names(self):
        self.assertEqual(self.labels("Washington", {"state": ["WA"]}),
                         [("Colleges in Washington", 2), ("Colleges named Washington", 3)])

    def test_a_place_said_with_in_is_not_offered_as_a_name(self):
        self.assertEqual(self.labels("colleges in Washington", {"state": ["WA"]}), [])

    def test_a_name_that_is_also_a_city(self):
        self.assertEqual(self.labels("Georgetown", {"q": "Georgetown"}),
                         [("Colleges named Georgetown", 2), ("Colleges in Georgetown, KY", 1)])

    def test_a_city_name_in_several_states(self):
        self.assertEqual(self.labels("colleges in Portland", {"city": ["Portland, OR"]}),
                         [("Colleges in Portland, OR", 1), ("Colleges in Portland, ME", 1)])

    def test_other_filters_are_kept_in_every_reading(self):
        # "in miami" is said as a place, so there is no name reading and nothing to offer.
        self.assertEqual(readings("public colleges in miami", {"city": ["Miami, FL"], "ownership": "1"}, count), [])
        options = readings("miami public", {"city": ["Miami, FL"], "ownership": "1"}, count)
        self.assertEqual(options[1]["params"], {"ownership": "1", "q": "Miami"})

    def test_nothing_ambiguous_gives_no_readings(self):
        self.assertEqual(readings("colleges in Ohio", {"state": ["OH"]}, count), [])
        self.assertEqual(readings("cheap colleges", {"prefer": ["low_cost:2"]}, count), [])


class NameTests(Data):
    def test_a_short_name_searches_the_full_name(self):
        params, _ = normalize({"intent": "name_lookup", "name_query": "MIT"}, {"MA"})
        self.assertEqual(params, {"q": "Massachusetts Institute of Technology"})
        self.assertEqual(count(params), 1)


class PageTests(Data):
    def setUp(self):
        self.client.force_login(self.user)

    def ask(self, reply, text):
        with fake_ai([reply]):
            response = self.client.post("/colleges/ask/", {"text": text})
        parts = urlsplit(response["Location"])
        return parts.path, parse_qs(parts.query)

    def test_typo_redirect_uses_the_named_route_not_the_incoming_path(self):
        Institution.objects.create(unitid=15, name="Stanford University", state="CA", data_release="Federal")
        request = RequestFactory().get("/colleges/", {"q": "Standford", "sort": "cost"})
        request.user = self.user
        request.path = "//untrusted.example/colleges/"
        response = colleges(request)
        destination = urlsplit(response["Location"])
        self.assertEqual(destination.netloc, "")
        self.assertEqual(destination.path, "/colleges/")
        self.assertEqual(parse_qs(destination.query)["sort"], ["cost"])

    def test_direct_name_alias_filters_before_substring_matches(self):
        Institution.objects.create(unitid=14, name="Mitchell College", state="CT", data_release="Federal")
        for query in ("MIT", "mit", "  MIT  "):
            with self.subTest(query=query):
                page = self.client.get("/colleges/", {"q": query, "sort": "cost"})
                self.assertEqual([school.unitid for school in page.context["page"]], [12])
                self.assertEqual(page.context["form"].cleaned_data["sort"], "cost")
        filtered = self.client.get("/colleges/", {"q": "MIT", "state": "CT"})
        self.assertEqual(list(filtered.context["page"]), [])  # keep other hard requirements

    def test_alias_fallback_when_ai_is_unavailable(self):
        with fake_ai([AIUnavailable("down")]):
            response = self.client.post("/colleges/ask/", {"text": "MIT"})
        page = self.client.get(response["Location"])
        self.assertEqual([school.unitid for school in page.context["page"]], [12])
        Institution.objects.filter(unitid=13).delete()  # fallback must not rely on Smith matching "mit"
        with fake_ai([AIUnavailable("down")]):
            response = self.client.post("/colleges/ask/", {"text": "MIT"})
        self.assertEqual([school.unitid for school in self.client.get(response["Location"]).context["page"]], [12])

    def test_like_x_sends_the_student_to_ask_ai(self):
        path, query = self.ask({"intent": "similar", "similar_to_name": "Yale"}, "colleges like Yale")
        self.assertEqual(set(query), {"interp", "list"})  # no filters, and no list of every college
        page = self.client.get(path, {"interp": query["interp"][0], "list": "none"})
        self.assertContains(page, "/chat/?q=colleges+like+Yale")
        self.assertNotContains(page, "Like Yale")

    def test_readings_are_saved_and_shown_with_the_current_one_marked(self):
        path, query = self.ask({"intent": "search", "must": {"cities": [{"city": "Miami", "state": "FL"}]}}, "miami")
        interp = SearchInterpretation.objects.get(pk=query["interp"][0])
        self.assertEqual([option["phrase"] for option in interp.readings],
                         ["Colleges in Miami, FL", "Colleges named Miami"])
        self.assertEqual(interp.other_notes, [])
        page = self.client.get(path, {key: values for key, values in query.items()})
        self.assertContains(page, 'aria-current="true">Colleges in Miami, FL')
        self.assertContains(page, "q=Miami")

    def test_a_misspelled_name_with_one_close_college_is_corrected(self):
        page = self.client.get("/colleges/", {"q": "Massachusets Institute of Technology", "sort": "cost"}, follow=True)
        self.assertEqual([school.unitid for school in page.context["page"]], [12])
        self.assertContains(page, "Showing results for")
        self.assertContains(page, "Massachusetts Institute of Technology")
        self.assertContains(page, "Search instead for")
        self.assertEqual(page.context["request"].GET["sort"], "cost")  # other settings are kept

    def test_search_instead_keeps_what_was_typed(self):
        page = self.client.get("/colleges/", {"q": "Massachusets Institute of Technology", "exact": "1"})
        self.assertEqual(list(page.context["page"]), [])
        self.assertNotContains(page, "Showing results for")

    def test_several_close_colleges_are_offered_not_picked(self):
        page = self.client.get("/colleges/", {"q": "Georgtown"})
        self.assertEqual(list(page.context["page"]), [])
        self.assertContains(page, "Did you mean")
        self.assertContains(page, "q=Georgetown+University")
        self.assertContains(page, "q=Georgetown+College")


class NothingFoundTests(Data):
    """A search that sets no filter shows no colleges, never the whole list (#109)."""

    def setUp(self):
        self.client.force_login(self.user)

    def ask(self, reply, text="a sentence"):
        with fake_ai([reply]):
            response = self.client.post("/colleges/ask/", {"text": text})
        return parse_qs(urlsplit(response["Location"]).query), self.client.get(response["Location"])

    def assertNoColleges(self, query, page):
        self.assertEqual(query.get("list"), ["none"])
        self.assertEqual(list(page.context["page"]), [])
        self.assertNotContains(page, 'id="result-count"')

    def test_out_of_scope(self):
        query, page = self.ask({"intent": "out_of_scope"}, "when is the deadline?")
        self.assertNoColleges(query, page)
        self.assertContains(page, "look like a college search")

    def test_like_x(self):
        self.assertNoColleges(*self.ask({"intent": "similar", "similar_to_name": "Yale"}, "colleges like Yale"))

    def test_nothing_filterable(self):
        reply = {"intent": "search", "clarify": {"question": "What matters most?", "suggestions": ["a"]}}
        self.assertNoColleges(*self.ask(reply, "good university"))

    def test_model_unavailable(self):
        with fake_ai([AIUnavailable("down")]):
            response = self.client.post("/colleges/ask/", {"text": "a sentence no college is named"})
        query = parse_qs(urlsplit(response["Location"]).query)
        self.assertNoColleges(query, self.client.get(response["Location"]))

    def test_a_search_with_filters_still_lists_colleges(self):
        query, page = self.ask({"intent": "search", "must": {"states": ["MA"]}}, "colleges in Massachusetts")
        self.assertNotIn("list", query)
        self.assertEqual({school.unitid for school in page.context["page"]}, {12, 13})

    def test_filters_applied_afterwards_list_colleges_again(self):
        page = self.client.get("/colleges/", {"state": "MA"})  # the sidebar form drops list=none
        self.assertEqual(len(page.context["page"]), 2)
