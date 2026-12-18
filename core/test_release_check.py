import io
import json
import os
from unittest import mock

from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import make_password
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import DatabaseError, connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext

from abtest.models import Click, Impression
from core.management.commands.release_check import collect_checks
from core.management.commands.seed import GRADER_ACCOUNTS
from core.models import Institution, Program


@override_settings(DEBUG=False)
class ReleaseCheckTests(TestCase):
    def setUp(self):
        self.env = mock.patch.dict(os.environ, {
            "OPENROUTER_API_KEY": "fake-provider-secret",
            "SEED_ADMIN_PASSWORD": "fake-admin-secret",
            "SEED_STUDENT_PASSWORD": "fake-student-secret",
        })
        self.env.start()
        self.addCleanup(self.env.stop)
        for spec in GRADER_ACCOUNTS:
            get_user_model().objects.create_user(
                username=spec["username"], email=spec["email"],
                password=os.environ[spec["password_env"]],
                is_staff=spec["is_staff"], is_superuser=spec["is_superuser"],
            )
        Institution.objects.create(unitid=900001, name="Demo")
        college = Institution.objects.create(unitid=100001, name="Federal fixture", data_release="2024-25")
        Program.objects.create(institution=college, cip_code="11.0701", name="Computer Science", credential_level=3)

    def checks(self):
        return {row["name"]: row for row in collect_checks()}

    def test_success_is_read_only_and_keeps_existing_ab_visits(self):
        Impression.objects.create(visitor="existing", variant="thanks")
        Click.objects.create(visitor="existing", variant="thanks")
        # Even an old hash must not be upgraded by this diagnostic.
        user = get_user_model().objects.get(username="student")
        user.password = make_password("fake-student-secret", hasher="pbkdf2_sha1")
        user.save(update_fields=["password"])
        old_hash = user.password
        out = io.StringIO()
        with mock.patch.object(connection, "vendor", "postgresql"), \
                mock.patch("requests.sessions.Session.request", side_effect=AssertionError("No network allowed")), \
                CaptureQueriesContext(connection) as queries:
            call_command("release_check", stdout=out)
        report = json.loads(out.getvalue())
        self.assertTrue(report["ok"])
        self.assertFalse(any(q["sql"].lstrip().upper().startswith(("INSERT", "UPDATE", "DELETE", "CREATE", "ALTER"))
                             for q in queries))
        user.refresh_from_db()
        self.assertEqual(user.password, old_hash)
        self.assertEqual((Impression.objects.count(), Click.objects.count()), (1, 1))
        for secret in ("fake-provider-secret", "fake-admin-secret", "fake-student-secret", old_hash):
            self.assertNotIn(secret, out.getvalue())

    def test_pending_migrations_do_not_query_unavailable_application_tables(self):
        with mock.patch("core.management.commands.release_check.MigrationExecutor") as executor:
            executor.return_value.migration_plan.return_value = [object()]
            checks = self.checks()
        self.assertEqual(checks["migrations"]["status"], "fail")
        self.assertNotIn("grader_admin", checks)

    def test_bad_credentials_inactive_account_and_missing_data_fail(self):
        get_user_model().objects.filter(username="admin").update(is_active=False)
        Institution.objects.exclude(data_release=Institution.SAMPLE).delete()
        with mock.patch.dict(os.environ, {"SEED_STUDENT_PASSWORD": "wrong", "OPENROUTER_API_KEY": ""}):
            checks = self.checks()
        for name in ("grader_admin", "grader_student", "federal_catalog", "openrouter_configured"):
            self.assertEqual(checks[name]["status"], "fail")

    def test_unseeded_database_and_sqlite_cannot_report_ready(self):
        get_user_model().objects.all().delete()
        Institution.objects.all().delete()
        with mock.patch.object(connection, "vendor", "sqlite"):
            out = io.StringIO()
            with self.assertRaises(CommandError):
                call_command("release_check", stdout=out)
        checks = {row["name"]: row for row in json.loads(out.getvalue())["checks"]}
        for name in ("postgresql", "grader_admin", "grader_student", "demo_data", "federal_catalog"):
            self.assertEqual(checks[name]["status"], "fail")

    def test_database_errors_never_echo_driver_credentials(self):
        with mock.patch.object(connection, "cursor", side_effect=DatabaseError("postgres://secret@private-host")):
            checks = self.checks()
        self.assertEqual(checks["database_read"]["status"], "fail")
        self.assertNotIn("secret@private-host", json.dumps(checks))
