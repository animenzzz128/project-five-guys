from django.contrib import admin

from .models import SearchInterpretation, WebSearchCache


@admin.register(SearchInterpretation)
class SearchInterpretationAdmin(admin.ModelAdmin):
    list_display = ("text", "user", "web_status", "created_at")
    search_fields = ("text", "user__username", "user__email")
    readonly_fields = ("user", "text", "raw_json", "params", "notes", "web_status", "web_results", "created_at")


@admin.register(WebSearchCache)
class WebSearchCacheAdmin(admin.ModelAdmin):
    list_display = ("phrase_key", "filters_key", "created_at")
    search_fields = ("phrase_key",)
    readonly_fields = ("phrase_key", "filters_key", "raw", "citations", "created_at")
