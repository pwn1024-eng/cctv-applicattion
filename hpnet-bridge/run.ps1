$ErrorActionPreference = 'Stop'
$configPath = Join-Path $PSScriptRoot '.env'
if (-not (Test-Path -LiteralPath $configPath)) {
    throw "Create hpnet-bridge/.env from .env.example and fill in the paths and secrets first."
}

Get-Content -LiteralPath $configPath | ForEach-Object {
    $line = $_.Trim()
    if ($line -and -not $line.StartsWith('#')) {
        $separator = $line.IndexOf('=')
        if ($separator -gt 0) {
            $name = $line.Substring(0, $separator).Trim()
            $value = $line.Substring($separator + 1).Trim().Trim('"')
            [Environment]::SetEnvironmentVariable($name, $value, 'Process')
        }
    }
}

# Resolve FFmpeg now so the child worker gets a stable absolute path even if the bridge
# was started before PATH was refreshed, or the SDK directory is its working directory.
if ([string]::IsNullOrWhiteSpace($env:HPNET_FFMPEG_PATH)) {
    $ffmpegCommand = Get-Command ffmpeg.exe, ffmpeg -ErrorAction SilentlyContinue |
        Where-Object { $_.CommandType -eq 'Application' } |
        Select-Object -First 1
    if ($ffmpegCommand) {
        [Environment]::SetEnvironmentVariable('HPNET_FFMPEG_PATH', $ffmpegCommand.Source, 'Process')
        Write-Host "Using FFmpeg: $($ffmpegCommand.Source)"
    }
}

dotnet run --project (Join-Path $PSScriptRoot 'hpnet-bridge.csproj') --configuration Release
