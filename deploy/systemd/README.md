# On-demand systemd unit

The `fallback-verdict.service` unit is provided for operators who want a single
command for starting and stopping the Compose project. It deliberately has no
`[Install]` section, so `systemctl enable` refuses to wire it into the boot
target. Containers are started only by an explicit `systemctl start` or
`docker compose up -d`.

The Compose file also sets `restart: "no"` on every service. Docker therefore
does not restart the gateway, worker, or optional Ollama container after a
daemon restart or host reboot.

See the Wiki Operations page for key revocation, rollback and restore steps.
