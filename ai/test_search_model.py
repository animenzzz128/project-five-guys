"""The one-sentence search reads sentences with its own model (#87)."""
import os
from unittest import mock

from django.test import SimpleTestCase

from ai.search import SEARCH_MODEL, parse_sentence
from ai.testing import fake_ai


def model_used(**env):
    with fake_ai([{"intent": "search"}]) as calls, mock.patch.dict(os.environ, env):
        parse_sentence("colleges in Ohio", None)
    return calls.call_args.args[0]["model"]


class SearchModelTests(SimpleTestCase):
    def test_search_uses_its_own_model_not_the_global_one(self):
        self.assertEqual(SEARCH_MODEL, "anthropic/claude-haiku-5.5")
        self.assertEqual(model_used(OPENROUTER_MODEL="openai/gpt-4o-mini", OPENROUTER_SEARCH_MODEL=""), SEARCH_MODEL)

    def test_the_search_model_can_be_overridden(self):
        self.assertEqual(model_used(OPENROUTER_SEARCH_MODEL=" some/model "), "some/model")
