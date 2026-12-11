# Changelog

Format inspiré des releases LarpCity : résumé en tête, puis sections groupées.

## 1.0.25 — 2026-12-11

### Summary

> - Langue « Système » fiable sous Windows ; icônes des jeux déjà liés poussées automatiquement vers le Cloud.

### Fixed

#### i18n
- Détection langue d’affichage Windows (API UI + `uiLanguages` Qt), plus robuste qu’un simple `QLocale.Language`

#### Sync
- Matérialisation des icônes depuis exe/sidecar au refresh, puis upload `icon.*` + `icon_file` catalogue pour les jeux déjà en place

## 1.0.24 — 2026-12-11

### Summary

> - Icônes Cloud syncées entre PC (y compris jeux non liés) ; dialogue jeu plus compact.

### New

#### Sync
- Icônes synchronisées via SFTP (`games/{id}/icon.*` + `icon_file` catalogue)
- Download / auto-update aussi pour les jeux Cloud non configurés sur ce PC

### Fixed

#### UI
- Dialogue Ajouter / Modifier : listes exe/saves qui ne s’étirent plus, hauteur adaptée à l’écran

## 1.0.23 — 2026-12-11

### Summary

> - Sync / tags / archives / lancer / journal pour saves hors launchers ; plus de micro-fenêtres Qt au démarrage.

### New

#### Sync & multi-PC
- Sync batch « À traiter », résumé taille/date avant sync, archives Cloud + restore
- Option session « ne pas sync à la fermeture »
- Dates local/cloud + machine de dernière sync sur les cartes ; tags + filtre

#### UX
- Lancer le jeu, journal d’événements local
- DnD exe/save (fenêtre + dialogue), raccourcis AppData/Documents, suggestions sidecar près de l’exe

### Fixed

#### UI
- Micro-fenêtres fantômes au démarrage / à l’enregistrement (widgets sans parent, listes de chemins)

## 1.0.22 — 2026-12-11

### Summary

> - La proposition de mise à jour au démarrage n’est plus avalée par le sync / les conflits.

### Fixed

#### Updates
- Vérif MAJ auto relancée si un modal ou une sync bloque au démarrage
- Flush de la MAJ en attente après refresh, sync et dialogues de conflit

### Changed

#### Quality
- Complexité cognitive Sonar réduite (`catalog_service`, `config_manager`, `workers`, `game_icons`)
- Analyse SonarQube **locale** (Docker) documentée ; gate avant commit / deploy

### Install

1. Acceptez la MAJ in-app depuis 1.0.21, ou installez `SlotKeeper_setup.exe` 1.0.22

## 1.0.21 — 2026-12-11

### Summary

> - Cartes plus lisibles (icônes, filtres, tri) ; formulaire jeu avec listes exe / saves compactes.

### New

