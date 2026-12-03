from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse

from .management.commands.seed import Command, DEMO_SHORTLIST_NAME
from .models import Institution, Shortlist, ShortlistItem


class ShortlistFlowTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.student = get_user_model().objects.create_user("student", password="sample-pass")
        cls.other = get_user_model().objects.create_user("other")
        Institution.objects.bulk_create([Institution(unitid=100+n, name=f"Campus {n}") for n in range(20)])

    def test_login_return_and_post_only(self):
        self.assertRedirects(self.client.get("/shortlist/"), "/login/?next=/shortlist/", fetch_redirect_response=False)
        res = self.client.post("/shortlist/add/100/", {"next": "/colleges/100/"})
        self.assertRedirects(res, "/login/?next=/colleges/100/", fetch_redirect_response=False)
        self.assertEqual(self.client.get("/shortlist/add/100/").status_code, 405)
        self.assertEqual(self.client.get("/shortlist/remove/1/").status_code, 405)

    def test_logged_out_bookmark_links_to_login_instead_of_posting(self):
        response = self.client.get("/colleges/100/")
        self.assertContains(response, 'href="/login/?next=/colleges/100/"')
        self.assertContains(response, "Log in to save")
        self.assertNotContains(response, 'action="/shortlist/add/100/"')

    def test_bookmark_flips_in_place_for_the_page_script(self):
        self.client.force_login(self.student)
        fetch = {"X-Requested-With": "fetch"}
        saved = self.client.post("/shortlist/add/101/", headers=fetch).json()
        item = ShortlistItem.objects.get(institution__unitid=101, shortlist__user=self.student)
        self.assertEqual(saved, {"saved": True, "action": reverse("shortlist_remove", args=[item.pk])})
        self.assertEqual(self.client.post("/shortlist/add/101/", headers=fetch).json(), saved)  # no duplicate
        removed = self.client.post(saved["action"], {"confirm": "yes"}, headers=fetch).json()
        self.assertEqual(removed, {"saved": False, "action": "/shortlist/add/101/"})
        self.assertFalse(ShortlistItem.objects.filter(pk=item.pk).exists())

    def test_save_twenty_duplicate_and_confirmed_removal(self):
        self.client.force_login(self.student)
        for n in range(20):
            self.client.post(f"/shortlist/add/{100+n}/")
        self.client.post("/shortlist/add/100/")
        self.assertContains(self.client.get("/shortlist/"), "20 saved")
        school = Institution.objects.get(unitid=100)
        item = ShortlistItem.objects.get(institution=school)
        other_list = Shortlist.objects.create(user=self.other)
        other_item = ShortlistItem.objects.create(institution=school, shortlist=other_list)
        url = reverse("shortlist_remove", args=[item.pk])
        self.assertContains(self.client.get("/colleges/100/"), url)
        self.assertContains(self.client.get("/colleges/"), url)
        self.assertContains(self.client.post(url), "Confirm removal")
        self.assertTrue(ShortlistItem.objects.filter(pk=item.pk).exists())
        self.assertRedirects(self.client.post(url, {"confirm": "yes"}), "/shortlist/")
        self.assertContains(self.client.get("/shortlist/"), "19 saved")
        self.assertContains(self.client.get("/colleges/100/"), "Add to shortlist")
        self.assertTrue(ShortlistItem.objects.filter(pk=other_item.pk).exists())

    def test_private_named_lists_and_csrf(self):
        private = Shortlist.objects.create(user=self.other, name="Private research")
        item = ShortlistItem.objects.create(shortlist=private, institution=Institution.objects.get(unitid=100))
        self.client.force_login(self.student)
        self.assertNotContains(self.client.get("/shortlist/"), "Private research")
        self.assertEqual(self.client.post(reverse("shortlist_remove", args=[item.pk]),
                                          {"confirm": "yes"}).status_code, 404)
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.student)
        self.assertEqual(csrf_client.post("/shortlist/add/100/").status_code, 403)
        self.assertEqual(csrf_client.post(reverse("shortlist_remove", args=[item.pk])).status_code, 403)

    def test_reseeding_respects_existing_lists_and_removed_items(self):
        command = Command()
        command._seed_institutions()
        command._seed_demo_shortlist(self.student)
        initial = Shortlist.objects.get(user=self.student, name=DEMO_SHORTLIST_NAME)
        item = initial.items.first()
        unit = item.institution.unitid
        self.client.force_login(self.student)
        self.client.post(f"/shortlist/add/{unit}/")
        self.assertEqual(self.student.shortlists.count(), 1)
        self.client.post(reverse("shortlist_remove", args=[item.pk]), {"confirm": "yes"})
        command._seed_demo_shortlist(self.student)
        self.assertFalse(initial.items.filter(institution__unitid=unit).exists())


