@echo off
rem Starts the local FAIR Enough (Windows): API + MongoDB + tests service.
rem  1. clones fair-enough and fair-enough-metrics (pinned commits) if missing
rem  2. creates .env with a random SECRET_KEY if it is missing
rem  3. builds and starts the containers, then waits for the API and the collection
setlocal EnableDelayedExpansion
set "APP_REPO=https://github.com/MaastrichtU-IDS/fair-enough.git"
set "APP_SHA=0f167142be7cc3b3c03dea5ec8002b181a5b0a73"
set "TESTS_REPO=https://github.com/MaastrichtU-IDS/fair-enough-metrics.git"
set "TESTS_SHA=dad29ef1f99f5e01a76799d909e538565ae2ed4e"
set "API=http://127.0.0.1:8100/collections/raise-local-data"
cd /d "%~dp0"

where git >nul 2>&1 || (echo [error] git is not installed or not on PATH & exit /b 1)
where docker >nul 2>&1 || (echo [error] docker is not installed or not on PATH & exit /b 1)
docker info >nul 2>&1 || (echo [error] Docker is not running. Start Docker Desktop and try again. & exit /b 1)

rem --- 1. Sources ------------------------------------------------------------
call :ensure_repo "..\fair-enough" "%APP_REPO%" "%APP_SHA%" || exit /b 1
call :ensure_repo "..\fair-enough-metrics" "%TESTS_REPO%" "%TESTS_SHA%" || exit /b 1

rem --- 2. .env ---------------------------------------------------------------
if not exist ".env" (
    for /f "delims=" %%p in ('powershell -NoProfile -Command "-join ((48..57)+(65..90)+(97..122) | Get-Random -Count 32 | ForEach-Object {[char]$_})"') do set "PW=%%p"
    > .env echo SECRET_KEY=!PW!
    >> .env echo APIKEY_GOOGLE_SEARCH=
    >> .env echo APIKEY_BING_SEARCH=
    echo [env] Created .env with a random SECRET_KEY
)
set "G=" & set "B="
for /f "tokens=1,* delims==" %%a in ('findstr /b "APIKEY_GOOGLE_SEARCH=" .env') do set "G=%%b"
for /f "tokens=1,* delims==" %%a in ('findstr /b "APIKEY_BING_SEARCH=" .env') do set "B=%%b"
if "!G!!B!"=="" echo [info] No Google/Bing search key in .env: f4-searchable can only pass for DOIs registered in DataCite.

rem --- 3. Containers -----------------------------------------------------------
echo [docker] Building and starting (first build takes a few minutes)
docker compose up -d --build || (echo [error] docker compose failed & exit /b 1)

echo [wait] Waiting for the FAIR Enough API and the raise-local-data collection
set /a TRIES=0
:wait
curl.exe -sf -o nul -m 3 %API% && goto ready
set /a TRIES+=1
if !TRIES! geq 90 (
    echo [error] FAIR Enough did not answer within 3 minutes. Last log lines:
    docker compose logs --tail 30 backend
    exit /b 1
)
timeout /t 2 /nobreak >nul
goto wait

:ready
echo.
echo FAIR Enough is running.
echo   API:      POST http://127.0.0.1:8100/evaluations  {"subject": "...", "collection": "raise-local-data"}
echo   Swagger:  http://127.0.0.1:8100/docs
echo   Tests:    http://127.0.0.1:8101/docs
echo   Test:     powershell -ExecutionPolicy Bypass -File test-fair-enough.ps1 -Doi 10.5281/zenodo.8435696
echo   Stop:     docker compose down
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
