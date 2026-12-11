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
            Write-Host "  En attente de SonarQube ($($_.Exception.Message))…" -ForegroundColor DarkGray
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
        Write-Verbose "Auth Sonar refusée : $($_.Exception.Message)"
        return $false
    }
}

function Invoke-SonarFormPost {
    param(
        [string]$BaseUrl,
        [string]$ApiPath,
        [hashtable]$Headers,
        [hashtable]$Body,
        [string]$OkHint
    )
    try {
        Invoke-WebRequest -Method POST -Uri "$BaseUrl$ApiPath" `
            -Headers $Headers -UseBasicParsing -TimeoutSec 15 `
            -Body $Body
        return $true
    } catch {
        Write-Host "  $OkHint ($($_.Exception.Message))" -ForegroundColor DarkGray
        return $false
    }
}

function Test-StoredLocalToken([string]$BaseUrl, [string]$Token) {
    if (-not $Token) {
        return $false
    }
    if (Test-SonarAuth $BaseUrl @{ Authorization = "Bearer $Token" }) {
        return $true
    }
    return (Test-SonarAuth $BaseUrl (Get-BasicAuthHeader $Token ""))
}

function Get-CachedLocalToken([string]$BaseUrl) {
    if ($env:SONAR_LOCAL_TOKEN) {
        return $env:SONAR_LOCAL_TOKEN
    }
    if (-not (Test-Path -LiteralPath $TokenFile)) {
        return $null
    }
    $existing = (Get-Content -LiteralPath $TokenFile -Raw).Trim()
    if (Test-StoredLocalToken $BaseUrl $existing) {
        return $existing
    }
    Write-Host "  Token .sonar\local-token invalide — nouveau bootstrap" -ForegroundColor DarkGray
    return $null
}

function Ensure-LocalAdminPassword([string]$BaseUrl) {
    $defaultHdr = Get-BasicAuthHeader "admin" "admin"
    $localHdr = Get-BasicAuthHeader "admin" $LocalAdminPassword

    if (Test-SonarAuth $BaseUrl $defaultHdr) {
        Write-Host "  Changement mot de passe admin initial…" -ForegroundColor DarkGray
        $null = Invoke-SonarFormPost -BaseUrl $BaseUrl `
            -ApiPath "/api/users/change_password" `
            -Headers $defaultHdr `
            -Body @{
                login            = "admin"
                previousPassword = "admin"
                password         = $LocalAdminPassword
            } `
            -OkHint "change_password ignoré (déjà appliqué ?)"
    }

    if (-not (Test-SonarAuth $BaseUrl $localHdr)) {
        throw @"
Auth Sonar locale impossible.
Ouvre $BaseUrl, connecte-toi, crée un User Token, puis :
  `$env:SONAR_LOCAL_TOKEN = '<token>'
  ou enregistre-le dans .sonar\local-token
"@
    }
    return $localHdr
}

function New-LocalUserToken([string]$BaseUrl, [hashtable]$Headers) {
    $tokenName = "slotkeeper-local"
    $null = Invoke-SonarFormPost -BaseUrl $BaseUrl `
        -ApiPath "/api/user_tokens/revoke" `
        -Headers $Headers `
        -Body @{ name = $tokenName } `
        -OkHint "revoke ignoré (token absent)"

    $gen = Invoke-WebRequest -Method POST -Uri "$BaseUrl/api/user_tokens/generate" `
        -Headers $Headers -UseBasicParsing -TimeoutSec 15 `
        -Body @{ name = $tokenName }
    $token = ($gen.Content | ConvertFrom-Json).token
    if (-not $token) {
        throw "Impossible de générer un token Sonar local."
    }
    return $token
}

function Save-LocalToken([string]$Token) {
    $dir = Split-Path -Parent $TokenFile
    if (-not (Test-Path -LiteralPath $dir)) {
        New-Item -ItemType Directory -Path $dir | Out-Null
    }
    Set-Content -LiteralPath $TokenFile -Value $Token -Encoding ascii -NoNewline
    Write-Host "  Token enregistré dans .sonar\local-token (gitignored)" -ForegroundColor DarkGray
}

function Initialize-LocalSonarToken([string]$BaseUrl) {
    $cached = Get-CachedLocalToken -BaseUrl $BaseUrl
    if ($cached) {
        return $cached
    }

    Write-Step "Bootstrap auth locale (admin)"
    $localHdr = Ensure-LocalAdminPassword -BaseUrl $BaseUrl
    $token = New-LocalUserToken -BaseUrl $BaseUrl -Headers $localHdr
    Save-LocalToken -Token $token
    return $token
}

function Get-TokenAuthHeaders([string]$Token) {
    return @{ Authorization = "Bearer $Token" }
}

function Ensure-ComprehensivePythonProfile([string]$BaseUrl, [string]$Token) {
    # Par défaut Community = "Sonar way core" (sans S3776 / catch vides).
    # On force "Sonar way comprehensive" pour se rapprocher de SonarCloud.
    $hdr = Get-TokenAuthHeaders $Token
    $ok = Invoke-SonarFormPost -BaseUrl $BaseUrl `
        -ApiPath "/api/qualityprofiles/add_project" `
        -Headers $hdr `
        -Body @{
            language       = "py"
            qualityProfile = "Sonar way comprehensive"
            project        = "SlotKeeper"
        } `
        -OkHint "profil py comprehensive (déjà associé ?)"
    if ($ok) {
        Write-Host "  Profil Python : Sonar way comprehensive" -ForegroundColor DarkGray
    }
}

function Ensure-LocalQualityGate([string]$BaseUrl, [string]$Token) {
    # QG Sonar par défaut exige new_coverage / hotspots — non branchés ici.
    # Gate locale : new_violations = 0 + duplications.
    $hdr = Get-TokenAuthHeaders $Token
    $gateName = "SlotKeeper local"
    $gates = Invoke-RestMethod -Uri "$BaseUrl/api/qualitygates/list" -Headers $hdr
    $existing = $gates.qualitygates | Where-Object { $_.name -eq $gateName } | Select-Object -First 1
    if (-not $existing) {
        Invoke-RestMethod -Method POST -Uri "$BaseUrl/api/qualitygates/create" `
            -Headers $hdr -Body @{ name = $gateName } | Out-Null
        Write-Host "  Quality gate créée : $gateName" -ForegroundColor DarkGray
    }

    $show = Invoke-RestMethod -Uri "$BaseUrl/api/qualitygates/show?name=$([uri]::EscapeDataString($gateName))" -Headers $hdr
    foreach ($cond in @($show.conditions)) {
        if ($cond.metric -in @("new_coverage", "new_security_hotspots_reviewed")) {
            $null = Invoke-SonarFormPost -BaseUrl $BaseUrl `
                -ApiPath "/api/qualitygates/delete_condition" `
                -Headers $hdr `
                -Body @{ id = $cond.id } `
                -OkHint "condition $($cond.metric) déjà absente"
        }
    }

    $null = Invoke-SonarFormPost -BaseUrl $BaseUrl `
        -ApiPath "/api/qualitygates/select" `
        -Headers $hdr `
        -Body @{ projectKey = "SlotKeeper"; gateName = $gateName } `
        -OkHint "quality gate déjà sélectionnée"
    Write-Host "  Quality gate : $gateName (violations + duplications)" -ForegroundColor DarkGray
}

