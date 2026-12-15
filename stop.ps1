$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$runtimePath = Join-Path $root ".runtime"
$processFile = Join-Path $runtimePath "processes.json"
if (-not (Test-Path -LiteralPath $processFile)) { Write-Host "MarketPulse is not running (no process record found)."; exit 0 }
$processIds = Get-Content -LiteralPath $processFile -Raw | ConvertFrom-Json
foreach ($processId in @($processIds.frontend, $processIds.backend)) {
    if (-not $processId) { continue }
    $process = Get-Process -Id ([int]$processId) -ErrorAction SilentlyContinue
    if ($process -and $process.ProcessName -in @("node", "python")) { Stop-Process -Id $process.Id -Force -ErrorAction SilentlyContinue }
}
Remove-Item -LiteralPath $processFile -Force -ErrorAction SilentlyContinue
Write-Host "MarketPulse has been stopped. Your Supabase data remains saved." 
