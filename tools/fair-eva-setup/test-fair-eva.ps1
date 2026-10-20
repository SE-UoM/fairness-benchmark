# Runs one FAIR EVA assessment (all 41 RDA indicators) against the local instance,
# saves the JSON and prints weighted scores.
# Usage:  .\test-fair-eva.ps1 -Doi 10.5281/zenodo.8435696
#         .\test-fair-eva.ps1 -Doi 10.5281/zenodo.8435696 -Repo oai_pmh -Endpoint https://zenodo.org/oai2d
# Weighted score = sum(points * weight) / sum(weight), weights 20/15/10 from the API
# (FAIR EVA's API returns no totals itself).
param(
    [Parameter(Mandatory = $true)][string]$Doi,
    [string]$Repo = 'oai_pmh',
    [string]$Endpoint = 'https://zenodo.org/oai2d',
    [string]$Lang = 'en'
)

$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$id = $Doi -replace '^https?://(dx\.)?doi\.org/', ''
$body = '{"id":"' + $id + '","repo":"' + $Repo + '","api_endpoint":"' + $Endpoint + '","lang":"' + $Lang + '"}'

$outDir = Join-Path $here 'results'
New-Item -ItemType Directory -Force $outDir | Out-Null
$outFile = Join-Path $outDir (($id -replace '[^A-Za-z0-9._-]', '_') + '.json')
$reqFile = Join-Path $env:TEMP "fair-eva-req-$PID.json"
[IO.File]::WriteAllText($reqFile, $body)

$status = & curl.exe -s -H 'Content-Type: application/json' --data-binary "@$reqFile" -m 900 `
    -o $outFile -w '%{http_code} %{time_total}' 'http://127.0.0.1:9090/v1.0/rda/rda_all'
Remove-Item $reqFile -ErrorAction SilentlyContinue
$code, $secs = $status -split ' '

if ($code -ne '200') {
    Write-Error "FAIR EVA returned HTTP $code for $Doi. Response saved in $outFile"
    exit 1
}

$r = Get-Content $outFile -Raw | ConvertFrom-Json
$item = ($r.PSObject.Properties | Where-Object { $_.Name -ne 'evaluator_logs' } | Select-Object -First 1).Value

$all = @(); $line = @()
foreach ($p in 'findable', 'accessible', 'interoperable', 'reusable') {
    $inds = @($item.$p.PSObject.Properties.Value)
    $errors = @($inds | Where-Object { $_.name -like '`[ERROR`]*' })
    $ok = @($inds | Where-Object { $_.name -notlike '`[ERROR`]*' })
    $all += $ok
    $sw = ($ok | ForEach-Object { $_.score.weight } | Measure-Object -Sum).Sum
    $spw = ($ok | ForEach-Object { $_.points * $_.score.weight } | Measure-Object -Sum).Sum
    $pct = if ($sw) { [Math]::Round($spw / $sw, 2) } else { 'n/a' }
    $line += "{0}={1}%{2}" -f $p.Substring(0, 1).ToUpper(), $pct, $(if ($errors.Count) { " ($($errors.Count) errors)" } else { '' })
}
$tw = ($all | ForEach-Object { $_.score.weight } | Measure-Object -Sum).Sum
$tpw = ($all | ForEach-Object { $_.points * $_.score.weight } | Measure-Object -Sum).Sum
"{0}  FAIR={1}%  {2}  ({3} s, {4} indicators)  -> {5}" -f $Doi, [Math]::Round($tpw / $tw, 2), ($line -join '  '), $secs, $all.Count, $outFile
