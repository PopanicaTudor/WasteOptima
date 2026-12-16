param(
    [ValidateSet('test', 'status', 'migrate', 'gis-test', 'gis-import', 'hosted-test')]
    [string]$Action = 'test',
    [string]$BackendImage = 'wasteoptima-backend:latest',
    [string]$PostgresImage = 'postgres:17',
    [string]$GisImage = 'wasteoptima-gis-tests:t09',
    [string]$GisRoot,
    [string]$ApprovedManifest,
    [string]$ApprovedFingerprint,
    [string[]]$PytestArguments = @()
)

$ErrorActionPreference = 'Stop'
function Invoke-FixtureDocker {
    docker @args
    if ($LASTEXITCODE -ne 0) { throw "Docker fixture command failed (exit $LASTEXITCODE)." }
}
function New-FixtureSecret {
    $bytes = New-Object byte[] 32
    $rng = [Security.Cryptography.RandomNumberGenerator]::Create()
    try { $rng.GetBytes($bytes) } finally { $rng.Dispose() }
    [BitConverter]::ToString($bytes).Replace('-', '').ToLowerInvariant()
}

$token = [Guid]::NewGuid().ToString('N')
$networkName = "wo-t09-net-$token"
$dbName = "wo_t09_$token"
$networkId = $null
$containerId = $null
$runnerId = $null
$nonce = New-FixtureSecret
$adminPassword = New-FixtureSecret
$migratorPassword = New-FixtureSecret
$appPassword = New-FixtureSecret
$rehearsalPassword = New-FixtureSecret
$repository = Split-Path -Parent $PSScriptRoot
$fixtureFailed = $false

if ($Action -eq 'gis-import' -and (-not $ApprovedManifest -or $ApprovedFingerprint -cnotmatch '^[a-f0-9]{64}$')) {
    throw 'GIS import requires an explicit approved manifest path and local fixture fingerprint.'
}

