import re
from django import template

register = template.Library()


@register.filter
def report_name(value, discipline):
    """Display existing pair names with one consistent separator."""
    if discipline == "AES":
        return re.sub(r"\s*[/／、]\s*", "/", value)
    return value
