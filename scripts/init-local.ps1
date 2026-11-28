$ErrorActionPreference = 'Stop'
$envPath = Join-Path (Split-Path -Parent $PSScriptRoot) '.env'
if (Test-Path -LiteralPath $envPath) {
    Write-Output 'Existing .env retained.'
    return
}

$rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
try {
    $values = foreach ($name in 'BETTER_AUTH_SECRET', 'PAPERCLIP_TOOL_ACTION_SIGNING_SECRET') {
        $bytes = New-Object byte[] 32
        $rng.GetBytes($bytes)
        $hex = [BitConverter]::ToString($bytes).Replace('-', '').ToLowerInvariant()
        "$name=$hex"
    }
    New-Item -ItemType File -Path $envPath -Value ($values -join [Environment]::NewLine) | Out-Null
} finally {
    $rng.Dispose()
}
