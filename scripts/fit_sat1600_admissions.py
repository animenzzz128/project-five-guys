"""Reproduce the pre-specified A2C 2019 pilot using separately obtained data.

No network access, personal attributes, free text, or raw rows in the output.
Eligibility was fixed before fitting: >=80 distinct school applications and
>=20 of each outcome; only Yale, USC, Brown (UC is now test blind).
Model: shared SAT/100 and UW GPA/0.1 slopes; unpenalized school intercepts;
fixed L2 penalty 1 on slopes. No hyperparameter search or outcome-based aliases.
Screen: positive slopes, pooled AND per-school Brier/log-loss improvement over
training-school prevalence in grouped holdout and grouped 5-fold evaluation.
Passing this screen permits a historical respondent-sample experiment only.
It does NOT establish current applicant-population calibration.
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

SCHOOLS = {
    "Yale University": 130794,
    "University of Southern California": 123961,
    "Brown University": 217156,
}
HASHES = {
    "sanitized_applications.csv": "4bf2120396bdc657592b644613a8bc179a8b97fed89b5d1c2788530e1beafb85",
    "applicant_groups.csv": "3672c9ae3f77a38a42e064691802578567f5717a24c176bcade0f1d2a4910493",
}


def load_rows(root):
    for name, expected in HASHES.items():
        if hashlib.sha256((root / name).read_bytes()).hexdigest() != expected:
            raise ValueError(f"Unreviewed input: {name}")
    with (root / "applicant_groups.csv").open() as stream:
        groups = {r["applicant_id"]: r["conservative_group_id"] for r in csv.DictReader(stream)}
    with (root / "sanitized_applications.csv").open() as stream:
        rows = list(csv.DictReader(stream))
    seen, selected = {}, []
    for row in rows:
        if row["school"] not in SCHOOLS:
            continue
        group = groups[row["applicant_id"]]
        key = group, row["school"]
        values = int(row["sat_total"]), float(row["gpa_unweighted"]), int(row["outcome"] == "accepted")
        assert row["application_year"] == "2019" and row["outcome"] in ("accepted", "rejected")
        assert 400 <= values[0] <= 1600 and values[0] % 10 == 0 and 0 < values[1] <= 4
        if key in seen:
            assert seen[key] == values, "Conflicting duplicate group"
            continue
        seen[key] = values
        selected.append((group, row["school"], *values))
    return sorted(selected)


def fit(x, y):
    def objective(beta):
        z = x @ beta
        penalty = beta.copy()
        penalty[:-2] = 0
        return (np.logaddexp(0, z).sum() - y @ z + .5 * penalty @ penalty,
                x.T @ (expit(z) - y) + penalty)

    result = minimize(objective, np.zeros(x.shape[1]), jac=True, method="L-BFGS-B",
                      options={"maxiter": 2000, "ftol": 1e-12, "gtol": 1e-8})
    if not result.success or not np.isfinite(result.x).all():
        raise ValueError("Model did not converge")
    return result.x


def metrics(y, p, baseline):
    return {
        "n": len(y), "accepted": int(y.sum()), "rejected": int(len(y) - y.sum()),
        "brier": float(brier_score_loss(y, p)),
        "baseline_brier": float(brier_score_loss(y, baseline)),
        "log_loss": float(log_loss(y, p, labels=[0, 1])),
        "baseline_log_loss": float(log_loss(y, baseline, labels=[0, 1])),
    }


def improves(result):
    return result["brier"] < result["baseline_brier"] and result["log_loss"] < result["baseline_log_loss"]


def build(root):
    rows = load_rows(root)
    names = list(SCHOOLS)
    groups = np.array([r[0] for r in rows])
    schools = np.array([names.index(r[1]) for r in rows])
    scores = np.array([[r[2], r[3]] for r in rows], dtype=float)
    y = np.array([r[4] for r in rows])
    x = np.column_stack((np.eye(len(names))[schools], (scores - [1500, 3.9]) / [100, .1]))
    train, test = next(GroupShuffleSplit(n_splits=1, test_size=.25, random_state=656).split(x, y, groups))
    assert not set(groups[train]) & set(groups[test])
    held_beta = fit(x[train], y[train])
    pred = expit(x[test] @ held_beta)
    base = np.array([y[train][schools[train] == s].mean() for s in schools[test]])
    oof, oof_base = np.zeros(len(y)), np.zeros(len(y))
    fold_betas = []
    for fold_train, fold_test in GroupKFold(n_splits=5, shuffle=True, random_state=656).split(x, y, groups):
        assert not set(groups[fold_train]) & set(groups[fold_test])
        beta = fit(x[fold_train], y[fold_train])
        fold_betas.append(beta.tolist())
        oof[fold_test] = expit(x[fold_test] @ beta)
        oof_base[fold_test] = [y[fold_train][schools[fold_train] == s].mean() for s in schools[fold_test]]
    final_beta = fit(x, y)
    audit = {
        "version": "a2c2019-sat1600-v1", "source_year": 2019, "input_sha256": HASHES,
        "applications": len(rows), "anonymous_groups": len(set(groups)),
        "method": "shared slopes; school intercepts; fixed slope L2=1; no tuning",
        "reference": {"sat": 1500, "gpa": 3.9}, "units": {"sat": 100, "gpa": .1},
        "split": {"seed": 656, "holdout_fraction": .25, "grouped_cv_folds": 5},
        "holdout": metrics(y[test], pred, base), "grouped_oof": metrics(y, oof, oof_base),
        "holdout_coefficients": held_beta.tolist(), "fold_coefficients": fold_betas,
        "final_coefficients": final_beta.tolist(), "schools": {},
    }
    positive = all(b[-2] > 0 and b[-1] > 0 for b in [held_beta, final_beta, *fold_betas])
    pooled_pass = positive and improves(audit["holdout"]) and improves(audit["grouped_oof"])
    for s, name in enumerate(names):
        mask, test_mask = schools == s, schools[test] == s
        count, accepted = int(mask.sum()), int(y[mask].sum())
        holdout = metrics(y[test][test_mask], pred[test_mask], base[test_mask])
        oof_result = metrics(y[mask], oof[mask], oof_base[mask])
        audit["schools"][str(SCHOOLS[name])] = {
            "name": name, "n": count, "accepted": accepted, "rejected": count - accepted,
            "ranges": {"sat": [int(scores[mask, 0].min()), int(scores[mask, 0].max())],
                       "gpa": [float(scores[mask, 1].min()), float(scores[mask, 1].max())]},
            "holdout": holdout, "grouped_oof": oof_result,
            "screen_passed": bool(pooled_pass and count >= 80 and min(accepted, count - accepted) >= 20
                                  and min(holdout["accepted"], holdout["rejected"]) >= 3
                                  and improves(holdout) and improves(oof_result)),
        }
    # Cluster bootstrap: resample complete anonymous groups, never school rows.
    # This measures model instability in this source, NOT population coverage.
    rng = np.random.default_rng(656)
    unique_groups = np.unique(groups)
    indices = {g: np.flatnonzero(groups == g) for g in unique_groups}
    bootstrap = []
    for _ in range(200):
        sample = np.concatenate([indices[g] for g in rng.choice(unique_groups, len(unique_groups), replace=True)])
        bootstrap.append(fit(x[sample], y[sample]).tolist())
    audit["bootstrap"] = {"unit": "anonymous applicant group", "seed": 656, "resamples": 200,
                          "interpretation": "conditional model instability; not a current-chance confidence interval"}
    artifact = {
        "version": audit["version"], "source_year": 2019,
        "probability_kind": "historical_source_sample",
        "source_url": "https://www.reddit.com/r/ApplyingToCollege/comments/bigth3/",
        "reference": audit["reference"], "units": audit["units"],
        "slopes": final_beta[-2:].tolist(), "schools": {},
    }
    for s, name in enumerate(names):
        school = audit["schools"][str(SCHOOLS[name])]
        if school["screen_passed"]:
            artifact["schools"][str(SCHOOLS[name])] = {
                **school, "intercept": float(final_beta[s]),
                "bootstrap": [[b[s], *b[-2:]] for b in bootstrap],
            }
    return audit, artifact


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, required=True)
    parser.add_argument("--audit", type=Path, required=True)
    parser.add_argument("--artifact", type=Path)
    args = parser.parse_args()
    audit, artifact = build(args.data_dir)
    args.audit.parent.mkdir(parents=True, exist_ok=True)
    args.audit.write_text(json.dumps(audit, indent=2, allow_nan=False) + "\n")
    if args.artifact:
        args.artifact.parent.mkdir(parents=True, exist_ok=True)
        args.artifact.write_text(json.dumps(artifact, indent=2, allow_nan=False) + "\n")
    print(json.dumps(audit, indent=2))
