import os
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db.utils import IntegrityError
from django.test import TestCase
from django.urls import reverse

from core.management.commands.seed import GRADER_ACCOUNTS
from core.models import Institution, Shortlist, ShortlistItem

# Passwords the tests inject through the environment, the same way Render does.
SEED_ENV = {
    "SEED_ADMIN_PASSWORD": "test-only-admin-password",
    "SEED_STUDENT_PASSWORD": "test-only-student-password",
}


class SeedEnvMixin:
    """Supply grader passwords through the environment, as deployment does."""

    def setUp(self):
        super().setUp()
        patcher = patch.dict(os.environ, SEED_ENV)
        patcher.start()
        self.addCleanup(patcher.stop)


class SkeletonSmokeTests(TestCase):
    def test_healthz_reports_database_ok(self):
        response = self.client.get(reverse("healthz"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "ok")

    def test_home_page_loads_without_login(self):
        response = self.client.get(reverse("home"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Admit Compass")


class HomePageTests(TestCase):
    def test_uses_shared_layout(self):
        response = self.client.get(reverse("home"))
        self.assertTemplateUsed(response, "base.html")
        self.assertContains(response, "data-theme-switch")

    def test_visitor_sees_sign_up_and_log_in(self):
        response = self.client.get(reverse("home"))
        self.assertContains(response, "Create a free account")
        self.assertContains(response, f'href="{reverse("signup")}"')
        self.assertContains(response, f'href="{reverse("login")}"')

    def test_signed_in_user_is_welcomed_without_sign_up_button(self):
        user = get_user_model().objects.create_user("a@example.com", "a@example.com", "pw-not-used-elsewhere")
        self.client.force_login(user)

        response = self.client.get(reverse("home"))

        self.assertContains(response, "Welcome back")
        self.assertContains(response, "a@example.com")
        self.assertNotContains(response, "Create a free account")

    def test_headline_is_a_working_search_form(self):
        Institution.objects.create(unitid=1, name="Alpha College", state="CT", data_release="2026")
        response = self.client.get(reverse("home"))
        self.assertContains(response, f'<form class="sentence-form" method="get" action="{reverse("find")}">')
        for name in ("home", "state", "max_cost", "admit"):
            self.assertContains(response, f'<select name="{name}"')
        self.assertContains(response, '<option value="CT">Connecticut</option>', html=True)
        self.assertContains(response, "1 U.S. colleges")

    def test_page_only_describes_things_that_exist(self):
        response = self.client.get(reverse("home"))
        for gone in ("Coming next", "Coming soon", "Essay planner", "Essays that worked", "thinking"):
            self.assertNotContains(response, gone)

    def test_map_links_states_that_have_colleges(self):
        Institution.objects.create(unitid=1, name="Alpha College", state="CT", data_release="2026")
        response = self.client.get(reverse("home"))
        self.assertContains(response, f'href="{reverse("colleges")}?state=CT"')
        self.assertNotContains(response, f'href="{reverse("colleges")}?state=TX"')

    def test_example_schools_answer_in_words_before_numbers(self):
        Institution.objects.create(unitid=1, name="Alpha College", state="CT", data_release="2026", admission_rate="0.05")
        Institution.objects.create(unitid=2, name="Beta College", state="TX", data_release="2026", admission_rate="0.90")
        response = self.client.get(reverse("home"))
        self.assertContains(response, "Can I get in?")
        self.assertContains(response, "Very few get in")
        self.assertContains(response, "admits 1 in 20")
        self.assertContains(response, "Not reported")  # cost, graduation and the rest are missing, never 0


class FindTests(TestCase):
    """The home page sentence posts here; it turns friendly choices into search filters."""

    def test_choices_become_filters(self):
        response = self.client.get(reverse("find"), {"state": "CA", "max_cost": "35000", "admit": "tenth"})
        self.assertRedirects(response, "/colleges/?state=CA&max_cost=35000&max_admit=0.1", fetch_redirect_response=False)
        response = self.client.get(reverse("find"), {"admit": "half"})
        self.assertRedirects(response, "/colleges/?min_admit=0.5", fetch_redirect_response=False)

    def test_blank_or_junk_choices_are_dropped(self):
        response = self.client.get(reverse("find"), {"state": "ZZ", "max_cost": "lots", "admit": "x", "home": "??"})
        self.assertRedirects(response, "/colleges/", fetch_redirect_response=False)

    def test_remembers_where_the_visitor_is_from(self):
        self.client.get(reverse("find"), {"home": "CT"})
        self.assertEqual(self.client.session["home_state"], "CT")
        self.client.get(reverse("find"), {"home": "INTL"})
        self.assertEqual(self.client.session["home_state"], "INTL")
        self.client.get(reverse("find"), {"home": ""})
        self.assertNotIn("home_state", self.client.session)


class SeedCommandTests(SeedEnvMixin, TestCase):
    """The seed runs on every Render deploy, so idempotence is a hard requirement."""

    def test_seed_is_idempotent(self):
        call_command("seed", verbosity=0)
        counts = (
            get_user_model().objects.count(),
            Institution.objects.count(),
            Shortlist.objects.count(),
            ShortlistItem.objects.count(),
        )

        call_command("seed", verbosity=0)

        self.assertEqual(
            counts,
            (
                get_user_model().objects.count(),
                Institution.objects.count(),
                Shortlist.objects.count(),
                ShortlistItem.objects.count(),
            ),
            "Running seed twice changed the row counts; it must be safe on every deploy.",
        )

    def test_grader_accounts_can_log_in(self):
        call_command("seed", verbosity=0)
        for spec in GRADER_ACCOUNTS:
            with self.subTest(username=spec["username"]):
                self.assertTrue(
                    self.client.login(
                        username=spec["username"],
                        password=SEED_ENV[spec["password_env"]],
                    ),
                    f"Grader account {spec['username']} could not log in.",
                )
                self.client.logout()

    def test_admin_account_reaches_the_django_admin(self):
        call_command("seed", verbosity=0)
        self.client.login(
            username="admin", password=SEED_ENV["SEED_ADMIN_PASSWORD"]
        )
        self.assertEqual(self.client.get("/admin/").status_code, 200)

    def test_seeded_rows_are_labelled_as_sample_data(self):
        call_command("seed", verbosity=0)
        self.assertTrue(Institution.objects.exists())
        self.assertFalse(
            Institution.objects.exclude(data_release=Institution.SAMPLE).exists(),
            "Seeded rows must be labelled SAMPLE so demo data is never shown as federal data.",
        )
        self.assertEqual(Institution.objects.first().scorecard_url, "")


class SeedPasswordSourceTests(TestCase):
    """Grader passwords must never come from the repository."""

    def test_no_grader_password_is_committed(self):
        for spec in GRADER_ACCOUNTS:
            with self.subTest(username=spec["username"]):
                self.assertNotIn("password", spec, "Passwords must not be stored in code.")
                self.assertIn("password_env", spec)

    def test_seed_refuses_to_run_when_the_password_is_not_configured(self):
        """DEBUG is off under the test runner, as it is on staging and production."""
        with patch.dict(os.environ):
            for spec in GRADER_ACCOUNTS:
                os.environ.pop(spec["password_env"], None)
            with self.assertRaises(CommandError) as ctx:
                call_command("seed", verbosity=0)
        self.assertIn("SEED_ADMIN_PASSWORD", str(ctx.exception))
        self.assertEqual(
            get_user_model().objects.count(), 0, "A refused seed must not create accounts."
        )


class InstitutionModelTests(SeedEnvMixin, TestCase):
    def test_missing_metrics_stay_null_rather_than_zero(self):
        """Scorecard suppresses figures for small schools; 0 would become a real number."""
        call_command("seed", verbosity=0)
        suppressed = Institution.objects.get(unitid=900006)
        self.assertIsNone(suppressed.admission_rate)
        self.assertIsNone(suppressed.sat_average)

    def test_real_rows_expose_a_checkable_source_link(self):
        institution = Institution.objects.create(
            unitid=130794, name="Example Real University", data_release="2024-25"
        )
        self.assertFalse(institution.is_sample)
        self.assertEqual(
            institution.scorecard_url, "https://collegescorecard.ed.gov/school/?130794"
        )

    def test_a_school_cannot_appear_twice_on_one_shortlist(self):
        user = get_user_model().objects.create_user("dup", password="x-not-a-real-password")
        institution = Institution.objects.create(unitid=900099, name="Dup College")
        shortlist = Shortlist.objects.create(user=user, name="List")
        ShortlistItem.objects.create(shortlist=shortlist, institution=institution)
        with self.assertRaises(IntegrityError):
            ShortlistItem.objects.create(shortlist=shortlist, institution=institution)
