"""Shared constants that Django/DRF do not publish.

Import ``SAFE_METHODS`` from ``rest_framework.permissions`` instead of defining
unsafe/safe HTTP method sets here.
"""

# Sentinel for "no value" (cache miss, missing attribute, etc.). Compare with ``is``.
MISSING = object()
