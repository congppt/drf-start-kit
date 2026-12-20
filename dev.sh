#!/usr/bin/env bash
set -Eeuo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT_DIR"

MODE="${1:-docker}"

usage() {
  cat <<'EOF'
Usage:
  bash dev.sh         Prepare missing prerequisites and start the Docker dev stack
  bash dev.sh docker  Same as default
  bash dev.sh local   Prepare local Python dev environment and run migrations
  bash dev.sh help    Show this help
EOF
}

command_exists() {
  command -v "$1" >/dev/null 2>&1
}

gettext_is_compatible() {
  command_exists msgfmt \
    && command_exists msgmerge \
    && msgmerge --help 2>&1 | grep -q -- '--previous'
}

generate_secret_key() {
  if command_exists python; then
    python - <<'PY'
import secrets

chars = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789!@#$%^&*(-_=+)"
print("".join(secrets.choice(chars) for _ in range(50)))
PY
    return
  fi

  if command_exists openssl; then
    openssl rand -base64 50
    return
  fi

  echo "change-me-in-production"
}

generate_root_password() {
  if command_exists python; then
    python - <<'PY'
import secrets

print(secrets.token_urlsafe(18))
PY
    return
  fi

  if command_exists openssl; then
    openssl rand -base64 18 | tr -d '\n'
    return
  fi

  echo "change-me"
}

encode_base64() {
  if command_exists python; then
    python -c 'import base64, sys; print(base64.b64encode(sys.argv[1].encode()).decode())' "$1"
    return
  fi

  printf '%s' "$1" | openssl base64 -A
}

ensure_env_file() {
  if [[ -f .env ]]; then
    echo ".env already exists"
    if ! grep -q '^ROOT_USERNAME=.' .env || ! grep -q '^ROOT_PASSWORD=.' .env; then
      echo "Add ROOT_USERNAME and a base64 ROOT_PASSWORD to .env. Settings will not import without them." >&2
    fi
    return
  fi

  local root_password root_password_b64 grafana_password
  root_password="$(generate_root_password)"
  root_password_b64="$(encode_base64 "$root_password")"
  grafana_password="$(generate_root_password)"

  echo "Creating .env with development defaults"
  cat > .env <<EOF
ENV=LOCAL
DB_URL=postgresql://postgres:postgres@localhost:5432/postgres
SECRET_KEY=$(generate_secret_key)
ROOT_USERNAME=root
ROOT_PASSWORD=${root_password_b64}
REDIS_URL=redis://localhost:6379
LANGUAGE_CODE=vi
FRONTEND_URL=http://localhost:3000
STORAGE__ENDPOINT=localhost:9000
STORAGE__ACCESS_KEY=rustfsadmin
STORAGE__SECRET_KEY=rustfsadmin
STORAGE__BUCKET=media
STORAGE__PUBLIC_PREFIX=public/
STORAGE__PRIVATE_PREFIX=private/
STORAGE__PUBLIC_URL=http://localhost:9000
STORAGE__SECURE=false
GRAFANA_ADMIN_USER=admin
GRAFANA_ADMIN_PASSWORD=${grafana_password}
EOF

  echo "Root user: root"
  echo "Root password: ${root_password}"
  echo "Grafana user: admin"
  echo "Grafana password: ${grafana_password}"
}

install_gettext() {
  echo "GNU gettext msgfmt was not found. Attempting to install gettext."

  if command_exists apt-get; then
    sudo apt-get update
    sudo apt-get install -y gettext
    return
  fi

  if command_exists apk; then
    sudo apk add gettext
    return
  fi

  if command_exists pacman; then
    sudo pacman -S --needed gettext
    return
  fi

  if command_exists brew; then
    brew install gettext
    brew link --force gettext || true
    return
  fi

  if command_exists choco.exe; then
    choco.exe install gettext -y
    return
  fi

  if command_exists winget.exe; then
    winget.exe install --id mlocati.GetText -e --accept-package-agreements --accept-source-agreements
    return
  fi

  echo "Could not find a supported package manager to install GNU gettext." >&2
  echo "Install gettext manually, restart the terminal, then rerun this script." >&2
  return 1
}

