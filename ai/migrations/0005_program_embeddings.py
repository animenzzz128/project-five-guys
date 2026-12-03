"""Add the public text-vector index after the hybrid chat merge migration."""
import django.db.models.deletion
import pgvector.django.vector
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("ai", "0004_hybrid_chat"), ("core", "0007_searchable_traits")]
    operations = [
        migrations.CreateModel(
            name="ProgramEmbedding",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("model", models.CharField(max_length=100)),
                ("content_hash", models.CharField(max_length=64)),
                ("vector", pgvector.django.vector.VectorField(dimensions=1536)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("program", models.OneToOneField(on_delete=django.db.models.deletion.CASCADE,
                                                 related_name="rag_embedding", to="core.program")),
            ],
        ),
    ]
