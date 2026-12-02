"""Template tags for a school's shape and colour. See core/compass.py."""

from django import template
from django.utils.html import format_html
from django.utils.safestring import mark_safe

from core import compass

register = template.Library()

# Pointing anywhere along one of the five spokes counts as pointing at that question.
_HIT_LINES = "".join(
    f'<line class="shape-hit-line" data-axis="{key}" x1="0" y1="0" x2="{x}" y2="{y}"/>'
    for (key, _label), (x, y) in zip(compass.AXES, ((0, -50), (47.6, -15.5), (29.4, 40.5), (-29.4, 40.5), (-47.6, -15.5)))
)

# The dial behind every school is the same, so build it once: a ring for each
# fifth of all schools, and five fine spokes.
_DIAL = "".join(f'<circle r="{r}"/>' for r in [17.2, 24.4, 31.6, 38.8, 46.0]) + "".join(
    f'<line x1="0" y1="0" x2="{x}" y2="{y}"/>' for x, y in [(0.0, -46.0), (43.7, -14.2), (27.0, 37.2), (-27.0, 37.2), (-43.7, -14.2)]
)


@register.simple_tag
def school_shape(school, css_class="shape"):
    """Inline SVG of the school's outline on its dial. Decorative: the same figures are in the text beside it."""
    points, missing = compass.shape_points(school)
    keys = [key for key, _label in compass.AXES]
    # Each corner: a wide invisible target (easy to point at) and the visible dot.
    dots = "".join(
        f'<circle class="shape-hit" data-axis="{keys[i]}" cx="{x}" cy="{y}" r="9"/>'
        f'<circle class="shape-dot{" shape-dot-none" if keys[i] in missing else ""}" data-axis="{keys[i]}" '
        f'style="--i: {i}" cx="{x}" cy="{y}" r="2.6"/>'
        for i, (x, y) in enumerate(points)
    )
    return format_html(
        '<svg class="{}" viewBox="-50 -50 100 100" aria-hidden="true" focusable="false">'
        '<circle class="shape-typical" r="{}"/><g class="shape-dial">{}</g>'
        '<polygon class="shape-area" points="{}"/><g class="shape-dots">{}</g></svg>',
        css_class,
        compass.R_TYPICAL,
        mark_safe(_DIAL),  # noqa: S308 - constant built above, no user data
        " ".join(f"{x},{y}" for x, y in points),
        mark_safe(dots),  # noqa: S308 - numbers computed in compass.shape_points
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
def school_cells(context, school):
    """The four scoreboard cells for /colleges/: who gets in, cost, graduate, earn after."""
    return compass.cells(school, _who(context))


@register.simple_tag(takes_context=True)
def school_headline(context, school, count=3):
    """The first few answers that have something to say, for a card."""
    return [row for row in compass.answers(school, _who(context)) if row["level"]][:count]


@register.simple_tag
def state_picker(field):
    """The state filter drawn as a tile map. `field` is the bound form field."""
    available = [code for code, _label in field.field.choices]
    return compass.state_picker(available, field.value() or [])


@register.filter
def tidy_name(value):
    """Federal field-of-study names end with a full stop ("Architecture."). Show them without it."""
    return str(value).rstrip(". ")


def _marker(series, dot):
    """A school's mark at one corner: circle, diamond, square or triangle, so schools differ by shape as well as colour."""
    x, y, key = dot["x"], dot["y"], dot["key"]
    if series == 1:
        return f'<circle class="shape-dot" data-axis="{key}" cx="{x}" cy="{y}" r="2.6"/>'
    if series == 4:
        return (f'<polygon class="shape-dot" data-axis="{key}" '
                f'points="{x},{round(y - 3, 1)} {round(x + 2.8, 1)},{round(y + 2, 1)} {round(x - 2.8, 1)},{round(y + 2, 1)}"/>')
    # The diamond is this square turned 45 degrees; the stylesheet does the turning (.s2 .shape-dot).
    return f'<rect class="shape-dot" data-axis="{key}" x="{round(x - 2.3, 1)}" y="{round(y - 2.3, 1)}" width="4.6" height="4.6" rx=".7"/>'


@register.simple_tag
def compare_shape(shapes):
    """Several schools' outlines on one dial, each in its own colour with its own mark at the corners."""
    layers = "".join(
        f'<g class="series s{shape["series"]}" data-series="{shape["series"]}">'
        f'<polygon class="shape-area" points="{shape["points"]}"/>'
        + "".join(_marker(shape["series"], dot) for dot in shape["dots"])
        + "</g>"
        for shape in shapes
    )
    return format_html(
        '<svg class="shape shape-compare" viewBox="-50 -50 100 100" aria-hidden="true" focusable="false">'
        '<circle class="shape-typical" r="{}"/><g class="shape-dial">{}</g>{}{}</svg>',
        compass.R_TYPICAL,
        mark_safe(_DIAL),  # noqa: S308 - constant built above, no user data
        mark_safe(layers),  # noqa: S308 - numbers computed in compass.comparison
        mark_safe(_HIT_LINES),  # noqa: S308 - constant built above, no user data
    )
