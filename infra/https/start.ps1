param(
    [Parameter(Mandatory = $true)]
    [ValidatePattern('^[a-zA-Z0-9][a-zA-Z0-9.-]*$')]
    [string]$LanHost,
    [ValidateRange(1, 65535)]
    [int]$Port = 8443
)

$ErrorActionPreference = 'Stop'
$projectDirectory = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '../..'))
$certificateDirectory = Join-Path $projectDirectory '.qa/https'
Push-Location $projectDirectory
$previousHost = $env:INTERVIEW_HTTPS_HOST
$previousPort = $env:INTERVIEW_HTTPS_PORT
try {
    $env:INTERVIEW_HTTPS_HOST = $LanHost
    $env:INTERVIEW_HTTPS_PORT = [string]$Port
    docker compose --profile https up -d --build --wait
    if ($LASTEXITCODE -ne 0) { throw 'HTTPS startup failed.' }
    New-Item -ItemType Directory -Force -Path $certificateDirectory | Out-Null
    docker compose cp 'https:/data/caddy/pki/authorities/local/root.crt' (Join-Path $certificateDirectory 'caddy-root.crt')
    if ($LASTEXITCODE -ne 0) { throw 'Could not export the public root certificate.' }
    Write-Output "Open https://${LanHost}:${Port} on both devices."
    Write-Output "Trust the public certificate at $certificateDirectory/caddy-root.crt on each device first. See README for instructions."
    Write-Output 'Set INTERVIEW_HTTPS_HOST and INTERVIEW_HTTPS_PORT in .env to retain this address for future Compose runs.'
} finally {
    $env:INTERVIEW_HTTPS_HOST = $previousHost
    $env:INTERVIEW_HTTPS_PORT = $previousPort
    Pop-Location
}
