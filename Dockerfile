# syntax=docker/dockerfile:1

ARG PYTHON_VERSION=3.14.11
FROM python:${PYTHON_VERSION}-slim AS base

# Prevents Python from writing pyc files.
ENV PYTHONDONTWRITEBYTECODE=1

# Keeps Python from buffering stdout and stderr to avoid situations where
# the application crashes without emitting any logs due to buffering.
ENV PYTHONUNBUFFERED=1

WORKDIR /dist

# Create a non-privileged user that the app will run under.
# See https://docs.docker.com/go/dockerfile-user-best-practices/
ARG UID=10001
RUN adduser \
    --disabled-password \
    --gecos "" \
    --home "/nonexistent" \
    --shell "/sbin/nologin" \
    --no-create-home \
    --uid "${UID}" \
    appuser

# Install curl for health checks, gettext for Django message compilation, and gosu to drop privileges.
# Log rotation is done by logtee.py, so the image does not need rotatelogs.
# Before pip so a requirements.txt change does not invalidate this layer.
RUN apt-get update \
    && apt-get install -y --no-install-recommends curl gettext gosu \
    && rm -rf /var/lib/apt/lists/*

# Download dependencies as a separate step to take advantage of Docker's caching.
# Leverage a cache mount to /root/.cache/pip to speed up subsequent builds.
# Leverage a bind mount to requirements.txt to avoid having to copy them into
# into this layer.
RUN --mount=type=cache,target=/root/.cache/pip \
    --mount=type=bind,source=requirements.txt,target=requirements.txt \
    python -m pip install -r requirements.txt

# Copy the source code into the container.
COPY . .

RUN sed -i 's/\r$//' /dist/entrypoint.sh /dist/logtee.py \
    && chmod +x /dist/entrypoint.sh \
    && django-admin compilemessages \
    && chown -R appuser:appuser /dist

# Expose the port that the application listens on.
EXPOSE 8000

ENTRYPOINT ["/dist/entrypoint.sh"]
CMD ["gunicorn", "config.wsgi:application", "--bind", "0.0.0.0:8000", "--workers", "4", "--timeout", "300", "--graceful-timeout", "300", "--no-control-socket"]
