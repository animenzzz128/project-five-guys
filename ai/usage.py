"""Per-user daily AI allowance (#49).

`ai.client.complete_json` calls `check_and_record` after its own checks (an
API key is configured) and just before the request goes to the model, so a
request that never reaches the model never uses up the allowance.

Every task shares one daily limit, `AI_DAILY_LIMIT` (default 30). A task can
have its own limit instead, through `AI_DAILY_LIMIT_<TASK>` (for example
`AI_DAILY_LIMIT_SEARCH_PARSE=20`), or a default in `TASK_DEFAULTS` (chat: 60);
such a task is then counted on its own and not against the shared limit.

A request counts once it is about to be sent, even if OpenRouter then times out
or fails: that is deliberate, so retrying a failing request cannot bypass the
limit. `python manage.py prune_ai_usage` deletes rows older than 30 days. A limit of 0 turns that AI feature off. Days are
UTC days: the count resets at 00:00 UTC.

Anonymous callers (`user_obj` None or not logged in) are not limited here,
because every AI view already requires a login.
"""

import os
from datetime import datetime, time, timezone

from django.contrib.auth import get_user_model
from django.db import transaction

DEFAULT_DAILY_LIMIT = 30
# Tasks that have their own limit even when no AI_DAILY_LIMIT_<TASK> is set. One chat question makes two or
# three LLM calls, so chat is counted on its own instead of eating the "AI searches left" shown under search.
TASK_DEFAULTS = {"chat": 60}


def _env_limit(name, default):
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        return max(int(raw), 0)
    except ValueError:
        return default


def _task_env(task):
    return "AI_DAILY_LIMIT_" + "".join(c if c.isalnum() else "_" for c in task).upper()


def own_limit(task):
    """The task's own daily limit, or None when it shares the common one."""
    return _env_limit(_task_env(task), TASK_DEFAULTS.get(task))


def daily_limit(task=None):
    """The limit that applies to `task` (the shared one when `task` is None or has none of its own)."""
    if task is not None:
        limit = own_limit(task)
        if limit is not None:
            return limit
    return _env_limit("AI_DAILY_LIMIT", DEFAULT_DAILY_LIMIT)


def start_of_today():
    return datetime.combine(datetime.now(timezone.utc).date(), time.min, tzinfo=timezone.utc)


def _counted(user_obj, task):
    """Today's requests that count toward `task`'s limit."""
    from .models import AIUsage

    rows = AIUsage.objects.filter(user=user_obj, created_at__gte=start_of_today())
    if own_limit(task) is not None:
        return rows.filter(task=task)
    # The shared limit counts every task that has no limit of its own.
    return rows.exclude(task__in=[t for t in rows.values_list("task", flat=True).distinct() if own_limit(t) is not None])


def _limited(user_obj):
    return user_obj is not None and getattr(user_obj, "is_authenticated", False)


def used_today(user_obj, task=None):
    """How many requests `user_obj` has made today against `task`'s limit (the shared one by default)."""
    if not _limited(user_obj):
        return 0
    return _counted(user_obj, task or "").count()


def remaining(user_obj, task=None):
    """Requests left today for `task` (the shared limit by default); None when not limited."""
    if not _limited(user_obj):
        return None
    return max(daily_limit(task) - used_today(user_obj, task), 0)


def check_and_record(user_obj, task):
    """Allow (and record) one `task` call for `user_obj`, or raise AILimitReached."""
    from .client import AILimitReached
    from .models import AIUsage

    if not _limited(user_obj):
        return None
    limit = daily_limit(task)
    with transaction.atomic():
        # Lock the user's row so two requests at once cannot both take the last one.
        get_user_model().objects.select_for_update().filter(pk=user_obj.pk).first()
        if _counted(user_obj, task).count() >= limit:
            raise AILimitReached(f"daily AI limit of {limit} reached for task {task}")
        return AIUsage.objects.create(user=user_obj, task=task)
