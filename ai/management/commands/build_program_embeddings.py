"""Explicitly index public catalog documents, with a bounded budget."""
from django.core.management.base import BaseCommand, CommandError

from ai.client import AIBadOutput, AIUnavailable
from ai.embeddings import MODEL, content_hash, embed_texts, program_text
from ai.knowledge_models import ProgramEmbedding
from core.models import Program


class Command(BaseCommand):
    help = "Build/refresh a bounded public program embedding index. Requires an authorized OpenRouter key."

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=100)
        parser.add_argument("--school", type=int, help="Optional college UNITID")
        parser.add_argument("--dry-run", action="store_true")

    def handle(self, *args, **options):
        limit = options["limit"]
        if not 1 <= limit <= 5000:
            raise CommandError("--limit must be between 1 and 5000.")
        rows = Program.objects.select_related("institution").exclude(
            summary="", core_courses="", entry_requirements="", capstone="").order_by("pk")
        if options["school"] is not None:
            rows = rows.filter(institution__unitid=options["school"])
        pending = []
        current = dict(ProgramEmbedding.objects.filter(model=MODEL).values_list("program_id", "content_hash"))
        for row in rows.iterator(chunk_size=500):
            if current.get(row.pk) != content_hash(row):
                pending.append(row)
            if len(pending) >= limit:
                break
        if options["dry_run"]:
            self.stdout.write(f"{len(pending)} public catalog records would be embedded.")
            return
        updated = 0
        try:
            for start in range(0, len(pending), 16):
                batch = pending[start:start+16]
                vectors = embed_texts([program_text(row) for row in batch], timeout=30)
                for row, vector in zip(batch, vectors):
                    ProgramEmbedding.objects.update_or_create(program=row, defaults={
                        "model": MODEL, "content_hash": content_hash(row), "vector": vector})
                    updated += 1
        except (AIUnavailable, AIBadOutput) as exc:
            raise CommandError(f"Indexing stopped after {updated} updates; retry safely. {exc}") from None
        self.stdout.write(self.style.SUCCESS(f"Indexed {updated} public catalog records."))
