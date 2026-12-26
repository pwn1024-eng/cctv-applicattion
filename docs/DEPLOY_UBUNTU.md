# Ubuntu server deployment

This is the supported production deployment for a single Ubuntu host: Docker Compose, Caddy (HTTPS), PostgreSQL, the FastAPI API and worker, the React UI, and MediaMTX. Keep one API replica; the audit-chain lock and rate limiters are process-local. This deployment does not support Hik-Partner Pro cloud (the supplied SDK worker is Windows-only).

## Before you start

- Ubuntu Server 22.04 or 24.04, a static public IP, and a DNS `A` record for a domain pointing to that IP. Use a VPN instead of exposing an installation to the public Internet if it is for private/LAN use.
- Docker Engine with the Compose v2 plugin, Git, and OpenSSL. The server must be able to reach the camera/NVR networks (normally through a site-to-site or client VPN); cameras do not need to be Internet-accessible.
- Allow inbound TCP 81 and UDP 8189 in the host/cloud firewall for the default HTTP deployment; UDP 8189 carries WebRTC. HTTPS is optional and requires host TCP 443 to be available. Do not expose PostgreSQL, the API, or MediaMTX's control/API ports. RTMP/RTSP/SRT push-ingest ports are not published by default.
- Size CPU, memory, and storage for the number and codecs of cameras. H.265/MJPEG conversion is CPU-heavy. Recording staging and local recording storage can grow significantly; plan disk capacity and off-host backups.

## Install Docker (Ubuntu)

Use Docker's official Ubuntu repository and install the Compose plugin. Run as a sudo-capable user:

```bash
sudo apt-get update
sudo apt-get install -y ca-certificates curl git openssl
sudo install -m 0755 -d /etc/apt/keyrings
sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
sudo chmod a+r /etc/apt/keyrings/docker.asc
UBUNTU_CODENAME=$(. /etc/os-release && printf '%s' "$VERSION_CODENAME")
echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu $UBUNTU_CODENAME stable" | sudo tee /etc/apt/sources.list.d/docker.list >/dev/null
sudo apt-get update
sudo apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
sudo systemctl enable --now docker
sudo docker version
sudo docker compose version
```

## Configure and launch

```bash
git clone <your-repository-url> cctv-platform
cd cctv-platform
cp .env.example .env
cp .env.example backend/.env
sh scripts/gen-secrets.sh
chmod 600 .env backend/.env
editor .env
editor backend/.env
```

Compose reads the project-root `.env` for `${...}` substitutions; backend and worker read `backend/.env` for application settings. Set the following values in the root `.env`:

```dotenv
PUBLIC_HOST=cctv.example.com
SITE_ADDRESS=cctv.example.com
HTTP_PORT=81
```

Set application values in `backend/.env`:

```dotenv
COOKIE_SECURE=true
CORS_ORIGINS=https://cctv.example.com
BOOTSTRAP_ADMIN_EMAIL=admin@example.com
BOOTSTRAP_ADMIN_PASSWORD=<unique-long-password>
SINGLE_USER_MODE=true
```

Do not commit either `.env`, `backend/.env`, or `secrets/`. `PUBLIC_HOST` must be the address browsers use for WebRTC ICE. `SITE_ADDRESS` must be the same domain for Caddy automatic HTTPS. `COOKIE_SECURE=true` is required over HTTPS. `SINGLE_USER_MODE=true` continuously enforces one administrator account; set it to `false` if the application needs additional users. Keep the bootstrap email/password stable while single-user mode is on because they are applied on every start. Avoid shell-special characters in the password if entering it directly in dotenv format; use a password manager and carefully quote/escape dotenv values as needed.

For a temporary HTTP-only run, set `SITE_ADDRESS=:80` in the root `.env` and `COOKIE_SECURE=false` in `backend/.env` (keep `HTTP_PORT=81`). Check the configuration, then build and start:

```bash
docker compose config -q
docker compose up -d --build
docker compose ps
docker compose logs --tail=100 proxy backend worker mediamtx db
```

The `devices` network uses Docker's automatic IP address allocation to avoid the fixed-subnet collision common on hosts with existing Docker networks. If Docker still reports `invalid pool request: Pool overlaps with other one on this address space`, inspect `ip -4 route` and `docker network ls` / `docker network inspect <network>`; the Docker daemon's configured address pools may overlap an existing network. Correct the daemon's address-pool configuration to an unused private range after checking host, LAN, VPN, and camera routes, then retry `docker compose up -d --build`. No volume deletion or `docker compose down -v` is needed for this network-creation failure. For the simulator, inspect the generated `*_devices` network subnet and allow that subnet in the simulator site's network list.

If startup says a bind source such as `secrets/db_password` does not exist, generate the Compose secrets from the project root and retry. If the backend logs `PermissionError` reading `/run/secrets/db_password`, check the container GID and resolved host secret paths, then grant that GID read access to the secret files:

