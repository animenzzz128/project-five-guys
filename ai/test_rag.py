"""AI chat answered from our own data (RAG).  Every test uses ai.testing.fake_ai: no network, no real model."""

import json
import tempfile
from decimal import Decimal
from io import StringIO
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from accounts.models import AcademicProfile
from ai import rag
from ai.client import AILimitReached, AIUnavailable
from ai.chat_models import ChatMessage, ChatSession
from ai.testing import fake_ai
from core.models import Institution, Shortlist, ShortlistItem

URL = "/chat/"


def route(kind, language="en", **extra):
    return {"type": kind, "language": language, **extra}


def sent(calls, index):
    """The user message of the index-th model request."""
    return calls.call_args_list[index].args[0]["messages"][-1]["content"]


class Schools(TestCase):
    @classmethod
    def setUpTestData(cls):
        rows = (
            (110662, "University of California-Los Angeles", "Los Angeles", "CA", 1, 33475, Decimal("0.0900"), 1420,
             15203, 49403, 38517, Decimal("0.9300"), 82511),
            (110680, "University of California-San Diego", "La Jolla", "CA", 1, 33096, Decimal("0.2400"), None,
             15348, 48594, 36125, Decimal("0.8800"), 85000),
            (500001, "University of Michigan-Ann Arbor", "Ann Arbor", "MI", 1, 33000, Decimal("0.1800"), 1450, 17000,
             58000, 35000, Decimal("0.9300"), 80000),
            (500002, "University of Michigan-Flint", "Flint", "MI", 1, 5000, Decimal("0.7000"), None, 13000, 26000,
             25000, Decimal("0.4300"), None),
            (500003, "Bowdoin College", "Brunswick", "ME", 2, 1900, Decimal("0.0700"), 1490, 65000, 65000, 85000,
             None, 70000),
        )
        for (unit, name, city, state, owner, size, admit, sat, t_in, t_out, cost, grad, earn) in rows:
            Institution.objects.create(unitid=unit, name=name, city=city, state=state, ownership=owner,
                                       enrollment_undergrad=size, admission_rate=admit, sat_average=sat,
                                       tuition_in_state=t_in, tuition_out_of_state=t_out, cost_attendance=cost,
                                       completion_rate_150=grad, median_earnings_10yr=earn, data_release="2026-11-02")
        cls.user = get_user_model().objects.create_user(username="sam", email="sam@example.com", password="x")
        cls.other = get_user_model().objects.create_user(username="kim", email="kim@example.com", password="x")


def add_named(*names):
    """Colleges that only matter for their names (and size, which must never decide between them)."""
    for unit, (name, size) in enumerate(names, 600001):
        Institution.objects.create(unitid=unit, name=name, state="FL", enrollment_undergrad=size,
                                   data_release="2026-11-02")


class MatchSchoolTests(Schools):
    def test_short_name_exact_name_and_single_partial_match(self):
        self.assertEqual(rag.match_school("UCLA").school.unitid, 110662)
        self.assertEqual(rag.match_school("university of california-san diego").school.unitid, 110680)
        self.assertEqual(rag.match_school("Bowdoin").school.unitid, 500003)
        self.assertEqual(rag.match_school("Bowdoin").others, [])

    def test_shared_name_is_never_decided_by_size(self):
        match = rag.match_school("Michigan")
        self.assertIsNone(match.school)
        self.assertEqual([s.unitid for s in match.others], [500001, 500002])

    def test_name_that_is_exactly_one_colleges_name_wins_and_the_others_are_named(self):
        add_named(("Miami Dade College", 90000), ("University of Miami", 12000), ("Miami University-Oxford", 17000),
                  ("Rice University", 4500), ("Luther Rice College & Seminary", 900))
        rice = rag.match_school("Rice")
        self.assertEqual(rice.school.name, "Rice University")
        self.assertEqual({s.name for s in rice.others}, {"Luther Rice College & Seminary"})
        # #109: other colleges' names start with "Miami", so the name is shared and nothing is picked.
        miami = rag.match_school("Miami")
        self.assertIsNone(miami.school)
        self.assertEqual({s.name for s in miami.others},
                         {"University of Miami", "Miami Dade College", "Miami University-Oxford"})

    def test_unknown_or_empty_name_matches_nothing(self):
        for name in ("Hogwarts School", "  ", "the university of"):
            match = rag.match_school(name)
            self.assertIsNone(match.school)
            self.assertEqual(match.others, [])


