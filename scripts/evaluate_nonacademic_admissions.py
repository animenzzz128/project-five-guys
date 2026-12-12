"""Evaluate a case-backed extension; never alter the bundled student model.

Input is a separately audited, minimized applicant-school table. No network,
raw narratives, identities or protected attributes. Feature coding and outcome
audits must be completed independently before constructing this input.

Predeclared before inspecting fitted results: primary Yale/USC/Brown only,
school n>=80 with >=20 outcomes per class; fixed slope L2=1, free school
intercepts. Two predeclared feature sets: leadership only, or leadership plus
honor. Neither fills unknown honors with zero. Compare each extension with an
academic-only model on exactly
the same cases and grouped splits, seed 656. No tuning, weights guessed from
anecdotes, or selecting a fresh seed after seeing validation results.
"""

import argparse
import csv
import hashlib
import json
from pathlib import Path

import numpy as np
from scipy.optimize import minimize
from scipy.special import expit
from sklearn.metrics import brier_score_loss, log_loss
from sklearn.model_selection import GroupKFold, GroupShuffleSplit

TARGETS = {130794: "Yale University", 123961: "University of Southern California", 217156: "Brown University"}
FEATURES = ["sat_per_100", "uw_gpa_per_0_1", "leadership_reported", "national_honor_reported"]


def fit(x, y, schools):
    def objective(beta):
        z = x @ beta
        penalty = beta.copy()
        penalty[:schools] = 0
        return (np.logaddexp(0, z).sum() - y @ z + .5 * penalty @ penalty,
                x.T @ (expit(z) - y) + penalty)

    result = minimize(objective, np.zeros(x.shape[1]), jac=True, method="L-BFGS-B",
                      options={"maxiter": 2000, "ftol": 1e-12, "gtol": 1e-8})
    if not result.success or not np.isfinite(result.x).all():
        raise ValueError("Model did not converge")
    return result.x


def metrics(y, prediction):
    return {"brier": float(brier_score_loss(y, prediction)),
            "log_loss": float(log_loss(y, prediction, labels=[0, 1]))}


def improvement(full, baseline):
    return all(full[metric] < baseline[metric] for metric in ("brier", "log_loss"))


