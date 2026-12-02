"""Build core/data/scorecard_2026/traits.csv.gz: the searchable traits behind core/tags.py.

Reads the same Department of Education institution ZIP as prepare_scorecard.py
and keeps four columns for the schools already in institutions.csv.gz, so the
rest of the snapshot does not change:

    python scripts/prepare_scorecard_traits.py Most-Recent-Cohorts-Institution_11022026.zip core/data/scorecard_2026

LOCALE (11-43), RELAFFIL (religious affiliation code; -1/-2 mean none / not
applicable and become empty), HBCU (0/1) and CCBASIC (Carnegie basic
classification; negative codes become empty).
"""

import argparse
import csv
import gzip
import io
import json
from pathlib import Path
from zipfile import ZipFile

SOURCE = "Most-Recent-Cohorts-Institution.csv"
COLUMNS = {"locale": "LOCALE", "religious_affiliation": "RELAFFIL", "hbcu": "HBCU", "carnegie_basic": "CCBASIC"}


def clean(field, value):
    value = (value or "").strip()
    if value in {"", "NULL", "NA", "PS", "PrivacySuppressed"}:
        return ""
    try:
        number = int(float(value))
    except ValueError:
        return ""
    if field == "hbcu":
        return str(number) if number in (0, 1) else ""
    return str(number) if number > 0 else ""


def wanted_ids(snapshot):
    with gzip.open(snapshot / "institutions.csv.gz", "rt", encoding="utf-8", newline="") as source:
        return {row["unitid"] for row in csv.DictReader(source)}


def prepare(institutions_zip, snapshot):
    ids = wanted_ids(snapshot)
    rows = []
    with ZipFile(institutions_zip) as archive, archive.open(SOURCE) as stream, \
            io.TextIOWrapper(stream, encoding="utf-8-sig", newline="") as source:
        for row in csv.DictReader(source):
            if row["UNITID"] in ids:
                rows.append({"unitid": row["UNITID"],
                             **{field: clean(field, row.get(column)) for field, column in COLUMNS.items()}})
    rows.sort(key=lambda row: int(row["unitid"]))
    with (snapshot / "traits.csv.gz").open("wb") as raw, \
            gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as gz, \
            io.TextIOWrapper(gz, encoding="utf-8", newline="") as dest:
        writer = csv.DictWriter(dest, fieldnames=["unitid", *COLUMNS], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    print(json.dumps({"institutions": len(ids), "with_traits": len(rows),
                      **{field: sum(1 for row in rows if row[field]) for field in COLUMNS}}, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("institutions_zip", type=Path)
    parser.add_argument("snapshot", type=Path)
    args = parser.parse_args()
    prepare(args.institutions_zip, args.snapshot)
