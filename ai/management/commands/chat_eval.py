"""Run the AI chat's evaluation set like a test:  python manage.py chat_eval [--min-score 0.8]  Owner: C.

Reads ai/evals/chat.jsonl, one case per line: {"input": question, "expect": {...}}. Each case runs the
real pipeline (route -> retrieve -> answer, real model), so it needs OPENROUTER_API_KEY and counts toward
the given user's AI allowance. CI never runs it; ai/test_rag.py tests this command with fake_ai.

Checks, only those named in "expect":
  type          the route type
  schools       UNITIDs that must be among the cited sources
  says_missing  true: the reply must say the data lacks it (a no-data reply, or "missing" not empty)
  notice        the reply's notice ("", "out_of_scope", "no_data", ...)
Always checked when the model wrote an answer: every number in it appears in the sources it was given.
"""

import json
import re
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from ai import rag

CASES = Path(__file__).resolve().parents[2] / "evals" / "chat.jsonl"
NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")


def numbers(text):
    return {n.replace(",", "").rstrip(".") for n in NUMBER.findall(text)}


def unsupported_numbers(reply):
    """Numbers the answer states that no source contains (a hallucination unless the model copied the question)."""
    if not reply.context:
        return set()
    return numbers(reply.text) - numbers(reply.context)


def check(case, reply):
    """[(check name, passed)] for one case."""
    expect, results = case["expect"], []
    if "type" in expect:
        results.append(("type", reply.route.get("type") == expect["type"]))
    if "schools" in expect:
        cited = {source["url"] for source in reply.sources}
        results.append(("schools", all(f"/colleges/{unit}/" in cited for unit in expect["schools"])))
    if "says_missing" in expect:
        said = reply.notice == "no_data" or bool(reply.missing)
        results.append(("says_missing", said == expect["says_missing"]))
    if "notice" in expect:
        results.append(("notice", reply.notice == expect["notice"]))
    if reply.notice in {"unavailable", "limit", "unverified"}:
        results.append(("successful_grounded_answer", False))
    if reply.context:
        results.append(("faithful_numbers", not unsupported_numbers(reply) - numbers(case["input"])))
    if "operation" in expect:
        results.append(("operation", reply.route.get("operation") == expect["operation"]))
    if "contains" in expect:
        results.append(("contains", all(str(value).lower() in reply.text.lower() for value in expect["contains"])))
    return results


class Command(BaseCommand):
    help = "Run the AI chat evaluation set (real model) and print a score."

    def add_arguments(self, parser):
        parser.add_argument("--user", help="Username whose AI allowance and shortlist/profile the run uses.")
        parser.add_argument("--min-score", type=float, default=0.8)
        parser.add_argument("--cases", default=str(CASES))

    def handle(self, *args, **options):
        users = get_user_model().objects
        user = (users.filter(username=options["user"]).first() if options["user"]
                else users.filter(is_superuser=True).order_by("pk").first())
        if user is None:
            raise CommandError("No such user. Pass --user <username>.")
        cases = [json.loads(line) for line in Path(options["cases"]).read_text(encoding="utf-8").splitlines()
                 if line.strip()]
        if any(case.get("fixture") == "shortlist" for case in cases):
            from ai import hybrid

            schools = hybrid.shortlist_schools(user)
            if len(schools) < 12:
                raise CommandError("Use a dedicated staging eval account with at least 12 saved schools.")
            for case in cases:
                if case.get("fixture") != "shortlist":
                    continue
                expect = case["expect"]
                if expect.get("operation") == "count":
                    expect["contains"] = [str(len(schools)), "[D0]"]
                metric = case.get("metric")
                if metric:
                    known = [s for s in schools if getattr(s, metric) is not None]
                    if not known:
                        raise CommandError(f"Fixture needs a reported value for {metric}.")
                    target = min if expect.get("operation") == "min" else max
                    value = target(getattr(s, metric) for s in known)
                    expect["contains"] = [hybrid.format_metric(value, metric), "[D0]"]
        passed = total = 0
        for number, case in enumerate(cases, 1):
            reply = rag.ask(case["input"], [], user)
            results = check(case, reply)
            ok = all(result for _, result in results)
            passed += sum(result for _, result in results)
            total += len(results)
            failed = ", ".join(name for name, result in results if not result)
            self.stdout.write(f"{'PASS' if ok else 'FAIL'} {number:2}. {case['input']}" + (f"  [{failed}]" if failed else ""))
            if not ok and reply.context:
                extra = sorted(unsupported_numbers(reply) - numbers(case["input"]))
                if extra:
                    self.stdout.write(f"      numbers not in the sources: {', '.join(extra)}")
        score = passed / total if total else 0.0
        self.stdout.write(f"Score: {passed}/{total} checks = {score:.0%} over {len(cases)} cases")
        if score < options["min_score"]:
            raise CommandError(f"Score {score:.0%} is below --min-score {options['min_score']:.0%}")
