param([switch]$Test)
$ErrorActionPreference = 'Stop'
$scriptPath = Join-Path $PSScriptRoot 'build.cmd'
if ($Test) { & $scriptPath test } else { & $scriptPath }
if ($LASTEXITCODE -ne 0) { throw 'Build or tests failed.' }
