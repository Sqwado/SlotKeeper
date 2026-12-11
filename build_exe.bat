@echo off
setlocal EnableExtensions
cd /d "%~dp0"

set PY=py -3.13
%PY% -c "import sys; print(sys.executable)" 2>nul || set PY=python

echo Closing running SlotKeeper instances - needed to overwrite the exe...
taskkill /F /IM SlotKeeper.exe >nul 2>&1
ping -n 2 127.0.0.1 >nul

%PY% -m pip install -r requirements.txt
%PY% scripts\sync_locale_bundle.py
if errorlevel 1 exit /b 1
%PY% scripts\build_icons.py
if errorlevel 1 exit /b 1

REM --onedir : pas d'extraction _MEI a chaque lancement (cold start + update)
%PY% -m PyInstaller --noconfirm --clean --onedir --windowed --noupx --name SlotKeeper ^
  --icon icon.ico ^
  --add-data "icon.ico;." ^
  --add-data "installer/icon.ico;installer" ^
  --add-data "assets/logo-mark-256.png;assets" ^
  --add-data "assets/logo.svg;assets" ^
  --add-data "assets/ui;assets/ui" ^
  --add-data "ui/locales;ui/locales" ^
  --hidden-import=paramiko --hidden-import=psutil ^
  --hidden-import=PySide6.QtCore --hidden-import=PySide6.QtGui --hidden-import=PySide6.QtWidgets ^
  --hidden-import=PySide6.QtNetwork ^
  --exclude-module=PySide6.QtWebEngineCore --exclude-module=PySide6.QtWebEngineWidgets ^
  --exclude-module=PySide6.QtWebEngineQuick --exclude-module=PySide6.Qt3DCore ^
  --exclude-module=PySide6.Qt3DRender --exclude-module=PySide6.Qt3DAnimation ^
  --exclude-module=PySide6.QtCharts --exclude-module=PySide6.QtDataVisualization ^
  --exclude-module=PySide6.QtMultimedia --exclude-module=PySide6.QtMultimediaWidgets ^
  --exclude-module=PySide6.QtPdf --exclude-module=PySide6.QtPdfWidgets ^
  --exclude-module=PySide6.QtQuick --exclude-module=PySide6.QtQml ^
  --exclude-module=PySide6.QtBluetooth --exclude-module=PySide6.QtNfc ^
  --exclude-module=PySide6.QtPositioning --exclude-module=PySide6.QtLocation ^
  --exclude-module=PySide6.QtSensors --exclude-module=PySide6.QtSerialPort ^
  --exclude-module=PySide6.QtSerialBus --exclude-module=PySide6.QtSql ^
  --exclude-module=PySide6.QtTest --exclude-module=PySide6.QtUiTools ^
  --exclude-module=PySide6.scripts ^
  main.py
set ERR=%ERRORLEVEL%
if not "%ERR%"=="0" goto :build_fail

echo(
echo Onedir: dist\SlotKeeper\SlotKeeper.exe

echo Creating portable zip...
%PY% -c "import shutil; from pathlib import Path; root=Path('dist'); z=root/'SlotKeeper-portable'; shutil.make_archive(str(z), 'zip', root='dist', base_dir='SlotKeeper'); print('Portable:', z.with_suffix('.zip'))"
if errorlevel 1 goto :build_fail

set "ISCC="
if exist "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if exist "%ProgramFiles%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles%\Inno Setup 6\ISCC.exe"
if exist "%LocalAppData%\Programs\Inno Setup 6\ISCC.exe" set "ISCC=%LocalAppData%\Programs\Inno Setup 6\ISCC.exe"
if not defined ISCC goto :no_iscc

echo(
echo Building installer with Inno Setup...
"%ISCC%" /DMyAppVersion=1.0.17 "installer\SlotKeeper.iss"
if errorlevel 1 goto :installer_fail
echo Installer: dist\SlotKeeper_setup.exe
goto :done

:build_fail
echo(
echo BUILD FAILED. exit=%ERR%
echo If Acces refuse on dist\SlotKeeper, quit SlotKeeper from the tray and retry.
exit /b %ERR%

:installer_fail
echo(
echo INSTALLER BUILD FAILED.
exit /b 1

:no_iscc
echo(
echo Inno Setup not found - skipped installer.
echo Install Inno Setup 6, then: ISCC /DMyAppVersion=1.0.17 installer\SlotKeeper.iss
goto :done

:done
endlocal
exit /b 0
