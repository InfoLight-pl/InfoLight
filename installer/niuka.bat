@echo off
if "%~1"=="" (
    echo Przeciagnij plik .py lub .pyw na ten plik nuitka.bat albo uzyj "Otworz za pomoca"!
    pause
    exit /b
)

cd /d "%~dp1"
set "ICON_OPT="
if exist "icon.ico" set "ICON_OPT=--windows-icon-from-ico=icon.ico"

echo Kompilowanie: %~nx1 ...
python -m nuitka --standalone --onefile --assume-yes-for-downloads --windows-console-mode=disable --enable-plugin=tk-inter %ICON_OPT% --output-filename="%~n1.exe" "%~1"
echo.
echo Gotowe! Utworzono: %~dp1%~n1.exe
pause
