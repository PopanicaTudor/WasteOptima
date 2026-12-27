[CmdletBinding()]
param(
    [string]$PrivateDirectory,
    [switch]$ValidateOnly,
    [switch]$Build
)

$ErrorActionPreference = 'Stop'

function Invoke-StartupNative {
    param([string]$FilePath, [string[]]$Arguments, [string]$StandardInput)

    # Windows PowerShell can turn redirected native stderr into PowerShell errors.
    $ErrorActionPreference = 'Ignore'
    $PSNativeCommandUseErrorActionPreference = $false
    $global:LASTEXITCODE = $null
    $stdout = @(if ($PSBoundParameters.ContainsKey('StandardInput')) {
        $StandardInput | & $FilePath @Arguments 2>$null
    } else {
        & $FilePath @Arguments 2>$null
    })
    $exitCode = $global:LASTEXITCODE
    if ($null -eq $exitCode) { throw 'Native command did not return an exit code.' }
    if ($exitCode -ne 0) { throw "Native command exited with code $exitCode." }
    $stdout
}

$failure = 'Could not resolve the repository or private configuration directory.'
try {
    $repo = Split-Path -Parent $PSScriptRoot
    if (-not $PrivateDirectory) {
        $PrivateDirectory = Join-Path (Split-Path -Parent $repo) 'WasteOptima-local'
    }
    $rootEnv = Join-Path $repo '.env'
    $profile = Join-Path $PrivateDirectory 'deployment/runtime.env'
    $firebaseProfile = Join-Path $PrivateDirectory 'deployment/firebase.env'
    $base = Join-Path $repo 'docker-compose.yml'
    $override = Join-Path $repo 'deploy/compose.supabase.example.yml'
    $caMount = '/run/wasteoptima/tls/prod-ca-2021.crt'
    $caFingerprint = '807025AD50D4ED219D2C9C7D299C004F824EB00CF7F65AFEF607D07B72E6CAFA'

    $failure = 'Clear shell overrides for Compose, Docker, the database, Flask or RabbitMQ.'
    $reserved = '(?:COMPOSE_|PG|WASTEOPTIMA_|RABBITMQ_|FIREBASE_)'
    $explicit = '(?:DATABASE_URL|FLASK_DEBUG|DOCKER_(?:HOST|CONTEXT|TLS|TLS_VERIFY|CERT_PATH)|OPENSSL_CONF|OPENSSL_MODULES|SSLKEYLOGFILE)'
    if (@(Get-ChildItem Env: | Where-Object Name -Match "^(${reserved}|${explicit}$)").Count) { throw $failure }

    $failure = 'The repository .env or private deployment/runtime.env file is missing.'
    if (-not (Test-Path -LiteralPath $rootEnv -PathType Leaf) -or
        -not (Test-Path -LiteralPath $profile -PathType Leaf)) { throw $failure }
    $profile = (Resolve-Path -LiteralPath $profile).ProviderPath

    $failure = 'Remove deployment overrides and duplicate DATABASE_URL entries from the repository .env.'
    if ((Select-String -Quiet -LiteralPath $rootEnv -Pattern '^\s*(?:export\s+)?(?:COMPOSE_\w+|WASTEOPTIMA_\w+)\s*(?:[=:]|$)') -or
        @(Select-String -LiteralPath $rootEnv -Pattern '^\s*(?:export\s+)?DATABASE_URL\s*(?:[=:]|$)').Count -gt 1) {
        throw $failure
    }
    $failure = 'The runtime profile must contain one URL and one CA assignment.'
    $entries = @(Get-Content -LiteralPath $profile -Encoding UTF8 | Where-Object { $_ -notmatch '^\s*(?:#.*)?$' })
    if ($entries.Count -ne 2 -or
        @($entries -cmatch '^\s*WASTEOPTIMA_RUNTIME_DATABASE_URL\s*=').Count -ne 1 -or
        @($entries -cmatch '^\s*WASTEOPTIMA_SUPABASE_CA_FILE\s*=').Count -ne 1) { throw $failure }

    $failure = 'Docker Compose could not validate the repository configuration.'
    $docker = (Get-Command docker -CommandType Application | Select-Object -First 1).Source
    $baseArgs = @('compose', '--project-directory', $repo, '--env-file', $rootEnv, '-f', $base)
    $rendered = Invoke-StartupNative $docker ($baseArgs + @('config', '--format', 'json', 'backend'))
    $baseConfig = ($rendered -join "`n") | ConvertFrom-Json
    $failure = 'Empty the legacy DATABASE_URL in the repository .env before startup.'
    if ([string]$baseConfig.services.backend.environment.DATABASE_URL -ne '') { throw $failure }

    $failure = 'Docker Compose could not validate the private runtime configuration.'
    $composeArgs = @('compose', '--project-directory', $repo, '--env-file', $rootEnv,
        '--env-file', $profile, '-f', $base, '-f', $override)
    $hasFirebaseProfile = Test-Path -LiteralPath $firebaseProfile
    if ($hasFirebaseProfile) {
        $failure = 'The private Firebase profile must contain only the project ID, database URL and credential file.'
        $firebaseProfile = (Resolve-Path -LiteralPath $firebaseProfile).ProviderPath
        $firebaseEntries = @(Get-Content -LiteralPath $firebaseProfile -Encoding UTF8 |
            Where-Object { $_ -notmatch '^\s*(?:#.*)?$' })
        if ($firebaseEntries.Count -ne 3 -or
            @($firebaseEntries -cmatch '^\s*WASTEOPTIMA_FIREBASE_PROJECT_ID\s*=').Count -ne 1 -or
            @($firebaseEntries -cmatch '^\s*WASTEOPTIMA_FIREBASE_DATABASE_URL\s*=').Count -ne 1 -or
            @($firebaseEntries -cmatch '^\s*WASTEOPTIMA_FIREBASE_ADMIN_FILE\s*=').Count -ne 1) { throw $failure }
        $composeArgs += @('--env-file', $firebaseProfile, '-f', (Join-Path $repo 'deploy/compose.firebase.example.yml'))
    }
    $failure = 'Docker Compose could not validate the private runtime configuration.'
    $null = Invoke-StartupNative $docker ($composeArgs + @('config', '--quiet'))
    $rendered = Invoke-StartupNative $docker ($composeArgs + @('config', '--format', 'json', 'backend'))
    $backend = (($rendered -join "`n") | ConvertFrom-Json).services.backend

    $failure = 'The runtime URL must use the dedicated app login, Session pooler and reviewed TLS settings.'
    $uri = '\Apostgres(?:ql)?://(?<login>wasteoptima_app\.[a-z0-9]{20}):(?:[A-Za-z0-9._~-]|%[0-9A-Fa-f]{2})+@(?<endpoint>aws-[0-9]+-eu-central-1\.pooler\.supabase\.com):5432/postgres\?(?<query>[^#\s]+)\z'
    if ([string]$backend.environment.DATABASE_URL -cnotmatch $uri) { throw $failure }
    $pooler = $Matches.endpoint
    $login = $Matches.login
    $options = @{}
    foreach ($pair in $Matches.query.Split('&')) {
        if ($pair -cnotmatch '\A(sslmode|sslrootcert|gssencmode)=([^=]+)\z' -or
            $options.ContainsKey($Matches[1])) { throw $failure }
        $options[$Matches[1]] = [Uri]::UnescapeDataString($Matches[2])
    }
    if ($options.sslmode -cne 'verify-full' -or $options.sslrootcert -cne $caMount -or
        $options.gssencmode -cne 'disable') { throw $failure }

    $failure = 'The reviewed CA must exist and be mounted read-only.'
    $mounts = @($backend.volumes | Where-Object target -CEQ $caMount)
    if ($mounts.Count -ne 1 -or $mounts[0].type -cne 'bind' -or -not $mounts[0].read_only -or
        -not [IO.Path]::IsPathRooted($mounts[0].source) -or
        -not (Test-Path -LiteralPath $mounts[0].source -PathType Leaf)) { throw $failure }
    $pem = [IO.File]::ReadAllText($mounts[0].source)
    if ($pem -cnotmatch '\A\s*-----BEGIN CERTIFICATE-----\r?\n([A-Za-z0-9+/=\r\n]+)-----END CERTIFICATE-----\s*\z') {
        throw $failure
    }
    $sha = [Security.Cryptography.SHA256]::Create()
    try {
        $actual = [BitConverter]::ToString($sha.ComputeHash([Convert]::FromBase64String($Matches[1]))).Replace('-', '')
    } finally {
        $sha.Dispose()
    }
    if ($actual -cne $caFingerprint) { throw $failure }
    if ($hasFirebaseProfile) {
        $failure = 'The Firebase credential file must be outside the repository and mounted read-only.'
        $keyMount = @($backend.volumes | Where-Object target -CEQ '/run/wasteoptima/firebase/service-account.json')
        $repoRoot = (Resolve-Path -LiteralPath $repo).ProviderPath.TrimEnd('\', '/') + [IO.Path]::DirectorySeparatorChar
        if ($keyMount.Count -ne 1 -or $keyMount[0].type -cne 'bind' -or -not $keyMount[0].read_only -or
            -not [IO.Path]::IsPathRooted($keyMount[0].source) -or
            -not (Test-Path -LiteralPath $keyMount[0].source -PathType Leaf)) { throw $failure }
        $keyPath = (Resolve-Path -LiteralPath $keyMount[0].source).ProviderPath
        if ($keyPath.StartsWith($repoRoot, [StringComparison]::OrdinalIgnoreCase)) { throw $failure }
    }
    if ($ValidateOnly) {
        Write-Output 'Runtime Compose configuration and CA verified offline.'
        return
    }

    $failure = 'Compose could not start backend and RabbitMQ. Check Docker Desktop and service readiness.'
    $upArgs = @('up', '-d', '--wait', '--wait-timeout', '90')
    if ($Build) { $upArgs += '--build' }
    $null = Invoke-StartupNative $docker ($composeArgs + $upArgs + @('backend', 'rabbitmq'))

    $failure = 'Backend runtime identity or TLS verification failed.'
    $probe = @'
import hashlib
import os
import ssl
import sys
from pathlib import Path

import psycopg
from psycopg.conninfo import conninfo_to_dict

host, login, ca, fingerprint = sys.argv[1:]
expected = {
    "host": host, "port": "5432", "dbname": "postgres", "user": login,
    "sslmode": "verify-full", "sslrootcert": ca, "gssencmode": "disable",
}

try:
    if any(key.upper().startswith("PG") or key.upper() in
           {"OPENSSL_CONF", "OPENSSL_MODULES", "SSLKEYLOGFILE"} for key in os.environ):
        sys.exit(1)
    url = os.environ["DATABASE_URL"]
    configured = conninfo_to_dict(url)
    if not configured.pop("password", "") or configured != expected:
        sys.exit(1)
    certificate = ssl.PEM_cert_to_DER_cert(Path(ca).read_text(encoding="ascii").strip())
    if hashlib.sha256(certificate).hexdigest().upper() != fingerprint:
        sys.exit(1)
    with psycopg.connect(url, connect_timeout=5, autocommit=True) as conn:
        effective = {item.keyword: item.val for item in conn.pgconn.info}
        if not conn.pgconn.ssl_in_use or any(effective.get(k.encode()) != v.encode() for k, v in expected.items()):
            sys.exit(1)
        with conn.transaction():
            conn.execute("SET TRANSACTION READ ONLY")
            conn.execute("SET LOCAL search_path = pg_catalog, pg_temp")
            conn.execute("SET LOCAL statement_timeout = '8s'")
            session = conn.execute(
                "SELECT current_database(), session_user, current_user, ssl "
                "FROM pg_catalog.pg_stat_ssl WHERE pid = pg_catalog.pg_backend_pid()"
            ).fetchone()
        if session != ("postgres", "wasteoptima_app", "wasteoptima_app", True):
            sys.exit(1)
except (KeyError, OSError, ValueError, psycopg.Error):
    sys.exit(1)
'@
    $probeArgs = $composeArgs + @('exec', '-T', 'backend', 'python', '-B', '-', $pooler, $login, $caMount, $caFingerprint)
    $null = Invoke-StartupNative $docker $probeArgs -StandardInput $probe

    $failure = 'The Flask health endpoint did not return HTTP 200 with a connected database.'
    $response = @(Invoke-StartupNative 'curl.exe' @(
        '--disable', '--noproxy', '*', '--silent', '--fail', '--max-time', '12',
        '--write-out', '\n%{http_code}', 'http://127.0.0.1:5000/api/v1/health'
    ))
    if ($response.Count -lt 2 -or $response[-1] -ne '200') { throw $failure }
    $health = ($response[0..($response.Count - 2)] -join "`n") | ConvertFrom-Json
    if ($health.status -cne 'ok' -or $health.database -cne 'connected' -or
        $health.service -cne 'wasteoptima-backend') { throw $failure }
    Write-Output 'RabbitMQ is healthy. Flask returned HTTP 200 with the verified runtime SQL identity and TLS.'
} catch {
    throw $failure
}
