"""Web-sourced colleges on /colleges/ (#70). Replies come from `fake_ai`; nothing reaches the network."""

from urllib.parse import parse_qs, urlsplit

from django.contrib.auth import get_user_model
from django.test import TestCase

from ai.client import AIUnavailable
from ai.models import SearchInterpretation
from ai.testing import cited, fake_ai
from core.models import Institution

SRC = "https://www.niche.com/colleges/search/best-college-food/"
COLLEGES = (  # unitid, name, url, state, ownership, cost
    (1, "University of California-Los Angeles", "https://www.ucla.edu/", "CA", 1, 38000),
    (2, "University of California-Davis", "https://www.ucdavis.edu/", "CA", 1, 36000),
    (3, "University of San Diego", "https://www.sandiego.edu/", "CA", 2, 75000),
    (4, "University of Massachusetts-Amherst", "https://www.umass.edu/", "MA", 1, 34000),
    (5, "Plain State College", "https://www.plain.edu/", "CA", 1, 20000),
)


def web_school(name, domain, reason):
    return {"name": name, "domain": domain, "reason": reason, "source_url": SRC}


def parse_reply(control=None, states=None, phrase="the best campus dining food"):
    return {"intent": "search", "must": {"states": states, "control": control},
            "unsupported": [{"phrase": "great food", "reason": "No dining data", "search_phrase": phrase}]}


FOUND = cited({"schools": [web_school("UC Davis", "ucdavis.edu", "Davis dining wins awards."),
                           web_school("UCLA", "ucla.edu", "UCLA is ranked #1 for food."),
                           web_school("UMass Amherst", "umass.edu", "UMass tops food lists.")]}, [SRC])


class WebPageTestCase(TestCase):
    """Five colleges, a signed-in student and a helper that asks with faked model replies."""

    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(username="sam", email="sam@example.com", password="x")
        cls.other = get_user_model().objects.create_user(username="kim", email="kim@example.com", password="x")
        for unitid, name, url, state, ownership, cost in COLLEGES:
            Institution.objects.create(unitid=unitid, name=name, school_url=url, state=state, ownership=ownership,
                                       cost_attendance=cost, data_release="Federal")

    def setUp(self):
        self.client.force_login(self.user)

    def ask(self, *replies, text="public colleges in California with great food"):
        with fake_ai(list(replies)):
            response = self.client.post("/colleges/ask/", {"text": text})
        return response["Location"]

    def names(self, response):
        return [school.name for school in response.context["page"]]


