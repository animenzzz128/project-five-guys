"""Offline test for scripts/prepare_scorecard_traits.py."""

import csv
import gzip
import io
import tempfile
from contextlib import redirect_stdout
from pathlib import Path
from unittest import TestCase
from zipfile import ZipFile

from scripts.prepare_scorecard_traits import prepare


class PrepareTraitsTests(TestCase):
    def test_keeps_snapshot_schools_and_cleans_codes(self):
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            with gzip.open(folder / "institutions.csv.gz", "wt", newline="") as out:
                out.write("unitid,name\n2,B\n1,A\n")
            source = io.StringIO()
            writer = csv.writer(source)
            writer.writerow(["UNITID", "LOCALE", "RELAFFIL", "HBCU", "CCBASIC", "OTHER"])
            writer.writerows([["1", "12", "-2", "0", "21", "x"], ["2", "41", "71", "1", "-2", "x"],
                              ["3", "11", "", "0", "15", "x"]])
            with ZipFile(folder / "inst.zip", "w") as archive:
                archive.writestr("Most-Recent-Cohorts-Institution.csv", source.getvalue())
            with redirect_stdout(io.StringIO()):
                prepare(folder / "inst.zip", folder)
            with gzip.open(folder / "traits.csv.gz", "rt", newline="") as result:
                rows = list(csv.DictReader(result))
        self.assertEqual(rows, [
            {"unitid": "1", "locale": "12", "religious_affiliation": "", "hbcu": "0", "carnegie_basic": "21"},
            {"unitid": "2", "locale": "41", "religious_affiliation": "71", "hbcu": "1", "carnegie_basic": ""},
        ])
