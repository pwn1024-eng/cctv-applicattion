# Test cameras for a local (non-Docker) run - no hardware and no third-party feeds.
#
# The "cameras" are FFmpeg test patterns published by the project's own simulator
# (simulator/mediamtx.yml), i.e. streams you generate yourself. Nothing here connects
# to anyone else's camera.
#
#   scripts\dev-demo.ps1          download tools (first run), start simulator + media gateway,
#                                 and register the demo companies/cameras through the API
#   scripts\dev-demo.ps1 -Stop    stop the simulator and the media gateway
#   scripts\dev-demo.ps1 -PublicCams
#                                 additionally add real street cameras: Caltrans (California DOT) public
#                                 traffic cameras, published free of charge at https://cwwp2.dot.ca.gov
#                                 (conditions: https://dot.ca.gov/conditions-of-use). The simulator pulls
#                                 their public HLS streams and re-serves them as RTSP, so they are added
#                                 like any other camera. They are pulled only while the simulator runs.
#
# Start the backend first (cd backend; .venv\Scripts\python -m uvicorn app.main:app --port 9000).
param(
  [switch]$Stop,
  [switch]$PublicCams,
  [string]$Api = 'http://localhost:9000',
  [string]$DeviceIp = ''          # address the backend uses to reach the simulator; default: this PC's LAN address
)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$root = Split-Path $PSScriptRoot -Parent
$tools = Join-Path $root 'tools'
$pidFile = Join-Path $tools 'demo.pids'

$MEDIAMTX_URL = 'https://github.com/bluenviron/mediamtx/releases/download/v1.11.3/mediamtx_v1.11.3_windows_amd64.zip'
$FFMPEG_URL = 'https://github.com/GyanD/codexffmpeg/releases/download/7.1/ffmpeg-7.1-essentials_build.zip'
$SIM_PORT = 8554          # simulated recorder (RTSP)
$GATEWAY_RTSP_PORT = 8654 # media gateway's internal RTSP port, moved off 8554
# Caltrans District 4 public traffic cameras (-PublicCams). Current list and status:
# https://cwwp2.dot.ca.gov/data/d4/cctv/cctvStatusD04.json  (field streamingVideoURL)


function Stop-Demo {
  if (Test-Path $pidFile) {
    foreach ($id in Get-Content $pidFile) { Stop-Process -Id $id -Force -ErrorAction SilentlyContinue }
    Remove-Item $pidFile
  }
  # FFmpeg publishers started by the simulator
  Get-Process ffmpeg -ErrorAction SilentlyContinue | Where-Object { $_.Path -like "$tools*" } | Stop-Process -Force -ErrorAction SilentlyContinue
}

if ($Stop) { Stop-Demo; 'Simulator and media gateway stopped.'; return }

# ---- 1. tools (kept in ./tools, git-ignored) ----
New-Item -ItemType Directory -Force $tools | Out-Null
function Get-Tool([string]$exe, [string]$url) {
  $target = Join-Path $tools $exe
  if (Test-Path $target) { return }
  "Downloading $exe ..."
  $zip = Join-Path $tools "$exe.zip"
  $dir = Join-Path $tools "$exe.unzip"
  Invoke-WebRequest -Uri $url -OutFile $zip -UseBasicParsing
  Expand-Archive -Path $zip -DestinationPath $dir -Force
  Copy-Item (Get-ChildItem $dir -Recurse -Filter $exe | Select-Object -First 1).FullName $target
  Remove-Item $zip, $dir -Recurse -Force
}
Get-Tool 'mediamtx.exe' $MEDIAMTX_URL
Get-Tool 'ffmpeg.exe' $FFMPEG_URL

# ---- 2. simulator + gateway ----
Stop-Demo
# Gateway: the Docker configuration, pointed at the local backend and moved off the simulator's ports.
$gateway = (Get-Content (Join-Path $root 'mediamtx\mediamtx.yml') -Raw) `
  -replace 'http://backend:9000', "http://127.0.0.1:$(([uri]$Api).Port)" `
  -replace 'rtspAddress: :8554', "rtspAddress: :$GATEWAY_RTSP_PORT"
$gateway += "`nrtpAddress: :8010`nrtcpAddress: :8011`n"
Set-Content (Join-Path $tools 'gateway.yml') $gateway -Encoding ascii
Copy-Item (Join-Path $root 'simulator\mediamtx.yml') (Join-Path $tools 'simulator.yml') -Force
if ($PublicCams) {   # extra simulator paths that pull the public HLS streams (the file ends with its paths: section)
  $extra = ($PUBLIC_CAMS | ForEach-Object { "  $($_.path):`n    source: $($_.url)" }) -join "`n"
  Add-Content (Join-Path $tools 'simulator.yml') "`n$extra" -Encoding ascii
}

