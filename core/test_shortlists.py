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
        self.assertEqual(self.names(self.client.get(reverse("shortlist"), {"sort": "name"})), ["Alpha", "Beta", "Gamma"])
        self.assertEqual(self.order(), ["Alpha", "Beta", "Gamma"])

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
