"""Ask AI stays inside its time and allowance budget (#77 review). All model calls are fake."""

import os
from decimal import Decimal
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase

from ai import client, rag
from ai.client import AIUnavailable
from ai.models import AIUsage
from ai.testing import fake_ai
from core.models import Institution

WISH = {"intent": "search", "must": {"states": ["CA"]},
        "unsupported": [{"phrase": "near the beach", "reason": "no location data", "search_phrase": "near the beach"}]}


def route(kind, **extra):
    return {"type": kind, "language": "en", **extra}


class BudgetTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        Institution.objects.create(unitid=110662, name="University of California-Los Angeles", state="CA", ownership=1,
                                   admission_rate=Decimal("0.09"), cost_attendance=38517, data_release="2026-11-02")
        cls.user = get_user_model().objects.create_user(username="budget", email="budget@example.com", password="x")

    def ask(self, question, replies, **env):
        with fake_ai(replies) as calls, mock.patch.dict(os.environ, env):
            reply = rag.ask(question, [], self.user)
        return reply, calls

    def test_every_request_is_cut_to_the_time_left_and_stops_before_it_is_counted(self):
        with fake_ai([{"type": "out_of_scope", "language": "en"}]) as calls, mock.patch("ai.client.time_left", return_value=4.0):
            client.complete_json(task="chat", system="s", user="u", schema=rag.ROUTE_SCHEMA, user_obj=self.user,
                                 timeout=10)
        self.assertEqual(calls.call_args.kwargs["timeout"], 4.0)
        with fake_ai([]), mock.patch("ai.client.time_left", return_value=1.0), self.assertRaises(AIUnavailable):
            client.complete_json(task="chat", system="s", user="u", schema=rag.ROUTE_SCHEMA, user_obj=self.user)
        self.assertEqual(AIUsage.objects.count(), 1)  # only the request that was sent

    def test_route_is_tried_once(self):
        reply, calls = self.ask("UCLA?", ["not json"])
        self.assertEqual(calls.call_count, 1)
        self.assertEqual(reply.notice, "unavailable")

    def test_too_little_allowance_spends_nothing(self):
        reply, calls = self.ask("UCLA?", [], AI_DAILY_LIMIT_CHAT="1")
        self.assertEqual(reply.notice, "limit")
        self.assertEqual(calls.call_count, 0)
        self.assertFalse(AIUsage.objects.exists())

    def test_web_search_is_skipped_when_it_would_leave_no_allowance_for_the_answer(self):
        replies = [route("find_schools", search_sentence="colleges in California near the beach"), WISH,
                   {"answer": "UCLA [S1].", "used_sources": ["S1"]}]
        reply, calls = self.ask("Beach colleges in California", replies, AI_DAILY_LIMIT_CHAT="3")
        self.assertEqual(calls.call_count, 3)  # route, parse, answer: no web call
        self.assertEqual(reply.notice, "")
        self.assertEqual(AIUsage.objects.count(), 3)

    def test_web_search_is_skipped_when_time_is_short(self):
        replies = [route("find_schools", search_sentence="colleges in California near the beach"), WISH,
                   {"answer": "UCLA [S1].", "used_sources": ["S1"]}]
        with mock.patch("ai.rag.time_left", return_value=rag.WEB_TIMEOUT + rag.ANSWER_RESERVE - 1):
            reply, calls = self.ask("Beach colleges in California", replies)
        self.assertEqual(calls.call_count, 3)
        self.assertIn("not confirmed", "\n".join(call.args[0]["messages"][-1]["content"]
                                                 for call in calls.call_args_list[2:]))

    def test_web_search_gets_its_own_longer_timeout(self):
        from ai.testing import cited

        url = "https://www.ucla.edu/about"
        replies = [route("find_schools", search_sentence="colleges in California near the beach"), WISH,
                   cited({"schools": [{"name": "University of California-Los Angeles", "domain": "ucla.edu",
                                       "reason": "Near the beach.", "source_url": url}]}, [url]),
                   {"answer": "UCLA [S1] is near the beach [W1].", "used_sources": ["S1", "W1"],
                    "evidence": [{"source_id": "W1", "claim": "is near the beach", "quote": "Near the beach."}]}]
        reply, calls = self.ask("Beach colleges in California", replies)
        self.assertEqual([round(c.kwargs["timeout"]) for c in calls.call_args_list],
                         [rag.ROUTE_TIMEOUT, rag.PARSE_TIMEOUT, rag.WEB_TIMEOUT, rag.ANSWER_TIMEOUT])

    def test_unreadable_description_points_to_the_colleges_page_without_an_answer_call(self):
        replies = [route("find_schools", search_sentence="colleges by the sea"), "not json", "still not json"]
        reply, calls = self.ask("Colleges by the sea", replies)
        self.assertEqual(calls.call_count, 3)  # route, parse and its one retry; no answer call
        self.assertEqual(reply.notice, "unavailable")
        self.assertEqual(reply.sources[0]["url"], "/colleges/")

    def test_worst_case_fits_inside_the_question_budget(self):
        worst = (rag.ROUTE_TIMEOUT + 2 * rag.PARSE_TIMEOUT + rag.WEB_TIMEOUT + 2 * rag.ANSWER_TIMEOUT)
        self.assertLessEqual(min(worst, rag.QUESTION_SECONDS), 60)
        self.assertLess(rag.QUESTION_SECONDS + 10, 90)  # gunicorn --timeout 90 (#65), with room for the database


class AnswerQualityTests(BudgetTests):
    def test_a_figure_question_never_triggers_web_search(self):
        replies = [route("school_facts", schools=["UCLA"], metric="admission_rate", knowledge_topic="program",
                         web_lookup=True),
                   {"answer": "UCLA admits 9% [S1].", "used_sources": ["S1"],
                    "evidence": [{"source_id": "S1", "claim": "Admission rate: 9%", "quote": "Admission rate: 9%"}]}]
        reply, calls = self.ask("What is UCLA's admission rate?", replies)
        self.assertEqual(calls.call_count, 2)  # route and answer only
        self.assertEqual(reply.notice, "")
        self.assertEqual(reply.text, "UCLA admits 9% [S1].")

    def test_an_uncited_answer_gets_one_retry_with_the_reason(self):
        replies = [route("school_facts", schools=["UCLA"]),
                   {"answer": "UCLA costs $38,517 a year.", "used_sources": []},
                   {"answer": "UCLA costs $38,517 a year [S1].", "used_sources": ["S1"]}]
        reply, calls = self.ask("How much does UCLA cost?", replies)
        self.assertEqual(calls.call_count, 3)
        self.assertIn("<feedback>", calls.call_args_list[2].args[0]["messages"][-1]["content"])
        self.assertEqual(reply.notice, "")
        self.assertEqual(reply.text, "UCLA costs $38,517 a year [S1].")

    def test_a_second_unsupported_answer_is_still_refused(self):
        replies = [route("school_facts", schools=["UCLA"]),
                   {"answer": "UCLA admits 12% [S1].", "used_sources": ["S1"]},
                   {"answer": "UCLA admits 12% [S1].", "used_sources": ["S1"]}]
        reply, calls = self.ask("UCLA admission rate?", replies)
        self.assertEqual(reply.notice, "unverified")
