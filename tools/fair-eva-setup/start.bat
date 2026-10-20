@echo off
rem Starts the local FAIR EVA (Windows).
rem  1. clones the FAIR EVA core and the oai_pmh plugin (pinned commits) if missing
rem  2. builds and starts the container, then waits for the API
setlocal EnableDelayedExpansion
set "CORE_REPO=https://github.com/IFCA-Advanced-Computing/FAIR_eva.git"
set "CORE_SHA=dfdacbc59d1b62259bb0893afc9bc6d862ac4430"
set "PLUGIN_REPO=https://github.com/IFCA-Advanced-Computing/fair-eva-plugin-oai-pmh.git"
set "PLUGIN_SHA=01e515a31c9e8b7972f389fb8eaa40b499d11994"
set "API=http://127.0.0.1:9090/v1.0/endpoints"
cd /d "%~dp0"

where git >nul 2>&1 || (echo [error] git is not installed or not on PATH & exit /b 1)
where docker >nul 2>&1 || (echo [error] docker is not installed or not on PATH & exit /b 1)
docker info >nul 2>&1 || (echo [error] Docker is not running. Start Docker Desktop and try again. & exit /b 1)

rem --- 1. Sources ------------------------------------------------------------
call :ensure_repo "..\fair-eva" "%CORE_REPO%" "%CORE_SHA%" || exit /b 1
call :ensure_repo "..\fair-eva-plugin-oai-pmh" "%PLUGIN_REPO%" "%PLUGIN_SHA%" || exit /b 1

rem --prepare: only clone sources and create .env (used by tools\start.bat)
if /i "%~1"=="--prepare" (echo [prepare] %~dp0 ready & exit /b 0)

rem --- 2. Container ------------------------------------------------------------
echo [docker] Building and starting (first build takes 1-2 minutes)
docker compose up -d --build || (echo [error] docker compose failed & exit /b 1)

echo [wait] Waiting for the FAIR EVA API
set /a TRIES=0
:wait
curl.exe -sf -o nul -m 3 %API% && goto ready
set /a TRIES+=1
if !TRIES! geq 60 (
    echo [error] FAIR EVA did not answer within 2 minutes. Last log lines:
    docker compose logs --tail 30 fair-eva
    exit /b 1
)
timeout /t 2 /nobreak >nul
goto wait

:ready
echo.
echo FAIR EVA is running.
echo   API:     http://127.0.0.1:9090/v1.0/rda/rda_all
echo   Swagger: http://127.0.0.1:9090/v1.0/ui/
echo   Test:    powershell -ExecutionPolicy Bypass -File test-fair-eva.ps1 -Doi 10.5281/zenodo.8435696
echo   Stop:    docker compose down
endlocal
exit /b 0

rem --- clone a repo at a pinned commit, or check the existing one ------------
:ensure_repo
set "DIR=%~1"
set "URL=%~2"
set "SHA=%~3"
if not exist "%DIR%\.git" (
    echo [src] Cloning %URL% into %DIR%
    git clone --quiet "%URL%" "%DIR%" || (echo [error] git clone failed & exit /b 1)
    git -C "%DIR%" -c advice.detachedHead=false checkout --quiet %SHA% || (echo [error] commit %SHA% not found & exit /b 1)
) else (
    set "CUR="
    for /f "delims=" %%c in ('git -C "%DIR%" rev-parse HEAD 2^>nul') do set "CUR=%%c"
    if /i "!CUR!"=="%SHA%" (
        echo [src] Found %DIR% at !CUR:~0,7!
    ) else (
        echo [warning] %DIR% is at !CUR:~0,7!, expected %SHA:~0,7%. Delete the folder to re-clone the pinned commit.
    )
)
exit /b 0