class RankingTests(TestCase):
    """The shortlist is a ranking the user makes: drag (reorder), arrows (move), or sort for a look (#57)."""

    def setUp(self):
        from django.contrib.auth import get_user_model

        User = get_user_model()
        self.user = User.objects.create_user("a@example.com", "a@example.com", "pw-not-used-elsewhere")
        self.other = User.objects.create_user("b@example.com", "b@example.com", "pw-not-used-elsewhere")
        self.list = Shortlist.objects.create(user=self.user, name="My shortlist")
        specs = [("Alpha", "0.90", 30000), ("Beta", "0.10", 10000), ("Gamma", "0.50", 20000)]
        self.items = []
        for unitid, (name, rate, tuition) in enumerate(specs, start=1):
            school = Institution.objects.create(unitid=unitid, name=name, state="CT", data_release="2026",
                                                admission_rate=rate, tuition_in_state=tuition, tuition_out_of_state=tuition)
            self.items.append(ShortlistItem.objects.create(shortlist=self.list, institution=school))
        self.client.force_login(self.user)

    def names(self, response):
        return [item.institution.name for group in response.context["groups"] for item in group["items"]]

    def order(self):
        return list(ShortlistItem.objects.filter(shortlist=self.list).order_by("position", "added_at", "pk")
                    .values_list("institution__name", flat=True))

    def test_default_order_is_the_users_ranking_with_numbers(self):
        response = self.client.get(reverse("shortlist"))
        self.assertEqual(self.names(response), ["Alpha", "Beta", "Gamma"])
        self.assertContains(response, '<span class="rank-n num">1</span>', html=True)
        self.assertContains(response, "data-ranked")

    def test_reorder_saves_a_new_ranking(self):
        alpha, beta, gamma = self.items
        response = self.client.post(reverse("shortlist_reorder"), {"order": f"{gamma.pk},{alpha.pk},{beta.pk}"},
                                    headers={"X-Requested-With": "fetch"})
        self.assertEqual(response.status_code, 204)
        self.assertEqual(self.order(), ["Gamma", "Alpha", "Beta"])

    def test_reorder_keeps_schools_left_out_and_ignores_junk(self):
        alpha, beta, gamma = self.items
        self.client.post(reverse("shortlist_reorder"), {"order": f"{beta.pk},999999,abc,{beta.pk}"})
        self.assertEqual(self.order(), ["Beta", "Alpha", "Gamma"])

    def test_reorder_skips_odd_digits_and_huge_numbers(self):
        alpha, beta, gamma = self.items
        response = self.client.post(reverse("shortlist_reorder"), {"order": f"\u00b2,99999999999999999999,{gamma.pk}"})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.order(), ["Gamma", "Alpha", "Beta"])

    def test_reorder_cannot_touch_another_users_list(self):
        theirs = Shortlist.objects.create(user=self.other, name="My shortlist")
        school = Institution.objects.create(unitid=50, name="Theirs A", data_release="2026")
        other_school = Institution.objects.create(unitid=51, name="Theirs B", data_release="2026")
        first = ShortlistItem.objects.create(shortlist=theirs, institution=school)
        second = ShortlistItem.objects.create(shortlist=theirs, institution=other_school)
        self.client.post(reverse("shortlist_reorder"), {"order": f"{second.pk},{first.pk}"})
        self.assertEqual(list(ShortlistItem.objects.filter(shortlist=theirs).values_list("position", flat=True)), [0, 0])
        self.assertEqual(self.client.post(reverse("shortlist_move", args=[first.pk]), {"direction": "down"}).status_code, 404)

    def test_arrows_move_one_step_and_stop_at_the_ends(self):
        alpha, beta, gamma = self.items
        response = self.client.post(reverse("shortlist_move", args=[gamma.pk]), {"direction": "up"})
        self.assertRedirects(response, f"/shortlist/#item-{gamma.pk}", fetch_redirect_response=False)
        self.assertEqual(self.order(), ["Alpha", "Gamma", "Beta"])
        self.client.post(reverse("shortlist_move", args=[alpha.pk]), {"direction": "up"})
        self.assertEqual(self.order(), ["Alpha", "Gamma", "Beta"])

    def test_reordering_needs_login_and_post(self):
        self.assertEqual(self.client.get(reverse("shortlist_reorder")).status_code, 405)
        self.client.logout()
        response = self.client.post(reverse("shortlist_reorder"), {"order": "1"})
        self.assertEqual(response.status_code, 302)
        self.assertIn("/login/", response["Location"])

    def test_sorting_for_a_look_leaves_the_ranking_alone(self):
        self.assertEqual(self.names(self.client.get(reverse("shortlist"), {"sort": "chance"})), ["Alpha", "Gamma", "Beta"])
        self.assertEqual(self.names(self.client.get(reverse("shortlist"), {"sort": "cost"})), ["Beta", "Gamma", "Alpha"])
        self.assertEqual(self.order(), ["Alpha", "Beta", "Gamma"])

    def test_sorting_by_outcomes_puts_unreported_schools_last(self):
        alpha, beta, gamma = (item.institution for item in self.items)
        Institution.objects.filter(pk=alpha.pk).update(median_earnings_10yr=50000, completion_rate_150="0.60")
        Institution.objects.filter(pk=gamma.pk).update(median_earnings_10yr=90000, completion_rate_150="0.95")
        response = self.client.get(reverse("shortlist"), {"sort": "earnings"})
        self.assertEqual(self.names(response), ["Gamma", "Alpha", "Beta"])  # Beta reports no earnings
        self.assertContains(response, "$90,000")
        self.assertContains(response, "Not reported")
        self.assertEqual(self.names(self.client.get(reverse("shortlist"), {"sort": "graduation"})), ["Gamma", "Alpha", "Beta"])

    def test_newest_first_and_no_alphabetical_order(self):
        self.assertEqual(self.names(self.client.get(reverse("shortlist"), {"sort": "recent"})), ["Gamma", "Beta", "Alpha"])
        self.assertEqual(self.client.get(reverse("shortlist"), {"sort": "name"}).context["sort"], "")

    def test_sort_choice_is_remembered_and_hides_the_drag_controls(self):
        self.client.get(reverse("shortlist"), {"sort": "cost"})
        response = self.client.get(reverse("shortlist"))
        self.assertEqual(response.context["sort"], "cost")
        self.assertNotContains(response, "data-ranked")
        self.assertNotContains(response, "drag-handle")
        self.assertEqual(self.client.get(reverse("shortlist"), {"sort": "nonsense"}).context["sort"], "")

    def test_each_row_says_chance_and_cost_in_words(self):
        response = self.client.get(reverse("shortlist"))
        self.assertContains(response, "Can I get in?", count=3)
        self.assertContains(response, "Nearly everyone gets in")
        self.assertContains(response, "$10,000 tuition a year")

    def test_removing_from_the_list_still_asks_first(self):
        beta = self.items[1]
        response = self.client.post(reverse("shortlist_remove", args=[beta.pk]), {"next": "/shortlist/"})
        self.assertContains(response, "Remove Beta?")
        self.assertTrue(ShortlistItem.objects.filter(pk=beta.pk).exists())

    def test_remove_controls_carry_the_school_name_for_the_in_page_dialog(self):
        # app.js asks "Remove <name>?" over the current page; the server still asks on its own without it.
        self.assertContains(self.client.get(reverse("shortlist")), 'data-confirm-remove="Beta"')
        self.assertContains(self.client.get(reverse("colleges")), 'data-confirm-remove="Beta"')


