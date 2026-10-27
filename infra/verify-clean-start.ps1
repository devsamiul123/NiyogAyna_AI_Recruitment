param([switch]$Keep, [switch]$NoCache)
$ErrorActionPreference = 'Stop'
$repoRoot = Split-Path $PSScriptRoot -Parent
Set-Location -LiteralPath $repoRoot
if (-not (Get-Command docker -ErrorAction SilentlyContinue)) { throw 'Install and start Docker with Compose v2 before running this check.' }
& docker info --format '{{.ServerVersion}}'
if ($LASTEXITCODE -ne 0) { throw 'The Docker daemon is unavailable.' }
$project = 'niyogayna-check-' + [guid]::NewGuid().ToString('N').Substring(0, 12)
if ($project -notmatch '^niyogayna-check-[a-f0-9]{12}$') { throw 'Invalid isolated project name.' }
$directory = Join-Path $repoRoot '.qa'
New-Item -ItemType Directory -Force -Path $directory | Out-Null
$environmentFile = Join-Path $directory ($project + '.env')
$overrideFile = Join-Path $directory ($project + '.yaml')
$password = [guid]::NewGuid().ToString('N') + [guid]::NewGuid().ToString('N')
$utf8 = New-Object System.Text.UTF8Encoding($false)
[IO.File]::WriteAllText($environmentFile, "POSTGRES_PASSWORD=$password`nOLLAMA_PULL_MODELS=false`n", $utf8)
$override = @"
services:
  db:
    image: ${project}-db
    ports: !override
      - "127.0.0.1::5432"
    environment:
      POSTGRES_DB: niyogayna_check
      POSTGRES_USER: niyogayna_check
      POSTGRES_PASSWORD: $password
  backend:
    image: ${project}-backend
    ports: !override
      - "127.0.0.1::8000"
    environment: &check_environment
      POSTGRES_DB: niyogayna_check
      POSTGRES_USER: niyogayna_check
      POSTGRES_PASSWORD: $password
      GEMINI_API_KEY: ""
      MISTRAL_API_KEY: ""
      GROQ_API_KEY: ""
      OPENROUTER_API_KEY: ""
      CLOUDFLARE_API_TOKEN: ""
      BLOGGER_CLIENT_SECRET: ""
      BLOGGER_REFRESH_TOKEN: ""
      GOOGLE_DRIVE_CLIENT_SECRET: ""
      GOOGLE_DRIVE_REFRESH_TOKEN: ""
      BLUESKY_APP_PASSWORD: ""
      SMTP_PASSWORD: ""
      ASSEMBLYAI_API_KEY: ""
      LIVEKIT_API_KEY: ""
      LIVEKIT_API_SECRET: ""
      QUICK_TUNNEL_ENABLED: "false"
  worker:
    image: ${project}-backend
    environment: *check_environment
  frontend:
    image: ${project}-frontend
    ports: !override
      - "127.0.0.1::80"
"@
[IO.File]::WriteAllText($overrideFile, $override, $utf8)
$composeArgs = @('compose', '--env-file', $environmentFile, '-f', 'compose.yaml', '-f', $overrideFile, '-p', $project)
try {
    & docker @composeArgs config --quiet
    if ($LASTEXITCODE -ne 0) { throw 'Compose configuration failed. The check requires Compose 2.24.4+ for port overrides.' }
    $buildArgs = @('build')
    if ($NoCache) { $buildArgs += @('--no-cache', '--pull') }
    & docker @composeArgs @buildArgs
    if ($LASTEXITCODE -ne 0) { throw 'Image build failed.' }
    & docker @composeArgs up -d --wait --wait-timeout 240
    if ($LASTEXITCODE -ne 0) { throw 'Isolated startup failed. Inspect the isolated project logs locally.' }
    $address = (& docker @composeArgs port frontend 80).Trim()
    $response = Invoke-WebRequest -UseBasicParsing -Uri ("http://" + $address + '/health')
    if ($response.StatusCode -ne 200) { throw 'Frontend health check failed.' }
    Write-Output "Isolated services healthy: $project. Frontend: http://$address"
    & docker @composeArgs exec -T backend alembic current
    if ($LASTEXITCODE -ne 0) { throw 'Migration check failed.' }
    & docker @composeArgs exec -T db psql -U niyogayna_check -d niyogayna_check -v ON_ERROR_STOP=1 -c "CREATE TABLE delivery_restart_probe (value text); INSERT INTO delivery_restart_probe VALUES ('fictional');"
    if ($LASTEXITCODE -ne 0) { throw 'Database persistence probe could not be written.' }
    & docker @composeArgs exec -T backend python -c "from pathlib import Path; Path('/app/data/cvs/.delivery-probe').write_text('fictional')"
    if ($LASTEXITCODE -ne 0) { throw 'File persistence probe could not be written.' }
    & docker @composeArgs restart db
    if ($LASTEXITCODE -ne 0) { throw 'Database restart failed.' }
    & docker @composeArgs up -d --wait --wait-timeout 120 db
    if ($LASTEXITCODE -ne 0) { throw 'Database did not recover.' }
    & docker @composeArgs restart backend worker
    if ($LASTEXITCODE -ne 0) { throw 'Application restart failed.' }
    & docker @composeArgs up -d --wait --wait-timeout 120
    if ($LASTEXITCODE -ne 0) { throw 'Application did not recover.' }
    $marker = (& docker @composeArgs exec -T db psql -U niyogayna_check -d niyogayna_check -At -c "SELECT value FROM delivery_restart_probe").Trim()
    if ($LASTEXITCODE -ne 0 -or $marker -ne 'fictional') { throw 'Database persistence check failed.' }
    & docker @composeArgs exec -T backend python -c "from pathlib import Path; assert Path('/app/data/cvs/.delivery-probe').read_text() == 'fictional'"
    if ($LASTEXITCODE -ne 0) { throw 'File persistence check failed.' }
    Write-Output 'Database and private-file markers survived service restarts.'
} finally {
    if (-not $Keep) {
        & docker @composeArgs down --volumes --remove-orphans
        if ($LASTEXITCODE -eq 0) {
            Remove-Item -LiteralPath $environmentFile, $overrideFile -Force
        }
    } else {
        Write-Output "Kept isolated project $project. Its private Compose files are in .qa. Remove only this project's volumes when finished."
    }
}
