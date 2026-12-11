"""Browser tests (Playwright) and accessibility checks (axe-core).

They start a real Django server and drive Chromium, so they are slower than
the unit tests and are tagged "e2e". CI runs them in their own job:

    python manage.py test --tag e2e        # only these
    python manage.py test --exclude-tag e2e  # everything else

Locally, install the browser once with `playwright install chromium`.
"""

import os
from pathlib import Path

from axe_playwright_python.sync_playwright import Axe
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.contrib.auth import get_user_model
from django.test import tag
from playwright.sync_api import sync_playwright

from abtest.models import Click, Impression
from core.models import Institution
from core.similarity import build_profiles

# Pages every visitor can reach without logging in.
PUBLIC_PAGES = [
    "/", "/login/", "/signup/", "/fd986fa", "/about/",
    # College search, a college, and "Find similar" (#7, #16). AccessibilityTests
    # creates the schools these need (see COLLEGES below).
    "/colleges/", "/colleges/1001/", "/colleges/1001/similar/",
    "/colleges/1001/admissions/",
]

# Small fixture for the college pages: enough reported figures that
# "Find similar" lists results with reasons instead of the no-data message.
COLLEGES = [
    (1001, "Harbor College", 5200, 61000, "0.1100", "0.8900", 79000),
    (1002, "Ridge College", 5000, 60000, "0.1000", "0.9000", 80000),
    (1003, "Valley University", 8000, 50000, "0.3000", "0.8000", 70000),
]

# axe impact levels that fail the build. "moderate" and "minor" are printed
# but do not fail, so the team can fix them over time.
BLOCKING_IMPACTS = {"critical", "serious"}

# Known problems that already exist on main, as (path, axe rule id). Each one
# has an issue; remove the entry when that issue is fixed. Anything new still
# fails the build, so the list can only shrink.
KNOWN_ISSUES = {}


@tag("e2e")
class BrowserTestCase(StaticLiveServerTestCase):
    @classmethod
    def setUpClass(cls):
        # Playwright's sync API runs an event loop; Django refuses ORM calls
        # from a thread that has one unless this is set. Set only while these
        # browser tests run, so unit tests keep Django's async-safety check.
        cls._old_async_unsafe = os.environ.get("DJANGO_ALLOW_ASYNC_UNSAFE")
        os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"] = "true"
        super().setUpClass()
        cls.playwright = sync_playwright().start()
        cls.browser = cls.playwright.chromium.launch()

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.playwright.stop()
        super().tearDownClass()
        if cls._old_async_unsafe is None:
            os.environ.pop("DJANGO_ALLOW_ASYNC_UNSAFE", None)
        else:
            os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"] = cls._old_async_unsafe

    def setUp(self):
        # A new context is a new visitor: fresh cookies, fresh session.
        # Reduced motion: scroll-reveal animations finish instantly, so checks
        # see the final colours instead of a half-faded frame.
        self.context = self.browser.new_context(reduced_motion="reduce")
        self.page = self.context.new_page()

    def tearDown(self):
        self.context.close()

    def url(self, path):
        return f"{self.live_server_url}{path}"


class ABTestFlowTests(BrowserTestCase):
    """The flow the course's grading bot follows, in a real browser."""

    def test_variant_is_stable_and_click_counts_once(self):
        self.page.goto(self.url("/fd986fa"))
        button = self.page.locator("button#abtest")
        self.assertEqual(button.count(), 1)
        variant = button.inner_text().strip()
        self.assertIn(variant, {"kudos", "thanks"})

        self.page.reload()
        self.assertEqual(self.page.locator("button#abtest").inner_text().strip(), variant)

        self.page.locator("button#abtest").click()
        self.page.wait_for_load_state()
        # The button stays on the page after a click; a second click must not count.
        self.page.locator("button#abtest").click()
        self.page.wait_for_load_state()

        self.assertEqual(Impression.objects.count(), 1)
        self.assertEqual(Click.objects.count(), 1)
        self.assertEqual(Click.objects.get().variant, variant)

        stats = self.page.request.get(self.url("/fd986fa/stats")).json()
        self.assertEqual(stats["preferred"], variant)

    def test_two_visitors_count_two_impressions(self):
        self.page.goto(self.url("/fd986fa"))
        other = self.browser.new_context()
        try:
            other.new_page().goto(self.url("/fd986fa"))
        finally:
            other.close()
        self.assertEqual(Impression.objects.count(), 2)

    def test_no_horizontal_scroll_on_a_phone(self):
        self.page.set_viewport_size({"width": 375, "height": 812})
        self.page.goto(self.url("/fd986fa"))
        overflow = self.page.evaluate("document.documentElement.scrollWidth > document.documentElement.clientWidth")
        self.assertFalse(overflow)