try {
    $networkId = Invoke-FixtureDocker network create --internal --label "wasteoptima.fixture=$token" $networkName
    $serverArgs = @(
        'create', '--name', "wo-t09-pg-$token", '--network', $networkId,
        '--label', "wasteoptima.fixture=$token", '--tmpfs', '/var/lib/postgresql/data:rw,nosuid,nodev',
        '--env', "POSTGRES_DB=$dbName", '--env', "POSTGRES_PASSWORD=$adminPassword", $PostgresImage
    )
    if ($Action -eq 'hosted-test') { $serverArgs += @('-c', 'wal_level=logical') }
    $containerId = Invoke-FixtureDocker @serverArgs
    Invoke-FixtureDocker start $containerId | Out-Null
    $ready = $false
    for ($poll = 0; $poll -lt 60; $poll++) {
        # The temporary server in the image entrypoint listens on a socket only.
        docker exec $containerId pg_isready -h 127.0.0.1 -q -U postgres -d $dbName
        if ($LASTEXITCODE -eq 0) { $ready = $true; break }
        Start-Sleep -Seconds 1
    }
    if (-not $ready) { throw 'Disposable PostgreSQL did not become ready.' }
    Write-Host "Fixture PostgreSQL image ID: $(Invoke-FixtureDocker inspect --format '{{.Image}}' $containerId)"
    Invoke-FixtureDocker exec $containerId postgres --version
    $inspection = Invoke-FixtureDocker inspect --format '{{json .NetworkSettings}}' $containerId | ConvertFrom-Json
    $networkInfo = Invoke-FixtureDocker network inspect --format '{{.Internal}}' $networkId
    $network = $inspection.Networks.$networkName
    if ($networkInfo -ne 'true' -or @($inspection.Networks.PSObject.Properties).Count -ne 1 -or
        @($inspection.Ports.PSObject.Properties | Where-Object { $_.Value }).Count -ne 0 -or
        $network.NetworkID -ne $networkId -or -not $network.IPAddress) {
        throw 'Disposable network or port isolation verification failed.'
    }

    $bootstrapArgs = @(
        'exec', '-i', '--env', "WASTEOPTIMA_TEST_NONCE=$nonce",
        '--env', "WASTEOPTIMA_TEST_MIGRATOR_PASSWORD=$migratorPassword",
        '--env', "WASTEOPTIMA_TEST_APP_PASSWORD=$appPassword", $containerId,
        'psql', '-X', '-q', '-h', '/var/run/postgresql', '-U', 'postgres', '-d', $dbName, '-v', 'ON_ERROR_STOP=1'
    )
    $bootstrap = 'bootstrap_test.sql'
    if ($Action -eq 'hosted-test') {
        $bootstrap = 'tests/hosted_fixture.sql'
        $bootstrapArgs = @('exec', '-i', '--env', "WASTEOPTIMA_TEST_NONCE=$nonce",
            '--env', "WASTEOPTIMA_TEST_HOSTED_ADMIN_PASSWORD=$rehearsalPassword",
            $containerId, 'psql', '-X', '-q', '-h', '/var/run/postgresql', '-U', 'postgres',
            '-d', $dbName, '-v', 'ON_ERROR_STOP=1')
    }
    Get-Content -Raw -Encoding UTF8 -LiteralPath (Join-Path $PSScriptRoot $bootstrap) | docker @bootstrapArgs
    if ($LASTEXITCODE -ne 0) { throw 'Disposable PostgreSQL bootstrap failed.' }

    $command = @('python', '-B', '-m', 'database.migrate', $Action)
    $image = $BackendImage
    $mounts = @()
    $rehearsalEnvironment = @()
    if ($Action -eq 'test') {
        $mounts += @('--mount', "type=bind,source=$repository/backend,target=/workspace/backend,readonly")
        $mounts += @('--mount', "type=bind,source=$repository/simulator,target=/workspace/simulator,readonly")
        $command = @('python', '-B', '-m', 'pytest', '-q', '-p', 'no:cacheprovider',
            '--ignore=database/tests/test_gis_import.py', '--ignore=database/tests/test_hosted_contract.py',
            'database/tests') + $PytestArguments
    }
    if ($Action -in @('gis-test', 'gis-import', 'hosted-test')) {
        $image = $GisImage
        $mounts += @('--mount', "type=bind,source=$repository/scripts,target=/workspace/scripts,readonly")
    }
    if ($Action -eq 'hosted-test') {
        $tlsArgs = @('exec', '-i', '--user', 'root', '--env', "WASTEOPTIMA_TEST_DATABASE=$dbName",
            '--env', "WASTEOPTIMA_TEST_HOST=$($network.IPAddress)", $containerId, 'bash', '-s')
        (Get-Content -Raw -Encoding UTF8 -LiteralPath (Join-Path $PSScriptRoot 'tests/hosted_fixture_tls.sh')).Replace([string][char]13, '') | docker @tlsArgs
        if ($LASTEXITCODE -ne 0) { throw 'Disposable rehearsal TLS setup failed.' }
        $caLines = Invoke-FixtureDocker exec $containerId cat /var/lib/postgresql/data/h2-tls/ca.crt
        $caBase64 = [Convert]::ToBase64String([Text.Encoding]::ASCII.GetBytes(($caLines -join [char]10) + [char]10))
        $restoreName = "wo_t09_$([Guid]::NewGuid().ToString('N'))"
        $restoreNonce = New-FixtureSecret
        Invoke-FixtureDocker exec $containerId createdb -U postgres --maintenance-db=$dbName --owner=rehearsal_admin $restoreName
        $restoreArgs = @('exec', '-i', '--env', "WASTEOPTIMA_TEST_NONCE=$restoreNonce", $containerId,
            'psql', '-X', '-q', '-h', '/var/run/postgresql', '-U', 'postgres', '-d', $restoreName, '-v', 'ON_ERROR_STOP=1')
        Get-Content -Raw -Encoding UTF8 -LiteralPath (Join-Path $PSScriptRoot 'tests/hosted_restore_fixture.sql') | docker @restoreArgs
        if ($LASTEXITCODE -ne 0) { throw 'Disposable restore target initialization failed.' }
        $rehearsalEnvironment = @('--env', "WASTEOPTIMA_TEST_HOSTED_ADMIN_PASSWORD=$rehearsalPassword",
            '--env', "WASTEOPTIMA_TEST_CA_BASE64=$caBase64", '--env', "WASTEOPTIMA_RESTORE_DATABASE=$restoreName",
            '--env', "WASTEOPTIMA_RESTORE_NONCE=$restoreNonce")
        $command = @('python', '-B', '-m', 'pytest', '-q', '-p', 'no:cacheprovider',
            'database/tests/test_hosted_contract.py') + $PytestArguments
    }
    if ($Action -eq 'gis-test') {
        $command = @('python', '-B', '-m', 'pytest', '-q', '-p', 'no:cacheprovider',
            'scripts/tests', 'database/tests/test_gis_import.py') + $PytestArguments
    }
    if ($Action -eq 'gis-import') {
        $artifactRoot = $repository
        if ($GisRoot) { $artifactRoot = (Resolve-Path -LiteralPath $GisRoot).Path }
        $manifestPath = (Resolve-Path -LiteralPath $ApprovedManifest).Path
        $manifest = Get-Content -Raw -Encoding UTF8 -LiteralPath $manifestPath | ConvertFrom-Json
        if ($manifest.fingerprint -cne $ApprovedFingerprint) { throw 'The supplied approval does not match the manifest.' }
        $allowedPaths = @(
            'data/raw/sector6_boundary.geojson', 'data/raw/collection_platforms.kml',
            'data/raw/ghs_population_2025_100m.tif', 'data/processed/collection_platforms.geojson',
            'data/processed/collection_platforms_population.geojson', 'data/processed/population_cells.geojson',
            'data/processed/sector6_population.tif', 'data/processed/sector6_roads.geojson',
            'data/processed/sector6_roads.graphml', 'data/processed/sector6_roads_routable.graphml'
        )
        $mountedPaths = @()
        foreach ($artifact in $manifest.artifacts) {
            $locator = $artifact.path
            if ($locator -cnotin $allowedPaths -or $locator -cin $mountedPaths) {
                throw 'The manifest contains an unexpected or duplicate artifact locator.'
            }
            $source = $artifactRoot
            foreach ($part in $locator.Split('/')) {
                $source = Join-Path $source $part
                $entry = Get-Item -LiteralPath $source
                if ($entry.Attributes -band [IO.FileAttributes]::ReparsePoint) {
                    throw 'GIS artifact mounts cannot cross a symlink or junction.'
                }
            }
            if ($entry.PSIsContainer) { throw 'A GIS artifact mount must be a file.' }
            $mountedPaths += $locator
            $mounts += @('--mount', "type=bind,source=$source,target=/workspace/gis/$locator,readonly")
        }
        $mounts += @('--mount', "type=bind,source=$manifestPath,target=/workspace/approved-manifest.json,readonly")
        $command = @('python', '-B', '-m', 'scripts.import_gis_dataset', '--root', '/workspace/gis',
            '--manifest', '/workspace/approved-manifest.json', '--fingerprint', $ApprovedFingerprint,
            '--initialize-fixture', '--verify-reimport')
    }
    $runnerArgs = @(
        'create', '--name', "wo-t09-test-$token", '--label', "wasteoptima.fixture=$token",
        '--network', $networkId, '--read-only', '--tmpfs', '/tmp',
        '--mount', "type=bind,source=$PSScriptRoot,target=/workspace/database,readonly", '--workdir', '/workspace',
        '--env', "WASTEOPTIMA_TEST_HOST=$($network.IPAddress)", '--env', "WASTEOPTIMA_TEST_DATABASE=$dbName",
        '--env', "WASTEOPTIMA_TEST_NONCE=$nonce", '--env', "WASTEOPTIMA_TEST_ADMIN_PASSWORD=$adminPassword",
        '--env', "WASTEOPTIMA_TEST_MIGRATOR_PASSWORD=$migratorPassword",
        '--env', "WASTEOPTIMA_TEST_APP_PASSWORD=$appPassword"
    ) + $mounts + $rehearsalEnvironment + @($image) + $command
    $runnerId = Invoke-FixtureDocker @runnerArgs
    Invoke-FixtureDocker start --attach $runnerId
}
catch {
    $fixtureFailed = $true
    throw
}
finally {
    $cleanupFailed = $false
    foreach ($resource in @(
        @{ Id = $runnerId; Arguments = @('rm', '-f', '-v') },
        @{ Id = $containerId; Arguments = @('rm', '-f', '-v') },
        @{ Id = $networkId; Arguments = @('network', 'rm') }
    )) {
        if (-not $resource.Id) { continue }
        try {
            $removeArgs = $resource.Arguments + @($resource.Id)
            Invoke-FixtureDocker @removeArgs | Out-Null
        }
        catch {
            $cleanupFailed = $true
            Write-Warning "Cleanup failed for recorded fixture resource $($resource.Id)."
        }
    }
    if ($cleanupFailed) {
        try {
            Invoke-FixtureDocker container ls -a --filter "label=wasteoptima.fixture=$token" --format '{{.ID}} {{.Names}}'
            Invoke-FixtureDocker network ls --filter "label=wasteoptima.fixture=$token" --format '{{.ID}} {{.Name}}'
        }
        catch { Write-Warning 'Could not list remaining labeled fixture resources.' }
        if (-not $fixtureFailed) { throw 'GIS/PostgreSQL fixture cleanup failed.' }
    }
}
