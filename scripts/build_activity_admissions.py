"""Build only screened activity-aware historical sample artifacts; no deployment."""

import argparse
import csv
import json
from pathlib import Path

import numpy as np

from evaluate_nonacademic_admissions import TARGETS, evaluate, fit


def build(cases, digest):
    audit = evaluate(cases, digest, "leadership")
    if audit.get("status") != "screen_complete_requires_review":
        raise ValueError("Candidate did not reach model evaluation")
    with cases.open() as stream:
        rows = sorted(csv.DictReader(stream), key=lambda r: (r["group_id"], int(r["unitid"])))
    eligible = [u for u in TARGETS if audit["school_counts"][str(u)]["eligible"]]
    rows = [r for r in rows if int(r["unitid"]) in eligible]
    groups = np.array([r["group_id"] for r in rows])
    schools = np.array([eligible.index(int(r["unitid"])) for r in rows])
    scores = np.array([[float(r["sat_total"]), float(r["gpa_unweighted"])] for r in rows])
    e = np.array([int(r["leadership_reported"]) for r in rows])
    y = np.array([int(r["accepted"]) for r in rows])
    x = np.column_stack((np.eye(len(eligible))[schools], (scores - [1500, 3.9]) / [100, .1], e))
    beta = fit(x, y, len(eligible))
    unique = np.unique(groups)
    indices = {g: np.flatnonzero(groups == g) for g in unique}
    rng, bootstrap = np.random.default_rng(656), []
    for _ in range(200):
        sample = np.concatenate([indices[g] for g in rng.choice(unique, len(unique), replace=True)])
        bootstrap.append(fit(x[sample], y[sample], len(eligible)))
    artifact = {
        "version": "forum-activities-v1", "probability_kind": "historical_source_sample",
        "source_url": "https://github.com/shreybirmiwal/college-predictor",
        "posted_years": [2020, 2024], "application_years_verified": False,
        "feature_rule": "reported-evidence-prototype-v3", "input_sha256": digest,
        "reference": {"sat": 1500, "gpa": 3.9, "leadership": 0},
        "units": {"sat": 100, "gpa": .1, "leadership": 1},
        "slopes": beta[-3:].tolist(), "schools": {},
        "honor_coefficient": None, "pooled_applications": len(rows), "pooled_groups": len(unique),
    }
    for index, unitid in enumerate(eligible):
        if not audit["per_school"][str(unitid)]["incremental_screen_passed"]:
            continue
        mask = schools == index
        artifact["schools"][str(unitid)] = {
            **audit["school_counts"][str(unitid)],
            "intercept": float(beta[index]),
            "ranges": {"sat": [int(scores[mask, 0].min()), int(scores[mask, 0].max())],
                       "gpa": [float(scores[mask, 1].min()), float(scores[mask, 1].max())]},
            "leadership_counts": {str(v): int((e[mask] == v).sum()) for v in (0, 1)},
            "bootstrap": [[float(b[index]), *b[-3:].tolist()] for b in bootstrap],
        }
    return audit, artifact


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", type=Path, required=True)
    parser.add_argument("--input-sha256", required=True)
    parser.add_argument("--audit", type=Path, required=True)
    parser.add_argument("--artifact", type=Path, required=True)
    args = parser.parse_args()
    audit, artifact = build(args.cases, args.input_sha256)
    args.audit.write_text(json.dumps(audit, indent=2, allow_nan=False) + "\n")
    args.artifact.write_text(json.dumps(artifact, indent=2, allow_nan=False) + "\n")
    print(json.dumps({"version": artifact["version"], "slopes": artifact["slopes"],
                      "schools": {k: {q: v[q] for q in ("name", "n", "intercept", "leadership_counts")}
                                  for k, v in artifact["schools"].items()}}, indent=2))