class AccessibilityTests(BrowserTestCase):
    """axe-core checks on the public pages (WCAG 2 A/AA rules)."""

    axe = Axe()

    def setUp(self):
        super().setUp()
        for unitid, name, size, cost, admit, completion, earnings in COLLEGES:
            Institution.objects.create(
                unitid=unitid, name=name, city="New Haven", state="CT", ownership=2, region=1,
                data_release="Scorecard e2e", enrollment_undergrad=size, cost_attendance=cost,
                tuition_in_state=cost - 20000, admission_rate=admit, completion_rate_150=completion,
                median_earnings_10yr=earnings,
            )
        build_profiles()

    def test_public_pages_have_no_serious_violations(self):
        failures = []
        for path in PUBLIC_PAGES:
            with self.subTest(path=path):
                response = self.page.goto(self.url(path))
                self.assertTrue(response.ok, f"{path} returned {response.status}")
                results = self.axe.run(self.page)
                for violation in results.response["violations"]:
                    line = f"{path}: [{violation['impact']}] {violation['id']} - {violation['help']}"
                    print(line)
                    allowed = KNOWN_ISSUES.get((path, violation["id"]), set())
                    targets = {" ".join(node["target"]) for node in violation["nodes"]}
                    new_targets = sorted(targets - allowed)
                    print(f"  targets: {sorted(targets)}")
                    if violation["impact"] in BLOCKING_IMPACTS and new_targets:
                        line += f" on {new_targets}"
                        failures.append(line)
        self.assertEqual(failures, [], "\n".join(failures))


