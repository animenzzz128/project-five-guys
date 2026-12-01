"""Tests for the academic profile (#55)."""

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import AcademicProfile, Activity, Honor
from .profile_forms import AcademicProfileForm, clean_majors

User = get_user_model()


def formset_data(prefix, rows, initial=0):
    data = {f"{prefix}-TOTAL_FORMS": str(len(rows)), f"{prefix}-INITIAL_FORMS": str(initial),
            f"{prefix}-MIN_NUM_FORMS": "0", f"{prefix}-MAX_NUM_FORMS": "1000"}
    for i, row in enumerate(rows):
        data.update({f"{prefix}-{i}-{key}": value for key, value in row.items()})
    return data


def post_data(activities=(), honors=(), activity_initial=0, honor_initial=0, **fields):
    data = {"gpa_scale": "4.0"}
    data.update(fields)
    data.update(formset_data("activities", list(activities), activity_initial))
    data.update(formset_data("honors", list(honors), honor_initial))
    return data


class ProfileTestCase(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("student@example.com", "student@example.com", "pw-not-used-123")
        self.client.force_login(self.user)

    def save(self, **kwargs):
        return self.client.post(reverse("profile_edit"), post_data(**kwargs))

    def errors(self, response, field):
        return response.context["form"].errors.get(field, [])


class AccessTests(ProfileTestCase):
    def test_both_pages_need_login(self):
        self.client.logout()
        for name in ("profile", "profile_edit"):
            response = self.client.get(reverse(name))
            self.assertRedirects(response, f"{reverse('login')}?next={reverse(name)}", fetch_redirect_response=False)

    def test_empty_profile_shows_a_first_step(self):
        response = self.client.get(reverse("profile"))
        self.assertContains(response, "Start your profile")
        self.assertContains(response, reverse("profile_edit"))

    def test_edit_page_renders_every_section(self):
        response = self.client.get(reverse("profile_edit"))
        self.assertEqual(response.status_code, 200)
        for section in ("basics", "school", "grades", "rigor", "tests", "goals", "activities", "honors"):
            self.assertContains(response, f'id="section-{section}"')
        self.assertContains(response, 'name="activities-TOTAL_FORMS"')
        self.assertContains(response, "__prefix__")  # the blank row JavaScript copies

    def test_each_user_only_ever_sees_their_own_profile(self):
        other = User.objects.create_user("other@example.com", "other@example.com", "pw-not-used-123")
        AcademicProfile.objects.create(user=other, preferred_name="Someone Else", high_school_name="Other High")
        response = self.client.get(reverse("profile"))
        self.assertNotContains(response, "Someone Else")
        self.save(preferred_name="Mine")
        self.assertEqual(AcademicProfile.objects.get(user=other).preferred_name, "Someone Else")
        self.assertEqual(AcademicProfile.objects.get(user=self.user).preferred_name, "Mine")

    def test_nav_links_to_profile_when_logged_in(self):
        self.assertContains(self.client.get(reverse("dashboard")), f'href="{reverse("profile")}"')


class SaveTests(ProfileTestCase):
    def test_full_profile_saves_and_shows(self):
        year = timezone.now().year + 1
        response = self.save(
            preferred_name="Ming", graduation_year=year, country="United States", state="CT",
            citizenship="us_citizen", first_generation="yes", high_school_name="New Haven High",
            high_school_type="public", gpa_unweighted="3.92", gpa_weighted="4.40", class_rank="12",
            class_size="350", ap_courses="8", sat_ebrw="720", sat_math="760", act_composite="33",
            major_1="Computer Science", major_2="Economics", career_interests="Product design",
            activities=[{"name": "Robotics Club", "role": "Captain", "category": "computing", "years": "3",
                         "hours_per_week": "6", "description": "Led a team of 12 to states."}],
            honors=[{"title": "AP Scholar", "level": "national", "grade_level": "11"}],
        )
        self.assertRedirects(response, reverse("profile"))
        profile = AcademicProfile.objects.get(user=self.user)
        self.assertEqual(profile.sat_total, 1480)  # filled in from the two sections
        self.assertEqual(profile.intended_majors, ["Computer Science", "Economics"])
        self.assertEqual(profile.rank_top_percent, 4)
        self.assertEqual(profile.activities.get().role, "Captain")
        self.assertEqual(profile.honors.get().get_level_display(), "National")
        self.assertEqual(profile.completeness, 1.0)

        page = self.client.get(reverse("profile"))
        self.assertContains(page, "Ming")
        self.assertContains(page, "100% complete")
        self.assertContains(page, "top 4%")
        self.assertContains(page, "Robotics Club")
        self.assertContains(page, "/colleges/?major=Computer+Science&amp;major=Economics")

    def test_blank_form_is_allowed(self):
        response = self.save()
        self.assertRedirects(response, reverse("profile"))
        self.assertEqual(AcademicProfile.objects.get(user=self.user).completeness, 0)

    def test_blank_extra_rows_are_ignored(self):
        self.save(activities=[{"name": "", "category": "other"}], honors=[{"title": "", "level": "school"}])
        self.assertFalse(Activity.objects.exists())
        self.assertFalse(Honor.objects.exists())

    def test_activity_can_be_removed(self):
        profile = AcademicProfile.objects.create(user=self.user)
        activity = Activity.objects.create(profile=profile, name="Chess", category="other")
        self.save(activities=[{"id": activity.pk, "profile": profile.pk, "name": "Chess", "category": "other",
                               "DELETE": "on"}], activity_initial=1)
        self.assertFalse(Activity.objects.exists())

    def test_at_most_ten_activities(self):
        rows = [{"name": f"Club {i}", "category": "other"} for i in range(11)]
        response = self.save(activities=rows)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "up to 10")
        self.assertFalse(AcademicProfile.objects.exists())

    def test_errors_keep_what_was_typed(self):
        response = self.save(high_school_name="Keep Me High", gpa_unweighted="38.5")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Keep Me High")
        self.assertContains(response, "nothing you typed was lost")
        self.assertFalse(AcademicProfile.objects.exists())


