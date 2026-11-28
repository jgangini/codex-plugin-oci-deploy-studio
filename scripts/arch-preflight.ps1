$ErrorActionPreference = 'Stop'
docker compose version --short
if ($LASTEXITCODE) { throw 'Docker Compose is required.' }
docker info --format '{{.OSType}}' | ForEach-Object {
    if ($_ -ne 'linux') { throw 'Paperclip requires Linux containers.' }
}
if ($LASTEXITCODE) { throw 'Docker engine is unavailable.' }
