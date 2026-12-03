"""Per-user daily AI allowance (#49). No test reaches a real LLM."""

import os
from datetime import timedelta
from unittest import mock

from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.test import TestCase

from ai import usage
from ai.client import AILimitReached, AIUnavailable, complete_json
from ai.models import AIUsage
from ai.testing import fake_ai

SCHEMA = {"type": "object", "properties": {"ok": {"type": "boolean"}}, "required": ["ok"]}


def call(user, task="search_parse"):
    return complete_json(task=task, system="s", user="u", schema=SCHEMA, user_obj=user)


class DailyLimitTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(username="sam", password="x")
        cls.other = get_user_model().objects.create_user(username="kim", password="x")

    def limits(self, **values):
        return mock.patch.dict(os.environ, {key: str(value) for key, value in values.items()})

    def test_calls_under_the_limit_are_allowed_and_recorded(self):
        with self.limits(AI_DAILY_LIMIT=2), fake_ai([{"ok": True}, {"ok": True}]):
            call(self.user)
            call(self.user)
        self.assertEqual(list(AIUsage.objects.values_list("user__username", "task")), [("sam", "search_parse")] * 2)

    def test_the_call_past_the_limit_raises_and_never_reaches_the_model(self):
        with self.limits(AI_DAILY_LIMIT=1), fake_ai([{"ok": True}]) as calls:
            call(self.user)
            with self.assertRaises(AILimitReached):
                call(self.user)
        self.assertEqual(calls.call_count, 1)
        self.assertEqual(AIUsage.objects.count(), 1)

    def test_limits_are_per_user(self):
        with self.limits(AI_DAILY_LIMIT=1), fake_ai([{"ok": True}, {"ok": True}]):
            call(self.user)
            call(self.other)

    def test_yesterdays_calls_do_not_count(self):
        row = AIUsage.objects.create(user=self.user, task="search_parse")
        AIUsage.objects.filter(pk=row.pk).update(created_at=usage.start_of_today() - timedelta(seconds=1))
        with self.limits(AI_DAILY_LIMIT=1), fake_ai([{"ok": True}]):
            call(self.user)
        self.assertEqual(usage.used_today(self.user), 1)

    def test_a_call_without_an_api_key_uses_nothing(self):
        with self.limits(AI_DAILY_LIMIT=1, OPENROUTER_API_KEY=""):
            with self.assertRaises(AIUnavailable):
                call(self.user)
        self.assertFalse(AIUsage.objects.exists())

    def test_the_limit_is_shared_across_tasks(self):
        with self.limits(AI_DAILY_LIMIT=1), fake_ai([{"ok": True}]):
            call(self.user, task="search_parse")
            with self.assertRaises(AILimitReached):
                call(self.user, task="resume_import")

    def test_a_task_with_its_own_limit_is_counted_separately(self):
        with self.limits(AI_DAILY_LIMIT=1, AI_DAILY_LIMIT_RESUME_IMPORT=2), \
                fake_ai([{"ok": True}, {"ok": True}, {"ok": True}]):
            call(self.user, task="search_parse")
            call(self.user, task="resume_import")
            call(self.user, task="resume_import")
            with self.assertRaises(AILimitReached):
                call(self.user, task="resume_import")
            with self.assertRaises(AILimitReached):
                call(self.user, task="search_parse")

    def test_zero_turns_the_feature_off(self):
        with self.limits(AI_DAILY_LIMIT=0), fake_ai([]):
            with self.assertRaises(AILimitReached):
                call(self.user)

    def test_default_and_bad_values(self):
        with self.limits(AI_DAILY_LIMIT=""):
            self.assertEqual(usage.daily_limit(), usage.DEFAULT_DAILY_LIMIT)
        with self.limits(AI_DAILY_LIMIT="lots"):
            self.assertEqual(usage.daily_limit(), usage.DEFAULT_DAILY_LIMIT)
        with self.limits(AI_DAILY_LIMIT="-5"):
            self.assertEqual(usage.daily_limit(), 0)

    def test_anonymous_callers_are_not_counted(self):
        with self.limits(AI_DAILY_LIMIT=0), fake_ai([{"ok": True}, {"ok": True}]):
            call(None)
            call(AnonymousUser())
        self.assertFalse(AIUsage.objects.exists())
        self.assertIsNone(usage.remaining(None))

    def test_remaining(self):
        AIUsage.objects.create(user=self.user, task="search_parse")
        with self.limits(AI_DAILY_LIMIT=3):
            self.assertEqual(usage.remaining(self.user, "search_parse"), 2)
            self.assertEqual(usage.remaining(self.other, "search_parse"), 3)


class QuotaOnCollegesPageTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(username="sam", password="x")

    def setUp(self):
        self.client.force_login(self.user)

    def test_shows_searches_left(self):
        AIUsage.objects.create(user=self.user, task="search_parse")
        with mock.patch.dict(os.environ, {"AI_DAILY_LIMIT": "5"}):
            response = self.client.get("/colleges/")
        self.assertContains(response, "4 of 5 AI searches left today.")

    def test_used_up_says_when_it_resets(self):
        with mock.patch.dict(os.environ, {"AI_DAILY_LIMIT": "1"}), fake_ai([]):
            AIUsage.objects.create(user=self.user, task="search_parse")
            response = self.client.post("/colleges/ask/", {"text": "cheap schools"}, follow=True)
        self.assertContains(response, "You&#x27;ve used today&#x27;s AI searches. They reset at midnight UTC")
        self.assertContains(response, "cheap schools")  # the box keeps the sentence

    def test_logged_out_visitors_see_no_quota(self):
        self.client.logout()
        self.assertNotContains(self.client.get("/colleges/"), "AI searches left")


class FollowUpTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(username="lee", password="x")

    def test_chat_has_its_own_default_and_does_not_use_search_quota(self):
        with mock.patch.dict(os.environ, {"AI_DAILY_LIMIT": "1"}), fake_ai([{"ok": True}, {"ok": True}]):
            call(self.user, task="chat")
            call(self.user, task="chat")
            self.assertEqual(usage.daily_limit("chat"), usage.TASK_DEFAULTS["chat"])
            self.assertEqual(usage.remaining(self.user, "search_parse"), 1)

    def test_env_overrides_the_chat_default(self):
        with mock.patch.dict(os.environ, {"AI_DAILY_LIMIT_CHAT": "5"}):
            self.assertEqual(usage.daily_limit("chat"), 5)

    def test_limit_zero_says_turned_off(self):
        self.client.force_login(self.user)
        with mock.patch.dict(os.environ, {"AI_DAILY_LIMIT": "0"}):
            page = self.client.get("/colleges/")
            with fake_ai([]):
                asked = self.client.post("/colleges/ask/", {"text": "cheap"}, follow=True)
        self.assertContains(page, "AI search is turned off right now")
        self.assertNotContains(page, "reset at midnight")
        self.assertContains(asked, "AI search is turned off right now")

    def test_prune_deletes_only_old_rows(self):
        from io import StringIO

        from django.core.management import call_command
        old = AIUsage.objects.create(user=self.user, task="search_parse")
        AIUsage.objects.filter(pk=old.pk).update(created_at=usage.start_of_today() - timedelta(days=40))
        AIUsage.objects.create(user=self.user, task="search_parse")
        out = StringIO()
        call_command("prune_ai_usage", stdout=out)
        self.assertEqual(AIUsage.objects.count(), 1)
        self.assertIn("Deleted 1", out.getvalue())