class AdmissionFlowTests(BrowserTestCase):
    def test_activity_experiment_uses_ordinary_students_saved_roles(self):
        from accounts.models import AcademicProfile, Activity, ApplicantType, Profile

        student = get_user_model().objects.create_user("activity-browser")
        Profile.objects.create(user=student, applicant_type=ApplicantType.HIGH_SCHOOL)
        profile = AcademicProfile.objects.create(user=student, sat_total=1500, gpa_unweighted="3.90")
        Activity.objects.create(profile=profile, name="Robotics", role="Captain")
        Institution.objects.create(unitid=130794, name="Yale University", data_release="2026")
        self.client.force_login(student)
        cookie = self.client.cookies["sessionid"]
        self.context.add_cookies([{"name": "sessionid", "value": cookie.value, "url": self.live_server_url}])
        self.page.goto(self.url("/admissions/"))
        self.page.get_by_role("link", name="Try the activity-aware experiment", exact=True).click()
        self.assertEqual(self.page.get_by_text("18%", exact=True).count(), 1)
        self.assertEqual(self.page.get_by_role("heading", name="Why honors have no numerical bonus yet").count(), 1)
        violations = Axe().run(self.page).response["violations"]
        self.assertEqual([v["id"] for v in violations if v["impact"] in BLOCKING_IMPACTS], [])
        self.page.set_viewport_size({"width": 375, "height": 812})
        self.assertFalse(self.page.evaluate("document.documentElement.scrollWidth > innerWidth"))
        preview = os.environ.get("ADMISSIONS_PREVIEW_DIR")
        if preview:
            Path(preview).mkdir(parents=True, exist_ok=True)
            self.page.screenshot(path=str(Path(preview) / "activity-experiment-phone.png"), full_page=True)
        self.page.get_by_role("link", name="Review my activity roles", exact=True).click()
        self.page.locator("#id_activities-0-role").fill("Member")
        self.page.get_by_role("button", name="Save profile", exact=True).click()
        self.page.goto(self.url("/colleges/130794/admissions/activities/"))
        self.assertEqual(self.page.get_by_text("7%", exact=True).count(), 1)

    def test_student_profile_to_sample_estimate_and_profile_update(self):
        from accounts.models import ApplicantType, Profile

        student = get_user_model().objects.create_user("sample-student", password="test-browser-password")
        Profile.objects.create(user=student, applicant_type=ApplicantType.HIGH_SCHOOL)
        Institution.objects.create(unitid=130794, name="Yale University", data_release="2026", state="CT")
        Institution.objects.create(unitid=123961, name="University of Southern California", data_release="2026")
        Institution.objects.create(unitid=217156, name="Brown University", data_release="2026")
        self.page.goto(self.url("/login/"))
        self.page.locator("#id_username").fill("sample-student")
        self.page.locator("#id_password").fill("test-browser-password")
        self.page.get_by_role("button", name="Log in", exact=True).click()
        self.page.goto(self.url("/profile/edit/"))
        self.page.get_by_label("Unweighted GPA", exact=True).fill("3.90")
        self.page.get_by_label("SAT total", exact=True).fill("1500")
        self.page.get_by_role("button", name="Save profile", exact=True).click()
        self.page.get_by_role("link", name="Explore admission estimates", exact=True).click()
        self.assertEqual(self.page.get_by_text("21%", exact=True).count(), 1)
        violations = Axe().run(self.page).response["violations"]
        self.assertEqual([v["id"] for v in violations if v["impact"] in BLOCKING_IMPACTS], [])
        self.page.set_viewport_size({"width": 375, "height": 812})
        self.assertFalse(self.page.evaluate("document.documentElement.scrollWidth > innerWidth"))
        preview = os.environ.get("ADMISSIONS_PREVIEW_DIR")
        if preview:
            Path(preview).mkdir(parents=True, exist_ok=True)
            self.page.screenshot(path=str(Path(preview) / "student-schools-phone.png"), full_page=True)
        self.page.get_by_role("link", name="Explore Yale University evidence", exact=True).click()
        self.assertEqual(self.page.get_by_role("heading", name="Why this number?").count(), 1)
        self.assertEqual(self.page.get_by_text("Experimental model — not yet validated as your current admission probability.",
                                             exact=True).count(), 1)
        violations = Axe().run(self.page).response["violations"]
        self.assertEqual([v["id"] for v in violations if v["impact"] in BLOCKING_IMPACTS], [])
        if preview:
            self.page.set_viewport_size({"width": 1280, "height": 900})
            self.page.screenshot(path=str(Path(preview) / "student-sat1600-desktop.png"), full_page=True)
        self.page.set_viewport_size({"width": 375, "height": 812})
        self.assertFalse(self.page.evaluate("document.documentElement.scrollWidth > innerWidth"))
        if preview:
            self.page.screenshot(path=str(Path(preview) / "student-sat1600-phone.png"), full_page=True)
        self.page.goto(self.url("/profile/edit/"))
        self.page.get_by_label("Unweighted GPA", exact=True).fill("4.00")
        self.page.get_by_role("button", name="Save profile", exact=True).click()
        self.page.get_by_role("link", name="Explore admission estimates", exact=True).click()
        self.assertEqual(self.page.get_by_text("31%", exact=True).count(), 1)

    def test_ucla_phone_view_and_staff_historical_calculator(self):
        Institution.objects.create(unitid=110662, name="University of California-Los Angeles", state="CA",
                                   data_release="2026", admission_rate="0.09")
        self.page.set_viewport_size({"width": 375, "height": 812})
        self.page.goto(self.url("/colleges/110662/admissions/"))
        self.assertEqual(self.page.get_by_role("cell", name="6.78%", exact=True).count(), 1)
        self.assertFalse(self.page.evaluate("document.documentElement.scrollWidth > innerWidth"))
        self.assertEqual(self.page.get_by_text("Not yet validated", exact=True).count(), 1)
        preview = os.environ.get("ADMISSIONS_PREVIEW_DIR")
        if preview:
            Path(preview).mkdir(parents=True, exist_ok=True)
            self.page.screenshot(path=str(Path(preview) / "outlook-phone.png"), full_page=True)
            self.page.set_viewport_size({"width": 1280, "height": 900})
            self.page.screenshot(path=str(Path(preview) / "outlook-desktop.png"), full_page=True)

        student = get_user_model().objects.create_user("student-reviewer")
        self.client.force_login(student)
        cookie = self.client.cookies["sessionid"]
        self.context.add_cookies([{"name": "sessionid", "value": cookie.value, "url": self.live_server_url}])
        response = self.page.goto(self.url("/admissions/lab/"))
        self.assertEqual(response.status, 403)
        self.assertEqual(self.page.get_by_role("heading", name="Staff research access required").count(), 1)

        staff = get_user_model().objects.create_user("research-reviewer", is_staff=True)
        self.client.force_login(staff)
        cookie = self.client.cookies["sessionid"]
        self.context.add_cookies([{"name": "sessionid", "value": cookie.value, "url": self.live_server_url}])
        self.page.goto(self.url("/admissions/lab/"))
        self.page.get_by_label("Historical as-reported GPA").fill("4.0")
        self.page.get_by_label("Legacy SAT (2400 scale)").fill("2100")
        self.page.get_by_role("checkbox").check()
        self.page.get_by_role("button", name="Calculate historical sample output").click()
        self.assertEqual(self.page.get_by_text("46.9%", exact=True).count(), 1)
        violations = Axe().run(self.page).response["violations"]
        self.assertEqual([v["id"] for v in violations if v["impact"] in BLOCKING_IMPACTS], [])
        if preview:
            self.page.screenshot(path=str(Path(preview) / "historical-lab.png"), full_page=True)
        for boundary in ("3.10", "4.56"):
            self.page.get_by_label("Historical as-reported GPA").fill(boundary)
            self.page.get_by_role("button", name="Calculate historical sample output").click()
            self.assertEqual(self.page.get_by_role("heading", name="Historical sample model output").count(), 1)
