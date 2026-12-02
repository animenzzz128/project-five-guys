from django.test import TestCase

from core.models import Institution, Program


class AboutPageTests(TestCase):
    def test_public_page_with_sources_privacy_and_faq(self):
        response = self.client.get("/about/")
        self.assertEqual(response.status_code, 200)
        for text in ("College Scorecard", "How the AI search works", "What we do not collect", "<details>"):
            self.assertContains(response, text)

    def test_counts_and_release_come_from_the_database(self):
        school = Institution.objects.create(unitid=1, name="A", data_release="Scorecard 2026-11-02")
        Institution.objects.create(unitid=2, name="Demo")  # seed sample: not counted
        Program.objects.create(institution=school, name="Nursing", degree="Bachelor's degree", cip_code="5138",
                               credential_level=3)
        response = self.client.get("/about/")
        self.assertEqual((response.context["schools"], response.context["fields"]), (1, 1))
        self.assertContains(response, "(Scorecard 2026-11-02)")

    def test_footer_links_to_it(self):
        self.assertContains(self.client.get("/"), 'href="/about/"')
