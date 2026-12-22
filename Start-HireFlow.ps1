param(
    [switch]$Build,
    [switch]$Initialize,
    [ValidateRange(1024,65535)][int]$DatabasePort = 55432,
    [string]$PostgresBin,
    [ipaddress]$ListenAddress = $(if ($env:UVICORN_HOST) { $env:UVICORN_HOST } else { [Net.IPAddress]::Loopback }),
    [ValidateRange(1,65535)][int]$Port = $(if ($env:UVICORN_PORT) { $env:UVICORN_PORT } else { 5174 })
)

$ErrorActionPreference = 'Stop'

$python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
$frontend = Join-Path $PSScriptRoot 'frontend'
$webRoot = Join-Path $frontend 'dist'
$databaseData = Join-Path $PSScriptRoot '.hireflow-local\postgres'
$previousWebRoot = $env:HIREFLOW_WEB_ROOT
$previousConnectTimeout = $env:PGCONNECT_TIMEOUT
$probeAddress = $ListenAddress
if ($ListenAddress.Equals([Net.IPAddress]::Any)) { $probeAddress = [Net.IPAddress]::Loopback }
if ($ListenAddress.Equals([Net.IPAddress]::IPv6Any)) { $probeAddress = [Net.IPAddress]::IPv6Loopback }
$listenUrl = ([UriBuilder]::new('http', $probeAddress.ToString(), $Port)).Uri.GetLeftPart([UriPartial]::Authority)

if (-not $PostgresBin) {
    $installedPgCtl = Get-Command pg_ctl.exe -ErrorAction SilentlyContinue
    $PostgresBin = if ($installedPgCtl) { Split-Path -Parent $installedPgCtl.Source } else { Join-Path $env:ProgramFiles 'PostgreSQL\18\bin' }
}

