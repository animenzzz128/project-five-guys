"""Run an AI task's evaluation set against the real model (#44).  Owner: C.

    python manage.py ai_eval search_parse
    python manage.py ai_eval web_search --min-score 0.8 --case dining

Reads ai/evals/<task>.jsonl, prints PASS/FAIL per case with what differed and a
total score, and exits non-zero when the score is below --min-score. It calls
the real model (costs money), so CI never runs it; CI tests the harness itself.
"""

import json
import time
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from ai.client import AIBadOutput, AILimitReached, AIUnavailable
from ai.evals import compare
from ai.evals.registry import RUNNERS

EVALS_DIR = Path(__file__).resolve().parents[2] / "evals"


def load_cases(path):
    """[{"input", "expect"}] from a .jsonl file; blank lines and lines starting with // are skipped."""
    cases = []
    for number, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip() or line.lstrip().startswith("//"):
            continue
        try:
            case = json.loads(line)
        except json.JSONDecodeError as error:
            raise CommandError(f"{path}:{number}: not valid JSON ({error.msg})") from error
        if not isinstance(case, dict) or not isinstance(case.get("input"), str) or not isinstance(
                case.get("expect"), dict):
            raise CommandError(f'{path}:{number}: each line needs "input" (text) and "expect" (object)')
        cases.append(case)
    return cases


class Command(BaseCommand):
    help = "Run an AI task's evaluation set (ai/evals/<task>.jsonl) against the real model."

    def add_arguments(self, parser):
        parser.add_argument("task", help=f"one of: {', '.join(sorted(RUNNERS))}")
        parser.add_argument("--min-score", type=float, default=0.8, help="fail below this share of passing cases")
        parser.add_argument("--file", help="a .jsonl file instead of ai/evals/<task>.jsonl")
        parser.add_argument("--case", help="only cases whose input contains this text")

    def handle(self, *args, task, min_score, file, case, **options):
        if task not in RUNNERS:
            raise CommandError(f"Unknown task {task!r}. Known: {', '.join(sorted(RUNNERS))}")
        path = Path(file) if file else EVALS_DIR / f"{task}.jsonl"
        if not path.exists():
            raise CommandError(f"No evaluation set at {path}")
        cases = [c for c in load_cases(path) if not case or case.lower() in c["input"].lower()]
        if not cases:
            raise CommandError("No cases to run.")

        runner, passed, started = RUNNERS[task], 0, time.monotonic()
        for number, item in enumerate(cases, 1):
            try:
                failures = compare(item["expect"], runner(item["input"]))
            except AILimitReached as error:
                raise CommandError(f"AI limit reached: {error}") from error
            except (AIUnavailable, AIBadOutput) as error:
                failures = [f"model call failed: {type(error).__name__}: {error}"]
            if failures:
                self.stdout.write(self.style.ERROR(f"FAIL {number:>2}. {item['input']}"))
                for failure in failures:
                    self.stdout.write(f"       - {failure}")
            else:
                passed += 1
                self.stdout.write(self.style.SUCCESS(f"PASS {number:>2}. {item['input']}"))

        score = passed / len(cases)
        summary = f"{task}: {passed}/{len(cases)} passed, score {score:.2f} (min {min_score:.2f}), " \
                  f"{time.monotonic() - started:.0f}s"
        if score < min_score:
            raise CommandError(summary)
        self.stdout.write(self.style.SUCCESS(summary))
