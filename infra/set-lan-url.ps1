param([string]$AdapterName = '')
$ErrorActionPreference = 'Stop'
$projectPath = Split-Path $PSScriptRoot -Parent
$envPath = Join-Path $projectPath '.env'
if (-not (Test-Path -LiteralPath $envPath)) { throw 'Create .env from .env.example first.' }
$adapters = @(Get-NetAdapter -Physical | Where-Object {
    $_.Status -eq 'Up' -and (($AdapterName -and $_.Name -eq $AdapterName) -or
        (-not $AdapterName -and $_.InterfaceDescription -match 'Wireless|Wi-Fi|802.11'))
})
if ($adapters.Count -ne 1) { throw 'Choose one active Wi-Fi adapter using -AdapterName.' }
$addresses = @(Get-NetIPAddress -InterfaceIndex $adapters[0].ifIndex -AddressFamily IPv4 | Where-Object {
    $_.IPAddress -notlike '169.254.*' -and $_.AddressState -eq 'Preferred'
})
if ($addresses.Count -ne 1) { throw 'The selected adapter needs one usable IPv4 address.' }
$content = [IO.File]::ReadAllText($envPath)
$port = 8080
$match = [regex]::Match($content, '(?m)^FRONTEND_PORT\s*=\s*(\d+)\s*$')
if ($match.Success) { $port = [int]$match.Groups[1].Value }
if ($port -lt 1 -or $port -gt 65535) { throw 'FRONTEND_PORT must be a valid TCP port.' }
$origin = 'http://{0}:{1}' -f $addresses[0].IPAddress, $port
$line = 'APPLICATION_BASE_URL=' + $origin
if ([regex]::IsMatch($content, '(?m)^APPLICATION_BASE_URL\s*=')) {
    $content = [regex]::Replace($content, '(?m)^APPLICATION_BASE_URL\s*=[^\r\n]*', $line)
} else { $content = $content.TrimEnd() + [Environment]::NewLine + $line + [Environment]::NewLine }
[IO.File]::WriteAllText($envPath, $content, [Text.UTF8Encoding]::new($false))
Write-Output ('Application and interview links: ' + $origin)
Write-Output 'Reload settings with: docker compose up -d --no-deps --force-recreate backend worker'
