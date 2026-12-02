"""Tests for filling the profile from a resume (#56). Never reaches the network: see ai.testing.fake_ai."""

from unittest import mock

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from ai.client import AILimitReached, AIUnavailable
from ai.resume import SCHEMA
from ai.testing import fake_ai

from . import profile_choices as choices
from .models import AcademicProfile, Activity, Honor
from .resume_import import MAX_UPLOAD_BYTES, ResumeError, read_resume_text

User = get_user_model()

RESUME_TEXT = """Ming Chen
New Haven High School, Class of 2027, New Haven, CT
GPA 3.92 unweighted / 4.40 weighted. Rank 12/350. SAT 1480 (Reading and Writing 720, Math 760)
Robotics Club, Captain, 3 years: led a team of 12 to the state championship
AP Scholar with Distinction (11th grade)
"""


def make_pdf(lines):
    """A small, valid one-page PDF whose text layer holds `lines` (no PDF library needed)."""
    stream = "BT /F1 11 Tf 50 740 Td 14 TL " + " ".join(
        "({}) Tj T*".format(line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")) for line in lines
    ) + " ET"
    objects = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        "/Resources << /Font << /F1 5 0 R >> >> >>",
        f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out, offsets = "%PDF-1.4\n", []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n{body}\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n"
    out += "".join(f"{offset:010d} 00000 n \n" for offset in offsets)
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n"
    return out.encode("latin-1")


def extraction(**profile):
    base = {
        "preferred_name": "Ming", "graduation_year": timezone.now().year + 1, "state": "CT",
        "high_school_name": "New Haven High School", "gpa_unweighted": 3.92, "gpa_weighted": 4.4,
        "class_rank": 12, "class_size": 350, "sat_total": 1480, "sat_ebrw": 720, "sat_math": 760,
        "intended_majors": ["Computer Science"],
    }
    base.update(profile)
    return {
        "profile": base,
        "activities": [{"name": "Robotics Club", "role": "Captain", "category": "computing", "years": 3,
                        "hours_per_week": None, "description": "Led a team of 12 to the state championship."}],
        "honors": [{"title": "AP Scholar with Distinction", "level": "national", "grade_level": "11"}],
    }


class ImportTestCase(TestCase):
    url = reverse("profile_import")

    def setUp(self):
        self.user = User.objects.create_user("student@example.com", "student@example.com", "pw-not-used-123")
        self.client.force_login(self.user)

    def upload(self, content=RESUME_TEXT.encode(), name="resume.txt", ai=None):
        file = SimpleUploadedFile(name, content, content_type="application/octet-stream")
        with fake_ai(ai if ai is not None else [extraction()]) as calls:
            response = self.client.post(self.url, {"resume": file})
        return response, calls


class UploadPageTests(ImportTestCase):
    def test_needs_login(self):
        self.client.logout()
        self.assertRedirects(self.client.get(self.url), f"{reverse('login')}?next={self.url}",
                             fetch_redirect_response=False)

    def test_page_explains_what_happens_to_the_file(self):
        response = self.client.get(self.url)
        self.assertContains(response, 'enctype="multipart/form-data"')
        self.assertContains(response, "Your file isn't stored")
        self.assertContains(response, "Nothing is saved yet")

    def test_profile_pages_link_to_import(self):
        self.assertContains(self.client.get(reverse("profile")), self.url)
        self.assertContains(self.client.get(reverse("profile_edit")), self.url)

    def test_no_file(self):
        self.assertContains(self.client.post(self.url, {}), "Choose a file to upload")


class ReadTextTests(TestCase):
    def test_pdf_text_is_read(self):
        text = read_resume_text(SimpleUploadedFile("r.pdf", make_pdf(RESUME_TEXT.splitlines())))
        self.assertIn("Robotics Club, Captain", text)
        self.assertIn("Rank 12/350", text)

    def test_plain_text_is_read_and_tidied(self):
        text = read_resume_text(SimpleUploadedFile("r.txt", b"\xef\xbb\xbfMing   Chen\n\n\n" + RESUME_TEXT.encode()))
        self.assertTrue(text.startswith("Ming Chen\n"))
        self.assertNotIn("\n\n", text)

    def test_scanned_pdf_with_no_text(self):
        with self.assertRaisesMessage(ResumeError, "couldn't find any text"):
            read_resume_text(SimpleUploadedFile("scan.pdf", make_pdf([])))

    def test_broken_pdf(self):
        with self.assertRaisesMessage(ResumeError, "couldn't open that PDF"):
            read_resume_text(SimpleUploadedFile("bad.pdf", b"%PDF-1.4\nthis is not really a pdf"))

    def test_other_binary_files(self):
        with self.assertRaisesMessage(ResumeError, "PDF and plain-text"):
            read_resume_text(SimpleUploadedFile("r.docx", b"PK\x03\x04\xff\xfe\x00\x81binary"))

    def test_too_large(self):
        with self.assertRaisesMessage(ResumeError, "larger than 2 MB"):
            read_resume_text(SimpleUploadedFile("big.txt", b"a" * (MAX_UPLOAD_BYTES + 1)))


class PrefillTests(ImportTestCase):
    def test_resume_prefills_the_edit_form_without_saving(self):
        response, calls = self.upload()
        self.assertTemplateUsed(response, "accounts/profile_edit.html")
        self.assertContains(response, "We filled in your profile from your resume")
        self.assertContains(response, 'value="New Haven High School"')
        self.assertContains(response, 'value="Robotics Club"')
        self.assertContains(response, "data-imported")
        self.assertContains(response, "1 activity")
        self.assertFalse(AcademicProfile.objects.exists())  # nothing saved until the student presses Save

        payload = calls.call_args_list[0].args[0]
        self.assertIn("<resume>", payload["messages"][1]["content"])
        self.assertIn("Rank 12/350", payload["messages"][1]["content"])

    def test_pressing_save_after_import_saves_it(self):
        response, _ = self.upload()
        saved = self.client.post(reverse("profile_edit"), response.context["form"].data)
        self.assertRedirects(saved, reverse("profile"))
        profile = AcademicProfile.objects.get(user=self.user)
        self.assertEqual(profile.high_school_name, "New Haven High School")
        self.assertEqual(profile.intended_majors, ["Computer Science"])
        self.assertEqual(profile.activities.get().role, "Captain")
        self.assertEqual(profile.honors.get().level, "national")

    def test_pdf_upload_end_to_end(self):
        response, calls = self.upload(make_pdf(RESUME_TEXT.splitlines()), name="resume.pdf")
        self.assertContains(response, "We filled in your profile from your resume")
        self.assertIn("Robotics Club", calls.call_args_list[0].args[0]["messages"][1]["content"])

    def test_scan_never_reaches_the_ai(self):
        response, calls = self.upload(make_pdf([]), name="scan.pdf", ai=[])
        self.assertContains(response, "couldn&#x27;t find any text")
        self.assertEqual(calls.call_count, 0)

    def test_the_file_is_never_stored(self):
        with mock.patch("django.core.files.storage.default_storage.save",
                        side_effect=AssertionError("resume written to storage")):
            response, _ = self.upload()
        self.assertEqual(response.status_code, 200)

    def test_values_that_break_the_rules_are_dropped(self):
        response, _ = self.upload(ai=[extraction(gpa_unweighted=38.5, class_rank=12, class_size=None,
                                                 act_composite=40)])
        form = response.context["form"]
        self.assertFalse(form.errors)
        self.assertNotIn("gpa_unweighted", form.data)
        self.assertNotIn("class_rank", form.data)
        self.assertNotIn("act_composite", form.data)
        self.assertContains(response, "Skipped, didn't look right")
        self.assertContains(response, "Unweighted GPA")

    def test_current_values_are_kept_and_rows_appended(self):
        profile = AcademicProfile.objects.create(user=self.user, country="United States", ap_courses=6,
                                                 high_school_name="Old Name High")
        Activity.objects.create(profile=profile, name="Varsity Tennis", category="athletics")
        Activity.objects.create(profile=profile, name="robotics club", category="computing")  # same, other case
        Honor.objects.create(profile=profile, title="Honor Roll", level="school")

        response, _ = self.upload()
        data = response.context["form"].data
        self.assertEqual(data["country"], "United States")      # resume silent: kept
        self.assertEqual(data["ap_courses"], "6")              # resume silent: kept
        self.assertEqual(data["high_school_name"], "New Haven High School")  # resume says otherwise
        self.assertEqual(data["activities-TOTAL_FORMS"], "2")  # no duplicate Robotics Club
        self.assertEqual(data["honors-TOTAL_FORMS"], "2")
        self.assertEqual(AcademicProfile.objects.get().high_school_name, "Old Name High")  # still not saved

    def test_limits_are_respected(self):
        profile = AcademicProfile.objects.create(user=self.user)
        for i in range(choices.MAX_ACTIVITIES):
            Activity.objects.create(profile=profile, name=f"Club {i}", category="other")
        response, _ = self.upload()
        self.assertEqual(response.context["form"].data["activities-TOTAL_FORMS"], str(choices.MAX_ACTIVITIES))

    def test_nothing_new_found(self):
        empty = {"profile": {}, "activities": [], "honors": []}
        response, _ = self.upload(ai=[empty])
        self.assertTemplateUsed(response, "accounts/profile_import.html")
        self.assertContains(response, "found nothing new")


class AIFailureTests(ImportTestCase):
    def test_ai_unavailable(self):
        response, _ = self.upload(ai=[AIUnavailable("down")])
        self.assertContains(response, "couldn&#x27;t read your resume just now")
        self.assertFalse(AcademicProfile.objects.exists())

    def test_ai_bad_output_twice(self):
        response, _ = self.upload(ai=["not json", {"profile": {}, "activities": [], "honors": [], "extra": 1}])
        self.assertContains(response, "couldn&#x27;t read your resume just now")

    def test_ai_limit_reached(self):
        with mock.patch("ai.usage.check_and_record", side_effect=AILimitReached("limit")):
            response, calls = self.upload(ai=[])
        self.assertContains(response, "today&#x27;s AI allowance")
        self.assertEqual(calls.call_count, 0)


class SchemaTests(TestCase):
    """The schema's enums must stay in step with the profile's choices, or valid answers would be rejected."""

    def test_enums_match_profile_choices(self):
        profile = SCHEMA["properties"]["profile"]["properties"]
        activity = SCHEMA["properties"]["activities"]["items"]["properties"]
        honor = SCHEMA["properties"]["honors"]["items"]["properties"]
        pairs = [
            (profile["state"], [code for code, _ in choices.US_STATES]),
            (profile["high_school_type"], choices.SchoolType.values),
            (profile["gpa_scale"], [value for value, _ in choices.GPA_SCALES]),
            (profile["english_test"], choices.EnglishTest.values),
            (activity["category"], choices.ActivityCategory.values),
            (honor["level"], choices.HonorLevel.values),
            (honor["grade_level"], choices.GradeLevel.values),
        ]
        for prop, values in pairs:
            self.assertEqual(prop["enum"], [*values, None])

    def test_schema_has_no_room_for_contact_details(self):
        profile = SCHEMA["properties"]["profile"]
        self.assertFalse(profile["additionalProperties"])
        for banned in ("email", "phone", "address"):
            self.assertNotIn(banned, profile["properties"])
