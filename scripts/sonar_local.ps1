<#
.SYNOPSIS
  Analyse SonarQube 100 % locale (Docker + scanner NPM). Aucun envoi SonarCloud.

.EXAMPLE
  .\scripts\sonar_local.ps1
  .\scripts\sonar_local.ps1 -SkipUp
#>
[CmdletBinding()]
param(
    [switch]$SkipUp,
    [string]$HostUrl = "http://127.0.0.1:9000"
)

$ErrorActionPreference = "Stop"
$Root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location -LiteralPath $Root

$TokenFile = Join-Path $Root ".sonar\local-token"
# Mot de passe local uniquement (localhost). Pas un secret cloud.
$LocalAdminPassword = if ($env:SONAR_LOCAL_PASSWORD) {
    $env:SONAR_LOCAL_PASSWORD
} else {
    "SlotKeeper-Local-Sonar1"
}

function Write-Step([string]$Message) {
    Write-Host ""
    Write-Host "==> $Message" -ForegroundColor Cyan
}

function Test-DockerEngine {
    cmd /c "docker info >nul 2>nul"
    return ($LASTEXITCODE -eq 0)
}

function Wait-SonarReady([string]$BaseUrl, [int]$TimeoutSec = 240) {
    $deadline = (Get-Date).AddSeconds($TimeoutSec)
    while ((Get-Date) -lt $deadline) {
        try {
            $resp = Invoke-WebRequest -Uri "$BaseUrl/api/system/status" -UseBasicParsing -TimeoutSec 5
            $json = $resp.Content | ConvertFrom-Json
            if ($json.status -eq "UP") {
                return
            }
            Write-Host "  Sonar status=$($json.status)…" -ForegroundColor DarkGray
        } catch {
            Write-Host "  En attente de SonarQube…" -ForegroundColor DarkGray
        }
        Start-Sleep -Seconds 5
    }
    throw "SonarQube non prêt après ${TimeoutSec}s ($BaseUrl)."
}

function Get-BasicAuthHeader([string]$User, [string]$Pass) {
    $pair = "{0}:{1}" -f $User, $Pass
    $bytes = [Text.Encoding]::ASCII.GetBytes($pair)
    return @{ Authorization = "Basic " + [Convert]::ToBase64String($bytes) }
}

function Test-SonarAuth([string]$BaseUrl, [hashtable]$Headers) {
    try {
        Invoke-WebRequest -Uri "$BaseUrl/api/authentication/validate" -Headers $Headers -UseBasicParsing -TimeoutSec 10 | Out-Null
        return $true
    } catch {
        return $false
    }
}

function Initialize-LocalSonarToken([string]$BaseUrl) {
    if ($env:SONAR_LOCAL_TOKEN) {
        return $env:SONAR_LOCAL_TOKEN
    }
    if (Test-Path -LiteralPath $TokenFile) {
        $existing = (Get-Content -LiteralPath $TokenFile -Raw).Trim()
        if ($existing) {
            $hdr = Get-BasicAuthHeader $existing ""
            # token as username, empty password
            if (Test-SonarAuth $BaseUrl @{ Authorization = "Bearer $existing" }) {
                return $existing
            }
            # Older scanners / APIs: token as basic user
            if (Test-SonarAuth $BaseUrl (Get-BasicAuthHeader $existing "")) {
                return $existing
            }
        }
    }

    Write-Step "Bootstrap auth locale (admin)"
    $defaultHdr = Get-BasicAuthHeader "admin" "admin"
    $localHdr = Get-BasicAuthHeader "admin" $LocalAdminPassword

    if (Test-SonarAuth $BaseUrl $defaultHdr) {
        Write-Host "  Changement mot de passe admin initial…" -ForegroundColor DarkGray
        try {
            Invoke-WebRequest -Method POST -Uri "$BaseUrl/api/users/change_password" `
                -Headers $defaultHdr -UseBasicParsing -TimeoutSec 15 `
                -Body @{
                login            = "admin"
                previousPassword = "admin"
                password         = $LocalAdminPassword
            } | Out-Null
        } catch {
            # Peut déjà être changé en parallèle
        }
    }

    if (-not (Test-SonarAuth $BaseUrl $localHdr)) {
        throw @"
Auth Sonar locale impossible.
Ouvre $BaseUrl, connecte-toi, crée un User Token, puis :
  `$env:SONAR_LOCAL_TOKEN = '<token>'
  ou enregistre-le dans .sonar\local-token
"@
    }

    $tokenName = "slotkeeper-local"
    # Supprime un éventuel token du même nom
    try {
        Invoke-WebRequest -Method POST -Uri "$BaseUrl/api/user_tokens/revoke" `
            -Headers $localHdr -UseBasicParsing -TimeoutSec 15 `
            -Body @{ name = $tokenName } | Out-Null
    } catch {
        # absent = OK
    }

    $gen = Invoke-WebRequest -Method POST -Uri "$BaseUrl/api/user_tokens/generate" `
        -Headers $localHdr -UseBasicParsing -TimeoutSec 15 `
        -Body @{ name = $tokenName }
    $token = ($gen.Content | ConvertFrom-Json).token
    if (-not $token) {
        throw "Impossible de générer un token Sonar local."
    }

    $dir = Split-Path -Parent $TokenFile
    if (-not (Test-Path -LiteralPath $dir)) {
        New-Item -ItemType Directory -Path $dir | Out-Null
    }
    Set-Content -LiteralPath $TokenFile -Value $token -Encoding ascii -NoNewline
    Write-Host "  Token enregistré dans .sonar\local-token (gitignored)" -ForegroundColor DarkGray
    return $token
}

Write-Step "Docker"
if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    throw "Docker introuvable. Installe Docker Desktop."
}
if (-not (Test-DockerEngine)) {
    throw "Le moteur Docker n'est pas démarré. Ouvre Docker Desktop puis relance."
}

if (-not $SkipUp) {
    Write-Step "Démarrage SonarQube local"
    docker compose -f docker-compose.sonar.yml up -d
}

Write-Step "Attente API ($HostUrl)"
Wait-SonarReady -BaseUrl $HostUrl

$token = Initialize-LocalSonarToken -BaseUrl $HostUrl

Write-Step "Analyse locale (pas de cloud)"
npx --yes @sonar/scan "-Dsonar.host.url=$HostUrl" "-Dsonar.token=$token"
if ($LASTEXITCODE -ne 0) {
    throw "Analyse Sonar locale échouée (exit $LASTEXITCODE)."
}

Write-Host ""
Write-Host "Analyse OK — UI : $HostUrl/dashboard?id=SlotKeeper" -ForegroundColor Green
Write-Host "Corrige les issues new-code avant commit / deploy." -ForegroundColor Green
