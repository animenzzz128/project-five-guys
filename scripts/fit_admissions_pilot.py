"""Reproduce the historical CMU coefficient pilot using separately obtained source files.

No downloads, database access, raw-data redistribution, or runtime dependency.
See docs/admissions-model.md for provenance, input hashes and limitations.
"""

import argparse
import hashlib
import json
import platform
from pathlib import Path

import numpy as np
import pandas as pd
import scipy
import sklearn
from scipy.special import expit
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss, log_loss, roc_auc_score
from sklearn.model_selection import StratifiedGroupKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from threadpoolctl import threadpool_limits


ROOT = Path(__file__).resolve().parent
SEED = 656
ANCHOR = np.array([4.0, 2100.0])
UNITS = np.array([0.1, 100.0])
TERMS = ["intercept_at_gpa4_sat2400_2100", "gpa_per_0_1", "sat2400_per_100"]


def load_csv(data_dir, name):
    expected = {"cmu_train.csv": "f37325094b96edc2b5fd6cbe7b0e2802eb0a5c55aa11a8066641ee37b8e5fc64",
                "cmu_holdout.csv": "04c22ac81b92a6bf7ce7cb1696116a101cc99a4d0348cddb4a18701a70a69299"}
    if hashlib.sha256((data_dir / name).read_bytes()).hexdigest() != expected[name]:
        raise ValueError(f"Unexpected source file: {name}. Do not silently substitute another dataset.")
    frame = pd.read_csv(data_dir / name, header=None,
                        names=["gpa_as_reported", "sat2400_as_reported", "admitted"])
    assert frame.shape[1] == 3 and not frame.isna().any().any()
    assert np.isfinite(frame.to_numpy()).all()
    assert set(frame.admitted.unique()) == {0, 1}
    assert frame.gpa_as_reported.between(0, 6).all()
    assert frame.sat2400_as_reported.between(600, 2400).all()
    return frame


def fit(x, y, c=1.0):
    # C fixed before evaluation. Scaling is learned exclusively from each fit's training rows.
    return make_pipeline(StandardScaler(), LogisticRegression(
        C=c, solver="lbfgs", max_iter=5000, random_state=SEED)).fit(x, y)


def readable_coefficients(model):
    scaler, logistic = model.steps[0][1], model.steps[1][1]
    raw = logistic.coef_[0] / scaler.scale_
    intercept = logistic.intercept_[0] + raw @ (ANCHOR - scaler.mean_)
    return np.r_[intercept, raw * UNITS]


def metrics(y, probabilities):
    return {"n": len(y), "admitted": int(np.sum(y)),
            "brier": float(brier_score_loss(y, probabilities)),
            "log_loss": float(log_loss(y, probabilities, labels=[0, 1])),
            "auc": float(roc_auc_score(y, probabilities))}


def fingerprint_groups(x):
    # Equal feature pairs may represent different people. Grouping is conservative
    # for validation, not a claim that these rows identify the same applicant.
    return np.array([f"{row[0]:.12g}|{row[1]:.12g}" for row in x])