$env:PATH = "$tools;$env:PATH"   # the simulator and the gateway start ffmpeg by name
$pids = @()
foreach ($name in 'simulator', 'gateway') {
  $p = Start-Process -FilePath (Join-Path $tools 'mediamtx.exe') -ArgumentList "$name.yml" -WorkingDirectory $tools -WindowStyle Hidden -PassThru `
    -RedirectStandardOutput (Join-Path $tools "$name.log") -RedirectStandardError (Join-Path $tools "$name.err.log")
  $pids += $p.Id
}
Set-Content $pidFile $pids
"Simulator (RTSP :$SIM_PORT) and media gateway (WebRTC :8889, HLS :8888) started. Logs: tools\*.log"

# ---- 3. register the demo companies and cameras through the normal API ----
if (-not $DeviceIp) {
  # Loopback is always refused by the server's SSRF policy, so the simulator is reached on the LAN address.
  $route = Get-NetRoute -DestinationPrefix '0.0.0.0/0' -ErrorAction SilentlyContinue | Sort-Object RouteMetric | Select-Object -First 1
  if ($route) { $DeviceIp = (Get-NetIPAddress -InterfaceIndex $route.InterfaceIndex -AddressFamily IPv4 | Select-Object -First 1).IPAddress }
}
if (-not $DeviceIp) { throw 'Could not find a LAN address for this PC. Pass one with -DeviceIp.' }

$envFile = Join-Path $root 'backend\.env'
$cfg = @{}
if (Test-Path $envFile) { Get-Content $envFile | Where-Object { $_ -match '^\s*([A-Z_]+)=(.*)$' } | ForEach-Object { $cfg[$Matches[1]] = $Matches[2].Trim() } }
if (-not $cfg['BOOTSTRAP_ADMIN_PASSWORD']) { "backend\.env has no BOOTSTRAP_ADMIN_PASSWORD: sign in and add the cameras with the wizard (host $DeviceIp, port $SIM_PORT, user viewer, password viewer123, brand hint 'simulator')."; return }

function Invoke-Api([string]$method, [string]$path, $body = $null) {
  $req = @{ Method = $method; Uri = "$Api/api/v1$path"; Headers = $script:auth; TimeoutSec = 180 }
  if ($null -ne $body) { $req.Body = ($body | ConvertTo-Json -Depth 6); $req.ContentType = 'application/json' }
  Invoke-RestMethod @req | ForEach-Object { $_ }   # Windows PowerShell 5.1 returns a JSON list as one object; unroll it so the filters below see each item
}
$script:auth = @{}
try {
  $login = Invoke-Api 'POST' '/auth/login' @{ email = $cfg['BOOTSTRAP_ADMIN_EMAIL']; password = $cfg['BOOTSTRAP_ADMIN_PASSWORD'] }
} catch { "The backend at $Api is not reachable or the sign-in failed ($($_.Exception.Message)). Start it, then run this script again."; return }
$script:auth = @{ Authorization = "Bearer $($login.access_token)" }

$cidr = "$DeviceIp/32"
function Get-DemoSite([string]$name, [string]$address) {
  $site = Invoke-Api 'GET' '/sites' | Where-Object { $_.name -eq $name }
  if (-not $site) { return Invoke-Api 'POST' '/sites' @{ name = $name; address = $address; timezone = 'Asia/Kolkata'; allowed_cidrs = @($cidr) } }
  if ($site.allowed_cidrs -notcontains $cidr) {   # this PC's address changed since the last run
    $site = Invoke-Api 'PATCH' "/sites/$($site.id)" @{ name = $site.name; address = $site.address; timezone = $site.timezone; allowed_cidrs = @($cidr) }
  }
  $site
}
$hq = Get-DemoSite 'Demo HQ (test cameras)' 'Simulated 4-channel DVR'
$branch = Get-DemoSite 'Demo Branch (test cameras)' 'Simulated single cameras'

'Waiting for the simulated channels to come up ...'
Start-Sleep -Seconds 8
$device = @{ host = $DeviceIp; port = $SIM_PORT; username = 'viewer'; password = 'viewer123' }

# Devices registered under an old address are replaced.
foreach ($r in (Invoke-Api 'GET' '/recorders' | Where-Object { $_.site_id -eq $hq.id -and $_.host -ne $DeviceIp })) { Invoke-Api 'DELETE' "/recorders/$($r.id)" | Out-Null }
foreach ($c in (Invoke-Api 'GET' '/cameras' | Where-Object { $_.site_id -eq $branch.id -and $_.host -ne $DeviceIp })) { Invoke-Api 'DELETE' "/cameras/$($c.id)" | Out-Null }

if (-not (Invoke-Api 'GET' '/recorders' | Where-Object { $_.site_id -eq $hq.id })) {
  $channels = @(@{ channel_no = 1; name = 'HQ Entrance' }, @{ channel_no = 2; name = 'HQ Lobby' }, @{ channel_no = 3; name = 'HQ Parking' }, @{ channel_no = 4; name = 'HQ Warehouse' })
  $rec = Invoke-Api 'POST' '/recorders' ($device + @{ name = 'Demo DVR'; site_id = $hq.id; vendor_hint = 'simulator'; max_channels = 4; channels = $channels; max_concurrent_streams = 8 })
  "Added recorder 'Demo DVR' with $($rec.cameras.Count) channels."
}
$existing = Invoke-Api 'GET' '/cameras' | Where-Object { $_.site_id -eq $branch.id }
foreach ($cam in @(@{ name = 'Branch Reception'; path = '/ch1_main' }, @{ name = 'Branch Loading Bay'; path = '/ch2_main' })) {
  if ($existing | Where-Object { $_.name -eq $cam.name }) { continue }
  Invoke-Api 'POST' '/cameras' ($device + @{ name = $cam.name; site_id = $branch.id; rtsp_path = $cam.path }) | Out-Null
  "Added camera '$($cam.name)'."
}