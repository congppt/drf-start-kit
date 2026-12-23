# AGENTS.md

Coding conventions for this repository.

## Git & Commits

- **Never** commit, push, amend, tag, or create branches unless the user explicitly orders it in that turn.
- Do not run `git add`, `git commit`, or `git push` "to be safe" after finishing work. Leave changes in the working tree and report them.
- Read-only git (`status`, `diff`, `log`, `show`) is fine for investigation.
- When the user does ask for a commit, commit only the changes made for the current task; never sweep in unrelated or in-progress edits.

## Shared Module (`extensions/`)

- `extensions/` is a **shared, cross-app module**. Do not edit anything under `extensions/` on your own initiative.
- To change `extensions/`, first present: the reason (bug, missing capability, caller need), the exact files/symbols to change, and the impact on existing apps that import them. Then **wait for explicit approval** before editing.
- If approval is not given, do not edit. Prefer implementing the behavior in the app under `apps/`, or ask the user how to proceed.
- Do not modify `extensions/` merely to make a local app change easier.

## Python Environment

- **Must** use the project virtualenv at `.venv`. Do not install project packages into the system Python, user site-packages, or any other environment.
- **Must** install and sync libraries with `uv`. Do not use `pip`, `pip3`, or `python -m pip` for this repository.
- If `uv` is not on `PATH`, install it first, then continue:
  - Windows: `powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"`
  - macOS / Linux: `curl -LsSf https://astral.sh/uv/install.sh | sh`
- Create or recreate the venv with Python 3.14:
  ```bash
  uv python install 3.14
  uv venv --python 3.14 .venv
  ```
- Install dependencies from the pinned lock list:
  ```bash
  uv pip install -r requirements.txt
  ```
- Run project Python through that venv: `.venv/Scripts/python.exe` on Windows, `.venv/bin/python` on macOS / Linux.

## Module Boundaries (`apps/`, `utils/`, `extensions/`)

- **Django apps (`apps/`)**: Follow all facade rules below — prefer project facades under `extensions/` over importing directly from Django or DRF.
- **Pure utilities (`utils/`)**: **Must not** import Django-related modules (`django`, `rest_framework`, `django_filters`, etc.). Keep `utils/` framework-agnostic pure Python.
- **Django-dependent utilities (`extensions/`)**: Any utility or helper that needs to import Django-related modules must be declared under `extensions/`, not `utils/`.

## Time & Clock (`apps/`)

- Import time helpers from `extensions.time` instead of calling `django.utils.timezone` directly:
  ```python
  from extensions import time

  current = time.now()
  today = time.local_date()
  ```
- Use the module-level functions (`now`, `is_past`, `is_future`, `ensure_aware`, `local_date`, `local_time`, `combine_local`, `parse`); they read the instant from the swappable `clock` source.
- Do not call `timezone.now()`, `timezone.localtime()`, `timezone.localdate()`, or `timezone.make_aware()` directly.
- In model field defaults always use `default=time.now` (the module-level function)

## Exceptions (`apps/`)

- **Do not** import exceptions from `django` or `rest_framework.exceptions`.
- **Service / application layer (`services.py`)**:
  - Only raise subclasses of `ApplicationError` from `extensions.exceptions.application` (`Conflict`, `Forbidden`, `NotFound`, or app-specific subclasses of `ApplicationError` / `application_error_class(...)`).
  - Declare custom app-specific application exceptions in `exceptions.py` directly inside the app module (e.g. `apps/<app>/exceptions.py`).
  - Catch expected Django/DB exceptions (e.g. `ObjectDoesNotExist`, `IntegrityError`, `ProtectedError`, `RestrictedError`) and re-raise them as appropriate `ApplicationError` subclasses (`NotFound`, `Conflict`, etc.) with clear domain messages. Do not rely on `extensions/exceptions/handler.py`'s DB exception mapping, which exists only as a fallback safety net.
  - Never raise presentation/DRF exceptions (e.g. `ValidationError`) or Django exceptions (e.g. `ObjectDoesNotExist`, `PermissionDenied`) from services.
- **Presentation layer (serializers / views)**:
  - Import presentation exceptions (such as `ValidationError`) from `extensions.exceptions.presentation`.
  - Do not manually re-raise framework HTTP exceptions (`NotAuthenticated`, `PermissionDenied`, `NotFound`, etc.) that are handled by DRF's auth/permission stack.

## DRF-Style Imports (`apps/`)

- Import DRF-style building blocks from `extensions` instead of `rest_framework` or `django_filters`:
  - `from extensions import serializers` (instead of `rest_framework.serializers`)
  - `from extensions import viewsets` (instead of `rest_framework.viewsets`)
  - `from extensions import mixins` (instead of `rest_framework.mixins`)
  - `from extensions import filters` (instead of `django_filters` / `rest_framework.filters`)
  - `from extensions import permissions` (instead of `rest_framework.permissions`)
  - `from extensions import pagination` (instead of `rest_framework.pagination`)
  - `from extensions import relations` (instead of `rest_framework.relations`)
  - `from extensions import routers` (instead of `rest_framework.routers`)
  - `from extensions import throttling` (instead of `rest_framework.throttling`)

## Models & ORM Expressions (`apps/`)

- **Model fields, base models, constraints, and `on_delete` constants**: import from `extensions.models` instead of `django.db.models`:
  ```python
  from extensions import models
  ```
- **ORM expressions, aggregates, DB functions, `Q`, `F`, and `QuerySet`**: import from `extensions.models.expressions` instead of `django.db.models`, `django.db.models.functions`, or `django.contrib.postgres.aggregates`:
  ```python
  from extensions.models.expressions import Count, F, Q, QuerySet, Value
  ```

## Unexpected File Changes / Context Mismatch

- If a file on disk does not match your context memory, **do not** attempt to revert or restore it to the previous state.
- Ask the user to confirm whether the difference is an intentional edit.
- If the file contains a bug or issue, explain the problem and present your proposed fix clearly to get the user's approval before modifying it.
