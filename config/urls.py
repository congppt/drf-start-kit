"""Root URLconf: project apps under ``{CONTEXT_ROOT}api/``."""

from __future__ import annotations

import importlib.util
from collections.abc import Iterable
from pathlib import Path

from django.apps import apps
from django.conf import settings
from django.urls import URLPattern, URLResolver, include, path
from django.views.generic import RedirectView

import env

URLPatternList = list[URLPattern | URLResolver]


def iter_installed_apps_url_module() -> Iterable[str]:
    """Yield ``<app>.urls`` for installed apps that live under ``BASE_DIR`` and define urls."""
    base = Path(settings.BASE_DIR).resolve()
    for config in apps.get_app_configs():
        try:
            Path(config.path).resolve().relative_to(base)
        except ValueError:
            continue
        module = f"{config.name}.urls"
        if importlib.util.find_spec(module) is None:
            continue
        yield module


def build_urlpatterns() -> URLPatternList:
    # env.CONTEXT_ROOT is "" or "prefix/" (see env.read_context_root).
    api_urlpatterns = [path("", include(module)) for module in iter_installed_apps_url_module()]
    urlpatterns: URLPatternList = [
        path(f"{env.CONTEXT_ROOT}api/", include(api_urlpatterns)),
        path(env.CONTEXT_ROOT, RedirectView.as_view(url="api/", permanent=False)),
    ]
    if env.CONTEXT_ROOT:
        urlpatterns.append(
            path("", RedirectView.as_view(url=f"/{env.CONTEXT_ROOT}api/", permanent=False)),
        )
    return urlpatterns


urlpatterns = build_urlpatterns()
