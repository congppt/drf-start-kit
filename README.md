# DRF Start Kit

A starter layout for Django REST Framework APIs. Domain apps live under `apps/`. Shared infrastructure (including auditable models) lives in `extensions`. Cross-cutting app glue (health, choices) lives in `apps/shared_kernel`.

JWT authentication, groups, filtering, pagination, auditable models, validators, Huey jobs, Redis caching, OpenAPI, and MinIO uploads are wired in. Views are public until they set `permission_classes`. The task queue is Huey stored in Postgres. Redis is only the cache.

JSON keys are camelCase. Python stays snake_case.

## Routes

Mounted from `config/urls.py`. Paths below assume empty `CONTEXT_ROOT`. When set (for example `snapshift`), every route is under that prefix (`/snapshift/api/...`).

| Resource | URL |
|----------|-----|
| API root | `/api/` redirects to Swagger outside production |
| Swagger UI | `/api/schema/swagger/` (omitted when `ENV=PRODUCTION`) |
| OpenAPI schema | `/api/schema/` (omitted when `ENV=PRODUCTION`) |
| Liveness | `GET /api/health/live/` |
| Readiness | `GET /api/health/ready/` |
| Choices | `GET /api/choices/` |
| JWT obtain | `POST /api/token/` |
| JWT refresh | `POST /api/token/refresh/` |
| JWT logout | `POST /api/token/logout/` |
| Password reset request | `POST /api/password-reset/` |
| Password reset confirm | `POST /api/password-reset/confirm/` |
| Users | `/api/users/` |
| Current user | `GET /api/users/me/` and `PATCH /api/users/me/` |
| Groups | `/api/groups/` |
| Permissions | `GET /api/permissions/` |
| Group permissions | `GET /api/groups/{id}/permissions/` |
| Notifications | `GET /api/notifications/`, `POST /api/notifications/{id}/mark-as-read/`, `POST /api/notifications/mark-all-as-read/` |
| Temporary files | `POST /api/files/temporary/` (multipart), `POST /api/files/presigned-upload-url/` |
| Logs | `GET /api/logs/`, only when the optional `journal` app is enabled (off by default) |

## Quick start

**Prerequisites:** Python 3.13+, Postgres. Docker Compose also starts Redis, MinIO, the API, and the Huey worker. Redis is unused while `ENV=LOCAL` because the cache backend is the dummy cache. MinIO is required only for file uploads.

### Docker

```bash
bash dev.sh
```

`dev.sh` creates a `.env` when one is missing, then runs `docker compose up --build`. The `migrate` service runs `migrate` on the default database and on `--database=logs`.

`dev.sh` writes `ROOT_USERNAME=root` and a random base64 `ROOT_PASSWORD` into a new `.env`, then prints the plaintext password once. An existing `.env` is left as it is. Settings will not import if either value is missing. `env.example` uses the base64 form of `change-me`.

