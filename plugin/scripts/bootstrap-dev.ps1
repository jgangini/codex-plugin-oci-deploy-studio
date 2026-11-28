[CmdletBinding()]
param(
    [string]$ProjectRoot = (Get-Location).Path,
    [switch]$CheckCredentials,
    [string]$Profile = 'DEFAULT'
)

$ErrorActionPreference = 'Stop'

function Get-LocalDirectory([string]$Parent, [string]$Name) {
    $path = Join-Path $Parent $Name
    $item = Get-Item -LiteralPath $path -Force -ErrorAction SilentlyContinue
    if ($item -and (-not $item.PSIsContainer -or ($item.Attributes -band [IO.FileAttributes]::ReparsePoint))) {
        throw "El destino local '$Name' debe ser una carpeta física."
    }
    return [IO.Directory]::CreateDirectory($path).FullName
}

$project = Get-Item -LiteralPath $ProjectRoot
if (-not $project.PSIsContainer -or $project.PSProvider.Name -ne 'FileSystem') {
    throw 'ProjectRoot debe ser una carpeta existente del proyecto.'
}
if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    throw 'Instala uv y Python 3.11 antes de iniciar el bootstrap.'
}

$support = Get-LocalDirectory $project.FullName '.oci-deploy-studio'
$ignore = Join-Path $support '.gitignore'
try {
    $stream = [IO.File]::Open($ignore, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write)
    try {
        $stream.WriteByte([byte][char]'*')
        $stream.WriteByte(10)
    } finally {
        $stream.Dispose()
    }
} catch [IO.IOException] {
    if (-not [IO.File]::Exists($ignore)) { throw }
}
$null = Get-LocalDirectory $support 'tmp'
$venv = Get-LocalDirectory $support '.venv'
$cache = Get-LocalDirectory $support 'uv-cache'
$ociDirectory = Get-LocalDirectory $project.FullName '.oci'
$lockedProject = Join-Path (Split-Path -Parent $PSScriptRoot) 'runtime'
$previousEnvironment = $env:UV_PROJECT_ENVIRONMENT
try {
    $env:UV_PROJECT_ENVIRONMENT = $venv
    uv sync --project $lockedProject --locked --python 3.11 --no-python-downloads --cache-dir $cache
    if ($LASTEXITCODE) { throw 'No se pudo sincronizar el entorno de OCI Deploy Studio.' }
} finally {
    $env:UV_PROJECT_ENVIRONMENT = $previousEnvironment
}

Write-Output 'Entorno local preparado en .oci-deploy-studio/.venv. Usa .oci-deploy-studio/tmp para referencias.'
if ($CheckCredentials) {
    $pythonRelative = if ([IO.Path]::DirectorySeparatorChar -eq '\') { 'Scripts/python.exe' } else { 'bin/python' }
    $python = Join-Path $venv $pythonRelative
    & $python (Join-Path $lockedProject 'oci_credentials_doctor.py') --oci-dir $ociDirectory --profile $Profile
    if ($LASTEXITCODE) { throw 'No pasaron las comprobaciones locales de credenciales OCI.' }
}
