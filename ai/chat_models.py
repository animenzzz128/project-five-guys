"""Models for the AI chat (/chat/).  Owner: C.  Imported by ai/models.py so Django finds them.

Kept in their own module so the chat does not edit the same lines as other AI work in models.py.
"""

from django.conf import settings
from django.db import models


class ChatSession(models.Model):
    """One conversation. Each belongs to one user and is never shown to anyone else."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="chat_sessions")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        app_label = "ai"
        ordering = ("-created_at", "-pk")

    def __str__(self):
        return f"{self.user}: chat {self.pk}"


class ChatMessage(models.Model):
    """A question or an answer. `sources` lists what an answer cites: [{"id", "label", "url"}]."""

    class Role(models.TextChoices):
        USER = "user", "Student"
        ASSISTANT = "assistant", "AI"

    session = models.ForeignKey(ChatSession, on_delete=models.CASCADE, related_name="messages")
    role = models.CharField(max_length=10, choices=Role.choices)
    text = models.TextField()
    sources = models.JSONField(default=list, blank=True)
    notice = models.CharField(max_length=20, blank=True, help_text="Why the answer is partial, e.g. unavailable.")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        app_label = "ai"
        ordering = ("created_at", "pk")

    def __str__(self):
        return f"{self.role}: {self.text[:60]}"
