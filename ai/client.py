"""The one place this app talks to an LLM.  Owner: C.

Every AI feature calls `complete_json`. It sends a chat request to OpenRouter
from the server (never from browser JavaScript), asks for a JSON object, and
returns it only after it validates against the caller's JSON Schema.
`complete_json_cited` does the same with a chosen model (e.g. a web-search
model) and also returns the URLs the model actually retrieved.

Configuration comes from the environment, never from git:

    OPENROUTER_API_KEY   required; without it every call raises AIUnavailable
    OPENROUTER_MODEL     optional; defaults to DEFAULT_MODEL

Tests never reach the network: wrap them in `ai.testing.fake_ai`.
"""

import contextvars
import json
import logging
import math
import os
import time
from contextlib import contextmanager

import jsonschema
import requests

from . import usage

logger = logging.getLogger(__name__)

OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
DEFAULT_MODEL = "openai/gpt-4o-mini"
MAX_REPLY_CHARS = 20_000  # far above any real reply; bounds parsing work and memory


class AIUnavailable(Exception):
    """No key, network error, timeout, or a non-2xx / unreadable reply."""


class AIBadOutput(Exception):
    """The model's reply was not valid JSON for the schema, even after one retry."""


class AILimitReached(Exception):
    """The user has used up their AI allowance (raised by ai.usage.check_and_record)."""


MIN_CALL_SECONDS = 2  # no point starting a request with less time than this
_deadline = contextvars.ContextVar("ai_deadline", default=None)


@contextmanager
def deadline(seconds):
    """Bound every model request made inside the block (retries included) to `seconds` in total.

    Used by the chat so one question, however many calls it makes, ends before gunicorn's worker timeout.
    """
    token = _deadline.set(time.monotonic() + seconds)
    try:
        yield
    finally:
        _deadline.reset(token)


def time_left():
    """Seconds left in the current `deadline` block, or None outside one."""
    end = _deadline.get()
    return None if end is None else max(end - time.monotonic(), 0.0)


def _bounded(timeout):
    """`timeout`, cut to the time left; raises AIUnavailable when too little is left to try."""
    left = time_left()
    if left is None:
        return timeout
    if left < MIN_CALL_SECONDS:
        raise AIUnavailable("Out of time for this question")
    return min(timeout, left)


class Reply(str):
    """Reply text from `_send`, plus the `url_citation` URLs OpenRouter attached (web-search models)."""

    citations: tuple = ()

    def __new__(cls, content, citations=()):
        reply = super().__new__(cls, content)
        reply.citations = tuple(citations)
        return reply


def complete_json(*, task: str, system: str, user: str, schema: dict, user_obj, timeout: float = 15,
                  attempts: int = 2, model: str | None = None) -> dict:
    """Ask the model for a JSON object matching `schema` and return it.

    `model` overrides OPENROUTER_MODEL / DEFAULT_MODEL for this one task.

    Raises AIUnavailable, AIBadOutput or AILimitReached; never returns invalid data.
    """
    return _complete(task=task, system=system, user=user, schema=schema, user_obj=user_obj, timeout=timeout,
                     attempts=attempts, model=model)[0]


def complete_json_cited(*, task: str, system: str, user: str, schema: dict, user_obj, model: str,
                        timeout: float = 30, json_mode: bool = False) -> tuple[dict, list[str]]:
    """Like `complete_json` with an explicit `model`; returns (data, cited URLs of the accepted reply).

    `json_mode` sends `response_format: json_object`; web-search models such as perplexity/sonar
    don't take it, so it is off by default here and the schema in the prompt does the work.
    """
    return _complete(task=task, system=system, user=user, schema=schema, user_obj=user_obj, timeout=timeout,
                     model=model, json_mode=json_mode)


def _complete(*, task, system, user, schema, user_obj, timeout, model=None, json_mode=True, attempts=2):
    api_key = os.environ.get("OPENROUTER_API_KEY", "").strip()
    model = model or os.environ.get("OPENROUTER_MODEL", "").strip() or DEFAULT_MODEL
    started = time.monotonic()
    outcome = "error"
    try:
        if not api_key:
            outcome = "unavailable"
            raise AIUnavailable("OPENROUTER_API_KEY is not set")
        try:
            _bounded(timeout)  # out of time: stop before the request is counted
        except AIUnavailable:
            outcome = "out_of_time"
            raise
        try:
            usage.check_and_record(user_obj, task)
        except AILimitReached:
            outcome = "limit"
            raise

        messages = [
            {"role": "system", "content": _with_schema(system, schema)},
            {"role": "user", "content": user},
        ]
        for attempt in range(1, attempts + 1):
            payload = {"model": model, "messages": messages, "temperature": 0}
            if json_mode:
                payload["response_format"] = {"type": "json_object"}
            try:
                content = _send(payload, api_key=api_key, timeout=_bounded(timeout))
            except AIUnavailable:
                outcome = "unavailable"
                raise
            try:
                result = _parse(content, schema)
            except AIBadOutput as error:
                if attempt == attempts:
                    outcome = "bad_output"
                    raise
                messages = [
                    *messages,
                    {"role": "assistant", "content": content},
                    {"role": "user", "content": f"That reply was invalid: {error}. "
                                                "Reply again with only a JSON object that matches the schema."},
                ]
                continue
            outcome = "ok" if attempt == 1 else "ok_after_retry"
            return result, list(getattr(content, "citations", ()))
    finally:
        latency_ms = round((time.monotonic() - started) * 1000)
        logger.info("ai task=%s model=%s latency_ms=%d outcome=%s", task, model, latency_ms, outcome)


