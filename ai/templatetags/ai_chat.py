"""Render a chat answer: the model's text escaped, its [S1] citations turned into links.  Owner: C."""

from django import template
from django.utils.html import escape, format_html
from django.utils.safestring import mark_safe

from ai.rag import CITATION

register = template.Library()


@register.filter
def with_citations(message):
    """The answer as safe HTML. Everything the model wrote is escaped; only citations of sources we sent link out."""
    urls = {source["id"]: (source["url"], source["label"]) for source in message.sources or []}

    def link(match):
        cited = match.group(1)
        if cited not in urls:
            return ""
        url, label = urls[cited]
        return format_html('<a class="cite" href="{}" title="{}">[{}]</a>', url, label, cited)

    pieces, last = [], 0
    for match in CITATION.finditer(message.text):
        pieces.append(escape(message.text[last:match.start()]))
        pieces.append(link(match))
        last = match.end()
    pieces.append(escape(message.text[last:]))
    return mark_safe("".join(pieces).replace("\n", "<br>"))
