; SlotKeeper — installateur Inno Setup (onedir)
; Icône : méthode standard Inno (FAQ + docs SetupIconFile)
;   SetupIconFile=icon.ico          → icône du setup.exe
;   UninstallDisplayIcon={app}\exe  → icône dans Apps & fonctionnalités
;
; Le .ico doit contenir au moins 16, 32, 48, 64, 256 (recommandation officielle).

#ifndef MyAppVersion
  #define MyAppVersion "1.0.25"
#endif

#define MyAppName "SlotKeeper"
#define MyAppPublisher "SlotKeeper"
#ifndef MyAppURL
  #define MyAppURL "https://github.com/OWNER/SlotKeeper"
#endif
#define MyAppExeName "SlotKeeper.exe"

[Setup]
AppId={{8F3C2A91-6B47-4E1D-9C55-2A1D8E4F7B30}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
; Nom propre dans « Applications » (évite « SlotKeeper version X.Y.Z »)
AppVerName={#MyAppName}
UninstallDisplayName={#MyAppName}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}
AppUpdatesURL={#MyAppURL}
DefaultDirName={localappdata}\Programs\{#MyAppName}
UninstallDisplayIcon={app}\{#MyAppExeName}
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
DisableProgramGroupPage=yes
; Install per-user : compatible avec la clé HKCU Run (autostart), sans warning UsedUserAreas.
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=SlotKeeper_setup
SetupIconFile=icon.ico
SolidCompression=yes
WizardStyle=modern
RestartIfNeededByRun=true
CloseApplications=force
; non : l'auto-update relance explicitement (évite double start / crash _MEI)
RestartApplications=no
DisableFinishedPage=no
DisableWelcomePage=yes
VersionInfoVersion={#MyAppVersion}
VersionInfoCompany={#MyAppPublisher}
VersionInfoProductName={#MyAppName}
SetupMutex=SlotKeeperSetupMutex

[Languages]
Name: "french"; MessagesFile: "compiler:Languages\French.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked
Name: "autostart"; Description: "Lancer SlotKeeper avec Windows (zone de notification)"; GroupDescription: "Démarrage"; Flags: unchecked

[Files]
; Onedir complet
Source: "..\dist\SlotKeeper\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "icon.ico"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Registry]
; Une seule entrée Run (ValueName=SlotKeeper) — l'app purge les doublons au démarrage
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "SlotKeeper"; ValueData: """{app}\{#MyAppExeName}"" --minimized"; Flags: uninsdeletevalue; Tasks: autostart

[Run]
; Install interactive uniquement. En /VERYSILENT la relance est faite par
; core/updater.py (une seule fois) — double start = crash PyInstaller _MEI / python313.dll.
Filename: "{app}\{#MyAppExeName}"; Description: "Lancer SlotKeeper"; Flags: nowait postinstall; Check: not WizardSilent
