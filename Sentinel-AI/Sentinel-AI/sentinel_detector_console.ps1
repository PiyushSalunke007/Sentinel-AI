param(
    [Parameter(Mandatory = $true)]
    [string]$PythonPath,
    [Parameter(Mandatory = $true)]
    [string]$ScriptPath,
    [Parameter(Mandatory = $true)]
    [string]$LogPath,
    [Parameter(Mandatory = $true)]
    [string]$DetectorName,
    [Parameter(Mandatory = $true)]
    [string]$DetectorArgumentsBase64
)

$ErrorActionPreference = "Continue"

Write-Host "Sentinel AI - $DetectorName detector" -ForegroundColor Cyan
Write-Host "Python: $PythonPath"
Write-Host "Script: $ScriptPath"
Write-Host "Log:    $LogPath"
Write-Host "Press Q in the detector window to stop detection, or use stop_sentinel.bat to stop the whole launcher session."
Write-Host ""

try {
    $argumentJson = [Text.Encoding]::UTF8.GetString(
        [Convert]::FromBase64String($DetectorArgumentsBase64)
    )
    $detectorArguments = ConvertFrom-Json -InputObject $argumentJson
    & $PythonPath $ScriptPath @detectorArguments 2>&1 | Tee-Object -FilePath $LogPath
    $detectorExitCode = $LASTEXITCODE
    Write-Host ""
    Write-Host "$DetectorName detector exited with code $detectorExitCode." -ForegroundColor Yellow
} catch {
    $_ | Tee-Object -FilePath $LogPath -Append
    Write-Host "Detector failed: $_" -ForegroundColor Red
}

Write-Host "The detector window will remain open so its output stays visible."
Read-Host "Press Enter to close this window"
