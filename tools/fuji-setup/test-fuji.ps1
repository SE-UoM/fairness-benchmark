# Runs one F-UJI assessment against the local instance and saves the JSON.
# Usage:  .\test-fuji.ps1 -Doi 10.5281/zenodo.8435696
#         .\test-fuji.ps1 -Doi 10.5281/zenodo.8435696 -NoHeadless
# Uses curl.exe (built into Windows 10/11): Windows PowerShell's Invoke-WebRequest
# got HTTP 400 from F-UJI with the same body.
param(
    [Parameter(Mandatory = $true)][string]$Doi,
    [string]$MetricVersion = 'metrics_v0.8',
    [switch]$NoHeadless
)

$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$envs = @{}
Get-Content (Join-Path $here '.env') | Where-Object { $_ -match '=' } | ForEach-Object {
    $k, $v = $_ -split '=', 2; $envs[$k.Trim()] = $v.Trim()
}

$id = if ($Doi -match '^https?://') { $Doi } else { "https://doi.org/$Doi" }
$headless = if ($NoHeadless) { 'false' } else { 'true' }
$body = '{"object_identifier":"' + $id + '","metric_version":"' + $MetricVersion +
        '","use_datacite":true,"use_headless":' + $headless + ',"test_debug":true}'

$outDir = Join-Path $here 'results'
New-Item -ItemType Directory -Force $outDir | Out-Null
$safe = ($Doi -replace '^https?://(dx\.)?doi\.org/', '') -replace '[^A-Za-z0-9._-]', '_'
$outFile = Join-Path $outDir "$safe.json"
$reqFile = Join-Path $env:TEMP "fuji-req-$PID.json"
[IO.File]::WriteAllText($reqFile, $body)

$status = & curl.exe -s -u "$($envs.FUJI_USER):$($envs.FUJI_PASSWORD)" -H 'Content-Type: application/json' `
    --data-binary "@$reqFile" -m 900 -o $outFile -w '%{http_code} %{time_total}' `
    'http://127.0.0.1:1071/fuji/api/v1/evaluate'
Remove-Item $reqFile -ErrorAction SilentlyContinue
$code, $secs = $status -split ' '

if ($code -ne '200') {
    Write-Error "F-UJI returned HTTP $code for $Doi. Response saved in $outFile"
    exit 1
}
$r = Get-Content $outFile -Raw | ConvertFrom-Json
$p = $r.summary.score_percent
"{0}  FAIR={1}%  F={2}%  A={3}%  I={4}%  R={5}%  ({6} s)  -> {7}" -f $Doi, $p.FAIR, $p.F, $p.A, $p.I, $p.R, $secs, $outFile
