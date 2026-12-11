"""Recheck score tokens in an existing candidate set without reading outcomes.

Reject SAT subject/section ambiguity and whole non-4.0 GPA tokens; never turn
100 into 1 or 4.3 into 4. Output remains a private minimized research input.
"""

import argparse
import csv
import hashlib
import json
import re
from collections import Counter
from pathlib import Path

NUMBER = r"(?<![\w.])([+-]?\d+(?:\.\d+)?)(?![\d.])"
UW = r"(?:UW|unweighted)"
SAT_HEADER = re.compile(r"^SAT(?:\s+I)?(?:\s*(?:/|and)\s*ACT)?\b", re.I)
SAT_COMPONENT = re.compile(r"^SAT\s*(?:II\b|2\b|subjects?\b|math\b|reading\b|writing\b|EBRW\b|verbal\b)", re.I)
NEGATIVE = re.compile(r"(?:didn['’]?t|did not|not|never)\s+(?:submit|report|send)|test[ -]optional|not\s+submitt", re.I)


def lines(text):
    return [line.replace("**", "").replace("__", "").strip().lstrip("#>*- ").strip()
            for line in text.splitlines()]


def sat_score(text):
    values = set()
    for line in lines(text):
        if not SAT_HEADER.match(line) or SAT_COMPONENT.match(line):
            continue
        if NEGATIVE.search(line) or re.search(r"/\s*2400\b|2400\s*(?:scale|point)", line, re.I):
            return None
        score_text = re.sub(r"/\s*1600\b", "", line)
        candidates = [int(v) for v in re.findall(r"(?<![\d.])([1-9]\d{2,3})(?![\d.])", score_text)]
        totals = [v for v in candidates if 1000 <= v <= 1600 and v % 10 == 0]
        if not totals and re.search(r"\btotal\b|/\s*1600\b", line, re.I):
            totals = [v for v in candidates if 400 <= v < 1000 and v % 10 == 0]
        values.update(totals)
    return next(iter(values)) if len(values) == 1 else None


def uw_gpa(text):
    values, explicit = set(), False
    for line in lines(text):
        if "gpa" not in line.lower() or not re.search(r"\b" + UW + r"\b", line, re.I):
            continue
        # Explicit value before its UW label, optionally with its denominator.
        hits = re.findall(NUMBER + r"(?:\s*/\s*(\d+(?:\.\d+)?))?\s*\(?" + UW + r"\b", line, re.I)
        if not hits:
            # Ordered UW/W values: the second value is weighted GPA, not a scale.
            ordered = re.search(r"GPA\s*\(\s*UW\s*/\s*W\s*\)\s*:\s*" + NUMBER, line, re.I)
            if ordered:
                hits = [(ordered.group(1), "")]
            else:
                prefix = r"(?:\b" + UW + r"\s*(?:GPA)?|GPA\s*\(\s*" + UW + r"\s*\))\s*[:=]\s*"
                labeled = re.search(prefix + NUMBER + r"(?:\s*/\s*(\d+(?:\.\d+)?))?", line, re.I)
                if labeled:
                    hits = [(labeled.group(1), labeled.group(2) or "")]
        for value, scale in hits:
            value = float(value)
            if not 0 < value <= 4 or scale and float(scale) != 4:
                return None, False
            values.add(value)
            explicit = explicit or bool(scale)
        stated_scale = re.search(r"(?:out of|on a)\s*(\d+(?:\.\d+)?)\s*(?:scale)?", line, re.I)
        if hits and stated_scale:
            if float(stated_scale.group(1)) != 4:
                return None, False
            explicit = True
    return (next(iter(values)), explicit) if len(values) == 1 else (None, False)


def revalidate(source, features, output):
    with features.open() as stream:
        reader = csv.DictReader(stream)
        fields, candidates = reader.fieldnames, {row["source_post_id"]: row for row in reader}
    counts, accepted = Counter(), []
    with source.open() as stream:
        for raw in stream:
            post = json.loads(raw)
            if post["id"] not in candidates:
                continue
            row = dict(candidates[post["id"]])
            counts["audited_posts"] += 1
            sat = sat_score(post["selftext"])
            gpa, explicit = uw_gpa(post["selftext"])
            if sat is None:
                counts["ambiguous_or_unsupported_sat"] += 1
            if gpa is None:
                counts["ambiguous_or_non4_gpa"] += 1
            if sat is None or gpa is None:
                continue
            counts["corrected_numeric_values"] += int(sat != int(row["sat_total"]) or
                                                       gpa != float(row["gpa_unweighted_candidate"]))
            row.update(sat_total=sat, gpa_unweighted_candidate=gpa, gpa_scale_4_explicit=explicit)
            accepted.append(row)
    accepted.sort(key=lambda row: row["source_post_id"])
    with output.open("w") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(accepted)
    counts["retained_posts"] = len(accepted)
    return {"version": "numeric-revalidation-v1", "counts": dict(counts),
            "source_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
            "features_sha256": hashlib.sha256(features.read_bytes()).hexdigest(),
            "output_sha256": hashlib.sha256(output.read_bytes()).hexdigest(),
            "reason": "fix component SAT ambiguity and partial numeric GPA token parsing; not outcome-based trimming"}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--features", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--audit", type=Path, required=True)
    args = parser.parse_args()
    audit = revalidate(args.source, args.features, args.output)
    args.audit.write_text(json.dumps(audit, indent=2) + "\n")
    print(json.dumps(audit, indent=2))
