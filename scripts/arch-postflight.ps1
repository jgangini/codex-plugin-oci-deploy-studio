[CmdletBinding()]
param([switch]$DeployStudio)

$ErrorActionPreference = 'Stop'
Push-Location (Split-Path -Parent $PSScriptRoot)
try {
    $composeArguments = @()
    if ($DeployStudio) {
        $composeArguments += '-f', 'compose.yaml'
        if (Test-Path -LiteralPath 'compose.override.yaml') {
            $composeArguments += '-f', 'compose.override.yaml'
        }
        $composeArguments += '-f', 'compose.deploy-studio.yaml'
        if (Test-Path -LiteralPath '.local/compose.deploy-studio.network.yaml') {
            $composeArguments += '-f', '.local/compose.deploy-studio.network.yaml'
        }
    }
    docker compose @composeArguments config --quiet
    if ($LASTEXITCODE) { throw 'Compose configuration failed.' }
    $health = Invoke-RestMethod -Uri 'http://localhost:3100/api/health' -TimeoutSec 10
    if ($health.status -ne 'ok') { throw 'Paperclip did not report healthy.' }
    $health | ConvertTo-Json -Compress
    if ($DeployStudio) {
        docker compose @composeArguments exec -T paperclip node -e "fetch('http://deploy-studio-engine:8080/health', {signal: AbortSignal.timeout(5000)}).then(async response => { const health = await response.json(); if (!response.ok || health.mode !== 'simulation') throw Error('Deploy Studio simulator is unhealthy'); console.log(JSON.stringify(health)) }).catch(error => { console.error(error.message); process.exitCode = 1 })"
        if ($LASTEXITCODE) { throw 'Deploy Studio health check from Paperclip failed.' }
    }
} finally {
    Pop-Location
}
