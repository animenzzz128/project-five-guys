"""One click sends one search (#95): the search forms carry the guard and load its script."""

from django.contrib.auth import get_user_model
from django.test import TestCase

from ai.models import SearchInterpretation
from core.models import Institution


class SearchOnceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(username="sam", email="sam@example.com", password="x")
        Institution.objects.create(unitid=1, name="Harbor College", state="CT", ownership=2, data_release="Federal")

    def setUp(self):
        self.client.force_login(self.user)

    def test_the_search_form_loads_the_guard(self):
        response = self.client.get("/colleges/")
        self.assertContains(response, "ai/search.js")
        self.assertContains(response, 'class="ask-form-row" method="post" action="/colleges/ask/" data-search-once')

    def test_the_clarify_suggestions_carry_the_guard(self):
        interp = SearchInterpretation.objects.create(
            user=self.user, text="good university", params={}, notes=[],
            raw_json={"intent": "search", "clarify": {"question": "What matters most?",
                                                      "suggestions": ["a good university in California"]}},
        )
        response = self.client.get("/colleges/", {"interp": interp.pk})
        self.assertContains(response, 'class="ai-clarify" data-search-once')
        self.assertContains(response, 'name="example" value="a good university in California"')

    def test_signed_out_visitors_get_no_search_script(self):
        self.client.logout()
        self.assertNotContains(self.client.get("/colleges/"), "ai/search.js")
