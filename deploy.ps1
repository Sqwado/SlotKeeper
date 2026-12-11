<#
.SYNOPSIS
  Déploie une nouvelle version SlotKeeper (bump partout + tag Git -> GitHub Actions Release).

.EXAMPLE
  .\deploy.ps1 1.0.1
  .\deploy.ps1 1.0.2 -Changelog "Fix sync + tray"
  .\deploy.ps1 1.0.3 -SkipCommit
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true, Position = 0)]
    [string]$Version,

    [Parameter(Position = 1)]
    [string]$Changelog = "",

    [switch]$SkipCommit,
    [switch]$DryRun
)

$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot

function Write-Step([string]$Message) {
    Write-Host ""
    Write-Host "==> $Message" -ForegroundColor Cyan
}

# --- Normalize version / tag ---
$Version = $Version.Trim().TrimStart("v", "V")
if ($Version -notmatch '^\d+\.\d+\.\d+$') {
    throw "Version invalide: '$Version'. Attendu: X.Y.Z (ex: 1.0.1)"
}
$Tag = "v$Version"
if (-not $Changelog) {
    $Changelog = "SlotKeeper $Version"
}

Write-Host "SlotKeeper deploy" -ForegroundColor Green
Write-Host "  version   : $Version"
Write-Host "  tag       : $Tag"
Write-Host "  changelog : $Changelog"
Write-Host "  notes     : CHANGELOG.md section ## $Version (détails New/Fixed)"

# --- Preconditions ---
Write-Step "Vérifications Git"
if (-not (Test-Path ".git")) {
    throw "Pas de dépôt Git. Initialise / clone le repo d'abord."
}

$branch = (git rev-parse --abbrev-ref HEAD).Trim()
Write-Host "  branche : $branch"

$remote = (git remote get-url origin 2>$null)
if (-not $remote) {
    throw "Remote 'origin' manquant. Ajoute: git remote add origin <url>"
}
Write-Host "  origin  : $remote"

$existingTag = git tag -l $Tag
if ($existingTag) {
    throw "Le tag $Tag existe déjà. Choisis une autre version."
}

$status = git status --porcelain
if ($status -and -not $SkipCommit) {
    Write-Host "  working tree non vide — les changements seront inclus dans le commit de release"
} elseif ($status -and $SkipCommit) {
    Write-Host "  attention: working tree dirty + -SkipCommit (le tag pointera sur HEAD actuel)" -ForegroundColor Yellow
}

# --- Changelog check ---
Write-Step "Vérification CHANGELOG.md"
$changelogPath = Join-Path $PSScriptRoot "CHANGELOG.md"
if (-not (Test-Path $changelogPath)) {
    throw "CHANGELOG.md manquant — ajoute une section ## $Version avant de déployer."
}
$changelogText = Get-Content -LiteralPath $changelogPath -Raw
if ($changelogText -notmatch "(?m)^##\s+$([regex]::Escape($Version))\b") {
    throw "CHANGELOG.md sans section '## $Version'. Documente New/Fixed avant le tag (style LarpCity)."
}
Write-Host "  section ## $Version trouvée"

# --- Bump version everywhere ---
Write-Step "Bump version dans tout le repo"
$py = "py"
if (Get-Command py -ErrorAction SilentlyContinue) {
    $pyArgs = @("-3.13", "scripts/bump_version.py", "--version", $Version)
} else {
    $py = "python"
    $pyArgs = @("scripts/bump_version.py", "--version", $Version)
}

if ($DryRun) {
    Write-Host "  [dry-run] $py $($pyArgs -join ' ')"
} else {
    & $py @pyArgs
    if ($LASTEXITCODE -ne 0) {
        throw "bump_version.py a échoué"
    }
}

# --- Commit ---
if (-not $SkipCommit) {
    Write-Step "Commit release"
    if ($DryRun) {
        Write-Host "  [dry-run] git add/commit"
    } else {
        git add `
            core/version.py `
            installer/SlotKeeper.iss `
            update.json.example `
            build_exe.bat `
            README.md
        git add -A
        $pending = git status --porcelain
        if ($pending) {
            git commit -m "Release $Tag`n`n$Changelog"
        } else {
            Write-Host "  rien à committer"
        }
    }
}

# --- Tag + push ---
Write-Step "Tag + push (déclenche GitHub Actions Release)"
if ($DryRun) {
    Write-Host "  [dry-run] git tag $Tag"
    Write-Host "  [dry-run] git push origin $branch"
    Write-Host "  [dry-run] git push origin $Tag"
} else {
    git tag -a $Tag -m "$Changelog"
    git push -u origin HEAD
    git push origin $Tag
}

# --- Optional: follow workflow ---
Write-Step "Suivi"
$repoMatch = [regex]::Match($remote, 'github\.com[:/](.+?)(?:\.git)?$')
if ($repoMatch.Success) {
    $repo = $repoMatch.Groups[1].Value.Replace('\', '/')
    $actionsUrl = "https://github.com/$repo/actions"
    $releaseUrl = "https://github.com/$repo/releases/tag/$Tag"
    Write-Host "  Actions : $actionsUrl"
    Write-Host "  Release : $releaseUrl"
    if (Get-Command gh -ErrorAction SilentlyContinue) {
        Write-Host ""
        Write-Host "Attente du workflow Release (gh)…" -ForegroundColor DarkGray
        try {
            gh run watch --repo $repo --exit-status 2>$null
        } catch {
            Write-Host "  (lance manuellement: gh run list --workflow=release.yml)" -ForegroundColor DarkGray
        }
    } else {
        Write-Host "  Astuce: installe GitHub CLI (gh) pour suivre le build en live." -ForegroundColor DarkGray
    }
} else {
    Write-Host "  Push OK. Surveille l'onglet Actions de ton dépôt GitHub."
}

Write-Host ""
Write-Host "Deploy lancé pour $Tag" -ForegroundColor Green
if (-not $DryRun) {
    Write-Host "Les PCs avec SlotKeeper proposeront la MAJ une fois la Release publiée."
}
