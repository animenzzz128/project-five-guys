from django.urls import path

from . import admission_views, colleges, shortlists, views

urlpatterns = [
    path("", views.home, name="home"),
    path("about/", views.about, name="about"),
    path("find/", views.find, name="find"),
    path("programs/", views.programs, name="programs"),
    path("healthz", views.healthz, name="healthz"),
    path("colleges/", colleges.colleges, name="colleges"),
    path("colleges/<int:unitid>/", colleges.college_detail, name="college_detail"),
    path("colleges/<int:unitid>/admissions/", admission_views.admission_outlook, name="admission_outlook"),
    path("admissions/lab/", admission_views.admission_lab, name="admission_lab"),
    path("admissions/", admission_views.admission_experiments, name="admission_experiments"),
    path("colleges/<int:unitid>/admissions/activities/", admission_views.activity_outlook, name="activity_outlook"),
    path("colleges/<int:unitid>/similar/", colleges.similar_colleges, name="similar_colleges"),
    path("shortlist/", shortlists.shortlist, name="shortlist"),
    path("shortlist/compare/", shortlists.compare, name="shortlist_compare"),
    path("shortlist/compare/lookup/", shortlists.compare_lookup, name="compare_lookup"),
    path("shortlist/reorder/", shortlists.reorder, name="shortlist_reorder"),
    path("shortlist/move/<int:pk>/", shortlists.move, name="shortlist_move"),
    path("shortlist/add/<int:unitid>/", shortlists.add, name="shortlist_add"),
    path("shortlist/remove/<int:pk>/", shortlists.remove, name="shortlist_remove"),
]
