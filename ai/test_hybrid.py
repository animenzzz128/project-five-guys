"""Regression tests for hybrid Ask AI (#77); all model calls are fake."""
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase

from accounts.models import AcademicProfile
from ai import hybrid, rag
from ai.chat_models import ChatPreference, ChatSession
from ai.testing import cited, fake_ai
from core.models import Institution, Program, Shortlist, ShortlistItem


class HybridTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        users = get_user_model().objects
        cls.user = users.create_user(username="hybrid", email="hybrid@example.com", password="x")
        cls.other = users.create_user(username="other", email="other@example.com", password="x")
        saved = Shortlist.objects.create(user=cls.user, name="Test")
        cls.schools = []
        for i in range(13):
            school = Institution.objects.create(
                unitid=810000 + i, name=f"Test College {chr(65+i)}", state="CT", ownership=1,
                cost_attendance=1000 if i == 12 else 30000 + i * 1000, sat_average=1300 + i * 10,
                admission_rate=Decimal("0.20"), completion_rate_150=Decimal("0.80"),
                data_release="2026-11-02", school_url=f"https://college{chr(97+i)}.edu")
            ShortlistItem.objects.create(shortlist=saved, institution=school, position=i)
            cls.schools.append(school)
        other_list = Shortlist.objects.create(user=cls.other, name="Private")
        secret = Institution.objects.create(unitid=820000, name="Other user's school", cost_attendance=1,
                                            data_release="2026-11-02")
        ShortlistItem.objects.create(shortlist=other_list, institution=secret)

    def test_whole_list_extreme_and_no_cross_user_leak(self):
        with fake_ai([{"type": "my_list", "language": "en", "operation": "min", "metric": "cost_attendance"}]) as calls:
            reply = rag.ask("Which college on my shortlist is cheapest?", [], self.user)
        self.assertEqual(calls.call_count, 1)
        self.assertIn("13 schools", reply.text)
        self.assertIn("Test College M", reply.text)
        self.assertIn("$1,000", reply.text)
        self.assertNotIn("Other user's school", reply.context)
        self.assertTrue(any(source["url"] == "/colleges/810012/" for source in reply.sources))

    def test_named_scope_count_and_missing_school(self):
        base = {"type": "my_list", "language": "en", "operation": "count"}
        reply = hybrid.deterministic_shortlist({**base, "schools": ["Test College M"]}, self.user)
        self.assertIn("1 distinct schools", reply.text)
        reply = hybrid.deterministic_shortlist({**base, "schools": ["Other user's school"]}, self.user)
        self.assertEqual(reply.notice, "no_data")
        self.assertEqual(reply.sources, [])

    def test_joint_context_and_private_fields(self):
        AcademicProfile.objects.create(user=self.user, preferred_name="PrivateName", sat_total=1450,
                                       gpa_unweighted=Decimal("3.7"), intended_majors=["Computer Science"])
        ChatPreference.objects.create(user=self.user, budget=35000, states=["CT"])
        sources, missing = hybrid.shortlist_context({"type": "my_list", "language": "en", "include_profile": True,
                                                     "use_preferences": True}, self.user)
        context = "\n".join(s.text for s in sources)
        self.assertFalse(missing)
        self.assertIn("SAT 1450", context)
        self.assertIn("35,000", context)
        self.assertIn("13 distinct schools", context)
        self.assertNotIn("PrivateName", context)
        self.assertNotIn("Other user's school", context)

    def test_budget_and_missing_values(self):
        ChatPreference.objects.create(user=self.user, budget=30000)
        Institution.objects.filter(pk=self.schools[0].pk).update(cost_attendance=None)
        reply = hybrid.deterministic_shortlist({"type": "my_list", "language": "en", "operation": "budget"}, self.user)
        self.assertIn("11 above budget", reply.text)
        self.assertIn("1 within budget", reply.text)
        self.assertIn("1 not reported", reply.text)

    def test_profile_fit_uses_entire_list(self):
        AcademicProfile.objects.create(user=self.user, sat_total=1450)
        reply = hybrid.deterministic_shortlist({"type": "my_list", "language": "en", "operation": "profile_fit"}, self.user)
        self.assertIn("not an admission prediction", reply.text)
        self.assertIn("13 distinct schools", reply.context)

    def test_profile_fit_excludes_test_blind_and_demo_schools(self):
        AcademicProfile.objects.create(user=self.user, sat_total=1450)
        Institution.objects.filter(pk=self.schools[0].pk).update(unitid=110662, sat_average=1000)
        Institution.objects.filter(pk=self.schools[1].pk).update(data_release=Institution.SAMPLE, sat_average=1000)
        reply = hybrid.deterministic_shortlist({"type": "my_list", "language": "en", "operation": "profile_fit"}, self.user)
        self.assertIn("Excluded 2 test-blind or demo schools", reply.text)
        self.assertIn("Excluded 2 test-blind or demo schools", reply.context)

    def test_all_excluded_schools_never_request_test_scores(self):
        ShortlistItem.objects.filter(shortlist__user=self.user).exclude(institution=self.schools[0]).delete()
        Institution.objects.filter(pk=self.schools[0].pk).update(unitid=110662)
        for with_profile in (False, True):
            if with_profile:
                AcademicProfile.objects.create(user=self.user, test_optional=True)
            for language in ("en", "zh"):
                with self.subTest(with_profile=with_profile, language=language):
                    reply = hybrid.deterministic_shortlist(
                        {"type": "my_list", "language": language, "operation": "profile_fit"}, self.user)
                    self.assertIn("test-blind or demo records", reply.context)
                    self.assertNotIn("Add a SAT", reply.text)
                    self.assertNotIn("请先填写", reply.text)
                    self.assertIn("[D0]", reply.text)

    def test_preferences_are_saved_explicitly_and_owned(self):
        self.client.force_login(self.user)
        with fake_ai([]):
            response = self.client.post("/chat/", {"save_preferences": "1", "budget": "50000", "states": "CT, NY",
                                                   "size_min": "100", "size_max": "10000", "priority": "cost"})
        self.assertEqual(response.status_code, 302)
        pref = ChatPreference.objects.get(user=self.user)
        self.assertEqual(pref.states, ["CT", "NY"])
        self.assertEqual(pref.budget, 50000)
        self.client.force_login(self.other)
        self.assertNotContains(self.client.get("/chat/"), "50000")
        self.assertFalse(ChatPreference.objects.filter(user=self.other).exists())

    def test_follow_up_refreshes_database_and_inherits_scope(self):
        self.client.force_login(self.user)
        first = {"type": "my_list", "language": "en", "scope": "shortlist", "operation": "min", "metric": "cost_attendance"}
        second = {"type": "school_facts", "language": "en", "follow_up": True, "operation": "max"}
        with fake_ai([first, second]):
            self.client.post("/chat/", {"text": "Which on my shortlist is cheapest?"})
            Institution.objects.filter(pk=self.schools[12].pk).update(cost_attendance=99000)
            self.client.post("/chat/", {"text": "And the most expensive?"})
        session = ChatSession.objects.get(user=self.user)
        self.assertEqual(session.state["scope"], "shortlist")
        self.assertEqual(session.state["metric"], "cost_attendance")
        self.assertIn("$99,000", session.messages.last().text)

    def test_catalog_source_is_scoped_and_has_provenance(self):
        Program.objects.create(institution=self.schools[0], name="Computer Science", degree="Bachelor",
                               summary="Machine learning and algorithms", credential_level=3,
                               catalog_url="https://collegea.edu/catalog/cs")
        sources = hybrid.program_sources({"knowledge_topic": "program", "topic": "machine learning"}, self.schools[:1])
        self.assertEqual(len(sources), 1)
        self.assertEqual(sources[0].url, "https://collegea.edu/catalog/cs")
        self.assertIn("Machine learning", sources[0].text)
        self.assertEqual(hybrid.program_sources({"knowledge_topic": "program", "topic": "machine learning"}, self.schools[1:2]), [])

    def test_web_sources_require_provider_citation_and_official_domain(self):
        official = "https://collegea.edu/admissions"
        bad = "https://bad.example/admissions"
        response = {"items": [{"school": "Test College A", "source_url": official, "excerpt": "Official application information."},
                              {"school": "Test College B", "source_url": bad, "excerpt": "Wrong domain."}]}
        with fake_ai([cited(response, [official, bad])]) as calls:
            sources = hybrid.official_web_sources({"knowledge_topic": "admission", "web_lookup": True},
                                                  self.schools[:2], self.user)
        self.assertEqual([s.url for s in sources], [official])
        payload = str(calls.call_args_list)
        self.assertNotIn("hybrid@example.com", payload)
        with fake_ai([cited(response, [])]):
            self.assertEqual(hybrid.official_web_sources({"knowledge_topic": "admission", "web_lookup": True},
                                                         self.schools[:2], self.user), [])

    def test_numeric_verification_rejects_wrong_field_and_wrong_school(self):
        sources = [rag.school_card(self.schools[0], "S1"), rag.school_card(self.schools[1], "S2")]
        self.assertTrue(hybrid.verify_numeric_claims("Admission rate 20% [S1].", sources))
        self.assertFalse(hybrid.verify_numeric_claims("Admission rate 80% [S1].", sources))
        self.assertFalse(hybrid.verify_numeric_claims("Test College A cost $31,000 [S2].", sources))
        self.assertFalse(hybrid.verify_numeric_claims("The cost is $30,000.", sources))

    def test_numeric_verification_accepts_how_people_write_numbers_but_not_other_values(self):
        ucla = rag.Source("S1", "University of California-Los Angeles", "/colleges/110662/",
                          "[S1] University of California-Los Angeles\nAdmission rate: 9%\n"
                          "Cost of attendance per year: $38,517")
        ucsd = rag.Source("S2", "University of California-San Diego", "/colleges/110680/",
                          "[S2] University of California-San Diego\nAdmission rate: 24%\n"
                          "Cost of attendance per year: $36,125")
        sources = [ucla, ucsd]
        accepted = (
            "UC San Diego 一年总花费 36,125 美元 [S2]，UCLA 38,517 美元 [S1]。",   # currency as a word
            "UCLA costs about $38.5k a year [S1].",                              # rounded
            "UCLA's cost of attendance for 1 year is $38,517 [S1].",              # a small count
            "UCLA admits 9.0% [S1].",
            "UC San Diego costs $36,125 [S2], UCLA $38,517 [S1], about $2,400 less.",  # gap of two cited costs
        )
        for text in accepted:
            self.assertTrue(hybrid.verify_numeric_claims(text, sources), text)
        self.assertTrue(hybrid.verify_numeric_claims("UCLA costs $38,517 [S1], above your $35,000 limit.", sources,
                                                     question="Which is under $35,000 a year?"))
        rejected = (
            "UCLA admits 12% [S1].",                     # a valid citation with the wrong value
            "UCLA costs $39,500 a year [S1].",           # more than rounding away
            "UCLA costs $38,650 a year [S1].",           # exact-looking, so it must be exact (a neighbour's figure)
            "UCLA costs $38,517 [S1], about $5,000 more than average.",  # an uncited figure from nowhere
            "UCLA admits 9% [S1], 15 points below UCSD.",  # percentage gaps are not derived for free
            "UCLA costs $38,517 [S1], under your $35,000 limit.",  # the limit was never stated
        )
        for text in rejected:
            self.assertFalse(hybrid.verify_numeric_claims(text, sources), text)


    def test_document_quote_must_exist_in_cited_source(self):
        source = rag.Source("K1", "Program", "https://collegea.edu/cs", "[K1] Courses: machine learning.")
        raw = {"answer": "Machine learning [K1].",
               "evidence": [{"source_id": "K1", "claim": "Machine learning", "quote": "Courses: machine learning."}]}
        self.assertTrue(hybrid.verify_document_evidence(raw, [source]))
        raw["evidence"][0]["quote"] = "Invented curriculum"
        self.assertFalse(hybrid.verify_document_evidence(raw, [source]))

    def test_semantic_rank_fusion_and_stale_index(self):
        from unittest.mock import patch

        from ai import embeddings
        from ai.knowledge_models import ProgramEmbedding

        first = Program.objects.create(institution=self.schools[0], name="Computer Science", degree="Bachelor",
                                       summary="Algorithms", credential_level=3)
        second = Program.objects.create(institution=self.schools[1], name="Data Science", degree="Bachelor",
                                        summary="Machine learning", credential_level=3)
        vector = [1.0] + [0.0] * (embeddings.DIMENSIONS - 1)
        ProgramEmbedding.objects.create(program=second, model=embeddings.MODEL,
                                        content_hash=embeddings.content_hash(second), vector=vector)
        self.assertEqual(embeddings.fuse([first, second], [second]), [second, first])
        with patch.dict("os.environ", {"ASK_AI_SEMANTIC_RETRIEVAL": "1"}), \
                patch("ai.embeddings.embed_texts", return_value=[vector]):
            self.assertEqual(embeddings.dense_programs("learning", self.schools[:2], self.user), [second])
            second.summary = "Changed content"
            second.save(update_fields=["summary"])
            self.assertEqual(embeddings.dense_programs("learning", self.schools[:2], self.user), [])
            self.assertEqual(embeddings.dense_programs("learning", self.schools[:1], self.user), [])