function Get-LocalQualityGateStatus([string]$BaseUrl, [string]$Token) {
    $hdr = Get-TokenAuthHeaders $Token
    $deadline = (Get-Date).AddSeconds(60)
    while ((Get-Date) -lt $deadline) {
        $qg = Invoke-RestMethod -Uri "$BaseUrl/api/qualitygates/project_status?projectKey=SlotKeeper" -Headers $hdr
        $status = $qg.projectStatus.status
        if ($status -ne "NONE") {
            return $qg.projectStatus
        }
        Start-Sleep -Seconds 2
    }
    return $null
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

Write-Step "Profils / Quality Gate locaux"
Ensure-ComprehensivePythonProfile -BaseUrl $HostUrl -Token $token
Ensure-LocalQualityGate -BaseUrl $HostUrl -Token $token

Write-Step "Analyse locale (pas de cloud)"
npx --yes @sonar/scan "-Dsonar.host.url=$HostUrl" "-Dsonar.token=$token"
if ($LASTEXITCODE -ne 0) {
    throw "Analyse Sonar locale échouée (exit $LASTEXITCODE)."
}

Write-Step "Quality Gate"
$qg = Get-LocalQualityGateStatus -BaseUrl $HostUrl -Token $token
if (-not $qg) {
    throw "Quality Gate indisponible (rapport encore en traitement ?)."
}
Write-Host "  status=$($qg.status)" -ForegroundColor $(if ($qg.status -eq "OK") { "Green" } else { "Yellow" })
foreach ($c in $qg.conditions) {
    Write-Host ("  {0}: {1} (actual={2}, threshold={3})" -f $c.metricKey, $c.status, $c.actualValue, $c.errorThreshold) -ForegroundColor DarkGray
}
if ($qg.status -ne "OK") {
    throw "Quality Gate KO — corrige les issues avant commit / deploy. UI: $HostUrl/dashboard?id=SlotKeeper"
}

Write-Host ""
Write-Host "Analyse OK — UI : $HostUrl/dashboard?id=SlotKeeper" -ForegroundColor Green
Write-Host "Corrige les issues new-code avant commit / deploy." -ForegroundColor Green
