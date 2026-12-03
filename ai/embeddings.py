"""Opt-in semantic retrieval for public catalog records; private profiles are never indexed."""
import hashlib
import math
import os

import requests
from django.db import connection
from pgvector.django import CosineDistance

from .client import AIBadOutput, AILimitReached, AIUnavailable, _bounded
from .knowledge_models import ProgramEmbedding
from .usage import check_and_record

MODEL = "openai/text-embedding-3-small"
DIMENSIONS = 1536
URL = "https://openrouter.ai/api/v1/embeddings"
POOL = 30


def program_text(program):
    """Only the public catalog fields; never a user's notes or profile."""
    return "\n".join((program.institution.name, program.name, program.degree,
                     program.summary, program.core_courses, program.entry_requirements,
                     program.capstone, program.catalog_year, program.catalog_url))[:10000]


def content_hash(program):
    return hashlib.sha256(program_text(program).encode("utf-8")).hexdigest()


def _valid_vector(vector):
    return (isinstance(vector, list) and len(vector) == DIMENSIONS and
            all(isinstance(v, (int, float)) and math.isfinite(v) for v in vector) and
            any(vector))


def embed_texts(texts, user=None, timeout=8):
    key = os.environ.get("OPENROUTER_API_KEY", "").strip()
    if not key:
        raise AIUnavailable("No embedding API key configured.")
    if not texts or len(texts) > 32:
        raise ValueError("Embedding batches must contain 1 to 32 texts.")
    timeout = _bounded(timeout)  # out of time: stop before the request is counted
    if user is not None:
        check_and_record(user, "chat")
    try:
        response = requests.post(URL, headers={"Authorization": "Bearer " + key, "X-Title": "Admit Compass"},
                                 json={"model": MODEL, "input": texts, "dimensions": DIMENSIONS,
                                       "encoding_format": "float"}, timeout=timeout)
        response.raise_for_status()
        data = response.json()["data"]
        indexed = {item["index"]: item["embedding"] for item in data}
    except (requests.RequestException, ValueError, KeyError, TypeError):
        raise AIUnavailable("Embedding provider unavailable or returned an invalid response.") from None
    if set(indexed) != set(range(len(texts))) or any(not _valid_vector(v) for v in indexed.values()):
        raise AIBadOutput("Invalid embedding dimensions or indices.")
    return [indexed[i] for i in range(len(texts))]


def _cosine(left, right):
    dot = sum(float(a) * float(b) for a, b in zip(left, right))
    denom = math.sqrt(sum(float(a) ** 2 for a in left) * sum(float(b) ** 2 for b in right))
    return dot / denom if denom else -1.0


def dense_programs(topic, schools, user):
    """Only retrieve within the already authorized/selected school scope.

    Embeddings are never mandatory; if the operator has not enabled and built
    the index, the lexical path works without a provider call.
    """
    if user is None or not topic or os.environ.get("ASK_AI_SEMANTIC_RETRIEVAL") != "1":
        return []
    rows = ProgramEmbedding.objects.filter(program__institution__in=schools, model=MODEL).select_related(
        "program", "program__institution")
    if not rows.exists():
        return []
    from .rag import EMBED_TIMEOUT, can_spend_optional

    if not can_spend_optional(user, EMBED_TIMEOUT):
        return []
    try:
        # Only the bounded program-retrieval keywords from the router, no profile/list/history.
        query = embed_texts([topic[:120]], user=user, timeout=EMBED_TIMEOUT)[0]
    except (AIUnavailable, AIBadOutput, AILimitReached):
        return []
    if connection.vendor == "postgresql":
        ranked = list(rows.annotate(distance=CosineDistance("vector", query)).order_by("distance", "pk")[:POOL])
    else:
        ranked = sorted(rows, key=lambda item: -_cosine(item.vector, query))[:POOL]
    # Do not cite stale embeddings from before a catalog update.
    return [row.program for row in ranked if row.content_hash == content_hash(row.program)]


def fuse(lexical, dense, limit=6):
    """Reciprocal rank fusion: combine independent ranks, not incomparable raw scores."""
    scores, records = {}, {}
    for ranking in (lexical, dense):
        for rank, row in enumerate(ranking, 1):
            records[row.pk] = row
            scores[row.pk] = scores.get(row.pk, 0.0) + 1.0 / (60 + rank)
    return [records[pk] for pk in sorted(scores, key=lambda pk: (-scores[pk], pk))[:limit]]
