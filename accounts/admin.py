from django.contrib import admin

from .models import AcademicProfile, Activity, Honor, Profile


@admin.register(Profile)
class ProfileAdmin(admin.ModelAdmin):
    list_display = ("user", "applicant_type", "created_at")
    list_filter = ("applicant_type",)
    search_fields = ("user__email", "user__username")
    raw_id_fields = ("user",)


class ActivityInline(admin.TabularInline):
    model = Activity
    extra = 0


class HonorInline(admin.TabularInline):
    model = Honor
    extra = 0


@admin.register(AcademicProfile)
class AcademicProfileAdmin(admin.ModelAdmin):
    list_display = ("user", "graduation_year", "state", "high_school_name", "updated_at")
    list_filter = ("graduation_year", "state")
    search_fields = ("user__email", "user__username", "high_school_name")
    raw_id_fields = ("user",)
    inlines = [ActivityInline, HonorInline]
