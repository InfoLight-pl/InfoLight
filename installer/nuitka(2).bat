@echo off
chcp 65001 >nul
title InfoLight - Auto-Instalator i Kompilator Nuitka

set "TARGET_FILE=%~1"
if "%TARGET_FILE%"=="" (
    echo ========================================================
    echo  Przeciagnij plik .py lub .pyw tutaj i wcisnij Enter:
    echo ========================================================
    set /p "TARGET_FILE=Sciezka do pliku: "
)

set "TARGET_FILE=%TARGET_FILE:"=%"
if "%TARGET_FILE%"=="" (
    echo [BLAD] Nie podano zadnego pliku.
    pause
    exit /b 1
)

if not exist "%TARGET_FILE%" (
    echo [BLAD] Plik nie istnieje: "%TARGET_FILE%"
    pause
    exit /b 1
)

for %%F in ("%TARGET_FILE%") do (
    set "TARGET_DIR=%%~dpF"
    set "TARGET_NAME=%%~nF"
    set "TARGET_EXT=%%~nxF"
)

cd /d "%TARGET_DIR%"

if exist "nuitka.py" (
    echo [UWAGA] Wykryto konfliktujacy plik nuitka.py w folderze!
    move /Y "nuitka.py" "nuitka_backup.txt" >nul
)

set "PY_EXE="
for %%P in (
    "%LocalAppData%\Programs\Python\Python312\python.exe"
    "%LocalAppData%\Programs\Python\Python313\python.exe"
    "%LocalAppData%\Programs\Python\Python311\python.exe"
    "C:\Python312\python.exe"
    "C:\Python313\python.exe"
) do (
    if exist "%%~P" if not defined PY_EXE set "PY_EXE=%%~P"
)

if not defined PY_EXE (
    for /f "delims=" %%I in ('where python.exe 2^>nul') do (
        echo "%%~I" | findstr /I /V "WindowsApps" >nul && if not defined PY_EXE set "PY_EXE=%%~I"
    )
)

if not defined PY_EXE (
    echo [1/4] Nie wykryto Pythona. Instalowanie Python 3.12 przez winget...
    winget install --id Python.Python.3.12 -e --source winget --accept-package-agreements --accept-source-agreements
    if exist "%LocalAppData%\Programs\Python\Python312\python.exe" (
        set "PY_EXE=%LocalAppData%\Programs\Python\Python312\python.exe"
    ) else (
        echo [BLAD] Nie udalo sie automatycznie zainstalowac Pythona.
        pause
        exit /b 1
    )
)

echo [1/4] Uzywam Pythona: "%PY_EXE%"

"%PY_EXE%" -B -c "import nuitka, zstandard, orderedset" >nul 2>&1
if errorlevel 1 (
    echo [2/4] Instalowanie Nuitka + kompresja zstandard + ordered-set...
    "%PY_EXE%" -B -m pip install --upgrade pip
    "%PY_EXE%" -B -m pip install "nuitka[onefile]" zstandard ordered-set
    if errorlevel 1 (
        echo [BLAD] Nie udalo sie zainstalowac Nuitki przez pip.
        pause
        exit /b 1
    )
) else (
    echo [2/4] Nuitka oraz pakiety kompresji sa gotowe.
)

set "ICON_OPT="
if exist "icon.ico" (
    set "ICON_OPT=--windows-icon-from-ico=icon.ico"
    echo [3/4] Wykryto ikone: icon.ico
) else (
    echo [3/4] Brak pliku icon.ico - kompilacja z domyslna ikona.
)

echo [4/4] Kompilowanie: %TARGET_EXT% -^> %TARGET_NAME%.exe ...
echo ========================================================
"%PY_EXE%" -B -m nuitka --standalone --onefile --assume-yes-for-downloads --windows-console-mode=disable --enable-plugin=tk-inter --nofollow-import-to=unittest,pydoc,doctest,test %ICON_OPT% --output-filename="%TARGET_NAME%.exe" "%TARGET_FILE%"

if errorlevel 1 (
    echo ========================================================
    echo [BLAD] Kompilacja nie powiodla sie! Sprawdz komunikat powyzej.
    pause
    exit /b 1
)

echo ========================================================
echo [SUKCES] Gotowe! Utworzono: "%TARGET_DIR%%TARGET_NAME%.exe"
pause
