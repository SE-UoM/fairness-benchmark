@echo off
rem Starts all four FAIR tools (Windows): F-UJI, FAIR EVA, FAIR-Checker, FAIR Enough.
rem  1. runs each <tool>-setup\start.bat --prepare (clone sources, create .env)
rem  2. stops per-tool stacks started with the per-tool scripts (same container names)
rem  3. builds and starts everything with tools\docker-compose.yml, then waits for all APIs
setlocal EnableDelayedExpansion
cd /d "%~dp0"

where git >nul 2>&1 || (echo [error] git is not installed or not on PATH & exit /b 1)
where docker >nul 2>&1 || (echo [error] docker is not installed or not on PATH & exit /b 1)
docker info >nul 2>&1 || (echo [error] Docker is not running. Start Docker Desktop and try again. & exit /b 1)

rem --- 1. Prepare each tool --------------------------------------------------
for %%t in (fuji-setup fair-eva-setup fair-checker-setup fair-enough-setup) do (
    echo.
    echo === %%t
    call "%~dp0%%t\start.bat" --prepare || (echo [error] %%t preparation failed & exit /b 1)
    cd /d "%~dp0"
)

rem --- 2. Stop per-tool stacks ---------------------------------------------------
echo.
for %%p in (raise-fuji raise-fair-eva raise-fair-checker raise-fair-enough) do (
    set "FOUND="
    for /f %%c in ('docker ps -aq --filter "label=com.docker.compose.project=%%p"') do set "FOUND=1"
    if defined FOUND (
        echo [docker] Stopping per-tool stack %%p
        docker compose -p %%p down >nul 2>&1
    )
)

rem --- 3. Start everything ---------------------------------------------------------
echo [docker] Building and starting all tools (first build takes 10-15 minutes)
docker compose up -d --build || (echo [error] docker compose failed & exit /b 1)

echo [wait] Waiting for the four APIs
call :wait_for "F-UJI"        "http://127.0.0.1:1071/fuji/api/v1/ui/"                   fuji           || exit /b 1
call :wait_for "FAIR EVA"     "http://127.0.0.1:9090/v1.0/endpoints"                    fair-eva       || exit /b 1
call :wait_for "FAIR-Checker" "http://127.0.0.1:5000/swagger.json"                      fair-checker   || exit /b 1
call :wait_for "FAIR Enough"  "http://127.0.0.1:8100/collections/raise-local-data"      backend        || exit /b 1

echo.
echo All four tools are running:
echo   F-UJI         http://127.0.0.1:1071/fuji/api/v1/ui/   (login in fuji-setup\.env)
echo   FAIR EVA      http://127.0.0.1:9090/v1.0/ui/
echo   FAIR-Checker  http://127.0.0.1:5000/swagger
echo   FAIR Enough   http://127.0.0.1:8100/docs   (collection raise-local-data)
echo   Stop:         docker compose down
endlocal
exit /b 0

rem --- wait until a URL answers (max 3 min) --------------------------------------
:wait_for
set /a TRIES=0
:wait_loop
curl.exe -sf -o nul -m 3 %~2 && (echo   [ok] %~1 & exit /b 0)
set /a TRIES+=1
if !TRIES! geq 90 (
    echo [error] %~1 did not answer within 3 minutes. Last log lines:
    docker compose logs --tail 30 %~3
    exit /b 1
)
timeout /t 2 /nobreak >nul
goto wait_loop
