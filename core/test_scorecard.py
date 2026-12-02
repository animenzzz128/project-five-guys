from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from .management.commands import import_scorecard
from .models import Institution, Program, Shortlist, ShortlistItem


class CatalogTests(TestCase):
    def setUp(self):
        self.school = Institution.objects.create(
            unitid=130794, name="Yale", data_release="previous", school_url="https://www.yale.edu/"
        )
        self.shortlist = Shortlist.objects.create(user=get_user_model().objects.create_user(username="student"))

    def test_federal_reimport_keeps_links_shortlists_and_specific_degrees(self):
        ShortlistItem.objects.create(shortlist=self.shortlist, institution=self.school)
        detail = Program.objects.create(institution=self.school, name="Computer Science", degree="BA")
        field = {"unitid": "130794", "cip_code": "0101", "name": "Agriculture", "credential_level": "3"}

        def records(filename):
            if filename == "institutions.csv.gz":
                return iter([{"unitid": "130794", "name": "Yale University", "region": "1"}])
            return iter([field.copy()])

        with patch.object(import_scorecard, "records", side_effect=records):
            import_scorecard.import_institutions()
            self.school.refresh_from_db()
            self.assertEqual(self.school.region, 1)
            ids = {self.school.unitid: self.school.pk}
            import_scorecard.import_fields(ids)
            federal = Program.objects.get(credential_level=3)
            federal.catalog_url = "https://example.edu/agriculture/"
            federal.save()
            field["name"] = "Updated field title"
            import_scorecard.import_fields(ids)

        federal.refresh_from_db()
        self.assertEqual(federal.name, "Updated field title")
        self.assertEqual(federal.cip_code, "0101")
        self.assertEqual(federal.catalog_url, "https://example.edu/agriculture/")
        self.assertEqual(self.shortlist.institutions.get(), self.school)
        self.assertTrue(Program.objects.filter(pk=detail.pk).exists())
        self.assertEqual(Program.objects.count(), 2)

    def test_unknown_school_rolls_back_specific_program_import(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "programs.csv"
            path.write_text(
                "unitid,name,degree,catalog_url\n130794,CS,BA,https://example.edu/cs/\n9999,CS,BA,https://example.edu/cs/\n"
            )
            with self.assertRaises(CommandError):
                call_command("import_programs", str(path))
        self.assertFalse(Program.objects.exists())

    def test_college_page_lists_programs_and_links_official_catalogs(self):
        # The standalone /programs/ list is gone (#57); each college page lists its own programs.
        Program.objects.create(institution=self.school, name="Biology", degree="Bachelor's degree")
        Program.objects.create(
            institution=self.school, name="Computer Science", degree="BA", catalog_url="https://example.edu/cs/"
        )
        response = self.client.get(f"/colleges/{self.school.unitid}/")
        self.assertContains(response, '<a href="https://example.edu/cs/" rel="noopener">Computer Science</a>', html=True)
        self.assertContains(response, "<li>Biology</li>", html=True)
        self.assertContains(response, 'href="https://www.yale.edu/"')

    def test_old_programs_page_redirects_to_college_search(self):
        for raw, target in ((" Bio\x00logy ", "/colleges/?major=Biology"), ("\x00", "/colleges/"), ("", "/colleges/")):
            with self.subTest(query=raw):
                response = self.client.get("/programs/", {"q": raw})
                self.assertRedirects(response, target, fetch_redirect_response=False)