Push-Location -LiteralPath $PSScriptRoot
try {
    $probe = [Net.Sockets.TcpListener]::new($ListenAddress, $Port)
    $probe.ExclusiveAddressUse = $true
    try {
        $probe.Start()
    } catch [Net.Sockets.SocketException] {
        try {
            $api = Invoke-RestMethod -Uri "$listenUrl/openapi.json" -TimeoutSec 3
        } catch {
            throw "Cannot listen on $ListenAddress port $Port. Check -ListenAddress and choose a free -Port. Use that port in PUBLIC_URL when accessing HireFlow directly."
        }
        if ($api.info.title -ne 'HireFlow API') { throw "Another service is using $listenUrl." }
        try {
            $health = Invoke-RestMethod -Uri "$listenUrl/ready" -TimeoutSec 5
        } catch {
            throw 'The running HireFlow instance is not ready. Stop it and check its startup output.'
        }
        if ($health.status -ne 'ready') { throw 'The running HireFlow instance is not ready. Stop it and check its startup output.' }
        if ($Build -or $Initialize) { throw 'HireFlow is already running. Stop the current instance before rebuilding or initializing.' }
        Write-Host "HireFlow is already running at $listenUrl."
        return
    } finally {
        $probe.Stop()
    }

    if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
        if (-not $Initialize) {
            throw 'This checkout needs a Python virtual environment. Run -Initialize for a new local database or follow the existing PostgreSQL setup in README.md.'
        }
        $pyLauncher = Get-Command py.exe -ErrorAction SilentlyContinue
        if ($pyLauncher) {
            & $pyLauncher.Source -3.14 -m venv .venv
        } else {
            $pathPython = Get-Command python.exe -ErrorAction SilentlyContinue
            if (-not $pathPython) { throw 'Install Python 3.14 and add Python to PATH before running -Initialize.' }
            & $pathPython.Source -c 'import sys; raise SystemExit(sys.version_info[:2] != (3, 14))'
            if ($LASTEXITCODE -ne 0) { throw 'Python on PATH must be Python 3.14 to bootstrap this checkout.' }
            & $pathPython.Source -m venv .venv
        }
        if ($LASTEXITCODE -ne 0) { throw 'Could not create .venv. Verify that Python 3.14 is installed and this checkout is writable.' }
    }
    if ($Initialize) {
        & $python -B -m pip install -r backend/requirements-dev.txt
        if ($LASTEXITCODE -ne 0) { throw 'Backend dependency installation failed. Check PyPI access and run .venv\Scripts\python.exe -m pip install -r backend/requirements-dev.txt to diagnose.' }
        & $python -B -m backend.local_setup initialize --postgres-bin $PostgresBin --database-port $DatabasePort --public-url $listenUrl
        if ($LASTEXITCODE -ne 0) { throw 'Local PostgreSQL initialization failed. Review the output and local PostgreSQL log.' }
    }

    if (Test-Path -LiteralPath $databaseData -PathType Container) {
        $pgCtl = Join-Path $PostgresBin 'pg_ctl.exe'
        if (-not (Test-Path -LiteralPath $pgCtl -PathType Leaf)) {
            throw 'PostgreSQL 18 was not found. Pass its bin folder with -PostgresBin.'
        }

        $previousNativePreference = $PSNativeCommandUseErrorActionPreference
        $PSNativeCommandUseErrorActionPreference = $false
        try {
            & $pgCtl status -D $databaseData 2>&1 | Out-Null
            $databaseStatus = $LASTEXITCODE
        } finally {
            $PSNativeCommandUseErrorActionPreference = $previousNativePreference
        }

        if ($databaseStatus -eq 3) {
            $databaseLog = Join-Path $PSScriptRoot '.hireflow-local\postgresql.log'
            & $pgCtl start -D $databaseData -l $databaseLog -w
            if ($LASTEXITCODE -ne 0) { throw "PostgreSQL failed to start. See $databaseLog." }
        } elseif ($databaseStatus -ne 0) {
            throw 'The local PostgreSQL data directory could not be checked.'
        }
    }

    if (-not $env:PGCONNECT_TIMEOUT) { $env:PGCONNECT_TIMEOUT = '5' }
    & $python -B -m backend.local_setup migrate --postgres-bin $PostgresBin
    if ($LASTEXITCODE -ne 0) { throw 'Database setup failed. Verify backend/.env, the PostgreSQL listener and the migration output above. See README.md for existing databases.' }

    $buildIndex = Get-Item -LiteralPath (Join-Path $webRoot 'index.html') -ErrorAction SilentlyContinue
    $frontendChanged = $false
    if ($buildIndex -and -not ($Build -or $Initialize)) {
        $frontendFiles = Get-ChildItem -LiteralPath (Join-Path $frontend 'src'),(Join-Path $frontend 'public') -Recurse -File
        $frontendFiles += Get-ChildItem -LiteralPath $frontend -Force -File | Where-Object {
            $_.Name -in 'index.html','vite.config.js','package.json','package-lock.json','.env','.env.local','.env.production','.env.production.local'
        }
        $frontendChanged = [bool]($frontendFiles | Where-Object LastWriteTimeUtc -gt $buildIndex.LastWriteTimeUtc | Select-Object -First 1)
        if ($frontendChanged) { Write-Host 'Frontend inputs changed since the last build. Rebuilding the frontend.' }
    }
    if ($Build -or $Initialize -or -not $buildIndex -or $frontendChanged) {
        if (-not (Get-Command npm.cmd -ErrorAction SilentlyContinue)) { throw 'Install Node.js 24 with npm to build the frontend.' }
        Push-Location -LiteralPath $frontend
        try {
            $installedLock = Get-Item -LiteralPath 'node_modules\.package-lock.json' -ErrorAction SilentlyContinue
            $lockChanged = $installedLock -and (Get-Item -LiteralPath 'package-lock.json').LastWriteTimeUtc -gt $installedLock.LastWriteTimeUtc
            if (-not $installedLock -or $lockChanged -or -not (Test-Path -LiteralPath 'node_modules\vite\bin\vite.js' -PathType Leaf)) {
                & npm.cmd ci
                if ($LASTEXITCODE -ne 0) { throw 'npm ci failed. Check Node.js, npm registry access and frontend/package-lock.json.' }
            }
            & npm.cmd run build
            if ($LASTEXITCODE -ne 0) { throw 'The frontend build failed.' }
        } finally {
            Pop-Location
        }
    }

    $env:HIREFLOW_WEB_ROOT = $webRoot
    Write-Host "HireFlow is listening at $listenUrl."
    & $python -B -m uvicorn backend.main:app --host ($ListenAddress.ToString()) --port $Port
    if ($LASTEXITCODE -ne 0) { throw 'The HireFlow server stopped with an error.' }
} finally {
    $env:HIREFLOW_WEB_ROOT = $previousWebRoot
    $env:PGCONNECT_TIMEOUT = $previousConnectTimeout
    Pop-Location
}
