# Futu OpenD deployment

This integration is quote-only. Do not configure a trade context or expose the API port publicly.

1. Download the **CentOS command-line** Futu OpenD archive from the official Futu OpenAPI download page and extract it to `/opt/futu-opend`.
2. Verify that `/opt/futu-opend/FutuOpenD` and `/opt/futu-opend/Appdata.dat` exist, then make the executable runnable.
3. Copy `aquant-futu-opend.service` to `/etc/systemd/system/`, run `systemctl daemon-reload`, and start `aquant-futu-opend` manually once to complete Futu's interactive login. Do not put a password in the unit file.
4. After a successful remembered login, enable it with `systemctl enable --now aquant-futu-opend`.
5. In the AQuant `.env`, set `FUTU_OPEND_HOST=host.docker.internal` and optionally `FUTU_OPEND_PORT=11111`, then rebuild and restart `aquant` and `aquant_api`.

The unit binds OpenD to `127.0.0.1`, so only local Docker containers that use the `host.docker.internal` gateway alias can reach it.
