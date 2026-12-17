@echo off
chcp 65001 >nul
title InfoLight - Publikacja na GitHub

set "FILE_PATH=%~1"
if "%FILE_PATH%"=="" (
    set /p "FILE_PATH=Przeciagnij plik (.pyw / .py / .exe) tutaj lub wpisz pelna sciezke i wcisnij Enter: "
)
set "FILE_PATH=%FILE_PATH:"=%"

if not exist "%FILE_PATH%" (
    echo [BLAD] Nie znaleziono pliku: "%FILE_PATH%"
    pause
    exit /b 1
)

for %%F in ("%FILE_PATH%") do (
    set "FILE_NAME=%%~nxF"
    set "FILE_EXT=%%~xF"
)

set "TARGET_SUBDIR=Notebook"
echo %FILE_NAME% | findstr /I "installer" >nul && set "TARGET_SUBDIR=Installer"
echo %FILE_NAME% | findstr /I "launcher" >nul && set "TARGET_SUBDIR=Launcher"
echo %FILE_NAME% | findstr /I "speednote" >nul && set "TARGET_SUBDIR=SpeedNotes"

set "GH_USER=InfoLight-pl"
set "GH_REPO=InfoLight"
set "WORK_DIR=%TEMP%\InfoLight_Publish_Cache"

echo ========================================================
echo  Plik:   %FILE_NAME%
echo  Folder: %TARGET_SUBDIR%/
echo ========================================================

if exist "%WORK_DIR%\.git" (
    echo [1/4] Aktualizacja lokalnego repozytorium...
    cd /d "%WORK_DIR%"
    git pull --rebase
) else (
    echo [1/4] Klonowanie repozytorium %GH_USER%/%GH_REPO%...
    rmdir /s /q "%WORK_DIR%" 2>nul
    git clone "https://github.com/%GH_USER%/%GH_REPO%.git" "%WORK_DIR%"
    if errorlevel 1 (
        echo [BLAD] Nie udalo sie sklonowac repozytorium. Sprawdz polaczenie i Git.
        pause
        exit /b 1
    )
    cd /d "%WORK_DIR%"
)

git config user.name "%GH_USER%"
git config user.email "%GH_USER%@users.noreply.github.com"

echo [2/4] Kopiowanie %FILE_NAME% do folderu %TARGET_SUBDIR%\...
if not exist "%TARGET_SUBDIR%" mkdir "%TARGET_SUBDIR%"
copy /Y "%FILE_PATH%" "%TARGET_SUBDIR%\%FILE_NAME%" >nul

echo [3/4] Tworzenie commita...
git add "%TARGET_SUBDIR%/%FILE_NAME%"
git commit -m "Aktualizacja %TARGET_SUBDIR%/%FILE_NAME%"

echo [4/4] Wysylanie na GitHub (git push)...
git push
if errorlevel 1 (
    echo [BLAD] Wysylanie nie powiodlo sie. Sprawdz logowanie lub rozmiar pliku.
    pause
    exit /b 1
)

echo.
echo [SUKCES] Plik %FILE_NAME% zostal opublikowany na GitHubie!
pause
