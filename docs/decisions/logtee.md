# Why `logtee.py` exists

Date: 2026-12-19

## Context

The application writes logs to stdout. Django uses a `StreamHandler` on `sys.stdout`. Gunicorn and Huey also write boot lines and crash traces to stdout and stderr.

Compose should keep that stdout stream, so `docker compose logs` and `podman compose logs` still work. The same lines also need to land in files under `/var/log/app`, because this kit asks operators to read the raw files with `grep` and `awk`, and because Alloy ships those files to Loki.

Kubernetes would solve the collection side with a node agent reading the container runtime's log stream. This kit runs on one host with Docker Compose or rootless Podman. There is no node agent, and Alloy must not need the engine socket.

## Decision

`logtee.py` is the container entry process when `LOG_FILE` is set. It starts Gunicorn or Huey, copies their combined stdout and stderr to the log file and back to the container stdout, rotates the file, and forwards stop and reload signals.

The application itself does not open the log file. Local runs without `LOG_FILE` stay on stdout only. The migrate service also leaves `LOG_FILE` unset, so migration output stays on stdout.

Server and worker each have one writer. Gunicorn's worker processes share the server stdout, so one file receives every worker line. The worker service writes `worker.log` the same way.

## Why this shape

**Files, not a push from the app.** If the app pushed logs to Alloy or Loki, a collector outage would drop lines the app had already emitted. A file remains on the volume. Alloy stores its read offset and continues from that offset after a restart, as long as the unread file has not been deleted.

**No engine socket.** Alloy could read container stdout through the Docker or Podman API. That needs a mounted socket, or a socket proxy. A raw socket is a host-control interface. Rootless Podman may not expose a Docker-compatible socket at all. Tailing files on a shared volume works for both engines without that socket.

**Not journald.** Mounting the host journal would collect container output, but it ties the kit to a host journal and to the engine's journald logging driver. The file volume stays inside Compose.

**One reader of stdout, not one file per worker.** A `WatchedFileHandler` in each Gunicorn worker can write files, but boot lines, tracebacks, and anything printed before Django configures logging would miss that handler. Reading the process stdout captures those lines too. A queue handler inside the app would still miss output that never went through `logging`.

**Rotation keeps the old path.** Alloy stores its offset by file path. `rotatelogs -n`, `RotatingFileHandler`, and `TimedRotatingFileHandler` rename or truncate the file that is being written. If Alloy is stopped during that rotation, the saved offset belongs to a path whose content has changed, and unread lines can disappear. `logtee.py` leaves a full file at its path and writes later lines to a new path, for example `server.log.2`. Alloy tails every retained path and discovers a new file through `file_match`.

**Rotate only after a newline.** Alloy ships a line only after it sees `\n`. Splitting a line across two files would leave the first half without a line ending.

**Retention is size, not file count.** Each stream keeps at most 40 MiB. One file rotates at 10 MiB. When the total is over the cap, the oldest finished file is deleted first. The file currently being written is not deleted. If Alloy stays down longer than that buffer, the deleted lines are gone from the volume. Loki is the longer store, and only for lines Alloy already shipped.

**`logtee.py` is PID 1.** The entrypoint replaces itself with this process, so Docker or Podman signals arrive here. It forwards those signals to Gunicorn or Huey. Without that, the stop signal would hit the log copier and never reach the application.

## Consequences

- stdout remains the application log contract.
- Compose adds a second copy on the `app-logs` volume for local reading and for Alloy.
- `logtee.py` is kit-specific glue. It is not a replacement for a node log agent.
- The 40 MiB cap is a local buffer. It is not the log retention policy.
- A line written while Alloy is down is collected after Alloy returns, unless that file was already removed to stay under the size cap.
