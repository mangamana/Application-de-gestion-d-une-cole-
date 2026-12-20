@echo off
REM ==========================================================================
REM  SYSGEST-SCOL - generation de l'executable Windows
REM
REM    build_exe.bat              -> dist\SYSGEST-SCOL\SYSGEST-SCOL.exe (recommande)
REM    build_exe.bat --onefile    -> dist\SYSGEST-SCOL.exe (fichier unique)
REM    build_exe.bat --skip-tests -> sans lancer les tests
REM
REM  Toujours utiliser ce script (et SYSGEST-SCOL.spec) : ne pas lancer
REM  "pyinstaller app/main.py", qui produit un executable incomplet.
REM ==========================================================================
setlocal
cd /d "%~dp0"

set ONEFILE=0
set SKIPTESTS=0
for %%A in (%*) do (
    if /I "%%A"=="--onefile" set ONEFILE=1
    if /I "%%A"=="--skip-tests" set SKIPTESTS=1
)

if not exist ".venv\Scripts\python.exe" (
    echo [1/6] Creation de l'environnement virtuel...
    python -m venv .venv || goto :error
)
call ".venv\Scripts\activate.bat" || goto :error

echo [2/6] Installation des dependances...
python -m pip install --disable-pip-version-check -q -r requirements.txt || goto :error

if "%SKIPTESTS%"=="0" (
    echo [3/6] Execution des tests...
    python -m pytest -q || (echo Les tests ont echoue : generation annulee. & goto :error)
) else (
    echo [3/6] Tests ignores.
)

echo [4/6] Generation de l'icone...
python tools\make_icon.py || goto :error

echo [5/6] Generation de l'executable...
set SYSGEST_ONEFILE=%ONEFILE%
pyinstaller --noconfirm --clean SYSGEST-SCOL.spec || goto :error
if "%ONEFILE%"=="1" (
    set "EXE=dist\SYSGEST-SCOL.exe"
) else (
    set "EXE=dist\SYSGEST-SCOL\SYSGEST-SCOL.exe"
)

echo [6/6] Auto-controle de l'executable (modules, ressources, base, PDF)...
set "REPORT=%TEMP%\sysgest_self_test.txt"
if exist "%REPORT%" del "%REPORT%"
REM L'executable n'a pas de console : "start /wait" attend sa fin et recupere son code retour.
start "" /wait "%EXE%" --self-test "%REPORT%"
set RESULT=%errorlevel%
if exist "%REPORT%" type "%REPORT%"
if not "%RESULT%"=="0" (
    echo.
    echo *** L'executable est incomplet : NE PAS le distribuer. Voir le rapport ci-dessus. ***
    goto :error
)

echo.
echo Termine : %EXE%
if "%ONEFILE%"=="0" echo Donnez tout le dossier dist\SYSGEST-SCOL au testeur (par exemple en .zip).
echo Au premier lancement, data\, receipts\, exports\, backups\ et logs\ sont crees a cote de l'executable.
exit /b 0

:error
echo.
echo *** ECHEC de la generation ***
exit /b 1
