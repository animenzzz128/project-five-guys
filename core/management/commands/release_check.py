"""Read-only deployment checks. No provider calls, writes, or secret output."""

import hashlib
import json
import os

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import check_password
from django.core.management.base import BaseCommand, CommandError
from django.db import DatabaseError, connection
from django.db.migrations.executor import MigrationExecutor
from django.urls import reverse

from abtest.models import Click, Impression
from core.management.commands.seed import GRADER_ACCOUNTS
from core.models import Institution, Program


def collect_checks():
    checks = []

    def add(name, passed, detail):
        checks.append({"name": name, "status": "pass" if passed else "fail", "detail": detail})

    add("debug_disabled", not settings.DEBUG, "DEBUG must be False on a deployed service.")
    add("postgresql", connection.vendor == "postgresql", "Hosted environments require PostgreSQL.")
    add("openrouter_configured", bool(os.environ.get("OPENROUTER_API_KEY", "").strip()),
        "Presence only: no API request was made; credits and live answers need a smoke test.")
    add("stdout_logging", settings.LOGGING.get("handlers", {}).get("console", {}).get("stream") == "ext://sys.stdout",
        "Application logs must use stdout.")
    team_hash = hashlib.sha1(b"noble-shape").hexdigest()[:7]
    add("ab_routes", reverse("abtest") == f"/{team_hash}" and reverse("abtest_stats") == f"/{team_hash}/stats",
        f"Expected /{team_hash} and /{team_hash}/stats; the landing page was not visited.")

    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
        executor = MigrationExecutor(connection)
        pending = executor.migration_plan(executor.loader.graph.leaf_nodes())
        add("migrations", not pending, f"{len(pending)} unapplied migration(s).")
        if pending:
            return checks  # Old schemas cannot safely support the checks below.

        # Compare these fingerprints across environments without disclosing DB
        # endpoints, database names, users or connection strings.
        target = [str(connection.settings_dict.get(k, "")) for k in ("HOST", "PORT", "NAME")]
        fingerprint = hashlib.sha256(json.dumps(target).encode()).hexdigest()[:16]
        add("database_connected", True, f"Target fingerprint: {fingerprint}; compare across environments.")

        for spec in GRADER_ACCOUNTS:
            user = get_user_model().objects.filter(username=spec["username"]).first()
            password = os.environ.get(spec["password_env"], "").strip()
            valid = bool(user and password and user.is_active
                         and user.email == spec["email"]
                         and user.is_staff == spec["is_staff"]
                         and user.is_superuser == spec["is_superuser"]
                         # The hash helper has no setter: unlike User.check_password,
                         # it cannot upgrade a password hash and write to the DB.
                         and check_password(password, user.password))
            add(f"grader_{spec['username']}", valid,
                "Account must be active with the expected email, role and environment password."
                " Passwords and hashes are never printed.")

        samples = Institution.objects.filter(data_release=Institution.SAMPLE).count()
        federal = Institution.objects.exclude(data_release=Institution.SAMPLE).count()
        programs = Program.objects.count()
        add("demo_data", samples > 0, f"{samples} labelled SAMPLE institution(s).")
        add("federal_catalog", federal > 0 and programs > 0,
            f"{federal} non-SAMPLE institution(s), {programs} program(s); this is not a completeness audit.")

        counts = {variant: {"impressions": Impression.objects.filter(variant=variant).count(),
                            "clicks": Click.objects.filter(variant=variant).count()}
                  for variant in ("kudos", "thanks")}
        checks.append({"name": "ab_counts", "status": "info", "detail": counts})
    except DatabaseError:
        # Driver exceptions may contain credentials or hostnames. Never echo them.
        add("database_read", False, "Database/schema check failed; inspect protected service logs.")
    return checks


class Command(BaseCommand):
    help = "Read-only release checks as JSON; exit nonzero on failed checks. Never resets A/B data."
    requires_system_checks = ()
    requires_migrations_checks = False

    def handle(self, *args, **options):
        checks = collect_checks()
        ok = all(check["status"] != "fail" for check in checks)
        self.stdout.write(json.dumps({"ok": ok, "checks": checks}, indent=2))
        if not ok:
            raise CommandError("Release checks failed. See JSON; no data was changed.")
