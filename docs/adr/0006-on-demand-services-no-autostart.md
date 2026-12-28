# ADR 0006 — Services are explicitly started and never boot-enabled

- **Status:** Accepted
- **Date:** 2026-12-28
- **Context:** Developers run the stack on different laptops, and a shared server
  may host other workloads. An always-on gateway or a restart policy could start
  inference, billable providers or background workers after a reboot without an
  operator present.
- **Decision:** Every Compose service uses `restart: "no"`, including the optional
  Ollama service. The supplied systemd unit intentionally has no `[Install]`
  section, so `systemctl enable` cannot wire it into a boot target. Operators
  start the unit or Compose project explicitly. The gateway binds to loopback by
  default; Compose publishes only `127.0.0.1` ports.
- **Consequences:** A server reboot leaves the application down until an
  operator starts it. This is the intended safety property. The on-demand unit
  is optional; `docker compose up -d` and `docker compose down` remain the
  primary interface.
