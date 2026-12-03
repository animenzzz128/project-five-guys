"""Versioned public program-text embeddings for Ask AI."""
from django.db import models
from pgvector.django import VectorField


class ProgramEmbedding(models.Model):
    program = models.OneToOneField("core.Program", on_delete=models.CASCADE, related_name="rag_embedding")
    model = models.CharField(max_length=100)
    content_hash = models.CharField(max_length=64)
    vector = VectorField(dimensions=1536)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        app_label = "ai"
