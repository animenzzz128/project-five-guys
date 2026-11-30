"""Template tags for a school's shape and colour. See core/compass.py."""

from django import template
from django.utils.html import format_html
from django.utils.safestring import mark_safe

from core import compass

register = template.Library()

# The five tracks (full-length arms) are the same for every school, so build them once.
_TRACKS = "".join(f'<line x1="0" y1="0" x2="{x}" y2="{y}"/>' for x, y in [(0.0, -46.0), (43.7, -14.2), (27.0, 37.2), (-27.0, 37.2), (-43.7, -14.2)])


@register.simple_tag
def school_shape(school, css_class="shape"):
    """Inline SVG of the school's five arms. Decorative: the same figures are in the text beside it."""
    points, _missing = compass.shape_points(school)
    bars = "".join(f'<line class="shape-bar" x1="0" y1="0" x2="{x}" y2="{y}"/>' for x, y in points)
    return format_html(
        '<svg class="{}" viewBox="-50 -50 100 100" aria-hidden="true" focusable="false">'
        '<g class="shape-tracks">{}</g><circle class="shape-typical" r="{}"/>'
        '<g class="shape-bars">{}</g><circle class="shape-hub" r="4.5"/></svg>',
        css_class,
        mark_safe(_TRACKS),  # noqa: S308 - constant built above, no user data
        compass.R_TYPICAL,
        mark_safe(bars),  # noqa: S308 - numbers computed in compass.shape_points
    )


@register.filter
def shape_data(school):
    """The shape's corners as "x,y x,y …", for scripts that redraw it."""
    points, _missing = compass.shape_points(school)
    return " ".join(f"{x},{y}" for x, y in points)


@register.filter
def region_class(school):
    """CSS class that colours a tile by the school's region."""
    return f"region-{compass.region_of(school)}"


@register.filter
def region_name(school):
    return compass.REGION_NAMES.get(compass.region_of(school), "")


# ---------- Figures in plain words ----------
# A grid of labels and numbers makes people stop reading, and "19%" means
# nothing without something to compare it to. See compass.profile().

@register.simple_tag
def school_profile(school):
    """[{key, label, level 0..5, word, compare, figure, levels}] for the five axes."""
    return compass.profile(school)


def _who(context):
    request = context.get("request")
    return compass.viewer(request) if request is not None else compass.NOBODY


@register.simple_tag(takes_context=True)
def school_answers(context, school):
    """The five questions, answered for whoever is looking. Each row adds "question"."""
    return compass.answers(school, _who(context))


@register.simple_tag(takes_context=True)
def school_headline(context, school, count=3):
    """The first few answers that have something to say, for a card."""
    return [row for row in compass.answers(school, _who(context)) if row["level"]][:count]