```bash
APP_GID="$(docker compose run --rm --no-deps backend id -g)"
docker compose config | grep -A20 '^secrets:'
ls -ln secrets/db_password
sudo chgrp "$APP_GID" secrets/db_password secrets/master_key secrets/jwt_secret
sudo chmod 0440 secrets/db_password secrets/master_key secrets/jwt_secret
docker compose up -d --force-recreate backend worker
docker compose ps
curl -i http://127.0.0.1:81/api/v1/health
```

Open `http://<server-ip>:81`, sign in with the configured admin, then create a site/company and explicitly allow only the camera network CIDRs it needs. To enable HTTPS later when host port 443 is available, set `SITE_ADDRESS` to the DNS name, set `COOKIE_SECURE=true`, and start with `docker compose -f docker-compose.yml -f docker-compose.https.yml up -d --build`. Keep using both `-f` files for later Compose operations. For an isolated Docker test with the simulated DVR, use `docker compose -f docker-compose.yml -f docker-compose.dev.yml up -d --build`; do not use that simulator in a real deployment.

If a camera tile stays on **Reconnecting**, run the device connection test in the UI and confirm the camera is reachable from the server. `PUBLIC_HOST` must be the Ubuntu server's address as seen by the viewer's browser (not the camera address); for a viewer on the same LAN this is the server's LAN IP, and for Internet viewers it is the public DNS/IP. Allow inbound UDP 8189 to the server for WebRTC. Then inspect `docker compose logs --since=5m backend mediamtx` while opening the camera. A CIDR allowlist entry authorizes the camera target but does not create a network route to it.

The MediaMTX image is built from `mediamtx/Dockerfile`. It includes Python 3.11 and the Accuvision P6S worker because MediaMTX runs that worker for P6S camera paths; using only the upstream MediaMTX image causes `python3.11: no such file or directory` and those streams will never publish. Rebuild after changing this Dockerfile or the P6S worker:

```bash
docker compose build mediamtx
docker compose up -d --force-recreate mediamtx
```

### Tailscale viewers

When viewers connect over Tailscale, use the Ubuntu server's Tailscale IPv4 address for `PUBLIC_HOST` (get it on the server with `tailscale ip -4`), not the DVR address. The server can keep pulling the DVR from its office-LAN address, e.g. `192.168.0.251`; its site policy should allow `192.168.0.251/32` or the intended camera subnet. Ensure the viewer can reach UDP 8189 on the server over Tailscale and that host firewall / tailnet policy permits it. After changing `PUBLIC_HOST` in the project-root `.env`, restart MediaMTX with `docker compose up -d --force-recreate mediamtx`.

## Firewall example

Docker-published ports can bypass some UFW policies depending on the Docker/UFW configuration. Apply equivalent rules in the cloud security group and host firewall, and verify from a different machine that only intended ports are reachable. Example for a server where SSH is on 22:

```bash
sudo ufw allow OpenSSH
sudo ufw allow 81/tcp
sudo ufw allow 8189/udp
sudo ufw enable
sudo ufw status verbose
```

When enabling HTTPS with the optional override, also allow TCP 443: `sudo ufw allow 443/tcp`.

If you use push cameras, open the relevant inbound ports at the provider firewall and start the optional push override (it publishes RTMP 1935/TCP, RTSP 8554/TCP, and SRT 8890/UDP):

```bash
docker compose -f docker-compose.yml -f docker-compose.push.yml up -d
```

The default `docker compose up -d --build` does not publish these optional ports, so another service using one of them will not block normal startup.

## Operations

```bash
docker compose ps
docker compose logs -f --tail=200
docker compose pull
docker compose up -d --build
```

Schedule maintenance and take backups before upgrades. For a consistent database backup, stop application writers briefly, dump PostgreSQL, then restart:

```bash
docker compose stop backend worker
docker compose exec -T db pg_dump -U cctv -Fc cctv > cctv-$(date -u +%F).dump
docker compose start backend worker
```

Back up the dump together with `secrets/master_key`, `secrets/jwt_secret`, `secrets/db_password`, and the `appdata`, `recordings`, and `recordings_store` volumes (or their actual bind-mounted locations). Store backups encrypted and off-host. Losing `master_key` makes saved device credentials unrecoverable. Test restore into a separate host/stack before relying on backups. A PostgreSQL dump alone does not include recordings or custom profiles.

To stop without deleting data: `docker compose down`. Do not use `docker compose down -v` unless intentionally deleting the database and recording volumes. To inspect failures use `docker compose logs <service>` and `docker compose config`; do not paste logs or `.env` publicly because logs/configuration may contain sensitive operational details.

## Deployment alternatives

The Compose stack is the maintained deployment method and is suitable for Ubuntu VPS, bare-metal, and private Ubuntu hosts. For a private network, use a private DNS name and an internal CA/reverse proxy or VPN; do not set an unreachable public hostname and expect automatic certificates. Running the API/UI/media services directly under systemd is not maintained or equivalent: it requires separately managing PostgreSQL, MediaMTX, FFmpeg, the frontend build, TLS proxying, shared recording permissions, and restart ordering. Kubernetes/multi-node deployment is also not supported (in particular, process-local API controls make API replicas unsafe).
