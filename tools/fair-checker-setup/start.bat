@echo off
rem Starts the local FAIR-Checker (Windows).
rem  1. clones FAIR-Checker %FC_VERSION% into ..\fair-checker if it is missing
rem  2. creates .env from .env.example if it is missing (BioPortal API key)
rem  3. builds and starts the containers (FAIR-Checker + MongoDB), then waits for the API
setlocal EnableDelayedExpansion
set "FC_VERSION=v1.3.4"
set "FC_REPO=https://github.com/IFB-ElixirFr/FAIR-checker.git"
set "API=http://127.0.0.1:5000/swagger.json"
cd /d "%~dp0"

where git >nul 2>&1 || (echo [error] git is not installed or not on PATH & exit /b 1)
where docker >nul 2>&1 || (echo [error] docker is not installed or not on PATH & exit /b 1)
docker info >nul 2>&1 || (echo [error] Docker is not running. Start Docker Desktop and try again. & exit /b 1)

rem --- 1. FAIR-Checker source ------------------------------------------------
if not exist "..\fair-checker\.git" (
    echo [src] Cloning FAIR-Checker %FC_VERSION% into ..\fair-checker
    rem Sparse checkout: upstream has a file whose name ends with a space
    rem (static/images/IFB-HAUT-COULEUR-GRAND.png), which Windows cannot create. Unused by the code.
    rem ^^! is a literal ! here (delayed expansion is on). core.protectNTFS=false applies to this
    rem one command only: Git for Windows rejects the name while reading the file list, before
    rem the sparse rule skips it; the file is never written to disk.
    git -c advice.detachedHead=false clone --no-checkout --depth 1 --branch %FC_VERSION% %FC_REPO% ..\fair-checker || (echo [error] git clone failed & exit /b 1)
    git -C ..\fair-checker sparse-checkout set --no-cone "/*" "^!/static/images/IFB-HAUT-COULEUR-GRAND.png*" || exit /b 1
    git -C ..\fair-checker -c core.protectNTFS=false -c advice.detachedHead=false checkout --quiet || (echo [error] git checkout failed & exit /b 1)
) else (
    set "CUR="
    for /f "delims=" %%t in ('git -C ..\fair-checker describe --tags --exact-match 2^>nul') do set "CUR=%%t"
    if /i "!CUR!"=="%FC_VERSION%" (
        echo [src] Found FAIR-Checker !CUR! in ..\fair-checker
    ) else (
        echo [warning] ..\fair-checker is not at %FC_VERSION% ^(found "!CUR!"^). Delete the folder to re-clone the pinned version.
    )
)

rem --- 2. .env and constraints ----------------------------------------------
if not exist ".env" (
    copy /y .env.example .env >nul
    echo [env] Created .env from .env.example
)
if not exist "constraints.txt" type nul > constraints.txt
set "KEY="
for /f "tokens=1,* delims==" %%a in ('findstr /b "BIOPORTAL_APIKEY=" .env') do set "KEY=%%b"
if "!KEY!"=="" (
    echo [warning] BIOPORTAL_APIKEY is empty in .env: F2B, I2 and R13 will always score 2, results are invalid.
    echo           Get a free key at https://bioportal.bioontology.org/accounts/new and add it to .env
)

rem --prepare: only clone sources and create .env (used by tools\start.bat)
if /i "%~1"=="--prepare" (echo [prepare] %~dp0 ready & exit /b 0)

rem --- 3. Containers -----------------------------------------------------------
echo [docker] Building and starting (first build takes about 5 minutes)
docker compose up -d --build || (echo [error] docker compose failed & exit /b 1)

echo [wait] Waiting for the FAIR-Checker API
set /a TRIES=0
:wait
curl.exe -sf -o nul -m 3 %API% && goto ready
set /a TRIES+=1
if !TRIES! geq 90 (
    echo [error] FAIR-Checker did not answer within 3 minutes. Last log lines:
    docker compose logs --tail 30 fair-checker
    exit /b 1
)
timeout /t 2 /nobreak >nul
goto wait

:ready
echo.
echo FAIR-Checker is running.
echo   API:     http://127.0.0.1:5000/api/check/legacy/metrics_all?url=^<DOI or URL^>
echo   Swagger: http://127.0.0.1:5000/swagger
echo   Test:    powershell -ExecutionPolicy Bypass -File test-fair-checker.ps1 -Doi 10.5281/zenodo.8435696
echo   Stop:    docker compose down
endlocal
