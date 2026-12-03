from django.urls import path

from . import chat_views, views

urlpatterns = [
    path("colleges/ask/", views.ask, name="ai_search"),
    path("chat/", chat_views.chat, name="ai_chat"),
    path("chat/notes/", chat_views.notes, name="ai_notes"),
]
