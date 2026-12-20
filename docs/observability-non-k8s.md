# Observability outside Kubernetes

This kit collects application telemetry only. Alloy receives traces and metrics from the app over OTLP, and it tails the log files that `logtee.py` writes. It does not mount the host filesystem, and it does not mount the Docker or Podman socket.

That boundary is the same one recorded in [docs/decisions/logtee.md](decisions/logtee.md). The runtime socket is a host-control interface. Rootless Podman may not expose a Docker-compatible socket at all. A collector that needs either one is no longer just shipping this application's telemetry.

## What this kit owns

| Signal | Source | Where it lands |
|---|---|---|
| HTTP traces | Django OpenTelemetry SDK | Alloy, then Tempo |
| HTTP metrics | Django OpenTelemetry SDK | Alloy, then Prometheus |
| Application logs | stdout, copied to `/var/log/app` | Alloy tails the files, then Loki |

Grafana dashboards in the Backend folder use those application metrics:

- **Overview**: request rate, 5xx rate, p95, p99, and how many API processes are exporting metrics.
- **HTTP**: the same RED signals, split by route and status. p50 stays on this dashboard.

A process showing up in `target_info` means that process exported metrics. It does not mean the host, the database, or the container runtime is healthy.

## What this kit does not collect

These signals need a collector that can see the machine or the dependency itself:

- Host CPU, memory, disk, network, and uptime.
- Per-container CPU, memory, disk, and network.
- PostgreSQL, Redis, or object-storage internals.
- One-shot jobs such as `migrate` and `rustfs-init`.

Do not add those signals by giving Alloy `privileged`, `pid: host`, host mounts, or `/var/run/docker.sock`. That turns the application collector into a node agent.

## How to add them on a non-Kubernetes host

Keep each collector beside the thing it measures. Scrape or receive it from the monitoring network. Do not ask the application container to inspect the host.

### Host metrics

Run `node_exporter`, or the OpenTelemetry host metrics receiver, on the Linux host itself. A systemd service is the usual shape. The process reads `/proc` and `/sys` directly, so it does not need to run inside this Compose project.

Point that exporter at the Prometheus in this kit only if the host is allowed to reach it. This kit does not publish Prometheus. Either publish a scrape path deliberately, or run the host collector in the platform monitoring stack and leave this Grafana focused on the application.

On Docker Desktop or Podman Machine, host metrics describe the Linux VM that runs the containers. They do not describe the Windows or macOS machine outside that VM.

### Container metrics

Per-container CPU and memory come from the runtime or from cAdvisor running as a node agent on a Linux Docker host. That agent needs runtime access. It belongs to the platform, not to Alloy in this kit.

cAdvisor expects Docker's cgroup layout. A Podman host stores containers under `libpod`, and cAdvisor may start without exporting one series per container. If the runtime cannot provide those metrics through its supported collector, leave the panel out. Do not add a custom exporter that talks to the runtime socket from inside the application stack.

### Dependency metrics

Ask the service for its own metrics:

- PostgreSQL: `postgres_exporter`, using a database role that can read the statistics views.
- Redis: `redis_exporter`, using the Redis protocol.
- An S3-compatible store: whatever metrics endpoint that server documents.

These exporters join the Compose network and speak the service protocol. They do not need the engine socket. Add them only when the deployment owns that dependency. A managed database is scraped by the platform that runs it, not by this kit.

### Logs and traces from other components

Application logs already have a path: stdout, the `app-logs` volume, Alloy, Loki. Database and proxy logs should follow the same rule when you need them: write a file or stdout that a shipper can read without the runtime socket.

Do not switch the engine log driver to journald just to collect those lines. That ties the kit to the host journal, which [logtee.md](decisions/logtee.md) already rejected.

## Dashboards and alerts

Split the views the same way the collectors are split:

- Application dashboards stay in this kit: traffic, errors, latency.
- Host and container dashboards live with the platform collector.
- Dependency dashboards live with the exporter for that service.

Alert on symptoms the owner can act on. For this kit, that is request errors and latency. Host disk pressure and container restarts are platform alerts, and they should not be inferred from missing application metrics.

## Checklist before adding a collector

1. Can the signal be emitted by the process that owns it? Prefer that.
2. Does collection require the runtime socket, host mounts, or privileged mode? Then it is a node agent, and it stays outside this kit.
3. Is the target a managed service? Scrape it through the platform that operates it.
4. Will the new series appear on the application Overview? Only if an application owner uses that series to judge the API or the worker.
