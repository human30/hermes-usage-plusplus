param(
    [Parameter(Mandatory=$true)][string]$Python,
    [Parameter(Mandatory=$true)][string]$HermesHome,
    [Parameter(Mandatory=$true)][string]$HermesSource
)
$ErrorActionPreference = 'Stop'
$PluginRoot = Split-Path -Parent $PSScriptRoot
$env:HERMES_HOME = $HermesHome
$env:PYTHONPATH = $HermesSource
$env:PYTHONIOENCODING = 'utf-8'
$Scratch = Join-Path $HermesHome 'cache\scratch'
New-Item -ItemType Directory -Force -Path $Scratch | Out-Null
$env:TMPDIR = $Scratch
$env:TEMP = $Scratch
$env:TMP = $Scratch
$OutputFile = Join-Path $Scratch ('usage-prices-' + [guid]::NewGuid().ToString('N') + '.json')
$ErrorFile = Join-Path $Scratch ('usage-prices-' + [guid]::NewGuid().ToString('N') + '.err')
$ReportDir = Join-Path $HermesHome 'cache\usage-plus'
function Save-Report($Report) {
    New-Item -ItemType Directory -Force -Path $ReportDir | Out-Null
    $Report | ConvertTo-Json -Depth 12 | Set-Content -LiteralPath (Join-Path $ReportDir 'last-scheduled-refresh.json') -Encoding UTF8
}
function New-FailureReport([string]$Message) {
    $Now = [DateTimeOffset]::UtcNow.ToUnixTimeSeconds()
    [pscustomobject]@{ status = 'error'; fetched_at = $Now; error = $Message }
}
try {
    $Arguments = '"' + (Join-Path $PluginRoot 'worker.py') + '" prices --home "' + $HermesHome + '"'
    $Process = Start-Process -FilePath $Python -ArgumentList $Arguments -PassThru -WindowStyle Hidden -RedirectStandardOutput $OutputFile -RedirectStandardError $ErrorFile
    # Windows PowerShell loses ExitCode unless the handle is opened while the process runs.
    $null = $Process.Handle
    if (-not $Process.WaitForExit(90000)) {
        Stop-Process -Id $Process.Id -Force -ErrorAction SilentlyContinue
        Save-Report (New-FailureReport 'The pricing refresh timed out (90 seconds).')
        throw 'Usage+ pricing refresh timed out (90 seconds).'
    }
    $ExitCode = $Process.ExitCode
    $Result = $null
    try { $Result = Get-Content -LiteralPath $OutputFile -Raw | ConvertFrom-Json } catch { }
    if (-not $Result.status) { $Result = New-FailureReport "The pricing worker returned no readable result (exit code $ExitCode)." }
    # Keep the report of a failed run too: it names the sources that failed.
    Save-Report $Result
    # powershell.exe -File turns this into exit code 1, which Task Scheduler records.
    if ($ExitCode -ne 0 -or $Result.status -ne 'ok') { throw "Usage+ pricing refresh failed (exit code $ExitCode). Last good rates retained." }
} finally {
    Remove-Item -LiteralPath $OutputFile,$ErrorFile -Force -ErrorAction SilentlyContinue
}
