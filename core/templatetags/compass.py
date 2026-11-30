"""Template tags for a school's shape and colour. See core/compass.py."""

from django import template
from django.utils.html import format_html
from django.utils.safestring import mark_safe

from core import compass

register = template.Library()

# The five spokes are the same for every school, so build them once.
_SPOKES = "".join(
    f'<line x1="0" y1="0" x2="{x}" y2="{y}"/>'
    for x, y in (
        (0, -46), (43.7, -14.2), (27, 37.2), (-27, 37.2), (-43.7, -14.2),
    )
)


@register.simple_tag
def school_shape(school, css_class="shape"):
    """Inline SVG of the school's five-point shape. Decorative: figures are in the text."""
    points, _missing = compass.shape_points(school)
    return format_html(
        '<svg class="{}" viewBox="-50 -50 100 100" aria-hidden="true" focusable="false">'
        '<circle class="shape-ring" r="46"/><g class="shape-spokes">{}</g>'
        '<polygon class="shape-fill" points="{}"/></svg>',
        css_class,
        mark_safe(_SPOKES),  # noqa: S308 - constant built above, no user data
        " ".join(f"{x},{y}" for x, y in points),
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


@register.simple_tag
def school_answers(school):
    """The five axes as the questions a student asks: adds "question" to each row."""
    return compass.answers(school)


@register.simple_tag
def school_headline(school, count=3):
    """The first few reported axes as short words: ["Very hard to get in", "Pricey", "Mid-sized"]."""
    order = ("selective", "cost", "size", "graduation", "earnings")
    rows = {row["key"]: row for row in compass.profile(school)}
    return [rows[key] for key in order if rows[key]["level"]][:count]
