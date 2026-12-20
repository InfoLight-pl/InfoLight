@echo off
chcp 65001 >nul
title InfoLight - Auto-Instalator i Kompilator Nuitka

if "%~1"=="" (
    echo ========================================================
    echo  Przeciagnij plik .py lub .pyw na ten plik nuitka.bat
    echo  albo kliknij prawym przyciskiem -^> Otworz za pomoca!
    echo ========================================================
    pause
    exit /b 1
)

set "TARGET_FILE=%~1"
set "TARGET_DIR=%~dp1"
set "TARGET_NAME=%~n1"
set "TARGET_EXT=%~nx1"

cd /d "%TARGET_DIR%"

:: 0. Zabezpieczenie przed lokalnym plikiem nuitka.py blokujacym modul
if exist "nuitka.py" (
    echo [UWAGA] Wykryto konfliktujacy plik nuitka.py w folderze!
    echo Zmieniam jego nazwe na nuitka_backup.txt ...
    move /Y "nuitka.py" "nuitka_backup.txt" >nul
)

:: 1. Sprawdzenie i automatyczna instalacja Pythona 3.12 przez winget
set "PY_CMD="
python --version >nul 2>&1 && set "PY_CMD=python"
if not defined PY_CMD (
    py -3 --version >nul 2>&1 && set "PY_CMD=py -3"
)

if not defined PY_CMD (
    echo [1/4] Nie wykryto Pythona. Instalowanie Python 3.12 przez winget...
    winget install --id Python.Python.3.12 -e --source winget --accept-package-agreements --accept-source-agreements
    if errorlevel 1 (
        echo [BLAD] Automatyczna instalacja Pythona nie powiodla sie.
        echo Zainstaluj recznie Python 3.12 ze strony python.org (zaznacz Add Python to PATH).
        pause
        exit /b 1
    )
    :: Odswiezenie sciezek po instalacji Pythona
    if exist "%LocalAppData%\Programs\Python\Python312\python.exe" (
        set "PATH=%LocalAppData%\Programs\Python\Python312;%LocalAppData%\Programs\Python\Python312\Scripts;%PATH%"
        set "PY_CMD=python"
    ) else (
        echo [INFO] Python zainstalowany. Uruchom ponownie ten plik nuitka.bat, aby odswiezyc srodowisko.
        pause
        exit /b 0
    )
) else (
    echo [1/4] Python wykryty poprawnie.
)

:: 2. Sprawdzenie i automatyczna instalacja Nuitki + zstandard + ordered-set
%PY_CMD% -B -c "import nuitka, zstandard, ordered_set" >nul 2>&1
if errorlevel 1 (
    echo [2/4] Instalowanie Nuitka + kompresja zstandard + ordered-set...
    %PY_CMD% -B -m pip install --upgrade pip
    %PY_CMD% -B -m pip install "nuitka[onefile]" zstandard ordered-set
    if errorlevel 1 (
        echo [BLAD] Nie udalo sie zainstalowac pakietow Nuitki przez pip.
        pause
        exit /b 1
    )
) else (
    echo [2/4] Nuitka oraz pakiety kompresji sa juz zainstalowane.
)

:: 3. Wykrywanie ikony w folderze projektu
set "ICON_OPT="
if exist "icon.ico" (
    set "ICON_OPT=--windows-icon-from-ico=icon.ico"
    echo [3/4] Wykryto ikone: icon.ico
) else (
    echo [3/4] Brak pliku icon.ico - kompilacja z domyslna ikona.
)

:: 4. Kompilacja pliku do skompresowanego EXE (kompilator gcc/depends pobierze sie automatycznie)
echo [4/4] Kompilowanie: %TARGET_EXT% -^> %TARGET_NAME%.exe ...
echo ========================================================
%PY_CMD% -B -m nuitka --standalone --onefile --assume-yes-for-downloads --windows-console-mode=disable --enable-plugin=tk-inter --nofollow-import-to=unittest,pydoc,doctest,test %ICON_OPT% --output-filename="%TARGET_NAME%.exe" "%TARGET_FILE%"

if errorlevel 1 (
    echo ========================================================
    echo [BLAD] Kompilacja nie powiodla sie! Sprawdz komunikat powyzej.
    pause
    exit /b 1
)

echo ========================================================
echo [SUKCES] Gotowe! Utworzono: "%TARGET_DIR%%TARGET_NAME%.exe"
pause
