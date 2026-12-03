"""Searchable traits (core/tags.py): filtering, chips and the traits import."""

import csv
import gzip
import tempfile
from pathlib import Path
from unittest import mock

from django.test import TestCase

from core.management.commands import import_scorecard
from core.models import Institution


def school(unitid, name, **traits):
    return Institution.objects.create(unitid=unitid, name=name, state="MA", data_release="Federal", **traits)


class TagFilterTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        school(1, "Hilltop Liberal Arts", locale=41, carnegie_basic=21)
        school(2, "Downtown University", locale=11, carnegie_basic=15, religious_affiliation=30)
        school(3, "Suburban College", locale=21, carnegie_basic=21, religious_affiliation=71)
        school(4, "Heritage University", locale=12, carnegie_basic=22, hbcu=True)
        school(5, "Unreported College")

    def names(self, **params):
        response = self.client.get("/colleges/", params)
        self.assertEqual(response.status_code, 200)
        return [row.name for row in response.context["page"]], response

    def test_liberal_arts(self):
        self.assertEqual(self.names(tag="liberal_arts")[0], ["Hilltop Liberal Arts", "Suburban College"])

    def test_place_tags_are_either_or(self):
        names, _ = self.names(tag=["city", "suburb"])
        self.assertEqual(names, ["Downtown University", "Heritage University", "Suburban College"])

    def test_other_tags_combine(self):
        self.assertEqual(self.names(tag=["liberal_arts", "religious"])[0], ["Suburban College"])
        self.assertEqual(self.names(tag="not_religious")[0], ["Heritage University", "Hilltop Liberal Arts"])
        self.assertEqual(self.names(tag="hbcu")[0], ["Heritage University"])

    def test_unreported_schools_never_match(self):
        for tag in ("city", "liberal_arts", "religious", "not_religious", "hbcu"):
            self.assertNotIn("Unreported College", self.names(tag=tag)[0])

    def test_each_tag_is_a_removable_chip(self):
        _, response = self.names(tag=["liberal_arts", "rural"])
        chips = {chip["label"]: chip["query"] for chip in response.context["form"].active_filters()}
        self.assertEqual(chips["Liberal arts college"], "tag=rural")
        self.assertEqual(chips["Rural campus"], "tag=liberal_arts")

    def test_unknown_tag_is_a_form_error_not_a_500(self):
        names, response = self.names(tag="beach")
        self.assertEqual(names, [])
        self.assertTrue(response.context["form"].errors)


class ImportTraitsTests(TestCase):
    def test_traits_file_sets_fields(self):
        a = school(10, "A")
        b = school(11, "B")
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "traits.csv.gz"
            with gzip.open(path, "wt", newline="") as out:
                writer = csv.writer(out)
                writer.writerow(["unitid", "locale", "religious_affiliation", "hbcu", "carnegie_basic"])
                writer.writerows([["10", "12", "", "1", "21"], ["11", "41", "71", "0", ""], ["99", "11", "", "", ""]])
            with mock.patch.object(import_scorecard, "SNAPSHOT", Path(folder)), \
                    mock.patch.object(import_scorecard, "TRAITS", path):
                count = import_scorecard.import_traits({10: a.pk, 11: b.pk})
        a.refresh_from_db()
        b.refresh_from_db()
        self.assertEqual(count, 2)
        self.assertEqual((a.locale, a.religious_affiliation, a.hbcu, a.carnegie_basic), (12, None, True, 21))
        self.assertEqual((b.locale, b.religious_affiliation, b.hbcu, b.carnegie_basic), (41, 71, False, None))

    def test_missing_file_is_skipped(self):
        with mock.patch.object(import_scorecard, "TRAITS", Path("/nonexistent/traits.csv.gz")):
            self.assertEqual(import_scorecard.import_traits({}), 0)


class TagReasonsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        school(1, "Hilltop Liberal Arts", locale=41, carnegie_basic=21)
        school(2, "Downtown University", locale=11, carnegie_basic=21)

    def test_each_result_lists_the_tags_it_meets(self):
        response = self.client.get("/colleges/", {"tag": ["liberal_arts", "city", "rural"]})
        reasons = {row.name: row.match_reasons for row in response.context["page"]}
        self.assertEqual(reasons["Hilltop Liberal Arts"], ["Liberal arts college", "Rural campus"])
        self.assertEqual(reasons["Downtown University"], ["Liberal arts college", "In a city"])