Open Swagger at [http://localhost:8000/api/schema/swagger/](http://localhost:8000/api/schema/swagger/) when `ENV` is not `PRODUCTION`.

### Local Python

```bash
bash dev.sh local
python manage.py runserver
```

Run the worker in a second terminal. Periodic tasks do not run inside `runserver`.

```bash
python manage.py run_huey
```

Install dependencies yourself when you are not using `dev.sh local`:

```bash
python -m venv .venv
source .venv/bin/activate    # Windows Git Bash: source .venv/Scripts/activate
python -m pip install -r requirements.txt
```

Pin direct dependencies in `requirements.txt` with `==`. Apply migrations to both databases:

```bash
python manage.py migrate
python manage.py migrate --database=logs
```

`createsuperuser` works. `post_migrate` ensures the root user from `ROOT_USERNAME` / `ROOT_PASSWORD`. When that row already exists, migrate sets its password from the environment again. That reset is intentional: the environment is the source for the root password.

## Configuration

`env.py` loads a `.env` file with `python-dotenv`. Compose reads the same file and overrides `DB_URL`, `REDIS_URL`, and the MinIO host for containers.

| Variable | Required | Notes |
|----------|----------|-------|
| `DB_URL` | yes | Postgres URL, for example `postgresql://user:pass@localhost:5432/dbname` |
| `SECRET_KEY` | yes | Django secret key |
| `ROOT_USERNAME` | yes | Username created or updated on migrate |
| `ROOT_PASSWORD` | yes | Base64-encoded password for that user. This is encoding, not encryption |
| `ENV` | no | `LOCAL` (default), `STAGING`, or `PRODUCTION` |
| `REDIS_URL` | staging and production | Cache only. Not the Huey broker. Omitted in `LOCAL` |
| `MINIO__ENDPOINT` | for files | Host and port, for example `localhost:9000` |
| `MINIO__ACCESS_KEY` | for files | MinIO access key |
| `MINIO__SECRET_KEY` | for files | MinIO secret key |
| `MINIO__PUBLIC_BUCKET` | for files | Public bucket |
| `MINIO__PRIVATE_BUCKET` | for files | Private bucket |
| `MINIO__PUBLIC_URL` | no | Browser-facing base URL. Defaults from `MINIO__SECURE` and `MINIO__ENDPOINT` |
| `MINIO__SECURE` | no | `true` or `false`. Default `false` |
| `MINIO__REGION` | no | SigV4 region. Default `us-east-1` |
| `FRONTEND_URL` | no | Frontend base URL, used in password-reset links. Its origin is the only CORS origin allowed. Default `http://localhost:3000` |
| `CONTEXT_ROOT` | no | API mount prefix. Empty or `/` → `/api/`. Normalized to `prefix/` for URLconf (`snapshift` → `snapshift/api/`) |
| `EMAIL__HOST` | for SMTP | Empty in `LOCAL` sends mail to the console backend |
| `EMAIL__PORT` | no | Default `587` |
| `EMAIL__HOST_USER` | no | SMTP username |
| `EMAIL__HOST_PASSWORD` | no | SMTP password |
| `EMAIL__USE_TLS` | no | Default `true` |
| `EMAIL__FROM` | no | `DEFAULT_FROM_EMAIL`. Default `noreply@example.com` |
| `ALLOWED_HOSTS` | outside local | Comma-separated. Default `*` when `ENV` is not `LOCAL` |
| `LANGUAGE_CODE` | no | Default `vi` |
| `HUEY_WORKERS` | no | Huey thread count. Default `6`. Must be at least 1 |
| `LOG_RETENTION` | no | Days to keep log rows and log files. Default `60` |
| `GUNICORN_WORKERS` | no | Compose server process count. Default `4` |

Service-specific variables use a double underscore (`MINIO__*`, `EMAIL__*`).

```env
ENV=LOCAL
DB_URL=postgresql://postgres:postgres@localhost:5432/postgres
SECRET_KEY=change-me-in-production
ROOT_USERNAME=root
ROOT_PASSWORD=Y2hhbmdlLW1l
REDIS_URL=redis://localhost:6379
MINIO__ENDPOINT=localhost:9000
MINIO__ACCESS_KEY=minioadmin
MINIO__SECRET_KEY=minioadmin
MINIO__PUBLIC_BUCKET=public
MINIO__PRIVATE_BUCKET=private
MINIO__SECURE=false
```

`ROOT_PASSWORD` above is the base64 form of `change-me`.

| `ENV` | `DEBUG` | Cache | Swagger |
|-------|---------|-------|---------|
| `LOCAL` | on | dummy | yes |
| `STAGING` | off | Redis | yes |
| `PRODUCTION` | off | Redis | hidden |

In every `ENV`, CORS allows only the origin of `FRONTEND_URL` (scheme and host, without any path) and exposes `Content-Disposition` so the browser can read download file names.

## Project structure

```text
config/             Settings, ASGI, WSGI, root URLs
apps/               Domain Django apps (INSTALLED_APPS)
  user/             User model, user API, root-user bootstrap
  identity/         Token, password reset, groups, permissions
  attachment/       FileAsset, presigned upload, MinIO cleanup
  journal/          LogEntry, log API, file-to-SQLite sync, DB router. Optional, off by default
  notification/     In-app notifications. Mounted at `/api/notifications/`
  shared_kernel/    Health probes, choices registry
extensions/         Filters, pagination, permissions, validators, audit, DRF mixins
integrations/       MinIO client and templated email
i18n/               Translation msgid overrides for DRF and SimpleJWT
locale/             Django catalogs. Commit .po files. .mo files are compiled
utils/              Loguru setup, Excel export, value parsers
env.py              Environment parsing
```

Put a new resource under `apps/` (`python manage.py startapp <name> apps/<name>`): `models.py`, `serializers.py`, `viewsets.py`, `urls.py`, and `services.py` when a write is shared with a task. Shared bases (audit, fields, filters) live in `extensions`. `apps.shared_kernel` is health/choices glue, not domain models.

`config/urls.py` auto-includes each installed project app's `urls` module (`apps.*`). Health, choices, and Swagger are registered in `apps/shared_kernel/urls.py`. There is no auto-discovery of view modules.

`journal` is optional and off by default. To enable it, uncomment `apps.journal` in `INSTALLED_APPS`. Root URLconf auto-includes each project app's `urls` module; `DATABASE_ROUTERS` follows `INSTALLED_APPS` on its own.

## Conventions

- Prefer `ModelViewSet` for full CRUD. Compose `GenericViewSet` with the mixins you need when the resource is list-only or mostly custom actions. `UserViewSet` is the second case: read, create, update, and `@action` methods, with no destroy.
- Validate input in serializers. Put reusable field checks in `extensions.validators`.
- List serializer fields explicitly, or inherit `ExcludeDeleteModelSerializer` / `ExcludeAuditableModelSerializer` from `extensions.serializers` when soft-delete / audit columns should stay out of the payload.
- Use `get_serializer_class()` when create, update, and read shapes differ.
- Auditable writes stamp the bound actor automatically. `JWTAuthenticationMiddleware` sets `request.user`; `AuditActorMiddleware` binds it. Pass `performed_by=` only to override (e.g. `SystemActor` in a job). Sensitive services may still take `performed_by` on their signature.
- Call `select_related()` and `prefetch_related()` on the viewset queryset when the serializer touches relations.
- Import filters, pagination, permissions, throttling, validators, and DRF mixins (including `ChoiceListModelMixin`) from `extensions`. Import nested routers (`ExtendedDefaultRouter`, and so on) from `extensions.routers`. Import choice fields and serializers from `extensions.choice` (`ChoiceModelPermissions` lives on `extensions.permissions`). Import `SystemActor` / `AuditableModel` / `SoftDeleteModel` / `SoftDeleteAuditableModel` from `extensions.models`. Inside an app, use relative imports for that app's modules.
- Keep a simple create or update in the serializer. Move the function into the app's `services.py` when a task or management command must run the same write. `apps/user/services.py` and `apps/attachment/services.py` are the examples. Reads stay on the viewset queryset.

Import order is standard library, third-party, then this project's packages. Ruff enforces that. See [Ruff](#ruff).

## Adding a viewset

1. Add the model in the app. Extend `SoftDeleteAuditableModel` when the row needs stamps and soft delete; use `AuditableModel` or `SoftDeleteModel` alone when only one applies.
2. Add a read serializer and separate create or update serializers when the write body differs from the response.
3. Add a `FilterSet` next to the viewset for typed query filters.
4. Set `queryset`, `permission_classes`, `serializer_class` or `get_serializer_class()`, `filterset_class`, and `pagination_class` on the viewset. There is no global permission default.
5. Register the router in the app's `urls.py` and `include` it from `config/urls.py`.

```python
class ExampleViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    mixins.UpdateModelMixin,
    viewsets.GenericViewSet,
):
    queryset = Example.objects.alive().select_related("owner")
    permission_classes = [permissions.DjangoModelPermissions]
    filterset_class = ExampleFilter
    pagination_class = pagination.limit_offset_class(maximum_limit=200)

    def get_serializer_class(self):
        match self.action:
            case "create":
                return ExampleCreateSerializer
            case "update" | "partial_update":
                return ExampleUpdateSerializer
            case _:
                return ExampleSerializer

```

`UserViewSet` is the reference for action-specific serializers, queryset scoping, self-service routes, and the avatar presign flow. Auditable `save()` / `delete()` pick up the request actor from context—no `perform_create`/`perform_update` override needed for stamping.

## Choice lists

`ChoiceListModelMixin` swaps in `ChoiceSerializer` when the query string is `?for=options`. `UserViewSet` and `GroupViewSet` include that mixin. The response items are `value`, `label`, and an optional `color`.

For a fixed `TextChoices` enum, keep it next to the model that stores it. `extensions/models/choices/` holds optional vocabularies such as gender and country. Nothing serves them until an app chooses to.

Register enums from the app's `AppConfig.ready` with `apps.shared_kernel.registries.register_choices(MyEnum)`. `GET /api/choices/` then returns `{"myEnum": [{"value", "label", "color"}]}`, with labels in the request's language (`BaseChoiceSerializer`). A subset that a form may pick is a business rule and gets its own endpoint.

`TextChoiceField` stores a `TextChoices` member. Pass the enum class as `choices`, not `Enum.choices`.

`extensions.sequence` provides PostgreSQL-only `PrefixedSequenceField` and AutoField-style sequence columns (`SequenceField`, `BigSequenceField`, `SmallSequenceField` — same `data_types` / `data_types_suffix` mechanism, not locked to PK). Put separators in `prefix` (e.g. `"TC-"`). See `extensions/sequence/__init__.py`.

## Auditable models

| Base | Columns |
|------|---------|
| `AuditableModel` | `created_at/by`, `updated_at/by` |
| `SoftDeleteModel` | `is_deleted`, `deleted_at/by` |
| `SoftDeleteAuditableModel` | Both (typical domain row) |

`objects` returns **all** rows (including soft-deleted) so shared policies / FK checks see the truth. List and retrieve querysets call `.alive()`; `.dead()` is soft-deleted only. `all_objects` is an unfiltered alias of `objects`.

Soft delete follows Spring `@SQLDelete`: `delete()` / `restore()` run an `UPDATE` on delete columns only (`deleted_by` is the delete actor). They do **not** go through `AuditableModel.save`, so `updated_by` / `updated_at` stay as last content write.

`QuerySet.update` / `create` / `bulk_*` on auditable managers stamp the actor the same way as `save()`.

Actor resolution: explicit `performed_by=` wins; otherwise `require_actor()` from the bound context (HTTP middleware or `bind_actor` in a job). Unbound writes raise.

```python
from extensions.audit.context import bind_actor

# HTTP — AuditActorMiddleware already bound request.user
serializer.save()
instance.delete()

# Job / migrate
with bind_actor(SystemActor("user", "ensure-root-user")):
    user.save()
# or pass the SystemActor explicitly: user.save(performed_by=SystemActor(...))
```

`AuditableModel.save()` stamps `created_by` when empty and `updated_by` on later writes. Soft delete does not call `save()`. Custom serializer `create()` / `update()` that call `save()` do not need to thread `performed_by` unless overriding the actor.

| Serializer base | What the client sees |
|-----------------|----------------------|
| `ExcludeDeleteModelSerializer` | Hides `is_deleted`, `deleted_at`, `deleted_by` |
| `ExcludeAuditableModelSerializer` | Hides soft-delete and audit stamp fields |

Opt-in readable actor labels: `Model.objects.annotate_actors()` → `created_by_name`, etc.

`User` extends `SoftDeleteAuditableModel`. `username` is unique only while `is_deleted` is false (`uq_user_username_when_active`), so a soft-deleted login can be registered again. A non-empty email is unique, case-insensitively, on the same condition (`uq_user_email_ci_when_set`). `auth.E003` is silenced because Django's check ignores a unique constraint that has a condition, while `ModelBackend` looks users up through `User.objects`. The user API has no destroy action. A user actor is stored as `str(user.id)`; a system actor is stored as `system:{app}:{action}`.

### System actor

Jobs and `post_migrate` have no request user. `bind_actor(SystemActor(...))` at the task entry, or pass `performed_by=SystemActor(...)` into the write. The stored value is `system:{app}:{action}`.

| Call site | Actor |
|-----------|--------|
| `createsuperuser` | `SystemActor("user", "create-superuser")` |
| Root bootstrap | `SystemActor("user", "ensure-root-user")` |
| Password reset | `SystemActor("identity", "reset-password")` |

Do not pass a `SystemActor` to `login()`, a permission check, or a foreign key that expects a saved `User`.

## Permissions, pagination, filtering

`DEFAULT_PERMISSION_CLASSES` is unset, so DRF's `AllowAny` stands. That is deliberate. Health, token, and password-reset views stay public without a special case. Set a class on every view that should not be public.

```python
permission_classes = [permissions.IsAuthenticated]
permission_classes = [permissions.DjangoModelPermissions]
permission_classes = [permissions.permissions_class("auth.view_group")]
```

With stock `DjangoModelPermissions`, safe methods require an authenticated user and do not require a view permission. Unsafe methods map to add, change, and delete. `UserViewSet.get_queryset()` additionally requires `user.view_user` before a list spans every user. Callers without that permission only see themselves. `GroupViewSet` also requires `auth.view_group` on every method, including GET.

`GET /api/permissions/` and the nested group-permission list use `permissions_class("auth.view_group")` and are not paginated.

Default pagination is limit-offset, page size 10, maximum 100 (`extensions.pagination.Max100LimitOffsetPagination`). Override with `pagination.limit_offset_class(maximum_limit=200)` or `pagination_class = None`.

Filter backends, in order:

- `extensions.filters.DjangoFilterBackend` for a `filterset_class`
- `SearchFilter` for `?search=`
- `extensions.filters.OrderingFilter`, which accepts camelCase `?ordering=` and converts it to snake_case field names

Use a `FilterSet` for booleans, dates, and relations. Use `search_fields` for text.

## Authentication

SimpleJWT with rotation and blacklist. Access tokens last 30 days when `DEBUG` is on (`ENV=LOCAL`) and 5 minutes otherwise. Refresh tokens last 7 days. Claims use `tokenType`, `userId`, and `username`.

Send `Authorization: Bearer <access>`.

| Endpoint | Limit |
|----------|--------|
| `POST /api/token/` | 10/minute per username, and 30/minute on the `auth` scope |
| `POST /api/token/refresh/` | 5/minute per user id, and 30/minute on the `reauth` scope |
| Password reset request and confirm | 5/minute |
| `PUT /api/users/me/password/` | 10/minute per user |
| Avatar presign | 10/minute per user |

Throttles use the Django cache. `LOCAL` uses the dummy cache, so those limits are not enforced in local development.

`POST /api/token/` accepts `username` and `password`.

`POST /api/token/refresh/` accepts `refresh`.

`POST /api/token/logout/` accepts `refresh` and blacklists it.

Password reset:

1. `POST /api/password-reset/` with `email`. A well-formed address returns 204. When that address belongs to an active user, a Huey task emails `{FRONTEND_URL}/reset-password?uid=...&token=...`. The token lifetime is `PASSWORD_RESET_TIMEOUT` (24 hours).
2. `POST /api/password-reset/confirm/` with `uid`, `token`, and `newPassword`. On success the password is saved with `SystemActor("identity", "reset-password")` and outstanding refresh tokens for that user are blacklisted.

In `LOCAL` with no `EMAIL__HOST`, the message is printed by the console email backend. The worker must be running for the task to send.

`PUT /api/users/{id}/password/` sets a new password and does not require the current one. `PUT /api/users/me/password/` requires `oldPassword`. Both save the password and blacklist that user's outstanding refresh tokens. An access token already issued stays valid until it expires.

`GET /api/users/me/` returns the signed-in user plus direct and group permissions. `PATCH /api/users/me/` updates that user, including an avatar file id. `update_self` is mapped onto the same action as `retrieve_self`, so both methods share one route.

## Files

`integrations.minio` uploads, downloads, stats, presigns, and deletes objects. Presigned URLs are signed for `MINIO_PUBLIC_URL`, not the internal endpoint.

The avatar flow creates a pending `FileAsset`, returns a presigned PUT, then checks the object on save. Replacing an avatar deletes the previous asset and its object after commit.

| Serializer | Role |
|------------|------|
| `FilePresignedUploadUrlSerializer` | Create a pending `FileAsset` and return a presigned PUT |
| `FileAssetInputSerializer` | Check owner, public flag, and that the MinIO object matches the row |
| `FileAttachmentInputSerializer` | Also reject a file already attached elsewhere |

`UserAvatarUploadUrlSerializer` forces a public image name. `FILE_UPLOAD_MAX_MEMORY_SIZE` is 20 MB. Pending assets older than `FILE_ORPHANED_INTERVAL` (10 minutes) are deleted by `minio_garbage_collect`, which runs daily at 00:00.

Register a readiness check from an app's `AppConfig.ready` with `apps.shared_kernel.registries.register_check(name, checker)`. `apps.shared_kernel` checks Postgres and Redis. `attachment` checks MinIO. A check returns `True`, `False`, or `None` when that service is not configured. `None` does not fail `GET /api/health/ready/`.

## Cache

`extensions.cache` re-exports Django's ``cache`` and adds memo helpers:

- ``cache`` — Django default backend (``get`` / ``set`` / ``add`` / ``delete``)
- ``@memoize(base_key, ttl, vary_on_args=True)`` — store a function result
- ``bump_memo_version`` / ``clear_memo`` — invalidate every variant of a base key
- ``join_key`` / ``hash_digest`` — shared key-building primitives

`LOCAL` uses `DummyCache`. Staging and production use Redis at `REDIS_URL`. Huey does not read Redis.

## Idempotency

Staging and production load `extensions.middlewares.idempotency.IdempotencyMiddleware` (skipped in `LOCAL` because of `DummyCache`). Opt in with `idempotency_ttl = <seconds>` or a per-action map (`{"create": 3600, "update": 600}`) on an APIView / ViewSet. `@action(..., idempotency_ttl=…)` overrides when the class already declares `idempotency_ttl` (DRF `as_view` initkwargs). Endpoints without a matching TTL ignore `Idempotency-Key`. On opted-in `POST`/`PUT`/`PATCH`/`DELETE`, send `Idempotency-Key`; replays return `X-Idempotent-Replayed: true`. Concurrent in-flight duplicates get `409`; same key with a different body gets `422`. Boot fails if the default cache backend is not Redis or Memcached.

## Background tasks

`extensions.config.build_database_config` and `build_huey_config` both take `DB_URL` (shared URL parsing lives in `extensions.config.utils.db_url`): Postgres uses Django's psycopg pool and Huey's `PostgresHuey` on the same DSN; SQLite and MySQL pick the matching Django backend and Huey storage (`SqliteHuey` or `SqlHuey`). Results are stored. `immediate` is false, so tasks wait for `python manage.py run_huey`. Compose runs that command as the `worker` service. Worker threads default to `HUEY_WORKERS` (6).

Huey imports each installed app's `tasks` module. These tasks are imported and registered:

| Task | When |
|------|------|
| `apps.identity.tasks.email.send_password_reset_email` | On reset request |
| `apps.journal.tasks.sync.sync_general_logs` | Every 5 minutes |
| `apps.journal.tasks.sync.purge_expired_logs` | Daily at 00:00 |
| `apps.attachment.tasks.minio_garbage_collect` | Daily at 00:00 |
| `apps.identity.tasks.garbage_cleanup.flush_expired_tokens` | Daily at 03:30 |

`apps.shared_kernel.tasks` logs Huey error, locked, canceled, and revoked signals. `apps/identity/tasks/__init__.py` imports the token flush, so Huey registers it with the other identity tasks.

## Operations

### Databases

| Alias | Engine | What it stores |
|-------|--------|----------------|
| `default` | Postgres | Users, files, auth, Huey tables |
| `logs` | SQLite at `logs/logs.sqlite3` | The `journal` app |

`LogDBRouter` sends every `journal` model to `logs` and refuses other apps on that alias. `LogEntry` is the only journal model today. Apply migrations to both aliases. Third-party apps show up in the logs database `django_migrations` table without tables. That is the router skipping them.

The SQLite file is gitignored. Avoid a foreign key from `LogEntry` to a Postgres row.

### Logging

`utils.log` configures Loguru. Request logs are written by `extensions.middlewares.log.LoggingMiddleware` to `logs/{date}.api.json`. View classes in `_WHITELIST_VIEW_CLASSES` (`RedirectView`, Spectacular schema/swagger) are excluded automatically. Whitelist FBVs with `@log.whitelist` (`from extensions.middlewares import log`), or set `request_log = False` on a ViewSet/APIView that already declares the attribute. `@action(..., request_log=False)` needs the class to declare `request_log` first. Correlation headers (`Idempotency-Key`, `X-Correlation-ID`, `traceparent`) are stored under `headers`. Sensitive keys in body and query params are censored. General logs go to `logs/{date}.json`. The journal sync task copies completed lines into `LogEntry`. `GET /api/logs/` requires `from_date` and `to_date` and `IsAdminUser`.

`sys.tracebacklimit` is set to 1 when `utils.log` is imported. Python then keeps only the innermost frame of every traceback in the process, including Django and Huey.

### Internationalization

`LocaleMiddleware` honors `Accept-Language`. Languages are `vi` and `en`. The default is `LANGUAGE_CODE`.

Wrap project strings in `gettext_lazy`. Third-party message ids live under `i18n/` (`drf.py`, `simplejwt.py`) so `makemessages` can see them. Catalogs are in `locale/`. Commit `.po` files. Compile `.mo` locally or in the image:

```bash
python manage.py makemessages -l vi
python manage.py compilemessages
```

The Docker image runs `compilemessages`. On Windows, install gettext with `winget install --id mlocati.GetText -e`.

### Time zone

`TIME_ZONE` is `Asia/Ho_Chi_Minh` and `USE_TZ` is on. Values are stored in UTC. API datetimes are ISO 8601. Use `extensions.time.clock.now()` for the current instant (`extensions.models.DateTimeField` `auto_now` / `auto_now_add` call that clock). Use `datetime.timedelta` for a fixed duration and `dateutil.relativedelta` for calendar months.

## Ruff

`pyproject.toml` selects Ruff rule `I` (isort) and formats with double quotes, line length 120. First-party packages are listed under `[tool.ruff.lint.isort].known-first-party` (including `env`).

```bash
uvx --from ruff==0.14.3 ruff check --fix .
uvx --from ruff==0.14.3 ruff format .
```


Format on save in VSCode-based IDE: set the Ruff extension as the Python formatter, enable format on save, and set `source.organizeImports` to `explicit`.