def evaluate(path, expected_hash, feature_set="leadership_and_honor"):
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if digest != expected_hash:
        raise ValueError("Unreviewed input hash")
    with path.open() as stream:
        raw = list(csv.DictReader(stream))
    rows, seen = [], set()
    for row in raw:
        unitid = int(row["unitid"])
        if unitid not in TARGETS:
            continue
        key = row["group_id"], unitid
        if key in seen:
            raise ValueError("Resolve repeated group-school records before fitting")
        seen.add(key)
        sat, gpa = float(row["sat_total"]), float(row["gpa_unweighted"])
        leadership = int(row["leadership_reported"])
        honor = int(row["national_honor_reported"]) if feature_set == "leadership_and_honor" else None
        outcome = int(row["accepted"])
        if not (400 <= sat <= 1600 and sat % 10 == 0 and 0 < gpa <= 4 and
                leadership in (0, 1) and honor in (0, 1, None) and outcome in (0, 1)):
            raise ValueError("Unsupported inputs; missing is not zero")
        rows.append((row["group_id"], unitid, sat, gpa, leadership, honor, outcome))
    rows.sort()
    counts = {}
    for unitid, name in TARGETS.items():
        cases = [r for r in rows if r[1] == unitid]
        admitted = sum(r[-1] for r in cases)
        counts[str(unitid)] = {"name": name, "n": len(cases), "accepted": admitted,
                               "rejected": len(cases) - admitted,
                               "eligible": len(cases) >= 80 and min(admitted, len(cases) - admitted) >= 20}
    eligible = [u for u in TARGETS if counts[str(u)]["eligible"]]
    selected_features = FEATURES if feature_set == "leadership_and_honor" else FEATURES[:3]
    audit = {"version": "nonacademic-candidate-v1", "input_sha256": digest,
             "features": selected_features, "school_counts": counts, "runtime_changed": False,
             "interpretation": "exploratory mixed historical self-report sample; not current calibration",
             "split": {"seed": 656, "holdout_fraction": .25, "grouped_folds": 5},
             "penalty": "0.5 * sum(shared_slopes**2); free school intercepts"}
    if not eligible:
        return {**audit, "status": "insufficient_complete_cases"}
    rows = [r for r in rows if r[1] in eligible]
    groups = np.array([r[0] for r in rows])
    schools = np.array([eligible.index(r[1]) for r in rows])
    y = np.array([r[-1] for r in rows])
    continuous = (np.array([[r[2], r[3]] for r in rows]) - [1500, 3.9]) / [100, .1]
    indicators = np.array([[r[4], r[5]] if feature_set == "leadership_and_honor" else [r[4]] for r in rows])
    academic = np.column_stack((np.eye(len(eligible))[schools], continuous))
    full = np.column_stack((academic, indicators))
    audit.update(applications=len(rows), anonymous_groups=len(set(groups)),
                 reported_positive_counts=indicators.sum(axis=0).tolist())
    # Repeated applications must not inflate the number supporting a feature.
    group_support = {FEATURES[j + 2]: {str(value): len(set(groups[indicators[:, j] == value]))
                                     for value in (0, 1)} for j in range(indicators.shape[1])}
    audit["feature_group_support"] = group_support
    if any(min(counts.values()) < 20 for counts in group_support.values()):
        return {**audit, "status": "insufficient_feature_variation"}
    train, test = next(GroupShuffleSplit(n_splits=1, test_size=.25, random_state=656).split(full, y, groups))
    if set(groups[train]) & set(groups[test]):
        raise ValueError("Applicant leakage")
    held_coefficients, held_predictions, oof_predictions, fold_coefficients = {}, {}, {}, {}
    for label, x in (("academic_only", academic), ("with_nonacademic", full)):
        beta = fit(x[train], y[train], len(eligible))
        held_coefficients[label], held_predictions[label] = beta.tolist(), expit(x[test] @ beta)
        oof_predictions[label], fold_coefficients[label] = np.zeros(len(y)), []
        for tr, te in GroupKFold(n_splits=5, shuffle=True, random_state=656).split(x, y, groups):
            if set(groups[tr]) & set(groups[te]):
                raise ValueError("Applicant leakage")
            beta = fit(x[tr], y[tr], len(eligible))
            oof_predictions[label][te] = expit(x[te] @ beta)
            fold_coefficients[label].append(beta.tolist())
    audit["holdout_coefficients"], audit["fold_coefficients"] = held_coefficients, fold_coefficients
    audit["holdout"] = {label: metrics(y[test], p) for label, p in held_predictions.items()}
    audit["grouped_oof"] = {label: metrics(y, p) for label, p in oof_predictions.items()}
    audit["final_coefficients"] = {label: fit(x, y, len(eligible)).tolist()
                                   for label, x in (("academic_only", academic), ("with_nonacademic", full))}
    audit["coefficient_order"] = [TARGETS[u] + " intercept" for u in eligible] + selected_features
    positive = all(all(v > 0 for v in b[len(eligible):]) for b in [
        held_coefficients["with_nonacademic"], audit["final_coefficients"]["with_nonacademic"],
        *fold_coefficients["with_nonacademic"]])
    audit["positive_slopes_in_all_fits"] = positive
    pooled = positive and all(improvement(audit[split]["with_nonacademic"], audit[split]["academic_only"])
                              for split in ("holdout", "grouped_oof"))
    audit["per_school"] = {}
    for index, unitid in enumerate(eligible):
        mask, held_mask = schools == index, schools[test] == index
        by_school = {
            "holdout_n": int(held_mask.sum()), "holdout_accepted": int(y[test][held_mask].sum()),
            "holdout": {label: metrics(y[test][held_mask], p[held_mask]) for label, p in held_predictions.items()},
            "grouped_oof": {label: metrics(y[mask], p[mask]) for label, p in oof_predictions.items()},
        }
        by_school["incremental_screen_passed"] = bool(
            pooled and min(by_school["holdout_accepted"],
                           by_school["holdout_n"] - by_school["holdout_accepted"]) >= 3 and
            all(improvement(by_school[split]["with_nonacademic"], by_school[split]["academic_only"])
                for split in ("holdout", "grouped_oof")))
        audit["per_school"][str(unitid)] = by_school
    audit["status"] = "screen_complete_requires_review"
    return audit


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", type=Path, required=True)
    parser.add_argument("--input-sha256", required=True)
    parser.add_argument("--audit", type=Path, required=True)
    parser.add_argument("--feature-set", choices=["leadership", "leadership_and_honor"], default="leadership_and_honor")
    args = parser.parse_args()
    report = evaluate(args.cases, args.input_sha256, args.feature_set)
    args.audit.parent.mkdir(parents=True, exist_ok=True)
    args.audit.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
    print(json.dumps(report, indent=2))
