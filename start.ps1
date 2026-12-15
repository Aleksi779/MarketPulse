$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$backendPath = Join-Path $root "backend"
$frontendPath = Join-Path $root "frontend"
$runtimePath = Join-Path $root ".runtime"
$envPath = Join-Path $root ".env"
$venvPython = Join-Path $backendPath ".venv\Scripts\python.exe"
$node = (Get-Command node -ErrorAction SilentlyContinue).Source

if (-not (Test-Path -LiteralPath $envPath)) { throw "Missing .env. Run setup.bat first." }
if (-not (Test-Path -LiteralPath $venvPython) -or -not (Test-Path -LiteralPath (Join-Path $frontendPath "node_modules"))) { throw "Dependencies are missing. Run setup.bat first." }
if (-not $node) { throw "Node.js was not found. Install Node.js 20.9+ (Node 22 recommended) and rerun setup.bat." }
$envText = [System.IO.File]::ReadAllText($envPath)
$supabaseMatch = [regex]::Match($envText, '(?m)^\s*SUPABASE_DATABASE_URL\s*=\s*([^\r\n]+)')
$databaseUri = if ($supabaseMatch.Success) { $supabaseMatch.Groups[1].Value.Trim().Trim('"').Trim("'") } else { "" }
if ([string]::IsNullOrWhiteSpace($databaseUri)) { throw "Add your Supabase PostgreSQL URI to SUPABASE_DATABASE_URL in .env, save the file, and run start.bat again." }
if ($databaseUri -notmatch '^(postgres|postgresql)(\+asyncpg)?://') { throw "SUPABASE_DATABASE_URL must be the PostgreSQL URI from Supabase Connect > Session pooler. It starts with postgresql:// (or postgres://), not https://." }
$secretMatch = [regex]::Match($envText, '(?m)^\s*SECRET_KEY\s*=\s*(.+)$')
if (-not $secretMatch.Success -or $secretMatch.Groups[1].Value.Trim().Length -lt 32 -or $secretMatch.Groups[1].Value -match '^replace-with-') { throw "SECRET_KEY is missing or too short. Run setup.bat to generate one." }
$apiListener = Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
if ($apiListener) { throw "Port 8000 is already in use. Stop the other service and try again." }
$webListener = Get-NetTCPConnection -LocalPort 3000 -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
if ($webListener) { throw "Port 3000 is already in use. Stop the other service and try again." }

New-Item -ItemType Directory -Path $runtimePath -Force | Out-Null
Write-Host "Applying Supabase database migrations..."
Push-Location $backendPath
try {
    & $venvPython (Join-Path $backendPath "migrate.py")
    if ($LASTEXITCODE -ne 0) { throw "Database migration failed. See the migration message above." }
} finally { Pop-Location }

$backendProcess = $null
$frontendProcess = $null
try {
    $backendProcess = Start-Process -FilePath $venvPython -ArgumentList @("-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8000") -WorkingDirectory $backendPath -PassThru -WindowStyle Hidden -RedirectStandardOutput (Join-Path $runtimePath "backend.log") -RedirectStandardError (Join-Path $runtimePath "backend-error.log")
    $nextCli = Join-Path $frontendPath "node_modules\next\dist\bin\next"
    $frontendProcess = Start-Process -FilePath $node -ArgumentList @($nextCli, "dev", "--hostname", "127.0.0.1", "--port", "3000") -WorkingDirectory $frontendPath -PassThru -WindowStyle Hidden -RedirectStandardOutput (Join-Path $runtimePath "frontend.log") -RedirectStandardError (Join-Path $runtimePath "frontend-error.log")
    @{ backend = $backendProcess.Id; frontend = $frontendProcess.Id } | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $runtimePath "processes.json") -Encoding utf8

    $ready = $false
    for ($attempt = 0; $attempt -lt 60; $attempt++) {
        if ($backendProcess.HasExited) { throw "Backend did not start. Read .runtime\backend-error.log." }
        if ($frontendProcess.HasExited) { throw "Dashboard did not start. Read .runtime\frontend-error.log." }
        try {
            $apiResponse = Invoke-WebRequest -Uri "http://127.0.0.1:8000/health" -TimeoutSec 2 -UseBasicParsing
            $webResponse = Invoke-WebRequest -Uri "http://127.0.0.1:3000" -TimeoutSec 2 -UseBasicParsing
            if ($apiResponse.StatusCode -eq 200 -and $webResponse.StatusCode -eq 200) { $ready = $true; break }
        } catch { }
        Start-Sleep -Seconds 1
    }
    if (-not $ready) { throw "Startup timed out. Check the logs in .runtime." }
    Write-Host "MarketPulse is running at http://localhost:3000"
    Write-Host "API documentation: http://localhost:8000/docs"
    Write-Host "Run stop.bat when you are finished. Logs are saved in .runtime."
    Start-Process -FilePath "http://localhost:3000"
} catch {
    foreach ($process in @($frontendProcess, $backendProcess)) { if ($process -and -not $process.HasExited) { Stop-Process -Id $process.Id -Force -ErrorAction SilentlyContinue } }
    Remove-Item -LiteralPath (Join-Path $runtimePath "processes.json") -Force -ErrorAction SilentlyContinue
    throw
}
