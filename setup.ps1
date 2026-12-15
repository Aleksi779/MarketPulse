$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$envPath = Join-Path $root ".env"
$backendPath = Join-Path $root "backend"
$frontendPath = Join-Path $root "frontend"
$venvPython = Join-Path $backendPath ".venv\Scripts\python.exe"

Push-Location $root
try {
    $pythonLauncher = Get-Command py -ErrorAction SilentlyContinue
    if (-not $pythonLauncher) { throw "Python 3.12+ is required. Install Python from python.org and enable the py launcher." }
    $versionText = (& py -3 -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')").Trim()
    if ($LASTEXITCODE -ne 0 -or [version]$versionText -lt [version]"3.12") { throw "Python 3.12 or newer is required. Detected: $versionText" }

    $nodeCommand = Get-Command node -ErrorAction SilentlyContinue
    $npmCommand = Get-Command npm.cmd -ErrorAction SilentlyContinue
    if (-not $nodeCommand -or -not $npmCommand) { throw "Node.js 20.9+ (Node 22 recommended) and npm are required. Install the Node.js LTS release, then reopen this window." }

    if (-not (Test-Path -LiteralPath $envPath)) { Copy-Item -LiteralPath (Join-Path $root ".env.example") -Destination $envPath }
    $envText = [System.IO.File]::ReadAllText($envPath)
    $secretMatch = [regex]::Match($envText, '(?m)^SECRET_KEY=(.*)$')
    if (-not $secretMatch.Success -or $secretMatch.Groups[1].Value.Trim().Length -lt 32 -or $secretMatch.Groups[1].Value -match '^replace-with-') {
        $generatedSecret = (& py -3 -c "import secrets; print(secrets.token_urlsafe(48))").Trim()
        if ($secretMatch.Success) {
            $envText = [regex]::Replace($envText, '(?m)^SECRET_KEY=.*$', "SECRET_KEY=$generatedSecret")
        } else {
            $envText += "`r`nSECRET_KEY=$generatedSecret`r`n"
        }
        [System.IO.File]::WriteAllText($envPath, $envText, [System.Text.UTF8Encoding]::new($false))
        Write-Host "Generated a private SECRET_KEY in .env."
    }

    if (-not (Test-Path -LiteralPath $venvPython)) {
        Write-Host "Creating the Python environment..."
        & py -3 -m venv (Join-Path $backendPath ".venv")
        if ($LASTEXITCODE -ne 0) { throw "Could not create the Python environment." }
    }
    Write-Host "Installing backend packages..."
    & $venvPython -m pip install --upgrade pip
    if ($LASTEXITCODE -ne 0) { throw "Could not update pip." }
    & $venvPython -m pip install -r (Join-Path $backendPath "requirements.txt")
    if ($LASTEXITCODE -ne 0) { throw "Backend package installation failed." }

    Write-Host "Installing dashboard packages..."
    Push-Location $frontendPath
    try {
        & npm.cmd ci
        if ($LASTEXITCODE -ne 0) { throw "Dashboard package installation failed." }
    } finally { Pop-Location }

    Write-Host "Setup is complete. Add your Supabase Session pooler URI to SUPABASE_DATABASE_URL in .env."
    Write-Host "Optional: add GEMINI_API_KEY and TELEGRAM_BOT_TOKEN."
    Start-Process -FilePath "notepad.exe" -ArgumentList @($envPath)
} finally { Pop-Location }
