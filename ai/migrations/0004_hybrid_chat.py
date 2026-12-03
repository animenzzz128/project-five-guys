"""Merge chat and web-search branches and add per-user Ask AI state/preferences."""
from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("ai", "0003_chat"),
        ("ai", "0003_web_search"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(model_name="chatsession", name="state", field=models.JSONField(blank=True, default=dict)),
        migrations.CreateModel(
            name="ChatPreference",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("budget", models.PositiveIntegerField(blank=True, null=True)),
                ("states", models.JSONField(blank=True, default=list)),
                ("size_min", models.PositiveIntegerField(blank=True, null=True)),
                ("size_max", models.PositiveIntegerField(blank=True, null=True)),
                ("major", models.CharField(blank=True, max_length=120)),
                ("ownership", models.CharField(blank=True, choices=[("1", "Public"), ("2", "Private nonprofit"), ("3", "Private for-profit")], max_length=1)),
                ("priority", models.CharField(blank=True, choices=[("cost", "Cost"), ("major", "Major"), ("location", "Location"), ("size", "Size")], max_length=20)),
                ("user", models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name="chat_preference", to=settings.AUTH_USER_MODEL)),
            ],
        ),
    ]
