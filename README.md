# SlotKeeper

Application desktop Windows pour synchroniser les sauvegardes de jeux entre plusieurs machines via un serveur **SFTP** privé (authentification par clé SSH).

![SlotKeeper](assets/logo-mark-256.png)

## Fonctionnalités

- Synchronisation manuelle Local ↔ Cloud avec résolution de conflits explicite
- Surveillance Launch / Close des `.exe` (upload auto à la fermeture du jeu)
- Catalogue multi-utilisateurs sur le SFTP (`games_catalog.json`)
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
3. Ajoutez un jeu (exécutable + dossier/fichier de sauvegarde)

Les mises à jour sont proposées automatiquement au démarrage (désactivable dans les paramètres).

## Configuration

La config locale est stockée dans :

```text
%APPDATA%\SlotKeeper\local_machine.json
```

Elle contient l’accès SFTP, le profil actif, les options et les jeux liés à **cette** machine.  
Ce fichier n’est **pas** versionné (secrets / chemins locaux).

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

### Build local (exe)

```powershell
.\build_exe.bat
```

Sortie : `dist\SlotKeeper.exe`

### Installateur Inno Setup (local)

1. Installer [Inno Setup 6](https://jrsoftware.org/isinfo.php)
2. Compiler :

```powershell
& "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe" /DMyAppVersion=1.0.10 installer\SlotKeeper.iss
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

1. Documente la version dans [`CHANGELOG.md`](CHANGELOG.md) (section `## X.Y.Z`, style résumé + New / Fixed / Install)
2. Lance :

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
- `SlotKeeper.exe`
- `update.json`

Les clients installés interrogent `releases/latest` et proposent l’installation silencieuse de la nouvelle version.

### Workflows GitHub Actions

| Workflow | Déclencheur | Rôle |
|----------|-------------|------|
| `CI` | push / PR | vérifie syntaxe + imports |
| `Release` | tag `v*` ou manuel | build exe + setup + publish Release |

## Structure

```text
SlotKeeper/
├── main.py
├── core/                 # config, SFTP, sync, watcher, updater
├── ui/                   # fenêtres PySide6 (Qt)
├── assets/               # logo SVG/PNG
├── installer/            # Inno Setup + icon.ico
├── scripts/              # build_icons, prepare_release
├── .github/workflows/    # CI + Release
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