ensure_gettext() {
  if gettext_is_compatible; then
    echo "GNU gettext is already compatible with Django"
    return 0
  fi

  if command_exists msgmerge; then
    echo "Existing gettext msgmerge is not compatible with Django makemessages." >&2
  fi

  install_gettext || return 1

  if gettext_is_compatible; then
    echo "GNU gettext is ready"
    return 0
  fi

  echo "GNU gettext was installed, but a compatible msgmerge is not available on PATH yet." >&2
  echo "If GnuWin32 appears before the new gettext install on PATH, remove it or move it later." >&2
  echo "Restart the terminal or update PATH, then rerun this script." >&2
  return 1
}

activate_venv() {
  if [[ -f .venv/bin/activate ]]; then
    # Linux/macOS
    # shellcheck disable=SC1091
    source .venv/bin/activate
    return
  fi

  if [[ -f .venv/Scripts/activate ]]; then
    # Windows Git Bash
    # shellcheck disable=SC1091
    source .venv/Scripts/activate
  fi
}

run_python() {
  activate_venv
  python "$@"
}

venv_python() {
  if [[ -x .venv/bin/python ]]; then
    printf '%s\n' .venv/bin/python
    return
  fi
  if [[ -x .venv/Scripts/python.exe ]]; then
    printf '%s\n' .venv/Scripts/python.exe
  fi
}

install_uv() {
  echo "uv was not found. Installing uv."
  case "$(uname -s)" in
    MINGW*|MSYS*|CYGWIN*)
      powershell.exe -NoProfile -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
      ;;
    *)
      if ! command_exists curl; then
        echo "curl is required to install uv." >&2
        return 1
      fi
      curl -LsSf https://astral.sh/uv/install.sh | sh
      ;;
  esac

  export PATH="${HOME}/.local/bin:${PATH}"
  if [[ -n "${USERPROFILE:-}" ]]; then
    if command_exists cygpath; then
      export PATH="$(cygpath -u "$USERPROFILE")/.local/bin:${PATH}"
    else
      export PATH="${USERPROFILE}/.local/bin:${PATH}"
    fi
  fi
}

ensure_uv() {
  if command_exists uv; then
    return
  fi

  install_uv
  if ! command_exists uv; then
    echo "uv was installed but is not on PATH. Restart the shell and rerun this script." >&2
    exit 1
  fi
}

install_dependencies() {
  ensure_uv
  echo "Ensuring Python 3.14"
  uv python install 3.14

  local py
  py="$(venv_python)"
  if [[ -z "$py" ]] || ! "$py" -c 'import sys; raise SystemExit(0 if sys.version_info[:2] == (3, 14) else 1)'; then
    echo "Creating Python 3.14 virtual environment"
    rm -rf .venv
    uv venv --python 3.14 .venv
  else
    echo ".venv already exists"
  fi

  echo "Installing Python dependencies with uv"
  uv pip install -r requirements.txt --python "$(venv_python)"
}

setup_local() {
  ensure_uv
  ensure_env_file
  install_dependencies

  if ensure_gettext; then
    echo "Compiling translation catalogs"
    run_python manage.py compilemessages
  else
    echo "Skipping compilemessages because GNU gettext is not ready." >&2
  fi

  echo "Running migrations"
  run_python manage.py migrate

  cat <<'EOF'

Local setup complete.

Start the API:
  python manage.py runserver

Start the worker in another terminal:
  python manage.py run_huey

Activate the virtual environment first:
  source .venv/bin/activate    # Linux/macOS
  source .venv/Scripts/activate    # Windows Git Bash
EOF
}

start_docker() {
  if ! command_exists docker; then
    echo "Docker is required for Docker setup." >&2
    exit 1
  fi

  ensure_env_file

  echo "Starting Docker development stack"
  docker compose up --build
}

case "$MODE" in
  docker)
    start_docker
    ;;
  local)
    setup_local
    ;;
  help|--help|-h)
    usage
    ;;
  *)
    echo "Unknown mode: $MODE" >&2
    usage >&2
    exit 1
    ;;
esac
