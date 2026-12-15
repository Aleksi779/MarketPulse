$ErrorActionPreference = "Stop"
$projectRoot = (Resolve-Path $PSScriptRoot).Path
$privateKey = Join-Path $projectRoot ".azure\marketpulse-host-ed25519"
$knownHosts = Join-Path $projectRoot ".azure\known_hosts"
$helper = Join-Path $projectRoot "deploy\set-telegram-bot.py"
$azureCli = (Get-Command az -ErrorAction SilentlyContinue).Source
if (-not $azureCli) { $azureCli = "C:\Program Files\Microsoft SDKs\Azure\CLI2\wbin\az.cmd" }
if (-not (Test-Path -LiteralPath $azureCli) -or -not (Test-Path -LiteralPath $privateKey) -or
    -not (Test-Path -LiteralPath $knownHosts)) { throw "Azure CLI or deployment SSH files are missing." }

$subscriptionId = & $azureCli account show --query id --output tsv
if ($LASTEXITCODE -ne 0 -or -not $subscriptionId) { throw "Run az login first." }
$subscriptionUrl = "https://management.azure.com/subscriptions/$subscriptionId" + "?api-version=2022-12-01"
$policy = & $azureCli rest --method get --url $subscriptionUrl --query subscriptionPolicies.quotaId --output tsv
if ($LASTEXITCODE -ne 0 -or $policy -ne "FreeTrial_2014-09-01") { throw "The selected subscription is not the expected Free Trial." }
$limit = & $azureCli rest --method get --url $subscriptionUrl --query subscriptionPolicies.spendingLimit --output tsv
if ($LASTEXITCODE -ne 0 -or $limit -ne "On") { throw "The Azure spending limit is not On." }

$ruleName = "marketpulse-telegram-setup"
$rulesJson = & $azureCli network nsg rule list --resource-group marketpulse-host-rg --nsg-name marketpulse-host-nsg --output json
if ($LASTEXITCODE -ne 0) { throw "Could not read Azure network rules." }
$rules = ($rulesJson -join "`n") | ConvertFrom-Json
if ($rules | Where-Object { $_.name -eq $ruleName }) { throw "A Telegram setup network rule already exists. Review it before continuing." }
$usedPriorities = @(foreach ($rule in $rules) {
    if ($null -ne $rule.priority) { [int]$rule.priority }
})
$rulePriority = 1001..1099 | Where-Object { $_ -notin $usedPriorities } | Select-Object -First 1
if (-not $rulePriority) { throw "No available priority for the temporary SSH rule." }

$secureToken = Read-Host "Enter the BotFather token for @ParsersTestbot (hidden)" -AsSecureString
$tokenPointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secureToken)
$token = $null
$ruleCreated = $false
$remoteHelper = "/home/mpadmin/marketpulse-set-telegram-bot.py"
$ssh = "C:\Windows\System32\OpenSSH\ssh.exe"
$scp = "C:\Windows\System32\OpenSSH\scp.exe"
$sshOptions = @("-i", $privateKey, "-o", "UserKnownHostsFile=$knownHosts", "-o", "StrictHostKeyChecking=yes", "-o", "BatchMode=yes")
try {
    $token = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($tokenPointer)
    if ($token -notmatch '^[0-9]+:[A-Za-z0-9_-]{30,}$') { throw "Invalid token format." }
    $publicIp = (Invoke-RestMethod -Uri "https://api.ipify.org" -TimeoutSec 15).Trim()
    $parsedIp = $null
    if (-not [Net.IPAddress]::TryParse($publicIp, [ref]$parsedIp) -or
        $parsedIp.AddressFamily -ne [Net.Sockets.AddressFamily]::InterNetwork) { throw "Could not determine your public IPv4 address." }
    & $azureCli network nsg rule create --resource-group marketpulse-host-rg --nsg-name marketpulse-host-nsg --name $ruleName --priority $rulePriority --direction Inbound --access Allow --protocol Tcp --source-address-prefixes "$publicIp/32" --destination-port-ranges 22 --output none
    if ($LASTEXITCODE -ne 0) { throw "Could not create the temporary SSH rule." }
    $ruleCreated = $true
    & $scp @sshOptions $helper "mpadmin@135.116.196.125:$remoteHelper"
    if ($LASTEXITCODE -ne 0) { throw "Could not upload the setup helper." }
    $token | & $ssh @sshOptions "mpadmin@135.116.196.125" "sudo python3 $remoteHelper"
    if ($LASTEXITCODE -ne 0) { throw "The bot token was not accepted." }
    & $ssh @sshOptions "mpadmin@135.116.196.125" "sudo systemctl restart marketpulse"
    if ($LASTEXITCODE -ne 0) { throw "The token was saved but MarketPulse could not restart." }
    Write-Host "Shared Telegram bot configured successfully."
} finally {
    $token = $null
    [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($tokenPointer)
    $secureToken.Dispose()
    if ($ruleCreated) {
        try {
            & $ssh @sshOptions "mpadmin@135.116.196.125" "rm -f $remoteHelper"
        } catch {
            Write-Warning "Could not remove the temporary remote helper."
        } finally {
            $previousPreference = $ErrorActionPreference
            try {
                $ErrorActionPreference = "Continue"
                & $azureCli network nsg rule delete --resource-group marketpulse-host-rg --nsg-name marketpulse-host-nsg --name $ruleName --output none
                if ($LASTEXITCODE -ne 0) { Write-Warning "Remove the temporary $ruleName network rule in Azure." }
            } finally {
                $ErrorActionPreference = $previousPreference
            }
        }
    }
}
