<#
Deploy AI DocSense to Azure Container Apps (Option A: scale to zero, free monthly allowance).
Uses an ARM template (infra/deploy/containerapp.json), so no Azure CLI extension is needed.

One Container App, two containers in the same replica:
  web  (Next.js, public on 443 -> 3000)           0.25 vCPU / 0.5 GiB
  api  (FastAPI on 127.0.0.1:8000, not exposed)   0.5 vCPU / 1.0 GiB
Min replicas 0, max 1: nothing billed while idle, and it can never scale past one copy.
No Log Analytics: live log streaming still works, nothing is stored or billed.

Secrets come from .env.deploy (git-ignored) and go into Container App secrets via a temporary parameters
file that is deleted afterwards. Nothing secret is printed.
Usage:  powershell -File infra/deploy/azure_deploy.ps1 -Tag <image tag>
#>
param(
  [Parameter(Mandatory = $true)][string]$Tag,
  [string]$Subscription = $env:AZURE_SUBSCRIPTION_ID,   # optional; defaults to the Azure CLI's current subscription
  [string]$Location = "eastus2",
  [string]$Group = "rg-docsense",
  [string]$Registry = "ghcr.io/pallavijain777"
)
$ErrorActionPreference = "Stop"
$root = Resolve-Path "$PSScriptRoot\..\.."
$envFile = Join-Path $root ".env.deploy"

function Read-DeployEnv {
  $h = @{}
  foreach ($line in Get-Content $envFile) {
    if ($line -match '^\s*([A-Z0-9_]+)\s*=\s*(.*)$') { $h[$matches[1]] = $matches[2].Trim().Trim('"').Trim("'") }
  }
  return $h
}

$cfg = Read-DeployEnv
if (-not $cfg.NEON_OWNER_URL -or -not $cfg.NEON_APP_PASSWORD) { throw "Run infra/deploy/neon_setup.py first." }
if (-not $cfg.PROD_SESSION_SECRET) {
  $bytes = New-Object byte[] 48; [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
  $cfg.PROD_SESSION_SECRET = [Convert]::ToBase64String($bytes).TrimEnd('=').Replace('+', '-').Replace('/', '_')
  Add-Content -Path $envFile -Value "PROD_SESSION_SECRET=$($cfg.PROD_SESSION_SECRET)" -Encoding utf8
}

# Runtime DB URL: the app role (row-level security applies), asyncpg driver, TLS required.
$u = [Uri]($cfg.NEON_OWNER_URL -replace '^postgres(ql)?(\+\w+)?://', 'https://')
$dbName = $u.AbsolutePath.TrimStart('/')
$appUrl = "postgresql+asyncpg://docsense_app:$([Uri]::EscapeDataString($cfg.NEON_APP_PASSWORD))@$($u.Host)/$dbName" + "?ssl=require"

if ($Subscription) { az account set --subscription $Subscription | Out-Null }
Write-Host ("Subscription: " + (az account show --query name -o tsv))
Write-Host "1/3 Resource group $Group ($Location)"
az group create -n $Group -l $Location --tags app=docsense -o none

Write-Host "2/3 Deploying environment + container app (images tag $Tag)"
$params = @{
  '$schema' = "https://schema.management.azure.com/schemas/2019-04-01/deploymentParameters.json#"
  contentVersion = "1.0.0.0"
  parameters = @{
    location        = @{ value = $Location }
    webImage        = @{ value = "$Registry/docsense-web:$Tag" }
    apiImage        = @{ value = "$Registry/docsense-api:$Tag" }
    databaseUrl     = @{ value = $appUrl }
    sessionSecret   = @{ value = $cfg.PROD_SESSION_SECRET }
    anthropicApiKey = @{ value = "$($cfg.ANTHROPIC_API_KEY)" }
  }
}
$tmp = Join-Path ([IO.Path]::GetTempPath()) ("docsense-params-" + [guid]::NewGuid().ToString("N") + ".json")
try {
  [IO.File]::WriteAllText($tmp, ($params | ConvertTo-Json -Depth 5), (New-Object System.Text.UTF8Encoding($false)))
  az deployment group create -g $Group -n "docsense-$Tag" --template-file (Join-Path $PSScriptRoot "containerapp.json") `
    --parameters "@$tmp" -o none
  if ($LASTEXITCODE -ne 0) { throw "Deployment failed" }
} finally { Remove-Item $tmp -Force -ErrorAction SilentlyContinue }

Write-Host "3/3 Done"
$fqdn = az deployment group show -g $Group -n "docsense-$Tag" --query properties.outputs.url.value -o tsv
Write-Host "URL: $fqdn"
