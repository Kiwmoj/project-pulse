# Run the PULSE account server on this computer.
#
#   .\deploy\run-local-server.ps1
#
# Reads its settings from %USERPROFILE%\PulseServer\.env, which is outside
# this repository on purpose: it holds a real signing key, and a file that
# cannot be committed by accident is better than one that is merely ignored.
#
# This is not development mode. The signing key is real and unique to this
# machine, the interactive API browser is not served, and the emailed links
# are not readable over HTTP. Plain HTTP is allowed only because the address
# is 127.0.0.1, where the traffic never leaves the machine.
#
# Stop it with Ctrl-C. Your records are in the SQLite file beside the .env;
# copy that file somewhere safe and you have a backup.

$ErrorActionPreference = 'Stop'

$settingsFile = Join-Path $env:USERPROFILE 'PulseServer\.env'
if (-not (Test-Path $settingsFile)) {
    Write-Error "No settings at $settingsFile. See docs/deploying.md."
}

foreach ($line in Get-Content $settingsFile) {
    $trimmed = $line.Trim()
    if ($trimmed -eq '' -or $trimmed.StartsWith('#')) { continue }
    $name, $value = $trimmed -split '=', 2
    if ($name -and $value -ne $null) {
        Set-Item -Path "env:$($name.Trim())" -Value $value.Trim()
    }
}

$serverDir = Join-Path $PSScriptRoot '..\server' | Resolve-Path
Write-Host "Starting the PULSE account server from $serverDir" -ForegroundColor Green
Write-Host "Settings from $settingsFile" -ForegroundColor DarkGray
Write-Host ''

Push-Location $serverDir
try {
    python -m pulse_server
}
finally {
    Pop-Location
}
