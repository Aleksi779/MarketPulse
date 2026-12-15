param(
    [string]$DesktopProjectPath = (Join-Path ([Environment]::GetFolderPath("DesktopDirectory")) "MarketPulse")
)

$ErrorActionPreference = "Stop"
$sourceDirectory = (Resolve-Path (Join-Path $PSScriptRoot "backend\alembic\versions")).Path
$targetDirectory = Join-Path $DesktopProjectPath "backend\alembic\versions"
if (-not (Test-Path -LiteralPath (Join-Path $DesktopProjectPath "start.ps1")) -or
    -not (Test-Path -LiteralPath $targetDirectory)) {
    Write-Host "Desktop MarketPulse copy was not found. Migration sync skipped."
    return
}
$targetDirectory = (Resolve-Path -LiteralPath $targetDirectory).Path
if ($sourceDirectory -eq $targetDirectory) { return }

function Read-NormalizedMigration([string]$Path) {
    return [IO.File]::ReadAllText($Path).Replace("`r`n", "`n")
}

$sourceFiles = @(Get-ChildItem -LiteralPath $sourceDirectory -File -Filter "*.py")
$targetFiles = @(Get-ChildItem -LiteralPath $targetDirectory -File -Filter "*.py")
$sourceNames = @($sourceFiles | ForEach-Object { $_.Name })
foreach ($file in $targetFiles) {
    if ($file.Name -notin $sourceNames) {
        throw "Desktop has a migration absent from this release: $($file.Name). Sync stopped."
    }
}
foreach ($file in $sourceFiles) {
    $target = Join-Path $targetDirectory $file.Name
    if ((Test-Path -LiteralPath $target) -and
        (Read-NormalizedMigration $file.FullName) -cne (Read-NormalizedMigration $target)) {
        throw "Migration contents differ: $($file.Name). Sync stopped."
    }
}
foreach ($file in $sourceFiles) {
    $target = Join-Path $targetDirectory $file.Name
    if (-not (Test-Path -LiteralPath $target)) {
        Copy-Item -LiteralPath $file.FullName -Destination $target -ErrorAction Stop
        Write-Host "Copied migration $($file.Name) to Desktop MarketPulse."
    }
}