class CompareTests(TestCase):
    """Two or three shortlisted schools side by side (#9)."""

    url = "/shortlist/compare/"

    def setUp(self):
        User = get_user_model()
        self.user = User.objects.create_user("a@example.com", "a@example.com", "pw-not-used-elsewhere")
        self.list = Shortlist.objects.create(user=self.user, name="My shortlist")
        specs = [("Alpha", "0.90", 30000, "0.60", 50000, 20000), ("Beta", "0.10", 10000, "0.95", 90000, 3000),
                 ("Gamma", "0.50", 20000, None, None, None), ("Delta", "0.40", 25000, "0.70", 60000, 9000)]
        self.schools = {}
        for unitid, (name, rate, tuition, grad, earn, size) in enumerate(specs, start=1):
            school = Institution.objects.create(
                unitid=unitid, name=name, state="CT", data_release="2026", admission_rate=rate, tuition_in_state=tuition,
                tuition_out_of_state=tuition, cost_attendance=tuition + 15000, completion_rate_150=grad,
                median_earnings_10yr=earn, enrollment_undergrad=size)
            ShortlistItem.objects.create(shortlist=self.list, institution=school)
            self.schools[name] = school
        self.client.force_login(self.user)

    def chosen(self, response):
        return [school.name for school in response.context["chosen"]]

    def test_needs_login(self):
        self.client.logout()
        self.assertRedirects(self.client.get(self.url), f"/login/?next={self.url}", fetch_redirect_response=False)

    def test_defaults_to_the_top_three_of_my_ranking(self):
        self.assertEqual(self.chosen(self.client.get(self.url)), ["Alpha", "Beta", "Gamma"])

    def verdicts(self, response):
        return {q["key"]: q["sentence"] for q in response.context["questions"]}

    def test_compares_the_schools_i_picked_in_that_order_and_stops_at_four(self):
        response = self.client.get(self.url, {"ids": ["4", "2"]})
        self.assertEqual(self.chosen(response), ["Delta", "Beta"])
        extra = Institution.objects.create(unitid=60, name="Epsilon", data_release="2026")
        response = self.client.get(self.url, {"ids": ["4", "3", "2", "1", str(extra.unitid)]})
        self.assertEqual(self.chosen(response), ["Delta", "Gamma", "Beta", "Alpha"])
        self.assertContains(response, "4 schools is the most at once")

    def test_any_college_can_join_not_only_shortlisted_ones(self):
        other = Institution.objects.create(unitid=50, name="Not Saved U", data_release="2026", admission_rate="0.2")
        response = self.client.get(self.url, {"ids": ["1", "50", "junk", "99999"]})
        self.assertEqual(self.chosen(response), ["Alpha", "Not Saved U"])
        self.assertContains(response, "Not on your shortlist", count=1)
        self.assertEqual(other.unitid, 50)

    def test_hand_edited_ids_are_skipped_not_a_crash(self):
        for odd in ("\u00b2", "99999999999999999999", "\u0663"):  # superscript two, too long, Arabic-Indic three
            response = self.client.get(self.url, {"ids": [odd, "2", "3"]})
            self.assertEqual(response.status_code, 200)
            self.assertEqual(self.chosen(response), ["Beta", "Gamma"])
            lookup = self.client.get(reverse("compare_lookup"), {"q": "Alpha", "not": [odd, "2"]})
            self.assertEqual(lookup.status_code, 200)

    def test_one_pick_is_not_a_comparison(self):
        response = self.client.get(self.url, {"ids": ["2"]})
        self.assertEqual(self.chosen(response), ["Beta", "Alpha", "Gamma"])  # the pick, filled up from the shortlist
        self.assertContains(response, "Pick at least two schools to compare")

    def test_each_question_names_who_comes_out_ahead_in_their_colour(self):
        response = self.client.get(self.url, {"ids": ["1", "2", "3"]})
        verdicts = self.verdicts(response)
        self.assertEqual(verdicts["selective"], "Alpha is the easiest to get into.")
        self.assertEqual(verdicts["cost"], "Beta costs the least.")
        self.assertEqual(verdicts["graduation"], "Beta has the highest graduation rate.")
        self.assertEqual(verdicts["earnings"], "Beta has the highest pay after graduating.")
        self.assertEqual(verdicts["size"], "From 3,000 students at Beta to 20,000 at Alpha.")
        self.assertContains(response, '<span class="cmp-who series s2"><span class="cmp-mark" aria-hidden="true"></span>Beta</span>', html=True)

    def test_every_school_gets_a_place_where_one_direction_is_better(self):
        response = self.client.get(self.url, {"ids": ["1", "2", "4"]})
        cost = next(q for q in response.context["questions"] if q["key"] == "cost")
        self.assertEqual([cell["rank_label"] for cell in cost["cells"]], ["3rd", "Best", "2nd"])  # 30k, 10k, 25k
        size = next(q for q in response.context["questions"] if q["key"] == "size")
        self.assertEqual([cell["rank"] for cell in size["cells"]], [None, None, None])
        self.assertContains(response, "Neither bigger nor smaller is better")
        figures = {f["key"]: f for f in response.context["figures"]}
        self.assertEqual([c["rank_label"] for c in figures["median_debt"]["cells"]], ["", "", ""])  # nobody reports it
        self.assertEqual([c["rank_label"] for c in figures["completion_rate_150"]["cells"]], ["3rd", "Best", "2nd"])
        self.assertEqual([c["rank"] for c in figures["sat_average"]["cells"]], [None, None, None])
        self.assertContains(response, "higher is better")
        self.assertContains(response, "no better or worse")

    def test_search_adds_any_college_by_name(self):
        Institution.objects.create(unitid=70, name="Purdue University", city="West Lafayette", state="IN",
                                   data_release="2026", enrollment_undergrad=40000)
        response = self.client.get(self.url, {"ids": ["1", "2"], "find": "purdue"})
        self.assertContains(response, 'href="/shortlist/compare/?ids=1&amp;ids=2&amp;ids=70"')
        data = self.client.get("/shortlist/compare/lookup/", {"q": "purd", "not": ["1"]}).json()
        self.assertEqual(data["results"], [{"unitid": 70, "name": "Purdue University", "place": "West Lafayette, IN"}])
        self.assertEqual(self.client.get("/shortlist/compare/lookup/", {"q": "p"}).json()["results"], [])
        self.assertContains(self.client.get(self.url, {"ids": ["1", "2"], "find": "zzzz"}), "No college matches")

    def test_a_missing_figure_is_a_dash_and_never_zero(self):
        response = self.client.get(self.url, {"ids": ["1", "3"]})
        self.assertContains(response, '<td class="num">—</td>', html=True)
        self.assertContains(response, "Not reported")
        self.assertEqual(self.verdicts(response)["graduation"], "Not enough reported to compare.")  # only Alpha reports it
        self.assertNotContains(response, '<td class="num">0</td>', html=True)

    def test_columns_can_be_lined_up_by_any_figure(self):
        response = self.client.get(self.url, {"ids": ["1", "2", "4"], "by": "tuition_in_state"})  # 30k, 10k, 25k
        self.assertEqual(self.chosen(response), ["Beta", "Delta", "Alpha"])
        self.assertContains(response, "lined up smallest first")
        self.assertEqual(self.chosen(self.client.get(self.url, {"ids": ["1", "2"], "by": "nonsense"})), ["Alpha", "Beta"])

    def test_with_scores_the_first_question_is_about_me(self):
        from accounts.models import AcademicProfile

        AcademicProfile.objects.create(user=self.user, sat_total=1400)
        Institution.objects.filter(unitid=1).update(sat_average=1100)
        Institution.objects.filter(unitid=2).update(sat_average=1500)
        response = self.client.get(self.url, {"ids": ["1", "2"]})
        self.assertEqual(self.verdicts(response)["selective"], "Alpha is your best chance of the two.")
        self.assertContains(response, "Likely for you")

    def test_fewer_than_two_saved_shows_what_to_do(self):
        ShortlistItem.objects.exclude(institution__unitid=1).delete()
        response = self.client.get(self.url)
        self.assertContains(response, "You need two schools to compare")
        self.assertContains(response, 'href="/colleges/"')

    def test_shortlist_offers_to_compare(self):
        response = self.client.get(reverse("shortlist"))
        self.assertContains(response, 'name="ids" value="2" form="compare-form"')
        self.assertContains(response, f'action="{self.url}"')


    def test_chances_only_decide_when_every_school_has_one(self):
        from accounts.models import AcademicProfile

        AcademicProfile.objects.create(user=self.user, sat_total=1300)
        Institution.objects.filter(unitid=2).update(sat_average=1500)  # Beta: a chance can be worked out (reach)
        # Alpha reports no average SAT, so no chance for it: rank both by admit rate instead.
        response = self.client.get(self.url, {"ids": ["1", "2"]})
        self.assertEqual(self.verdicts(response)["selective"], "Alpha is the easiest to get into.")
