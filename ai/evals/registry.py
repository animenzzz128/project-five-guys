"""Runners for `manage.py ai_eval <task>` (#44).  Owner: C.

A runner takes one case's `input` and returns a flat dict of what the real
pipeline did; `ai.evals.compare` checks it against the case's `expect`. Another
AI feature adds its evaluation set by registering a runner here and writing
`ai/evals/<task>.jsonl`; the command needs no change.

Runners call the real model and count as no particular user (`user_obj=None`).
"""

from core.models import Institution

RUNNERS = {}
NUMERIC = {"tuition_max", "max_cost", "min_earnings", "size_min", "size_max", "min_admit", "max_admit",
           "min_completion", "sat_min", "sat_max", "max_tuition_oos", "max_debt", "min_retention"}


def register(task):
    def add(runner):
        RUNNERS[task] = runner
        return runner
    return add


def _number(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return value


@register("search_parse")
def search_parse(text):
    """One sentence -> the `/colleges/` parameters our server derives from the model's reply."""
    from ai.search import available_states, normalize, parse_sentence
    from ai.web_search import phrases_from

    raw = parse_sentence(text, None)
    params, notes = normalize(raw, available_states())
    observed = {key: _number(value) if key in NUMERIC else value for key, value in params.items()}
    observed["prefer"] = [wish.partition(":")[0] for wish in params.get("prefer", [])]
    observed.update({
        "intent": raw.get("intent"),
        "param_count": len(params),
        "note_count": len(notes),
        "unsupported_count": len(raw.get("unsupported") or []),
        "similar_to_name": (raw.get("similar_to_name") or "").strip() or None,
        "search_phrases": phrases_from(raw),
        "search_phrase_count": len(phrases_from(raw)),
    })
    return observed


@register("web_search")
def web_search(text):
    """One sentence -> what the web-search fallback (#69) kept, looked up fresh (no cache)."""
    from ai.client import AIBadOutput, AIUnavailable
    from ai.search import available_states, normalize, parse_sentence
    from ai.web_search import lookup, phrases_from

    raw = parse_sentence(text, None)
    params, _ = normalize(raw, available_states())
    phrases = phrases_from(raw)
    status, results = "", []
    if phrases and raw.get("intent") in ("search", "similar", None):
        try:
            results = lookup(phrases, params, None, use_cache=False)
            status = "found" if results else "none"
        except (AIUnavailable, AIBadOutput):
            status = "unavailable"
    schools = Institution.objects.in_bulk([row["unitid"] for row in results], field_name="unitid")
    found = [schools[row["unitid"]] for row in results if row["unitid"] in schools]
    return {
        "web_status": status,
        "result_count": len(found),
        "result_names": [school.name for school in found],
        "result_states": sorted({school.state for school in found}),
        "result_ownership": sorted({str(school.ownership) for school in found}),
        "search_phrases": phrases,
    }
