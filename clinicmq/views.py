"""Project-wide views."""

from django.http import Http404
from django.shortcuts import render

# The error pages and the template Django renders for each status (Django finds them by name).
ERROR_TEMPLATES = {
    "400": "400.html",
    "403": "403.html",
    "csrf": "403_csrf.html",
    "404": "404.html",
    "500": "500.html",
}


def error_preview(request, code):
    """DEBUG only (see urls.py): /errors/403/ shows the 403 page.

    With DEBUG on, Django shows its yellow debug page for 404 and 500 instead of
    these templates, so this is how to look at them while developing.
    """
    template = ERROR_TEMPLATES.get(code)
    if template is None:
        raise Http404
    context = {"exception": "Only admins can void bills."} if code == "403" else {}
    status = 403 if code == "csrf" else int(code)
    return render(request, template, context, status=status)