def _with_schema(system, schema):
    return (f"{system}\n\nReply with one JSON object holding your answer, and nothing else. "
            f"Do not repeat the schema itself. The object must be valid against this JSON Schema:\n"
            f"{json.dumps(schema)}")


def _send(payload, *, api_key, timeout):
    """POST one chat request and return the reply text as a `Reply`.  The only network call."""
    headers = {"Authorization": f"Bearer {api_key}", "X-Title": "Admit Compass"}
    try:
        response = requests.post(OPENROUTER_URL, json=payload, headers=headers, timeout=timeout)
    except requests.Timeout as error:
        raise AIUnavailable("OpenRouter timed out") from error
    except requests.RequestException as error:
        raise AIUnavailable(f"OpenRouter request failed: {type(error).__name__}") from error
    if not 200 <= response.status_code < 300:
        raise AIUnavailable(f"OpenRouter returned HTTP {response.status_code}")
    try:
        body = response.json()
        choice = body["choices"][0] if isinstance(body, dict) and "error" not in body else None
    except (ValueError, KeyError, IndexError, TypeError) as error:
        raise AIUnavailable("OpenRouter reply had an unexpected shape") from error
    # OpenRouter can report a failure inside an HTTP 200: a top-level or choice-level
    # "error", or finish_reason "error". Never treat such a reply as an answer.
    if choice is None or not isinstance(choice, dict) or choice.get("error") or choice.get("finish_reason") == "error":
        raise AIUnavailable("OpenRouter reported an error in its reply")
    try:
        content = choice["message"]["content"]
    except (KeyError, TypeError) as error:
        raise AIUnavailable("OpenRouter reply had an unexpected shape") from error
    if not isinstance(content, str):
        raise AIUnavailable("OpenRouter reply had no text content")
    return Reply(content, _citations(choice["message"]))


def _citations(message):
    """URLs of the message's `url_citation` annotations, in order, without duplicates."""
    urls = []
    for note in message.get("annotations") or []:
        cited = note.get("url_citation") if isinstance(note, dict) and note.get("type") == "url_citation" else None
        url = cited.get("url") if isinstance(cited, dict) else None
        if isinstance(url, str) and url not in urls:
            urls.append(url)
    return urls


class _NonFinite(Exception):
    pass


def _reject_constant(name):
    """json.loads accepts NaN / Infinity / -Infinity by default; JSON itself does not, nor can we store them."""
    raise _NonFinite(name)


def _finite_float(text):
    value = float(text)
    if not math.isfinite(value):  # e.g. 1e999 overflows to inf
        raise _NonFinite(text)
    return value


def _parse(content, schema):
    """Reply text -> validated dict, or AIBadOutput. Every parser failure maps to AIBadOutput."""
    if len(content) > MAX_REPLY_CHARS:
        raise AIBadOutput(f"reply too long ({len(content)} characters)")
    text = content.strip()
    if text.startswith("```"):  # some models wrap JSON in a Markdown fence
        text = text.strip("`").removeprefix("json").strip()
    try:
        data = json.loads(text, parse_constant=_reject_constant, parse_float=_finite_float)
    except _NonFinite as error:
        raise AIBadOutput(f"non-finite number in reply ({error})") from error
    except json.JSONDecodeError as error:
        raise AIBadOutput(f"not valid JSON ({error.msg})") from error
    except (ValueError, RecursionError) as error:  # e.g. a 4,400-digit integer, or nesting too deep
        raise AIBadOutput(f"JSON beyond parser limits ({type(error).__name__})") from error
    try:
        jsonschema.validate(data, schema)
    except jsonschema.ValidationError as error:
        where = "/".join(str(part) for part in error.absolute_path) or "(root)"
        raise AIBadOutput(f"schema mismatch at {where}: {error.message}") from error
    except RecursionError as error:
        raise AIBadOutput("JSON nested too deeply to validate") from error
    return data
