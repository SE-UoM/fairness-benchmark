@echo off
rem Starts the local F-UJI (Windows).
rem  1. clones F-UJI %FUJI_VERSION% into ..\fuji if it is missing
rem  2. creates .env with a random password if it is missing
rem  3. builds and starts the containers, then waits for the API
setlocal EnableDelayedExpansion
set "FUJI_VERSION=v4.0.1"
set "FUJI_REPO=https://github.com/pangaea-data-publisher/fuji.git"
set "API=http://127.0.0.1:1071/fuji/api/v1/ui/"
cd /d "%~dp0"

where git >nul 2>&1 || (echo [error] git is not installed or not on PATH & exit /b 1)
where docker >nul 2>&1 || (echo [error] docker is not installed or not on PATH & exit /b 1)
docker info >nul 2>&1 || (echo [error] Docker is not running. Start Docker Desktop and try again. & exit /b 1)

rem --- 1. F-UJI source -------------------------------------------------------
if not exist "..\fuji\.git" (
    echo [fuji] Cloning F-UJI %FUJI_VERSION% into ..\fuji
    git -c advice.detachedHead=false clone --depth 1 --branch %FUJI_VERSION% %FUJI_REPO% ..\fuji || (echo [error] git clone failed & exit /b 1)
) else (
    set "CUR="
    for /f "delims=" %%t in ('git -C ..\fuji describe --tags --exact-match 2^>nul') do set "CUR=%%t"
    if /i "!CUR!"=="%FUJI_VERSION%" (
        echo [fuji] Found F-UJI !CUR! in ..\fuji
    ) else (
        echo [warning] ..\fuji is not at %FUJI_VERSION% ^(found "!CUR!"^). Delete the ..\fuji folder to re-clone the pinned version.
    )
)

rem --- 2. .env ---------------------------------------------------------------
if not exist ".env" (
    for /f "delims=" %%p in ('powershell -NoProfile -Command "-join ((48..57)+(65..90)+(97..122) | Get-Random -Count 24 | ForEach-Object {[char]$_})"') do set "PW=%%p"
    > .env echo FUJI_USER=raise
    >> .env echo FUJI_PASSWORD=!PW!
    echo [env] Created .env with a random password
)

rem --prepare: only clone sources and create .env (used by tools\start.bat)
if /i "%~1"=="--prepare" (echo [prepare] %~dp0 ready & exit /b 0)

rem --- 3. Containers -----------------------------------------------------------
echo [docker] Building and starting (first build takes about 5 minutes)
docker compose up -d --build || (echo [error] docker compose failed & exit /b 1)

echo [wait] Waiting for the F-UJI API
set /a TRIES=0
:wait
curl.exe -sf -o nul -m 3 %API% && goto ready
set /a TRIES+=1
if !TRIES! geq 90 (
    echo [error] F-UJI did not answer within 3 minutes. Last log lines:
    docker compose logs --tail 30 fuji
    exit /b 1
)
timeout /t 2 /nobreak >nul
goto wait

:ready
echo.
echo F-UJI is running.
echo   API:     http://127.0.0.1:1071/fuji/api/v1/evaluate  ^(login in .env^)
echo   Swagger: %API%
echo   Test:    powershell -ExecutionPolicy Bypass -File test-fuji.ps1 -Doi 10.5281/zenodo.8435696
echo   Stop:    docker compose down
endlocal
