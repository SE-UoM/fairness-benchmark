# Runs one FAIR Enough evaluation (collection raise-local-data, 22 tests, 0/1 each)
# against the local instance, saves the JSON and prints the scores.
# Usage:  .\test-fair-enough.ps1 -Doi 10.5281/zenodo.8435696
#         .\test-fair-enough.ps1 -Url https://example.org/dataset
# Total = FAIR Enough's own score_percent (passed / 22 x 100). The API has no
# per-principle totals; here they come from each test's id prefix (f1-, a1-, ...).
# Tests that failed to run come back as the string "Error: ..." and count as 0
# (FAIR Enough's behaviour); they are listed separately.
param(
    [string]$Doi,
    [string]$Url,
    [string]$Collection = 'raise-local-data'
)
if (-not $Doi -and -not $Url) { Write-Error 'Give -Doi or -Url'; exit 1 }

$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$subject = if ($Url) { $Url } else { 'https://doi.org/' + ($Doi -replace '^https?://(dx\.)?doi\.org/', '') }
$name = if ($Doi) { $Doi -replace '^https?://(dx\.)?doi\.org/', '' } else { $Url }

$outDir = Join-Path $here 'results'
New-Item -ItemType Directory -Force $outDir | Out-Null
$outFile = Join-Path $outDir (($name -replace '[^A-Za-z0-9._-]', '_') + '.json')
$reqFile = Join-Path $env:TEMP "fair-enough-req-$PID.json"
[IO.File]::WriteAllText($reqFile, '{"subject":"' + $subject + '","collection":"' + $Collection + '"}')

$status = & curl.exe -s -H 'Content-Type: application/json' --data-binary "@$reqFile" -m 900 `
    -o $outFile -w '%{http_code} %{time_total}' 'http://127.0.0.1:8100/evaluations'
Remove-Item $reqFile -ErrorAction SilentlyContinue
$code, $secs = $status -split ' '
if ($code -notin '200', '201') {
    Write-Error "FAIR Enough returned HTTP $code for $subject. Response saved in $outFile"
    exit 1
}

$r = Get-Content $outFile -Raw | ConvertFrom-Json
$scoreKey = 'http://semanticscience.org/resource/SIO_000300'
$byP = @{ F = @(); A = @(); I = @(); R = @() }
$tests = @(); $errors = @()
foreach ($p in $r.contains.PSObject.Properties) {
    $id = $p.Name.Split('/')[-1]
    $v = $p.Value
    if ($v -is [string]) { $errors += "$id ($($v.Substring(0, [Math]::Min(60, $v.Length))))"; $s = 0 }
    else { $s = [int][double](@($v)[0].$scoreKey[0].'@value') }
    $byP[$id.Substring(0, 1).ToUpper()] += $s
    $tests += '{0}:{1}' -f $id, $s
}
$parts = foreach ($k in 'F', 'A', 'I', 'R') {
    $s = $byP[$k]; '{0}={1}%' -f $k, [Math]::Round(($s | Measure-Object -Sum).Sum / $s.Count * 100, 2)
}
'{0}  FAIR={1}% ({2}/{3})  {4}  ({5} s)' -f $name, $r.score_percent, $r.score, $r.score_max, ($parts -join '  '), $secs
$tests | Sort-Object | ForEach-Object { '  ' + $_ }
if ($errors) { "  ERRORS (counted as 0): " + ($errors -join '; ') }
'  -> ' + $outFile
