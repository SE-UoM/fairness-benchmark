# Runs one FAIR-Checker assessment (12 metrics) against the local instance,
# saves the JSON and prints the scores.
# Usage:  .\test-fair-checker.ps1 -Doi 10.5281/zenodo.8435696
#         .\test-fair-checker.ps1 -Url https://example.org/dataset
# Each metric scores 0, 1 (weak) or 2 (strong). The API returns no total; the
# total here is FAIR-Checker's own web-UI formula: sum / (2 x number of metrics) x 100.
param(
    [string]$Doi,
    [string]$Url
)
if (-not $Doi -and -not $Url) { Write-Error 'Give -Doi or -Url'; exit 1 }

$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$target = if ($Url) { $Url } else { 'https://doi.org/' + ($Doi -replace '^https?://(dx\.)?doi\.org/', '') }

$outDir = Join-Path $here 'results'
New-Item -ItemType Directory -Force $outDir | Out-Null
$name = if ($Doi) { $Doi -replace '^https?://(dx\.)?doi\.org/', '' } else { $Url }
$outFile = Join-Path $outDir (($name -replace '[^A-Za-z0-9._-]', '_') + '.json')

$status = & curl.exe -s -G -m 900 -o $outFile -w '%{http_code} %{time_total}' `
    --data-urlencode "url=$target" 'http://127.0.0.1:5000/api/check/legacy/metrics_all'
$code, $secs = $status -split ' '
if ($code -ne '200') {
    Write-Error "FAIR-Checker returned HTTP $code for $target. Response saved in $outFile"
    exit 1
}

# PowerShell 5.1 returns a JSON array as one object; the pipeline unrolls it
$r = @((Get-Content $outFile -Raw | ConvertFrom-Json) | ForEach-Object { $_ })
# Results served from FAIR-Checker's cache (same URL within 60 s; RDF within 10 min)
# come back without the metric name (AbstractFAIRMetrics.evaluate, cache branch).
# The API always returns the 12 metrics in this fixed order, so fill names from it.
$order = 'F1A', 'F1B', 'F2A', 'F2B', 'A11', 'A12', 'I1', 'I2', 'I3', 'R11', 'R12', 'R13'
$cached = @($r | Where-Object { -not $_.metric }).Count
if ($cached -gt 0 -and $r.Count -eq $order.Count) {
    for ($i = 0; $i -lt $r.Count; $i++) { if (-not $r[$i].metric) { $r[$i].metric = $order[$i] } }
    Write-Warning "$cached of $($r.Count) metrics came from FAIR-Checker's cache (no name in the response). Wait 10 min between repeated runs of the same DOI for a fresh assessment."
}
$byP = @{ F = @(); A = @(); I = @(); R = @() }
foreach ($m in $r) { $byP[$m.metric.Substring(0, 1)] += [int]$m.score }
$parts = foreach ($p in 'F', 'A', 'I', 'R') {
    $s = $byP[$p]; '{0}={1}%' -f $p, [Math]::Round(($s | Measure-Object -Sum).Sum / (2 * $s.Count) * 100, 2)
}
$all = $r | ForEach-Object { [int]$_.score }
$metrics = ($r | ForEach-Object { '{0}:{1}' -f $_.metric, $_.score }) -join ' '
'{0}  FAIR={1}%  {2}  ({3} s)' -f $name, [Math]::Round(($all | Measure-Object -Sum).Sum / (2 * $all.Count) * 100, 2), ($parts -join '  '), $secs
'  ' + $metrics
'  -> ' + $outFile
