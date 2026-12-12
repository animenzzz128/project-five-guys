"""Real failure formats in the candidate parser, independent of applicant data."""
from django.test import SimpleTestCase

from scripts.revalidate_case_scores import sat_score, uw_gpa


class CandidateScoreParsingTests(SimpleTestCase):
    def test_whole_gpa_tokens_and_denominators(self):
        for text, expected in [
            ("GPA (UW/W): 100/100", None), ("GPA (UW): 4.3/4.3", None),
            ("GPA (UW): 3.8/5.0", None), ("GPA (UW/W): 3.95/4.5", 3.95),
            ("GPA: 3.9 UW, 4.5 W", 3.9), ("UW GPA: 3.7/4.0", 3.7),
            ("GPA: 3.85/4.0 UW, 4.3 W", 3.85), ("GPA (UW): -3.9", None),
            ("GPA (UW): 3.8 on a 5.0 scale", None),
        ]:
            with self.subTest(text=text):
                self.assertEqual(uw_gpa(text)[0], expected)

    def test_sat_components_denominators_legacy_and_non_submission(self):
        for text, expected in [
            ("SAT Subject Tests: Math 800", None), ("SAT: Math 800", None), ("SAT II: 800", None),
            ("SAT: 1540 (Math 800, Reading 740)", 1540), ("SAT total: 980/1600", 980),
            ("SAT: 1600/2400", None), ("SAT: 1500 (not submitted)", None),
            ("SAT: 1510/1600", 1510), ("SAT: 1500 single; 1530 superscore", None),
        ]:
            with self.subTest(text=text):
                self.assertEqual(sat_score(text), expected)
