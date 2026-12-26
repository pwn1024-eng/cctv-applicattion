# Creates ./secrets/{master_key,jwt_secret,db_password} for docker compose. Existing files are kept.
$dir = Join-Path (Split-Path $PSScriptRoot -Parent) "secrets"
New-Item -ItemType Directory -Force $dir | Out-Null

function New-RandomBase64([int]$bytes) {
    $buffer = New-Object byte[] $bytes
    [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($buffer)
    return [Convert]::ToBase64String($buffer)
}

$files = @{
    "master_key"  = { New-RandomBase64 32 }                                   # AES-256 key-encryption key
    "jwt_secret"  = { New-RandomBase64 48 }
    "db_password" = { (New-RandomBase64 24) -replace '[^A-Za-z0-9]', '' }      # URL-safe
}
foreach ($name in $files.Keys) {
    $path = Join-Path $dir $name
    if (Test-Path $path) { Write-Output "kept     $name"; continue }
    [System.IO.File]::WriteAllText($path, (& $files[$name]))                  # no BOM, no trailing newline
    Write-Output "created  $name"
}
Write-Output "Back up secrets/master_key safely: without it stored device credentials cannot be decrypted."
