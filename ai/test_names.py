"""The shared school-name matcher (#109): word order, shared names and typos."""

from django.test import TestCase

from ai.names import match_school
from core.models import Institution

NAMES = (
    ("University of Miami", 12000),
    ("Miami University-Oxford", 17000),
    ("Miami University-Hamilton", 3000),
    ("Miami Dade College", 90000),
    ("Rice University", 4500),
    ("Luther Rice College & Seminary", 900),
    ("Washington College", 1000),
    ("Washington State University", 25000),
    ("Georgetown University", 7000),
    ("Georgetown College", 1500),
    ("Massachusetts Institute of Technology", 4600),
    ("Smith College", 2500),
    ("Yale University", 6500),
)


class MatchSchoolTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        for unit, (name, size) in enumerate(NAMES, start=1):
            Institution.objects.create(unitid=unit, name=name, state="FL", enrollment_undergrad=size,
                                       data_release="2026-11-02")

    def names(self, match):
        return {school.name for school in match.others}

    def test_x_university_is_not_university_of_x(self):
        match = match_school("Miami University")
        self.assertIsNone(match.school)  # two campuses share the name: the student picks
        self.assertEqual(self.names(match), {"Miami University-Oxford", "Miami University-Hamilton"})
        self.assertEqual(match_school("University of Miami").school.name, "University of Miami")

    def test_a_bare_shared_name_is_never_picked_for_the_student(self):
        match = match_school("Miami")
        self.assertIsNone(match.school)
        self.assertEqual(self.names(match), {"University of Miami", "Miami University-Oxford",
                                             "Miami University-Hamilton", "Miami Dade College"})
        match = match_school("Washington")
        self.assertIsNone(match.school)
        self.assertIn("Washington State University", self.names(match))

    def test_a_name_no_other_college_starts_with_still_wins(self):
        match = match_school("Rice")  # Luther Rice College only has "Rice" in the middle
        self.assertEqual(match.school.name, "Rice University")
        self.assertEqual(self.names(match), {"Luther Rice College & Seminary"})

    def test_short_names_and_exact_names(self):
        self.assertEqual(match_school("MIT").school.name, "Massachusetts Institute of Technology")
        self.assertEqual(match_school("yale university").school.name, "Yale University")
        self.assertFalse(match_school("Yale").fuzzy)

    def test_a_typo_suggests_names_but_never_picks(self):
        match = match_school("miami unversity")
        self.assertIsNone(match.school)
        self.assertTrue(match.fuzzy)
        self.assertEqual(self.names(match), {"Miami University-Oxford", "Miami University-Hamilton"})
        match = match_school("Georgtown")
        self.assertTrue(match.fuzzy)
        self.assertEqual(self.names(match), {"Georgetown University", "Georgetown College"})
        match = match_school("Yael")
        self.assertTrue(match.fuzzy)
        self.assertEqual(self.names(match), {"Yale University"})

    def test_nothing_close_matches_nothing(self):
        match = match_school("Hogwarts School")
        self.assertIsNone(match.school)
        self.assertEqual(match.others, [])
        self.assertFalse(match.fuzzy)
