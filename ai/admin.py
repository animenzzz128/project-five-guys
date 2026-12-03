from django.contrib import admin

from .models import AIUsage, SearchInterpretation, WebSearchCache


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


@admin.register(AIUsage)
class AIUsageAdmin(admin.ModelAdmin):
    """Who used how much AI, and when (#49). Read-only: rows are written by ai.usage."""

    list_display = ("user", "task", "created_at")
    list_filter = ("task", "created_at")
    search_fields = ("user__username", "user__email")
    date_hierarchy = "created_at"
    readonly_fields = ("user", "task", "created_at")

    def has_add_permission(self, request):
        return False
