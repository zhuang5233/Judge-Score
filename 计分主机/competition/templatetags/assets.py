import hashlib
from pathlib import Path

from django import template
from django.contrib.staticfiles import finders
from django.templatetags.static import static

register = template.Library()


@register.simple_tag
def versioned_static(name):
    path = finders.find(name)
    if path is None:
        raise FileNotFoundError(name)
    version = hashlib.sha256(Path(path).read_bytes()).hexdigest()[:12]
    return f"{static(name)}?v={version}"
