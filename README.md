# SlotKeeper

Application desktop Windows pour synchroniser les sauvegardes de jeux entre plusieurs machines via un serveur **SFTP** privé (authentification par clé SSH).

![SlotKeeper](assets/logo-mark-256.png)

## Fonctionnalités

- Synchronisation manuelle Local ↔ Cloud avec résolution de conflits explicite
- Multi-exécutables et multi-saves par jeu (launchers / miroirs alignés entre eux et avec le Cloud)
- Surveillance Launch / Close des `.exe` (upload auto à la fermeture, quel que soit le launcher)
- Catalogue multi-utilisateurs sur le SFTP (`games_catalog.json`) + dédup des doublons Cloud
- Cartes jeu : icônes (exe / image perso + recadrage), recherche, filtre de statut, tri
- Édition des jeux déjà liés (chemins, miroirs, icône)
- System Tray Windows (réduction dans la zone de notification)
- Démarrage avec Windows (optionnel)
- Auto-update via **GitHub Releases** + installateur Inno Setup

## Stack

- Python 3.11+
- **PySide6** (Qt 6, licence LGPL — permet un projet en MIT)
- paramiko (SFTP / SSH)
- psutil
- PyInstaller + Inno Setup (distribution)

## Installation (utilisateur)

1. Téléchargez `SlotKeeper_setup.exe` depuis la [page Releases](../../releases/latest)
2. Installez, puis configurez SFTP + profil dans **Paramètres**
3. Ajoutez un jeu : un ou plusieurs **exécutables** + un ou plusieurs **dossiers / fichiers de save**. SlotKeeper aligne les miroirs locaux et le Cloud

Les mises à jour sont proposées automatiquement au démarrage (désactivable dans les paramètres). Tray → **Vérifier les mises à jour** pour un check manuel.

## Configuration

Données locales (non versionnées) :

```text
%APPDATA%\SlotKeeper\
├── local_machine.json   # SFTP, profil, options, jeux liés à cette machine
└── icons\               # copies des icônes personnalisées
```

`local_machine.json` contient l’accès SFTP, le profil actif, les options et les jeux liés à **cette** machine (secrets / chemins locaux).

### Arborescence SFTP attendue

```text
<remote_root>/
└── users/
    └── <profil>/
        ├── games_catalog.json
        └── games/
            └── <game_id>/
                ├── data/       # sauvegarde active
                └── archive/    # snapshots horodatés
```

## Développement

### Prérequis

- Python 3.13 recommandé (3.11+ OK)
- Windows (tray + registre)

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
py -3.13 main.py
```

### Build local (onedir + setup)

```powershell
.\build_exe.bat
```

Sorties :
- `dist\SlotKeeper\SlotKeeper.exe` (onedir — démarrage rapide)
- `dist\SlotKeeper-portable.zip`
- `dist\SlotKeeper_setup.exe` (si Inno Setup est installé)

### Tester les mises à jour sans deploy GitHub

```powershell
# Terminal 1 — feed local
py -3.13 scripts\local_update_server.py --version 9.9.9 --dummy

# Terminal 2 — app avec overrides
$env:SLOTKEEPER_UPDATE_BASE_URL="http://127.0.0.1:8765"
$env:SLOTKEEPER_ALLOW_UPDATE_IN_DEV="1"
$env:SLOTKEEPER_UPDATE_ALLOW_SMALL="1"
py -3.13 main.py
# Menu tray → Vérifier les mises à jour
```

Ou en une commande (smoke + lancement) :

```powershell
powershell -ExecutionPolicy Bypass -File scripts\test_update_local.ps1 -DryRunOnly
powershell -ExecutionPolicy Bypass -File scripts\test_update_local.ps1
```

Tests unitaires :

```powershell
py -3.13 -m pytest tests/ -q
```

### Installateur Inno Setup (local)

1. Installer [Inno Setup 6](https://jrsoftware.org/isinfo.php)
2. Compiler :

```powershell
& "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe" /DMyAppVersion=1.0.23 installer\SlotKeeper.iss
```

Sortie : `dist\SlotKeeper_setup.exe`

### Logo / icônes

Sources vectorielles :

- `assets/logo.svg` — mark
- `assets/logo-wordmark.svg` — mark + texte

Régénérer `icon.ico` + PNG :

```powershell
pip install Pillow
py -3.13 scripts\build_icons.py
```

L’icône est utilisée par :

- la fenêtre + system tray
- l’exécutable PyInstaller (`--icon`)
- l’installateur Inno (`SetupIconFile`, raccourcis, désinstallation)

## Release & auto-update

### Déployer une version

1. Analyse **SonarQube locale** OK (`.\scripts\sonar_local.ps1` — voir [`AGENTS.md`](AGENTS.md)) avant commit / deploy ; pas de SonarCloud
2. Documente la version dans [`CHANGELOG.md`](CHANGELOG.md) (section `## X.Y.Z`, style résumé + New / Fixed / Install)
3. Lance :

```powershell
.\deploy.bat 1.0.1 "Notes courtes (optionnel)"
```

Cela :

1. vérifie que `CHANGELOG.md` contient `## 1.0.1`
2. bump la version **partout** (`core/version.py`, `installer/SlotKeeper.iss`, `update.json.example`, `build_exe.bat`, `README.md`)
3. commit + tag `v1.0.1`
4. push vers `origin` → déclenche `.github/workflows/release.yml` (notes détaillées + checksums)

La CI produit et publie sur la Release GitHub :

- `SlotKeeper_setup.exe`
- `SlotKeeper-portable.zip`
- `update.json` (feed auto-update + checksums SHA-256)

Les clients installés interrogent `releases/latest` (via `update.json`, sinon l’API Releases) et proposent la mise à jour.

### Workflows GitHub Actions

| Workflow | Déclencheur | Rôle |
|----------|-------------|------|
| `CI` | push / PR | vérifie syntaxe + imports |
| `Release` | tag `v*` ou manuel | build onedir + setup + publish Release |

## Structure

```text
SlotKeeper/
├── main.py
├── core/                 # config, SFTP, sync, catalogue, watcher, updater
├── ui/                   # fenêtres PySide6 (Qt), locales, icônes jeu
├── assets/               # logo SVG/PNG
├── installer/            # Inno Setup + icon.ico
├── scripts/              # bump_version, build_icons, tests update locaux
├── tests/
├── .github/workflows/    # CI + Release
├── CHANGELOG.md
├── build_exe.bat
├── deploy.bat / deploy.ps1
└── requirements.txt
```

## Licence

Ce projet est sous licence **MIT** — voir [`LICENSE`](LICENSE).

En résumé, le MIT autorise à :
- utiliser, modifier, redistribuer le code
- l’intégrer dans un projet open source **ou** propriétaire
- sans obligation de republier vos modifications

La seule condition : conserver la mention de copyright / licence.

> Les dépendances (ex. PySide6 en LGPL) gardent leurs propres licences.