class ValidationTests(ProfileTestCase):
    def test_unweighted_gpa_cannot_exceed_its_scale(self):
        self.assertTrue(self.errors(self.save(gpa_unweighted="4.5"), "gpa_unweighted"))
        self.assertRedirects(self.save(gpa_unweighted="4.5", gpa_scale="5.0"), reverse("profile"))

    def test_weighted_gpa_gets_headroom_but_not_typos(self):
        self.assertRedirects(self.save(gpa_weighted="4.80"), reverse("profile"))
        self.assertTrue(self.errors(self.save(gpa_weighted="38.5"), "gpa_weighted"))

    def test_hundred_point_scale(self):
        self.assertRedirects(self.save(gpa_unweighted="96.5", gpa_scale="100"), reverse("profile"))

    def test_rank_needs_size_and_fits_inside_it(self):
        self.assertTrue(self.errors(self.save(class_rank="12"), "class_size"))
        self.assertTrue(self.errors(self.save(class_size="300"), "class_rank"))
        self.assertTrue(self.errors(self.save(class_rank="400", class_size="350"), "class_rank"))

    def test_no_rank_when_school_does_not_rank(self):
        response = self.save(school_does_not_rank="on", class_rank="3", class_size="100")
        self.assertTrue(self.errors(response, "class_rank"))
        self.assertRedirects(self.save(school_does_not_rank="on"), reverse("profile"))

    def test_sat_ranges_steps_and_sum(self):
        self.assertTrue(self.errors(self.save(sat_math="850"), "sat_math"))
        self.assertTrue(self.errors(self.save(sat_total="1475"), "sat_total"))
        self.assertTrue(self.errors(self.save(sat_total="1500", sat_ebrw="700", sat_math="700"), "sat_total"))
        self.assertRedirects(self.save(sat_total="1400", sat_ebrw="700", sat_math="700"), reverse("profile"))

    def test_act_range(self):
        self.assertTrue(self.errors(self.save(act_composite="37"), "act_composite"))

    def test_english_score_matches_its_test(self):
        self.assertTrue(self.errors(self.save(english_test_score="100"), "english_test"))
        self.assertTrue(self.errors(self.save(english_test="ielts", english_test_score="9.5"), "english_test_score"))
        self.assertTrue(self.errors(self.save(english_test="ielts", english_test_score="7.3"), "english_test_score"))
        self.assertTrue(self.errors(self.save(english_test="duolingo", english_test_score="5"), "english_test_score"))
        self.assertRedirects(self.save(english_test="ielts", english_test_score="7.5"), reverse("profile"))
        self.assertRedirects(self.save(english_test="toefl", english_test_score="105"), reverse("profile"))

    def test_graduation_year_is_plausible(self):
        year = timezone.now().year
        self.assertTrue(self.errors(self.save(graduation_year=str(year + 20)), "graduation_year"))
        self.assertRedirects(self.save(graduation_year=str(year + 3)), reverse("profile"))

    def test_activity_numbers(self):
        response = self.save(activities=[{"name": "Band", "category": "arts", "years": "9", "hours_per_week": "200"}])
        errors = response.context["activities"].forms[0].errors
        self.assertIn("years", errors)
        self.assertIn("hours_per_week", errors)


class MajorTests(TestCase):
    def test_clean_majors_trims_dedupes_and_caps(self):
        self.assertEqual(clean_majors(["  Computer   Science ", "computer science", "", "Math", "Art", "Music"]),
                         ["Computer Science", "Math", "Art"])

    def test_form_fills_major_boxes_from_saved_list(self):
        user = User.objects.create_user("a@example.com", "a@example.com", "pw-not-used-123")
        profile = AcademicProfile.objects.create(user=user, intended_majors=["Biology", "Chemistry"])
        form = AcademicProfileForm(instance=profile)
        self.assertEqual(form.initial["major_1"], "Biology")
        self.assertEqual(form.initial["major_2"], "Chemistry")


class DashboardTests(ProfileTestCase):
    def test_dashboard_shows_profile_completeness(self):
        self.assertContains(self.client.get(reverse("dashboard")), "Add your grades, tests and goals")
        self.save(graduation_year=str(timezone.now().year + 1), state="NY", high_school_name="Stuyvesant")
        self.assertContains(self.client.get(reverse("dashboard")), "33% complete")