class CardTests(Schools):
    def test_school_card_lists_reported_figures_and_names_the_missing_ones(self):
        card = rag.school_card(Institution.objects.get(unitid=110680), "S2")
        self.assertEqual(card.id, "S2")
        self.assertEqual(card.url, "/colleges/110680/")
        self.assertIn("[S2] University of California-San Diego (La Jolla, CA) · Public", card.text)
        self.assertIn("Cost of attendance per year: $36,125", card.text)
        self.assertIn("Admission rate: 24%", card.text)
        self.assertIn("Not reported: Average SAT of admitted students", card.text)
        self.assertNotIn("None", card.text)
        self.assertNotIn("$0", card.text)

    def test_profile_card_sends_scores_and_majors_but_nothing_identifying(self):
        AcademicProfile.objects.create(user=self.user, preferred_name="Sammy", high_school_name="Lincoln High",
                                       state="CA", citizenship="us_citizen", first_generation="yes",
                                       gpa_unweighted=Decimal("3.85"), sat_total=1460,
                                       intended_majors=["Computer Science"])
        card = rag.profile_card(self.user)
        self.assertIn("Unweighted GPA 3.85 on a 4.0 scale", card.text)
        self.assertIn("SAT 1460", card.text)
        self.assertIn("Computer Science", card.text)
        for private in ("Sammy", "Lincoln", "CA", "citizen", "first"):
            self.assertNotIn(private, card.text)

    def test_no_profile_or_empty_profile_gives_no_card(self):
        self.assertIsNone(rag.profile_card(self.user))
        AcademicProfile.objects.create(user=self.user, preferred_name="Sam")
        self.assertIsNone(rag.profile_card(self.user))

    def test_notes_search_finds_the_matching_section(self):
        hits = rag.search_notes("retention rate")
        self.assertEqual(hits[0][1], "Retention rate")
        self.assertEqual(rag.search_notes("??"), [])


