from django.conf import settings
from django.db import models

from .chat_models import ChatMessage, ChatPreference, ChatSession  # noqa: F401
from .knowledge_models import ProgramEmbedding  # noqa: F401


class WebSearchCache(models.Model):
    """A web-search model's reply for one (phrases, filters) question, reused for a while (#69).  Owner: C.

    Stores the raw validated reply and its cited URLs, not the resolved colleges, so matching against our
    data runs again on every use and follows data updates. Shared across users: it holds no personal data.
    """

    phrase_key = models.CharField(max_length=300)
    filters_key = models.CharField(max_length=1000)
    raw = models.JSONField()
    citations = models.JSONField(default=list)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at",)
        indexes = (models.Index(fields=["phrase_key", "filters_key", "created_at"]),)

    def __str__(self):
        return f"{self.phrase_key} {self.filters_key}"


class SearchInterpretation(models.Model):
    """How one sentence typed into the AI search was understood (#38).  Owner: C.

    `raw_json` is the validated LLM reply; `params` the `/colleges/` query it
    produced after server-side checks; `notes` the wishes that did not become
    filters; `web_results` the colleges the web-search fallback found for those
    wishes. Each row belongs to one user and is never shown to anyone else.
    """

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="search_interpretations")
    text = models.CharField(max_length=300)
    raw_json = models.JSONField()
    params = models.JSONField(default=dict)
    notes = models.JSONField(default=list)
    web_status = models.CharField(max_length=12, blank=True, choices=[
        ("found", "Found"), ("none", "None found"), ("unavailable", "Unavailable"), ("limit", "Limit reached"),
    ], help_text="Outcome of the web-search fallback (#69); blank when it didn't run.")
    web_results = models.JSONField(default=list, blank=True, help_text="[{unitid, reason, source_url}] from #69.")
    created_at = models.DateTimeField(auto_now_add=True)

    @property
    def web_phrases(self):
        """The English phrases the web-search fallback looked up (#69)."""
        from .web_search import phrases_from  # web_search imports this module

        return phrases_from(self.raw_json or {})

    @property
    def web_only(self):
        """True when only web sources back the results: wishes were looked up, but no filter was set (#83)."""
        return bool(self.web_status) and not self.params

    class Meta:
        ordering = ("-created_at",)

    def __str__(self):
        return f"{self.user}: {self.text[:60]}"

    @property
    def relaxed_notes(self):
        """Requirements loosened because nothing matched them all."""
        return [note for note in self.notes if note.get("relaxed")]

    @property
    def other_notes(self):
        """Wishes that could not become filters."""
        return [note for note in self.notes if not note.get("relaxed") and not note.get("reading")]

    @property
    def readings(self):
        """The ways to read a place or a name in the sentence, the one searched first (#109)."""
        return [note for note in self.notes if note.get("reading")]


class AIUsage(models.Model):
    """One LLM request a user made, for the daily allowance (#49).

    `ai.usage.check_and_record` writes a row just before each request reaches
    the model and counts today's rows (UTC) to decide whether to allow it.
    """

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="ai_usage")
    task = models.CharField(max_length=40)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ("-created_at",)
        indexes = [models.Index(fields=("user", "created_at"))]
        verbose_name = "AI usage"
        verbose_name_plural = "AI usage"

    def __str__(self):
        return f"{self.user} {self.task} {self.created_at:%Y-%m-%d %H:%M}"