def main(bootstrap_repetitions, data_dir, outdir):
    train, holdout = load_csv(data_dir, "cmu_train.csv"), load_csv(data_dir, "cmu_holdout.csv")
    full = pd.concat([train, holdout], ignore_index=True)
    x, y = train.iloc[:, :2].to_numpy(), train.admitted.to_numpy()
    xt, yt = holdout.iloc[:, :2].to_numpy(), holdout.admitted.to_numpy()
    assert len(train) == 67 and len(holdout) == 15
    train_pairs, test_pairs = set(map(tuple, x)), set(map(tuple, xt))
    assert not train_pairs.intersection(test_pairs), "Observed feature-pair overlap across source split"

    model = fit(x, y)
    coefficients = readable_coefficients(model)
    # Check that the readable formula exactly reconstructs the fitted pipeline.
    all_x = full.iloc[:, :2].to_numpy()
    manual = expit(coefficients[0] + ((all_x - ANCHOR) / UNITS) @ coefficients[1:])
    assert np.allclose(manual, model.predict_proba(all_x)[:, 1], atol=1e-12)

    p_test = model.predict_proba(xt)[:, 1]
    p_baseline = np.full(len(yt), y.mean())
    fixed_holdout = {"model": metrics(yt, p_test), "training_prevalence_baseline": metrics(yt, p_baseline)}

    splitter = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=SEED)
    groups = fingerprint_groups(x)
    oof, oof_baseline = np.empty(len(y)), np.empty(len(y))
    fold_rows = []
    for fold, (a, b) in enumerate(splitter.split(x, y, groups), start=1):
        assert not set(groups[a]).intersection(groups[b])
        local_model = fit(x[a], y[a])
        oof[b] = local_model.predict_proba(x[b])[:, 1]
        oof_baseline[b] = y[a].mean()
        fold_rows.append({"fold": fold, "train_n": len(a), "validation_n": len(b),
                          "validation_admitted": int(y[b].sum())})
    internal_cv = {"model": metrics(y, oof), "fold_training_prevalence_baseline": metrics(y, oof_baseline),
                   "folds": fold_rows}

    rng = np.random.default_rng(SEED)
    bootstrap = []
    while len(bootstrap) < bootstrap_repetitions:
        sampled = rng.integers(0, len(y), size=len(y))
        if len(np.unique(y[sampled])) < 2:
            continue
        bootstrap.append(readable_coefficients(fit(x[sampled], y[sampled])))
    bootstrap = np.asarray(bootstrap)
    intervals = np.quantile(bootstrap, [0.025, 0.975], axis=0)

    sensitivity = []
    for c in [0.1, 1.0, 10.0]:
        sensitivity.append({"analysis": "regularization", "C": c,
                            "coefficients": dict(zip(TERMS, readable_coefficients(fit(x, y, c)).tolist()))})
    dedup = train.drop_duplicates()
    sensitivity.append({"analysis": "remove_identical_triplets_sensitivity_only", "n": len(dedup),
                        "coefficients": dict(zip(TERMS, readable_coefficients(
                            fit(dedup.iloc[:, :2].to_numpy(), dedup.admitted.to_numpy())).tolist()))})

    audit = {
        "all_rows": len(full), "training_rows": len(train), "holdout_rows": len(holdout),
        "training_admitted": int(y.sum()), "holdout_admitted": int(yt.sum()),
        "all_admitted": int(full.admitted.sum()), "all_denied": int((full.admitted == 0).sum()),
        "unique_feature_label_triplets": len(full.drop_duplicates()),
        "excess_identical_triplets": int(full.duplicated().sum()),
        "unique_feature_pairs": len(full.iloc[:, :2].drop_duplicates()),
        "gpa_range": [float(full.gpa_as_reported.min()), float(full.gpa_as_reported.max())],
        "gpa_over_4_rows": int((full.gpa_as_reported > 4).sum()),
        "sat2400_range": [float(full.sat2400_as_reported.min()), float(full.sat2400_as_reported.max())],
        "sat_not_multiple_of_10_rows": int((full.sat2400_as_reported % 10 != 0).sum()),
        "train_test_feature_overlap": len(train_pairs.intersection(test_pairs)),
        "holdout_min_accepted_gpa": float(holdout.loc[holdout.admitted == 1, "gpa_as_reported"].min()),
        "holdout_max_denied_gpa": float(holdout.loc[holdout.admitted == 0, "gpa_as_reported"].max()),
        "note": "Rows are not verified distinct applicants. No applicant IDs or grading-scale labels exist. No score correction or modern-SAT conversion performed.",
    }
    coefficient_rows = []
    for j, term in enumerate(TERMS):
        coefficient_rows.append({"term": term, "beta": float(coefficients[j]),
                                 "within_file_bootstrap_p2_5": float(intervals[0, j]),
                                 "within_file_bootstrap_p97_5": float(intervals[1, j]),
                                 "bootstrap_positive_fraction": float(np.mean(bootstrap[:, j] > 0)),
                                 "odds_multiplier_per_defined_unit": float(np.exp(coefficients[j])) if j else None})
    output = {
        "analysis_date": "2026-12-10", "status": "exploratory_not_production", "production_ready": False,
        "method": {"model": "binary L2-regularized logistic regression", "C": 1.0,
                   "penalty_space": "training-standardized GPA and SAT2400", "seed": SEED,
                   "fit_rows": 67, "source_holdout_rows": 15, "test_used_for_tuning": False,
                   "bootstrap_repetitions": bootstrap_repetitions},
        "formula": {"link": "sigmoid", "intercept": float(coefficients[0]),
                    "terms": [{"feature": "gpa_as_reported", "center": 4.0, "unit": 0.1, "beta": float(coefficients[1])},
                              {"feature": "sat2400_as_reported", "center": 2100.0, "unit": 100.0, "beta": float(coefficients[2])}],
                    "domain": "Only descriptive of this historical source sample; not current CMU or SAT1600."},
        "unestimated_features": {f: {"beta": None, "reason": "not observed in this source"}
                                 for f in ["course_rigor", "activities", "honors", "essay"]},
        "coefficients": coefficient_rows, "audit": audit,
        "source_holdout_evaluation": fixed_holdout, "training_grouped_5fold_evaluation": internal_cv,
        "sensitivity": sensitivity,
        "bootstrap_scope": "Conditional percentile ranges from resampling the 67 observed rows as independent records; not population confidence intervals or personal admission intervals. Does not correct self-selection, unverifiable identity, GPA-scale mixing, old testing regime or school policy drift.",
        "versions": {"python": platform.python_version(), "numpy": np.__version__, "pandas": pd.__version__,
                     "scipy": scipy.__version__, "sklearn": sklearn.__version__},
        "cached_file_sha256": {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(data_dir.glob("cmu_*.csv"))},
    }
    outdir.mkdir(exist_ok=True, parents=True)
    (outdir / "model_audit.json").write_text(json.dumps(output, ensure_ascii=False, indent=2) + "\n")
    pd.DataFrame(coefficient_rows).to_csv(outdir / "coefficients.csv", index=False)
    print(json.dumps({"audit": str(outdir / "model_audit.json"),
                      "coefficients": coefficient_rows}, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--bootstrap", type=int, default=1000)
    args = parser.parse_args()
    if args.bootstrap < 100:
        parser.error("Use at least 100 resamples")
    with threadpool_limits(limits=1):
        main(args.bootstrap, args.data_dir, args.output_dir)