class AskTests(Schools):
    def test_compare_cites_only_sources_it_was_given(self):
        answer = {"answer": "UCSD costs $36,125 a year [S2], less than UCLA's $38,517 [S1]. Source [S9] is made up.",
                  "used_sources": ["S1", "S2", "S9"], "missing": []}
        with fake_ai([route("compare", schools=["UCLA", "UC San Diego"]), answer]) as calls:
            reply = rag.ask("Which is cheaper, UCLA or UCSD?", [], self.user)
        self.assertEqual([s["id"] for s in reply.sources], ["S1", "S2"])
        self.assertEqual(reply.sources[0]["url"], "/colleges/110662/")
        self.assertNotIn("[S9]", reply.text)
        self.assertIn("[S2]", reply.text)
        context = sent(calls, 1)
        self.assertIn("[S1] University of California-Los Angeles", context)
        self.assertIn("[S2] University of California-San Diego", context)
        self.assertIn("<question>\nWhich is cheaper, UCLA or UCSD?\n</question>", context)

    def test_citations_found_only_in_the_text_still_count(self):
        answer = {"answer": "Bowdoin admits 7% [S1].", "used_sources": []}
        with fake_ai([route("school_facts", schools=["Bowdoin College"]), answer]):
            reply = rag.ask("Bowdoin admission rate?", [], self.user)
        self.assertEqual([s["id"] for s in reply.sources], ["S1"])

    def test_out_of_scope_makes_one_call_and_answers_in_the_students_language(self):
        with fake_ai([route("out_of_scope", language="zh")]) as calls:
            reply = rag.ask("帮我写一篇文书", [], self.user)
        self.assertEqual(calls.call_count, 1)
        self.assertEqual(reply.notice, "out_of_scope")
        self.assertIn("不能写文书", reply.text)

    def test_unknown_college_is_said_plainly_without_a_second_call(self):
        with fake_ai([route("school_facts", schools=["Hogwarts"])]) as calls:
            reply = rag.ask("Hogwarts tuition?", [], self.user)
        self.assertEqual(calls.call_count, 1)
        self.assertEqual(reply.notice, "no_data")
        self.assertIn("Hogwarts", reply.text)

    def test_ambiguous_name_asks_which_college_without_a_second_call(self):
        with fake_ai([route("school_facts", schools=["Michigan"])]) as calls:
            reply = rag.ask("Michigan tuition?", [], self.user)
        self.assertEqual(calls.call_count, 1)
        self.assertIn("Which one do you mean?", reply.text)
        self.assertEqual([s["url"] for s in reply.sources], ["/colleges/500001/", "/colleges/500002/"])

    def test_a_pick_between_similar_names_is_said_in_the_answer(self):
        add_named(("Rice University", 4500), ("Luther Rice College & Seminary", 900))
        with fake_ai([route("school_facts", language="zh", schools=["Rice"]),
                      {"answer": "莱斯大学的数据如下 [S1]。", "used_sources": ["S1"]}]):
            reply = rag.ask("Rice 的学费？", [], self.user)
        self.assertIn("我把「Rice」理解为 Rice University", reply.text)
        self.assertIn("Luther Rice College & Seminary", reply.text)

    def test_a_shared_name_is_asked_about_not_picked(self):
        # #109: "Miami" could be University of Miami or Miami Dade College, so the student chooses.
        add_named(("Miami Dade College", 90000), ("University of Miami", 12000))
        with fake_ai([route("school_facts", language="zh", schools=["Miami"])]):
            reply = rag.ask("Miami 的学费？", [], self.user)
        self.assertIn("你指的是哪一所", reply.text)
        self.assertIn("University of Miami", reply.text)
        self.assertIn("Miami Dade College", reply.text)

    def test_find_schools_with_no_match_points_to_the_colleges_page(self):
        search = {"intent": "search", "must": {"states": ["CA"], "size_max": 100}}
        with fake_ai([route("find_schools", search_sentence="tiny colleges in California"), search,
                      {"answer": "None match all of it [D0].", "used_sources": ["D0"]}]):
            reply = rag.ask("Tiny colleges in California?", [], self.user)
        self.assertEqual(reply.sources[0]["label"], "This search on the Colleges page")
        self.assertTrue(reply.sources[0]["url"].startswith("/colleges/?"))

    def test_find_schools_reuses_the_search_and_its_ranking(self):
        search = {"intent": "search", "must": {"states": ["CA"]}, "prefer": [{"factor": "low_cost", "weight": 2}]}
        answer = {"answer": "Two fit: UCSD [S1] and UCLA [S2]. See all [D0].", "used_sources": ["S1", "S2", "D0"]}
        with fake_ai([route("find_schools", search_sentence="affordable colleges in California"), search,
                      answer]) as calls:
            reply = rag.ask("Cheap schools in California?", [], self.user)
        self.assertEqual(calls.call_count, 3)
        self.assertEqual(sent(calls, 1), "affordable colleges in California")
        self.assertEqual([s["label"] for s in reply.sources],
                         ["University of California-San Diego", "University of California-Los Angeles",
                          "All 2 matching colleges"])
        self.assertTrue(reply.sources[2]["url"].startswith("/colleges/?"))
        self.assertIn("Why it matched the search", sent(calls, 2))

    def test_my_list_uses_only_this_students_shortlist(self):
        mine = Shortlist.objects.create(user=self.user, name="My shortlist")
        ShortlistItem.objects.create(shortlist=mine, institution=Institution.objects.get(unitid=500003))
        theirs = Shortlist.objects.create(user=self.other, name="My shortlist")
        ShortlistItem.objects.create(shortlist=theirs, institution=Institution.objects.get(unitid=110662))
        answer = {"answer": "Bowdoin [S1].", "used_sources": ["S1"]}
        with fake_ai([route("my_list"), answer]) as calls:
            rag.ask("Which school on my list earns most?", [], self.user)
        self.assertIn("Bowdoin", sent(calls, 1))
        self.assertNotIn("Los Angeles", sent(calls, 1))

    def test_empty_shortlist_and_empty_profile_get_a_next_step(self):
        with fake_ai([route("my_list")]):
            self.assertIn("shortlist is empty", rag.ask("my list?", [], self.user).text)
        with fake_ai([route("my_profile", schools=["UCLA"])]):
            self.assertIn("Profile page", rag.ask("Is my SAT enough for UCLA?", [], self.user).text)

    def test_my_profile_sends_the_profile_card_first(self):
        AcademicProfile.objects.create(user=self.user, sat_total=1460)
        answer = {"answer": "Your SAT 1460 [P] is above UCLA's average 1420 [S1].", "used_sources": ["P", "S1"]}
        with fake_ai([route("my_profile", schools=["UCLA"]), answer]) as calls:
            reply = rag.ask("Is my SAT ok for UCLA?", [], self.user)
        self.assertLess(sent(calls, 1).index("[P]"), sent(calls, 1).index("[S1]"))
        self.assertEqual([s["id"] for s in reply.sources], ["P", "S1"])

    def test_concept_question_cites_a_note(self):
        answer = {"answer": "It is the share who come back [D1].", "used_sources": ["D1"]}
        with fake_ai([route("concept", topic="retention rate"), answer]):
            reply = rag.ask("What is retention rate?", [], self.user)
        self.assertEqual(reply.sources[0]["label"], "Retention rate")
        self.assertEqual(reply.sources[0]["url"], "/chat/notes/#retention-rate")

    def test_ai_failures_never_raise(self):
        with fake_ai([AIUnavailable("down")]):
            self.assertEqual(rag.ask("UCLA?", [], self.user).notice, "unavailable")
        with fake_ai([AILimitReached("limit")]):
            self.assertEqual(rag.ask("UCLA?", [], self.user).notice, "limit")

    def test_answer_failure_still_shows_the_records_found(self):
        with fake_ai([route("school_facts", schools=["UCLA"]), AIUnavailable("down")]):
            reply = rag.ask("UCLA cost?", [], self.user)
        self.assertEqual(reply.notice, "unavailable")
        self.assertEqual(reply.sources[0]["url"], "/colleges/110662/")

    def test_history_is_sent_so_follow_ups_make_sense(self):
        session = ChatSession.objects.create(user=self.user)
        history = [ChatMessage(session=session, role="user", text="Tell me about Bowdoin"),
                   ChatMessage(session=session, role="assistant", text="Bowdoin admits 7% [S1].")]
        with fake_ai([route("school_facts", schools=["Bowdoin College"]),
                      {"answer": "Not reported [S1].", "used_sources": ["S1"]}]) as calls:
            rag.ask("And its graduation rate?", history, self.user)
        self.assertIn("Student: Tell me about Bowdoin", sent(calls, 0))