#### UI
- Barre de recherche, filtre de statut et tri (nom / statut) sur la liste des jeux
- Icônes de jeu sur les cartes (extraction exe ou image perso)
- Icône personnalisée copiée dans `%APPDATA%\SlotKeeper\icons\` + dialogue recadrage / zoom
- Formulaire **Ajouter / Modifier** : lignes exe / saves avec nom court, parent en muted, badge Principal

### Changed

#### UI
- Chemins complets masqués sur les cartes (tooltip au survol)
- Compteurs `+N` retirés ; boutons Sync / Modifier / Retirer sur une seule ligne
- Boutons d’ajout / retrait alignés dans l’en-tête des sections Exécutables et Sauvegardes

### Install

1. Acceptez la MAJ in-app depuis 1.0.20, ou installez `SlotKeeper_setup.exe` 1.0.21

## 1.0.20 — 2026-12-11

### Summary

> - Plus de doublons Cloud après un échec d’ajout (ex. Death Stranding ×2 « Non lié »).

### Fixed

#### Catalogue
- Dédup automatique à l’actualisation (même `save_template_path` → une seule entrée)
- Réutilisation de l’id catalogue existant à l’ajout (plus de `…-2`, `…-3`)
- Masquage des entrées Cloud déjà couvertes par un jeu lié (même template)

#### Quality
- Ternaire imbriqué Sonar retiré dans `_recover_failed_text_write`

### Install

1. Acceptez la MAJ in-app depuis 1.0.19, ou installez `SlotKeeper_setup.exe` 1.0.20
2. **Actualiser** une fois pour purger les doublons déjà présents dans le catalogue

## 1.0.19 — 2026-12-11

### Summary

> - Correctif ajout de jeu / upload Cloud : plus d’`[Errno 2] No such file` sur le staging `data.tmp-*`.

### Fixed

#### Sync & SFTP
- L’archivage legacy ne déplace plus le staging `data.tmp-*` (rename final cassé)
- ENOENT Paramiko géré sur mkdir / listdir / remove / rename
- Écriture catalogue atomique avec restauration `.bak` si la bascule échoue
- Purge des `data.tmp-*` orphelins (> 2 h)

#### Quality
- Réduction complexité cognitive Sonar (`sftp_service`, `sync_engine`, `conflict_dialog`, `main_window`)

### Install

1. Acceptez la MAJ in-app depuis 1.0.18, ou installez `SlotKeeper_setup.exe` 1.0.19

## 1.0.18 — 2026-12-11

### Summary

> - Formulaire jeu catégorisé (exe / saves) ; multi-exe = même jeu ; choix sync si copies locales divergent.

### New

#### UI
- Formulaire **Ajouter / Modifier** : listes séparées Exécutables et Sauvegardes (+ lignes)
- Dialogue conflit : sélection d’une version locale quand les miroirs divergent

#### Sync / Watcher
- `extra_exes` : n’importe quel launcher du jeu déclenche la sync à la fermeture
- Alignement / upload depuis la copie locale choisie (plus seulement « la plus récente » en silence)

### Install

1. Acceptez la MAJ in-app depuis 1.0.17, ou installez `SlotKeeper_setup.exe` 1.0.18

## 1.0.17 — 2026-12-11

### Summary

> - Édition d’un jeu déjà lié : chemins, miroirs et mise à jour catalogue.

### New

#### UI
- Bouton **Modifier** sur les jeux liés (exe, save principale, miroirs)
- Alignement des miroirs + sync catalogue Cloud à l’enregistrement

### Install

1. Acceptez la MAJ in-app depuis 1.0.16, ou installez `SlotKeeper_setup.exe` 1.0.17

## 1.0.16 — 2026-12-11

### Summary

> - Miroirs de sauvegarde multi-launchers : même état de save entre dossiers locaux, et sync Cloud depuis la copie la plus récente.

### New

#### Sync
- Plusieurs dossiers/fichiers locaux par jeu (`local_save_mirrors`)
- À la sync / fermeture : upload depuis la save la plus récente, puis réplique vers tous les launchers
- Download Cloud répliqué sur tous les chemins locaux

### Install

1. Acceptez la MAJ in-app depuis 1.0.15, ou installez `SlotKeeper_setup.exe` 1.0.16

## 1.0.15 — 2026-12-11

### Summary

> - Correctif CI release : `prepare_release` ne plantait plus sur une référence `os` orpheline.

### Fixed

#### Release
- Retrait de `_ = os` résiduel après nettoyage Sonar (NameError en CI)

#### Quality
- Condition cloud toujours vraie dans `_compare_result`
- `_build_panel` : un seul `return` (plus de double return identique)
- Serveur de test local : suppression S5332 (HTTP loopback intentionnel)

### Install

1. Acceptez la MAJ in-app depuis 1.0.13, ou installez `SlotKeeper_setup.exe` 1.0.15


## 1.0.14 — 2026-12-11

### Summary

> - Qualité SonarCloud : complexité, duplications, path traversal du serveur de test local, littéraux et accessibilité UI.

### Fixed

#### Quality / Security
- Refactor complexité cognitive (`updater`, `sftp`, `sync`, `windows_integration`, `catalog`, UI)
- Constantes pour littéraux répétés ; `startswith` en tuple ; exceptions redondantes retirées
- Serveur de test local : validation anti path-traversal, loopback uniquement
- `prepare_release` : remplacement sans regex à backtracking
- Labels UI associés (`setBuddy`) et noms accessibles

### Install

1. (Release CI annulée — utiliser 1.0.15)

## 1.0.13 — 2026-12-11

### Summary

> - Update launcher robuste (prepare à chaud → fermeture courte → swap onedir), packaging `--onedir`, démarrage Windows allégé, SFTP à la demande, tests locaux sans deploy.

### Changed

#### Updates
- Prepare à chaud : download + extract zip avant quit ; fast-path `robocopy` (Inno en fallback)
- Helper silencieux (`wscript` + PowerShell Hidden) — plus de terminal visible
- Relance unique, sync ARP (`DisplayVersion` / Applications), report au prochain démarrage possible
- Asset portable = `SlotKeeper-portable.zip` ; feed local via `SLOTKEEPER_UPDATE_BASE_URL`

#### Packaging / Startup
- PyInstaller `--onedir` (froid start sans extraction `_MEI`)
- Une seule entrée démarrage Windows ; purge des doublons Run
- Boot `--minimized` différé (watcher / SFTP / check update)

#### Sync & UI
- `sync_on_app_startup` respecté (plus de refresh forcé si désactivé)
- Métadonnées locales avant connexion SFTP ; moins d’allers-retours catalogue
- Dialogues en singleton (update, settings, add/link, conflits)

### Install

1. Acceptez la MAJ in-app depuis 1.0.12, ou installez `SlotKeeper_setup.exe` 1.0.13
2. Pour tests locaux sans GitHub : `scripts/local_update_server.py` + env `SLOTKEEPER_UPDATE_*`

## 1.0.12 — 2026-12-11

### Summary

> - Correctif auto-update : plus de blocage sur une fenêtre noire `find "PID"` (attente stdin infinie).

### Fixed

#### Updates
- Attente de fermeture via PowerShell (plus de `tasklist | find`)
- Retrait de `DETACHED_PROCESS` qui cassait les pipes du helper `.cmd`

### Install

1. Si une fenêtre noire `find "…"` reste ouverte : fermez-la, SlotKeeper 1.0.11 est déjà installable via le setup
2. Passez en 1.0.12 pour les prochaines MAJ in-app

## 1.0.11 — 2026-12-11

### Summary

> - Correctifs d’intégrité sync (empreinte contenu, transferts atomiques) + update/config plus robustes.

### Fixed

#### Sync & Cloud
- Comparaison Local/Cloud sur empreinte `chemin+taille` (plus de faux « À jour » sur saves taille fixe)
- Download / upload atomiques (staging puis replace) — plus de save perdue ou `data/` tronqué
- Type fichier/dossier mémorisé avant suppression ; `is_single_file` du catalogue respecté
- Upload auto à la fermeture du jeu uniquement si Local ≠ Cloud
- Verrou par jeu pendant sync ; catalogue écrit en `.tmp` + rename
- Plus de fichier save vide à la liaison Cloud

#### Updates
- `apply_update.cmd` en page de code OEM ; relance même en cas d’échec apply
- Vérification Content-Length + SHA-256 (`update.json`) ; cancel interruptible
- Timeouts d’attente PID ; cible Inno via `InstallLocation` ; purge staging

#### App / Config
- `local_machine.json` atomique + backup ; instance unique via `QLockFile`
- game_id unique ; watcher sur chemin exe ; deps Python figées

### Install

1. Installez `SlotKeeper_setup.exe` 1.0.11 (ou MAJ in-app depuis 1.0.10)

## 1.0.10 — 2026-12-11

### Summary

> - Correctif auto-update : plus de `Failed to load Python DLL` à la réouverture (héritage `_PYI_*` / PyInstaller 6.10+).

### Fixed

#### Updates
- Relance avec `PYINSTALLER_RESET_ENVIRONMENT=1` et purge des variables `_PYI_*` / `_MEIPASS*`
- Helper démarré via `Popen` + env nettoyé (évite le faux mode « worker » qui charge un `_MEI` déjà effacé)

### Install

1. Si la MAJ a planté à la réouverture : lance SlotKeeper depuis le menu Démarrer (le binaire est déjà à jour)
2. Ou installe une fois `SlotKeeper_setup.exe` 1.0.10 — les MAJ suivantes se rouvriront correctement

## 1.0.9 — 2026-12-11

### Summary

> - MAJ in-app plus propre : installateur silencieux Inno (version Windows à jour) + libellé « SlotKeeper » sans « version X.Y.Z » dans Applications.

### Changed

#### Updates / Installer
- Priorité au `SlotKeeper_setup.exe` silencieux (ARP / désinstall cohérents) ; swap `.exe` seulement en fallback
- Sync `DisplayVersion` / `DisplayName` registre si fallback portable
- `UninstallDisplayName` / `AppVerName` = SlotKeeper (plus de doublon « version … » dans le nom)

### Install

1. Depuis 1.0.7/1.0.8 : installez **une fois** `SlotKeeper_setup.exe` 1.0.9 (ancien updater)
2. Les MAJ suivantes mettent aussi à jour la fiche dans « Applications »

## 1.0.8 — 2026-12-11

### Summary

> - Auto-update entièrement refait (style launcher) : préparation pendant que l’app reste ouverte, puis fermeture / réouverture à jour — plus de crash `python313.dll`.

### Changed

#### Updates
- Flux prepare → handoff → apply → relaunch (plus d’installation depuis le worker pendant que le process vit)
- Préférence swap portable `SlotKeeper.exe` (évite Inno + Job Object PyInstaller)
- Staging dans `%LOCALAPPDATA%\SlotKeeper\updates` + helper `apply_update.cmd` hors Job Object
- Dialogue de progression pendant le téléchargement ; quit propre (`QApplication.quit`) avant le remplacement
- `update.json` publie aussi `portable_url`

### Install

1. Si vous êtes encore sur 1.0.6/1.0.7 et que la MAJ in-app plante : installez **une fois** `SlotKeeper_setup.exe` à la main
2. Ensuite les MAJ in-app suivront le nouveau flux launcher

## 1.0.7 — 2026-12-11

### Summary

> - Correctif UI : flèches des listes et +/− des champs numériques de nouveau visibles dans les builds Release.

### Fixed

#### Interface / Packaging
- `assets/ui` emballé dans le workflow GitHub Release (PyInstaller `--add-data`)
- Fallback : génération des icônes dans `%APPDATA%\\SlotKeeper\\ui-icons` si absentes du bundle

### Install

1. Acceptez la MAJ in-app, ou installez `SlotKeeper_setup.exe` depuis cette Release

## 1.0.6 — 2026-12-11

### Summary

> - Correctif auto-update : plus de crash `Failed to load Python DLL` (`_MEI*/python313.dll`) après MAJ.

### Fixed

#### Updates
- Une seule relance après setup (plus de double start Inno + script)
- `/NORESTARTAPPLICATIONS` + attente qu’aucun `SlotKeeper.exe` ne reste
- Relance uniquement si le setup a réussi (`ERRORLEVEL`)

### Install

1. Si vous voyez l’erreur Python DLL : lancez **une fois** `SlotKeeper_setup.exe` à la main depuis cette Release
2. Les MAJ suivantes pourront se faire in-app

## 1.0.5 — 2026-12-11

### Summary

> - Correctif sync : plus de faux « Différences détectées » juste après avoir pris la version Cloud.

### Fixed

#### Sync & Cloud
- Comparaison Local/Cloud sur nombre de fichiers + taille (le mtime ne déclenche plus un conflit)
- Download : conservation des dates de modification distantes sur les fichiers locaux

### Install

1. Acceptez la MAJ in-app, ou installez `SlotKeeper_setup.exe` depuis cette Release  
   (si vous êtes encore ≤ 1.0.3, installez **une fois à la main** — voir notes 1.0.4)

## 1.0.4 — 2026-12-11

### Summary

> - Correctif critique auto-update : l’installateur silencieux était tué avec l’app (Job Object PyInstaller), donc la version installée ne bougeait jamais.

### Fixed

#### Updates
- Lancement du setup **hors** du Job Object (`ShellExecute` + script `.cmd` qui attend la fin du PID)
- Relance Inno dédiée au mode `/VERYSILENT`
- `GITHUB_REPO` figé par défaut (`Sqwado/SlotKeeper`) dans le binaire

### Install

1. **Une fois** : lancez manuellement `SlotKeeper_setup.exe` (Downloads ou cette Release) — les builds ≤ 1.0.3 ne peuvent pas s’auto-réparer
2. Ensuite les MAJ in-app fonctionneront

## 1.0.3 — 2026-12-11

### Summary

> - Correctif sync : la comparaison Cloud n’incluait plus à tort le dossier `archive/`, ce qui empêchait d’être « à jour ».

### Fixed

#### Sync & Cloud
- Métadonnées Cloud : exclusion de `archive/` pour éviter des conflits faux en boucle
- Upload : archivage aussi de l’ancien layout (fichiers à la racine `games/<id>/`)
- Download : ne traite plus un dossier dont le nom contient un point comme un fichier unique

### Install

1. Acceptez la MAJ in-app, ou installez `SlotKeeper_setup.exe` depuis cette Release

## 1.0.2 — 2026-12-11

### Summary

> - Correctif auto-update : l’application se relance après une mise à jour silencieuse.

### Fixed

#### Updates
- Après `/VERYSILENT`, Inno ne relançait pas SlotKeeper (`skipifsilent` sur l’entrée `[Run]`)
- L’updater planifie maintenant un `start` de `SlotKeeper.exe` une fois le setup terminé

### Install

1. Lancez SlotKeeper (manuel si la 1.0.1 ne s’est pas rouverte) et acceptez la MAJ 1.0.2
2. Ou installez `SlotKeeper_setup.exe` depuis cette Release

## 1.0.1 — 2026-12-11

### Summary

> - Correctifs multi-PC : retirer un jeu local et lier une save Cloud depuis un second poste.
> - Interface paramètres : sections style onglet (titre lié à la zone) + flèches des listes / +/− des nombres.
> - Résolution Cloud plus tolérante (`data/`, racine du jeu, archives).

### Fixed

#### Sync & Cloud
- Le bouton **Retirer** n’avait aucun effet (le clic `clicked(bool)` écrasait l’id du jeu par `False`)
- Liaison depuis le Cloud : plus d’échec « sauvegarde introuvable » quand la save est sous `games/<id>/` (sans `data/`) ou en archive
- Message d’erreur Cloud plus explicite (Remote root + contenu vu via SFTP)

#### Interface
- Titres de sections paramètres intégrés à la zone (excroissance type onglet navigateur)
- Flèches des listes déroulantes et +/− des champs numériques visibles (thème sombre / clair)

### Install

1. Téléchargez `SlotKeeper_setup.exe` depuis cette Release (ou acceptez la MAJ in-app)
2. Sur le second PC : Paramètres SFTP (même Remote root que le partage) → Configurer le jeu Cloud

## 1.0.0 — 2026-12-11

### Summary

> - Première version publique de **SlotKeeper** : sync de sauvegardes de jeux via SFTP, résident dans la zone de notification Windows.
> - Téléchargements : `SlotKeeper_setup.exe` (installation) ou `SlotKeeper.exe` (portable).
> - Langue et thème suivent Windows par défaut, avec override dans Paramètres.
> - Auto-update via les GitHub Releases (`update.json`).

### New

#### Sync & Cloud
- Synchronisation des sauvegardes locales ↔ Cloud (SFTP / Paramiko)
- Détection des conflits (local / cloud / différent) avec résolution guidée
- Publication d’un jeu vers le Cloud et liaison d’un jeu Cloud sur un autre PC
- Archives distantes limitées (configurable) + option copie locale `_backup_local`
- Sync au démarrage de l’app (option)

#### Application Windows
- Fenêtre principale + icône dans la zone de notification (flèche ^)
- Double-clic = fenêtre ; « Démarrer avec Windows » = `--minimized` en tray
- Instance unique (second lancement ramène la fenêtre)
- Surveillance des processus de jeux (statut « en cours d’exécution »)

#### Interface
- Thème **Système / Sombre / Clair**
- Langue **Système / Français / English** (`ui/locales/*.json`)
- Interrupteurs (switch) à la place des cases à cocher dans les paramètres
- Paramètres SFTP, profil, apparence, options de sync

#### Packaging & updates
- Build one-file PyInstaller + installateur Inno Setup
- Icônes app / setup / tray
- Vérification des mises à jour au démarrage + install silencieuse du setup
- Pipeline CI/CD GitHub Actions (tag `v*` → Release)

### Install

1. Téléchargez `SlotKeeper_setup.exe` depuis cette Release
2. Installez (per-user, pas besoin d’admin)
3. Configurez SFTP + profil, puis activez « Démarrer avec Windows » si besoin

### Notes

- Clé SSH privée requise pour le serveur SFTP
- Fermer la fenêtre réduit dans le tray ; « Quitter » dans le menu de l’icône arrête l’app
