"""Join two independently audited minimized files without reading narratives.

No training, networking, identities, protected attributes or missing-value
imputation. Outputs contain private case rows: keep them OUTSIDE the repository.
"""

import argparse
import csv
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path

HASHES = {
    "features": "01d3ff96c3129a9275819a0c18496ebd31186307325c670be0d9b2ff3d0b9da0",
    "outcomes": "6efbc507368ef158127dcfabfb1a5440ad05475615839fd40ef2de6d6082bd37",
}
TARGETS = {"YALE": 130794, "USC": 123961, "BROWN": 217156}
FIELDS = ["group_id", "unitid", "sat_total", "gpa_unweighted", "leadership_reported",
          "national_honor_reported", "accepted", "gpa_scale_4_explicit", "cycle_status"]


def read_checked(path, kind):
    if hashlib.sha256(path.read_bytes()).hexdigest() != HASHES[kind]:
        raise ValueError(f"Unreviewed {kind} file")
    with path.open() as stream:
        return list(csv.DictReader(stream))


def prepare(features_path, outcomes_path, output_dir):
    features = {r["source_post_id"]: r for r in read_checked(features_path, "features")}
    outcomes = read_checked(outcomes_path, "outcomes")
    report = {"input_sha256": HASHES, "feature_posts": len(features), "modes": {},
              "scope": "Yale/USC/Brown self-reported historical outcomes; unknown cycles are not confirmed years"}
    output_dir.mkdir(parents=True, exist_ok=True)
    for mode in ("leadership", "leadership_and_honor"):
        grouped, dropped = defaultdict(list), Counter()
        for outcome in outcomes:
            if outcome["school"] not in TARGETS:
                continue
            f = features.get(outcome["source_post_id"])
            if f is None:
                dropped["no_feature_record"] += 1
                continue
            if f["leadership_evidence"] not in ("0", "1"):
                dropped["unknown_leadership"] += 1
                continue
            if mode == "leadership_and_honor" and f["national_honor_evidence"] not in ("0", "1"):
                dropped["unknown_honor"] += 1
                continue
            if outcome["outcome"] not in ("accepted", "rejected"):
                raise ValueError("Nonfinal label")
            row = {
                "group_id": outcome["conservative_group_id"], "unitid": TARGETS[outcome["school"]],
                "sat_total": int(f["sat_total"]), "gpa_unweighted": float(f["gpa_unweighted_candidate"]),
                "leadership_reported": int(f["leadership_evidence"]),
                "national_honor_reported": int(f["national_honor_evidence"]) if mode == "leadership_and_honor" else "",
                "accepted": int(outcome["outcome"] == "accepted"),
                "gpa_scale_4_explicit": f["gpa_scale_4_explicit"], "cycle_status": outcome["cycle_status"],
            }
            grouped[(row["group_id"], row["unitid"])].append(row)
        selected = []
        for rows in grouped.values():
            signatures = {tuple(r[k] for k in FIELDS[:7]) for r in rows}
            if len(signatures) != 1:
                dropped["inconsistent_group_school_rows"] += len(rows)
                continue
            row = dict(rows[0])
            row["gpa_scale_4_explicit"] = all(r["gpa_scale_4_explicit"] == "True" for r in rows)
            if any(r["cycle_status"] == "unknown" for r in rows):
                row["cycle_status"] = "unknown"
            selected.append(row)
            dropped["identical_group_school_duplicates"] += len(rows) - 1
        selected.sort(key=lambda r: (r["group_id"], r["unitid"]))
        path = output_dir / f"{mode}_cases.csv"
        with path.open("w") as stream:
            writer = csv.DictWriter(stream, fieldnames=FIELDS)
            writer.writeheader()
            writer.writerows(selected)
        report["modes"][mode] = {
            "cases": len(selected), "groups": len({r["group_id"] for r in selected}),
            "explicit_gpa_scale_cases": sum(r["gpa_scale_4_explicit"] for r in selected),
            "unknown_cycle_cases": sum(r["cycle_status"] == "unknown" for r in selected),
            "dropped": dict(dropped), "case_file_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        }
    (output_dir / "join-audit.json").write_text(json.dumps(report, indent=2) + "\n")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--features", type=Path, required=True)
    parser.add_argument("--outcomes", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(prepare(args.features, args.outcomes, args.output_dir), indent=2))
