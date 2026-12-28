# Ubuntu server deployment

This is the supported production deployment for a single Ubuntu host: Docker Compose, Caddy (HTTPS), PostgreSQL, the FastAPI API and worker, the React UI, and MediaMTX. Keep one API replica; the audit-chain lock and rate limiters are process-local. Hik-Partner Pro can be enabled with the optional Windows bridge described below.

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

### Hik-Partner Pro Windows bridge

The HPNet SDK is Windows-only. This bridge keeps the backend, UI, and MediaMTX on Ubuntu while a Windows PC runs the SDK worker. The Windows PC must stay awake, stay connected to Tailscale, and be able to reach Hik-Partner Pro. Install FFmpeg on Windows; either put `ffmpeg.exe` on `PATH` (`ffmpeg -version` should work) or set `HPNET_FFMPEG_PATH` in `hpnet-bridge/.env` to its full path. The Ubuntu server and Windows PC must be able to reach each other over Tailscale.

On the Windows PC, install the .NET 10 SDK/runtime, put the project and vendor SDK files on the PC, and publish the worker from PowerShell in the project folder:

```powershell
dotnet publish .\hpnet\hpnet-worker.csproj -c Release -r win-x64 --self-contained false -o .\hpnet\publish
Copy-Item .\hpnet-bridge\.env.example .\hpnet-bridge\.env
```

Edit `hpnet-bridge/.env`: use the published `hpnet-worker.exe`, the `HPNetSDK.dll` directory, AK/SK one-line file paths, and `https://apiiind.hik-partner.com/`. Set `HPNET_PUBLISH_HOST` to the Ubuntu server's Tailscale IPv4 (on Ubuntu: `tailscale ip -4`). Generate separate long random values for `HPNET_BRIDGE_TOKEN` and `HPNET_PUBLISH_TOKEN`; do not reuse an application password. Then start the bridge from PowerShell:

```powershell
Set-Location .\hpnet-bridge
.\run.ps1
```

If the PowerShell prompt already ends in `\hpnet-bridge>`, do not run `Set-Location .\hpnet-bridge` again; just run `.\run.ps1` from that prompt. The project-local `NuGet.Config` clears a stale Visual Studio fallback-package path and restores from nuget.org.

Keep that PowerShell process running. For startup after reboot, configure the bridge as a Windows service/task and ensure the service account can read the SDK and AK/SK files. Allow inbound TCP 8765 from only the Ubuntu server's Tailscale IP in Windows Firewall, for example in an elevated PowerShell window:

```powershell
New-NetFirewallRule -DisplayName 'HPNet bridge from CCTV server' -Direction Inbound -Protocol TCP -LocalPort 8765 -RemoteAddress <SERVER_TAILSCALE_IP> -Action Allow
```

Do not expose 8765 to the public Internet.

On Ubuntu, put the Windows PC's Tailscale IPv4 in `HPNET_BRIDGE_URL` as `http://<windows-tailscale-ip>:8765` in **both** the root `.env` and `backend/.env`. Put the exact `HPNET_BRIDGE_TOKEN` in both files. Put the exact `HPNET_PUBLISH_TOKEN` in `backend/.env`, and set `HPNET_PUBLISH_HOST` there to the Ubuntu server's Tailscale IPv4 and `HPNET_PUBLISH_PORT=18554`. These values must match those in the Windows bridge `.env`.

The remote worker publishes RTSP back to the Ubuntu server on host port 18554 (mapped to MediaMTX's 8554). Bind that port only to the Ubuntu Tailscale interface by putting the server's Tailscale IPv4 in root `.env` as `HPNET_SERVER_TAILSCALE_IP`, then start/rebuild with the HPNet Compose override:

```bash
docker compose -f docker-compose.yml -f docker-compose.hpnet.yml config -q
docker compose -f docker-compose.yml -f docker-compose.hpnet.yml up -d --build
```

Use both Compose files for later operations too. Permit TCP 18554 only from the Windows PC's Tailscale IP in the server firewall/tailnet policy. The application's normal public ports do not need to change. Check `http://<windows-tailscale-ip>:8765/health` from the Ubuntu server and inspect `docker compose logs --tail=100 backend mediamtx` while testing a Hik-Partner device. The bridge requires its bearer token; MediaMTX publish authentication accepts `HPNET_PUBLISH_TOKEN` only on enabled Hik-Partner paths.

#### Run the HPNet bridge as a Windows Docker container

The Windows server must have Docker configured for **Windows containers** and be compatible with the Windows Server Core LTSC 2022 base image in `hpnet-bridge/Dockerfile.windows`. The image contains the bridge, .NET worker, and repository HPNet SDK. FFmpeg and the AK/SK files are mounted from the Windows host rather than copied into the image.

On the Windows server, copy the project (including `hpnet/hikvision/lib/HPNetSDK`), install FFmpeg, and put the AK/SK files in a protected directory. From the project root, create the private Compose environment file:

```powershell
Copy-Item .\hpnet-bridge\.env.docker.example .\hpnet-bridge\.env.docker
```

Edit `hpnet-bridge/.env.docker` with the Windows server's Tailscale IP, absolute host paths to `ak.txt`, `sk.txt`, and `ffmpeg.exe`, the Ubuntu server's Tailscale IP, and the matching bridge/publish tokens from the Ubuntu configuration. Then build and start:

```powershell
docker info --format '{{.OSType}}'
docker compose --env-file .\hpnet-bridge\.env.docker -f .\docker-compose.hpnet-bridge.windows.yml config -q
docker compose --env-file .\hpnet-bridge\.env.docker -f .\docker-compose.hpnet-bridge.windows.yml up -d --build
docker compose --env-file .\hpnet-bridge\.env.docker -f .\docker-compose.hpnet-bridge.windows.yml ps
```

`docker info` must report `windows`. Allow inbound TCP 8765 on Windows Firewall only from the Ubuntu server's Tailscale IP; do not expose the bridge publicly. Confirm from Ubuntu with `curl http://<windows-tailscale-ip>:8765/health`, then open a Hik-Partner camera and inspect the bridge container logs. Keep using the same `--env-file` and Compose file for later operations. If the Windows Server/container image version is incompatible, change both Dockerfile base-image tags to a supported matching LTSC version before building.

### Public static IP (temporary HTTP)

For the current port-81 HTTP setup, set the project-root `.env` to `PUBLIC_HOST=49.207.184.81`, `HTTP_PORT=81`, and `SITE_ADDRESS=:80`; set `COOKIE_SECURE=false` and `CORS_ORIGINS=http://49.207.184.81:81` in `backend/.env`. Create router forwards: TCP 81 to the server LAN address on port 81, and UDP 8189 to that server on port 8189. Allow those ports in the host/provider firewall. Test from outside the office network (for example, a phone with Wi-Fi disabled) at `http://49.207.184.81:81`. Do not forward database, backend, or MediaMTX API ports. HTTP is unencrypted and exposes sign-in/session traffic; use Tailscale for private access or configure HTTPS on a domain before public use. Recreate MediaMTX after changing `PUBLIC_HOST`.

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
