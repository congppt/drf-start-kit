#!/bin/sh
set -eu

# The image starts as root so this script can fix volume permissions.
# The app itself must not keep running as root.
if [ "$(id -u)" = "0" ]; then
  # Compose mounts the log volume here. A new volume is owned by root,
  # and appuser cannot create the log file until the directory is handed over.
  if [ -n "${LOG_FILE:-}" ]; then
    log_dir=$(dirname "$LOG_FILE")
    mkdir -p "$log_dir"
    chown appuser:appuser "$log_dir"
    # Rotation opens the next file, for example server.log.2, and leaves older files in place.
    # A previous root writer may have left those files unwritable by appuser.
    for log_path in "$LOG_FILE" "$LOG_FILE".*; do
      if [ -e "$log_path" ]; then
        chown appuser:appuser "$log_path"
      fi
    done
  fi
  # gosu replaces this root process with appuser, then runs this script again.
  # HOME=/tmp: Gunicorn 25+ creates a control socket under $HOME/.gunicorn,
  # and appuser has no writable home directory.
  exec gosu appuser env HOME=/tmp "$0" "$@"
fi

# Server and worker set LOG_FILE. logtee stays PID 1, copies stdout and stderr
# to that file, and still leaves the same lines on the container stdout.
# migrate does not set LOG_FILE, so its output stays on stdout only.
if [ -n "${LOG_FILE:-}" ]; then
  exec python /dist/logtee.py "$LOG_FILE" -- "$@"
fi

exec "$@"