class ChatViewTests(Schools):
    def test_login_required(self):
        response = self.client.get(URL)
        self.assertEqual(response.status_code, 302)
        self.assertIn("/login/", response["Location"])

    def test_question_and_answer_are_saved_and_shown_with_links(self):
        self.client.force_login(self.user)
        answer = {"answer": "UCLA admits 9% <b>[S1]</b>.", "used_sources": ["S1"]}
        with fake_ai([route("school_facts", schools=["UCLA"]), answer]):
            response = self.client.post(URL, {"text": "UCLA admission rate?"})
        self.assertRedirects(response, "/chat/#latest", fetch_redirect_response=False)
        self.assertEqual(list(ChatMessage.objects.values_list("role", flat=True)), ["user", "assistant"])
        page = self.client.get(URL)
        self.assertContains(page, "UCLA admission rate?")
        self.assertContains(page, '<a class="cite" href="/colleges/110662/"')
        self.assertContains(page, "&lt;b&gt;")  # the model's markup is shown as text, never rendered
        self.assertNotContains(page, "<b>[")

    def test_each_student_sees_only_their_own_chat(self):
        session = ChatSession.objects.create(user=self.other)
        ChatMessage.objects.create(session=session, role="user", text="kim's secret question")
        self.client.force_login(self.user)
        self.assertNotContains(self.client.get(URL), "secret question")

    def test_empty_and_too_long_questions_never_reach_the_model(self):
        self.client.force_login(self.user)
        with fake_ai([]):
            self.client.post(URL, {"text": "   "})
            self.client.post(URL, {"text": "x" * (rag.MAX_QUESTION + 1)})
        self.assertFalse(ChatMessage.objects.exists())

    def test_new_chat_starts_an_empty_conversation(self):
        self.client.force_login(self.user)
        session = ChatSession.objects.create(user=self.user)
        ChatMessage.objects.create(session=session, role="user", text="old question")
        self.client.post(URL, {"new": "1"})
        self.assertNotContains(self.client.get(URL), "old question")
        self.assertEqual(ChatSession.objects.filter(user=self.user).count(), 2)

    def test_prefilled_question_from_a_college_page(self):
        self.client.force_login(self.user)
        self.assertContains(self.client.get(URL, {"q": "Tell me about Bowdoin College"}),
                            "Tell me about Bowdoin College</textarea>")

    def test_notes_page_has_an_anchor_for_every_cited_note(self):
        page = self.client.get("/chat/notes/")
        self.assertContains(page, 'id="retention-rate"')
        self.assertContains(page, 'id="cost-of-attendance"')


class ChatEvalCommandTests(Schools):
    def run_eval(self, cases, replies, min_score="0.8"):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "cases.jsonl"
            path.write_text("".join(json.dumps(case) + chr(10) for case in cases), encoding="utf-8")
            out = StringIO()
            with fake_ai(replies):
                call_command("chat_eval", "--user", "sam", "--cases", str(path), "--min-score", min_score, stdout=out)
            return out.getvalue()

    def test_passing_case_and_score(self):
        case = {"input": "UCLA admission rate?", "expect": {"type": "school_facts", "schools": [110662]}}
        out = self.run_eval([case], [route("school_facts", schools=["UCLA"]),
                                     {"answer": "UCLA admits 9% [S1].", "used_sources": ["S1"]}])
        self.assertIn("PASS  1. UCLA admission rate?", out)
        self.assertIn("Score: 3/3 checks = 100%", out)

    def test_a_number_not_in_the_sources_fails_the_run(self):
        case = {"input": "UCLA admission rate?", "expect": {"type": "school_facts"}}
        with self.assertRaises(CommandError):
            self.run_eval([case], [route("school_facts", schools=["UCLA"]),
                                   {"answer": "UCLA admits 12% [S1].", "used_sources": ["S1"]},
                                   {"answer": "UCLA admits 12% [S1].", "used_sources": ["S1"]}], min_score="1")
