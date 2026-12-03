"""Evaluation sets for the AI features, run like tests (#44).  Owner: C.

Each task has `ai/evals/<task>.jsonl`, one case per line:

    {"input": "a small public college in Massachusetts",
     "expect": {"state": ["MA"], "ownership": "1", "prefer_includes": ["small"], "absent": ["size_max"]}}

`python manage.py ai_eval <task>` runs the task's real pipeline (real model plus
our server-side rules) on every input and compares only the keys in `expect`
with what the runner observed. Unit tests never run it; they test this harness
with `fake_ai`.

How an expected value is compared, by key (see `compare`):

    <key>_includes  every listed value is in the observed list
    <key>_any       at least one listed value is in the observed list
    <key>_excludes  no listed value is in the observed list
    <key>_at_least  observed number >= expected
    <key>_at_most   observed number <= expected
    absent          each listed key is missing or empty
    a number        within ±15% of the observed number
    a list          the same values as the observed list, in any order
    anything else   equal

Strings in lists compare without regard to case.
"""

NUMBER_TOLERANCE = 0.15
SUFFIXES = ("_includes", "_any", "_excludes", "_at_least", "_at_most")  # not _min/_max: size_min is a real key


def _norm(value):
    return value.lower() if isinstance(value, str) else value


def _as_set(value):
    if value in (None, ""):
        return set()
    return {_norm(item) for item in (value if isinstance(value, (list, tuple, set)) else [value])}


def _empty(value):
    return value in (None, "", [], {}, 0, False)


def _close(expected, observed):
    if observed is None or isinstance(observed, bool) or not isinstance(observed, (int, float)):
        return False
    if expected == 0:
        return observed == 0
    return abs(observed - expected) <= abs(expected) * NUMBER_TOLERANCE


def compare(expect, observed):
    """The failures for one case, as readable strings; [] when every expected key matches."""
    failures = []
    for key, want in expect.items():
        if key == "absent":
            present = [name for name in want if not _empty(observed.get(name))]
            if present:
                failures.append(f"expected no {', '.join(present)}; got "
                                + ", ".join(f"{name}={observed.get(name)!r}" for name in present))
            continue
        base, suffix = key, ""
        for candidate in SUFFIXES:
            if key.endswith(candidate):
                base, suffix = key[: -len(candidate)], candidate
                break
        got = observed.get(base)
        if suffix == "_includes":
            ok = _as_set(want) <= _as_set(got)
        elif suffix == "_any":
            ok = bool(_as_set(want) & _as_set(got))
        elif suffix == "_excludes":
            ok = not (_as_set(want) & _as_set(got))
        elif suffix == "_at_least":
            ok = isinstance(got, (int, float)) and got >= want
        elif suffix == "_at_most":
            ok = isinstance(got, (int, float)) and got <= want
        elif isinstance(want, bool) or want is None:
            ok = got == want
        elif isinstance(want, (int, float)):
            ok = _close(want, got)
        elif isinstance(want, list):
            ok = _as_set(want) == _as_set(got)
        else:
            ok = _norm(want) == _norm(got)
        if not ok:
            failures.append(f"{key}: expected {want!r}, got {got!r}")
    return failures
