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

# Resolve and validate FFmpeg before starting the bridge so a missing path cannot become a later stream 502.
if (-not [string]::IsNullOrWhiteSpace($env:HPNET_FFMPEG_PATH)) {
    if (-not (Test-Path -LiteralPath $env:HPNET_FFMPEG_PATH -PathType Leaf)) {
        throw "HPNET_FFMPEG_PATH does not point to a file: $env:HPNET_FFMPEG_PATH"
    }
} else {
    $ffmpegCommand = Get-Command ffmpeg.exe, ffmpeg -ErrorAction SilentlyContinue |
        Where-Object { $_.CommandType -eq 'Application' } |
        Select-Object -First 1
    if (-not $ffmpegCommand) {
        $ffmpegPath = & "$env:SystemRoot\System32\where.exe" ffmpeg.exe 2>$null | Select-Object -First 1
        if (-not $ffmpegPath) {
            $ffmpegPath = & "$env:SystemRoot\System32\where.exe" ffmpeg 2>$null | Select-Object -First 1
        }
        if ($ffmpegPath -and (Test-Path -LiteralPath $ffmpegPath -PathType Leaf)) {
            $ffmpegCommand = [pscustomobject]@{ Source = $ffmpegPath }
        }
    }
    if (-not $ffmpegCommand) {
        throw 'FFmpeg was not found. Set HPNET_FFMPEG_PATH in hpnet-bridge/.env to the full path of ffmpeg.exe.'
    }
    [Environment]::SetEnvironmentVariable('HPNET_FFMPEG_PATH', $ffmpegCommand.Source, 'Process')
}
Write-Host "HPNet bridge will use FFmpeg: $env:HPNET_FFMPEG_PATH"

dotnet run --project (Join-Path $PSScriptRoot 'hpnet-bridge.csproj') --configuration Release
