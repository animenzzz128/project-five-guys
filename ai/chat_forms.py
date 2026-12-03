"""Explicit, user-owned Ask AI preferences (#77)."""
from django import forms

from core.compass import STATE_NAMES

from .chat_models import ChatPreference


class ChatPreferenceForm(forms.ModelForm):
    states = forms.CharField(required=False, max_length=200, help_text="Comma-separated U.S. state codes, e.g. CT, NY, MA.")
    budget = forms.IntegerField(required=False, min_value=0, max_value=199999, label="Annual total cost budget (USD)")
    size_min = forms.IntegerField(required=False, min_value=0, max_value=1000000, label="Minimum undergraduate enrollment")
    size_max = forms.IntegerField(required=False, min_value=0, max_value=1000000, label="Maximum undergraduate enrollment")

    class Meta:
        model = ChatPreference
        fields = ("budget", "states", "major", "ownership", "size_min", "size_max", "priority")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk and not self.is_bound:
            self.initial["states"] = ", ".join(self.instance.states or [])

    def clean_states(self):
        states = list(dict.fromkeys(s.strip().upper() for s in self.cleaned_data["states"].split(",") if s.strip()))
        if any(state not in STATE_NAMES for state in states):
            raise forms.ValidationError("Use valid two-letter U.S. state codes.")
        return states

    def clean(self):
        data = super().clean()
        low, high = data.get("size_min"), data.get("size_max")
        if low is not None and high is not None and low > high:
            self.add_error("size_max", "Maximum must be at least the minimum.")
        return data
