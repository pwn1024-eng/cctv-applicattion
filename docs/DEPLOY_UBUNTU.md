# Ubuntu server deployment

This is the supported production deployment for a single Ubuntu host: Docker Compose, Caddy (HTTPS), PostgreSQL, the FastAPI API and worker, the React UI, and MediaMTX. Keep one API replica; the audit-chain lock and rate limiters are process-local. This deployment does not support Hik-Partner Pro cloud (the supplied SDK worker is Windows-only).

## Before you start

- Ubuntu Server 22.04 or 24.04, a static public IP, and a DNS `A` record for a domain pointing to that IP. Use a VPN instead of exposing an installation to the public Internet if it is for private/LAN use.
- Docker Engine with the Compose v2 plugin, Git, and OpenSSL. The server must be able to reach the camera/NVR networks (normally through a site-to-site or client VPN); cameras do not need to be Internet-accessible.
- Allow inbound TCP 80 and 443 and UDP 8189 in the host/cloud firewall. Caddy uses 80/443 for ACME and HTTPS; UDP 8189 carries WebRTC. Do not expose PostgreSQL, the API, or MediaMTX's control/API ports. The compose file also publishes RTMP/RTSP/SRT ingest ports for push cameras (1935/TCP, 8554/TCP, 8890/UDP); block these at the firewall unless push ingest is deliberately required.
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
sh scripts/gen-secrets.sh
chmod 600 .env
editor .env
```

Set the following values in `.env` before starting. Do not commit `.env` or `secrets/`:

```dotenv
PUBLIC_HOST=cctv.example.com
SITE_ADDRESS=cctv.example.com
COOKIE_SECURE=true
CORS_ORIGINS=https://cctv.example.com
BOOTSTRAP_ADMIN_EMAIL=admin@example.com
BOOTSTRAP_ADMIN_PASSWORD=<unique-long-password>
SINGLE_USER_MODE=true
```

`PUBLIC_HOST` must be the public DNS name browsers use for WebRTC ICE. `SITE_ADDRESS` must be the same domain for Caddy automatic HTTPS. `COOKIE_SECURE=true` is required over HTTPS. `SINGLE_USER_MODE=true` continuously enforces one administrator account; set it to `false` if the application needs additional users. Keep the bootstrap email/password stable while single-user mode is on because they are applied on every start. Avoid shell-special characters in the password if entering it directly in dotenv format; use a password manager and carefully quote/escape dotenv values as needed.

Check the fully merged configuration, then build and start:

```bash
docker compose config -q
docker compose up -d --build
docker compose ps
docker compose logs --tail=100 proxy backend worker mediamtx db
```

If Docker reports `invalid pool request: Pool overlaps with other one on this address space`, the default `DEVICES_SUBNET=172.28.0.0/24` conflicts with a network already configured on that server. Inspect `ip route` and `docker network ls` / `docker network inspect <network>`; set `DEVICES_SUBNET` in `.env` to an unused private `/24` that does not overlap the server, LAN, VPN, camera networks, or Docker networks, then run `docker compose config -q` and `docker compose up -d --build` again. For example, `172.29.240.0/24` is only an example—verify that it is actually unused in your environment. No volume deletion or `docker compose down -v` is needed for this network-creation failure. If the simulator is used, allow the configured `DEVICES_SUBNET` in the simulator site's network list (not the old default).

Open `https://cctv.example.com`, sign in with the configured admin, then create a site/company and explicitly allow only the camera network CIDRs it needs. For an isolated Docker test with the simulated DVR, use `docker compose -f docker-compose.yml -f docker-compose.dev.yml up -d --build`; do not use that simulator in a real deployment.

## Firewall example

Docker-published ports can bypass some UFW policies depending on the Docker/UFW configuration. Apply equivalent rules in the cloud security group and host firewall, and verify from a different machine that only intended ports are reachable. Example for a server where SSH is on 22:

```bash
sudo ufw allow OpenSSH
sudo ufw allow 80/tcp
sudo ufw allow 443/tcp
sudo ufw allow 8189/udp
sudo ufw enable
sudo ufw status verbose
```

If push ingest is not used, deny 1935/tcp, 8554/tcp, and 8890/udp at the provider firewall. The compose file publishes them for the push-camera feature; remove those three `ports` entries from `mediamtx` and recreate the stack to ensure they are not published at all.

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