class WebResultsPageTests(WebPageTestCase):

    def test_found_colleges_are_listed_first_with_badge_reason_and_link(self):
        location = self.ask(parse_reply(control="public", states=["CA"]), FOUND)
        self.assertEqual(parse_qs(urlsplit(location).query)["web"], parse_qs(urlsplit(location).query)["interp"])
        page = self.client.get(location)
        # Only web-named colleges that also meet CA + public, in the source's order; UMass is outside the filters.
        self.assertEqual(self.names(page), ["University of California-Davis", "University of California-Los Angeles"])
        self.assertContains(page, "Davis dining wins awards.")
        self.assertContains(page, f'<a href="{SRC}" rel="noopener nofollow ugc">niche.com', html=False)
        self.assertContains(page, '<span class="web-badge">Web source</span>', count=3)  # 2 rows + the status line
        self.assertContains(page, "Searched the web for <q>the best campus dining food</q>: 2 colleges")
        self.assertContains(page, "Web: the best campus dining food")

    def test_only_unsupported_wish_never_lists_every_college(self):
        page = self.client.get(self.ask(parse_reply(), FOUND, text="colleges with great food"))
        self.assertEqual(len(self.names(page)), 3)
        nothing = parse_reply(phrase="a quidditch team on the moon")
        page = self.client.get(self.ask(nothing, cited({"schools": []}, []), text="a quidditch team on the moon"))
        self.assertEqual(self.names(page), [])
        self.assertContains(page, "no source named a college in our list that fits")
        # The web-only notice (#83) offers the conditions instead of repeating them in the status line.
        self.assertContains(page, "Only web sources back this search.")
        self.assertNotContains(page, "Try describing it with what we can filter by")

    def test_web_failure_keeps_the_structured_results_with_a_message(self):
        location = self.ask(parse_reply(control="public", states=["CA"]), AIUnavailable("down"))
        self.assertNotIn("web", parse_qs(urlsplit(location).query))
        page = self.client.get(location)
        self.assertEqual(len(self.names(page)), 3)  # every CA public college
        self.assertContains(page, "Web search is unavailable right now")

    def test_removing_the_web_chip_shows_the_filtered_list_again(self):
        page = self.client.get(self.ask(parse_reply(control="public", states=["CA"]), FOUND))
        chip = next(chip for chip in page.context["form"].active_filters() if chip["label"].startswith("Web:"))
        self.assertNotIn("web=", chip["query"])
        self.assertIn("state=CA", chip["query"])
        self.assertEqual(len(self.names(self.client.get("/colleges/?" + chip["query"]))), 3)

    def test_explicit_sort_overrides_the_web_order(self):
        location = self.ask(parse_reply(control="public", states=["CA"]), FOUND)
        page = self.client.get(location + "&sort=cost")
        self.assertEqual(self.names(page), ["University of California-Davis", "University of California-Los Angeles"])
        page = self.client.get(location.replace("web=", "sort=earnings&web="))
        self.assertEqual(len(self.names(page)), 2)

    def test_web_results_rank_with_preferences(self):
        reply = parse_reply(control="public", states=["CA"])
        reply["prefer"] = [{"factor": "low_cost", "weight": 1}]
        page = self.client.get(self.ask(reply, FOUND))
        self.assertEqual(sorted(self.names(page)),
                         ["University of California-Davis", "University of California-Los Angeles"])
        self.assertContains(page, "Named by a web source")

    def test_another_users_web_results_are_ignored(self):
        location = self.ask(parse_reply(control="public", states=["CA"]), FOUND)
        self.client.force_login(self.other)
        page = self.client.get(location)
        self.assertEqual(len(self.names(page)), 3)  # plain CA public list, no web limit or badges
        self.assertNotContains(page, "web-badge")
        self.assertNotContains(page, "Web:")

    def test_logged_out_viewer_ignores_web_results(self):
        location = self.ask(parse_reply(control="public", states=["CA"]), FOUND)
        self.client.logout()
        self.assertNotContains(self.client.get(location), "web-badge")

    def test_bad_web_values_are_ignored(self):
        for value in ("abc", "-1", "0", "99999999999999999999999"):
            response = self.client.get("/colleges/", {"web": value})
            self.assertEqual(response.status_code, 200)

    def test_interpretation_records_status(self):
        self.ask(parse_reply(control="public", states=["CA"]), FOUND)
        self.assertEqual(SearchInterpretation.objects.get().web_status, "found")


class WebOnlyNoticeTests(WebPageTestCase):
    """A sentence with only web wishes says so and offers filterable conditions (#83)."""

    NOTICE = "Only web sources back this search."

    def test_found_with_no_filter_shows_the_notice_and_condition_chips(self):
        page = self.client.get(self.ask(parse_reply(), FOUND, text="colleges with great food"))
        self.assertContains(page, self.NOTICE)
        self.assertContains(page, "as a reference, not a filtered result")
        self.assertContains(page, 'data-ask-add="in California"', count=2)  # under the box and in the notice
        self.assertContains(page, "Searched the web for")  # the web lookup still ran and is reported

    def test_unavailable_web_with_no_filter_still_shows_the_notice(self):
        page = self.client.get(self.ask(parse_reply(), AIUnavailable("down"), text="colleges with great food"))
        self.assertContains(page, "Web search is unavailable right now")
        self.assertContains(page, self.NOTICE)

    def test_any_filter_means_no_notice(self):
        page = self.client.get(self.ask(parse_reply(control="public", states=["CA"]), FOUND))
        self.assertNotContains(page, self.NOTICE)
        none = self.client.get(self.ask(parse_reply(states=["CA"]), cited({"schools": []}, [])))
        self.assertNotContains(none, self.NOTICE)
        self.assertContains(none, "Try describing it with what we can filter by")

    def test_plain_filter_search_without_web_lookup_has_no_notice(self):
        reply = {"intent": "search", "must": {"states": ["CA"]}}
        page = self.client.get(self.ask(reply, text="colleges in California"))
        self.assertNotContains(page, self.NOTICE)
        self.assertNotContains(page, "Searched the web for")


class WebOnlyPropertyTests(TestCase):
    def test_web_only_needs_a_web_status_and_no_params(self):
        def interp(status, params):
            return SearchInterpretation(text="x", raw_json={}, params=params, notes=[], web_status=status)
        self.assertTrue(interp("found", {}).web_only)
        self.assertTrue(interp("none", {}).web_only)
        self.assertTrue(interp("limit", {}).web_only)
        self.assertFalse(interp("found", {"state": ["CA"]}).web_only)
        self.assertFalse(interp("", {}).web_only)
