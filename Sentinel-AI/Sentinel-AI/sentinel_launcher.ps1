param(
    [ValidateSet("Start", "Stop", "Check")]
    [string]$Mode = "Start"
)

$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$BackendUrl = "http://127.0.0.1:8000"
$FrontendUrl = "http://127.0.0.1:5173"
$StateDirectory = Join-Path $ProjectRoot "storage\launcher"
$LogDirectory = Join-Path $StateDirectory "logs"
$StatePath = Join-Path $StateDirectory "runtime.json"
$PythonPath = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
$BackendEntry = Join-Path $ProjectRoot "backend\app\main.py"
$FrontendEntry = Join-Path $ProjectRoot "frontend\index.html"
$ViteEntry = Join-Path $ProjectRoot "frontend\node_modules\vite\bin\vite.js"
$DetectorConsole = Join-Path $ProjectRoot "sentinel_detector_console.ps1"
$PowerShellPath = (Get-Command powershell.exe -ErrorAction SilentlyContinue).Source
$script:TrackedProcesses = @()
$script:NewProcesses = @()
$script:StateMutex = $null

function Write-Info([string]$Message) {
    Write-Host "[Sentinel AI] $Message" -ForegroundColor Cyan
}

function Write-Failure([string]$Message) {
    Write-Host "[Sentinel AI] ERROR: $Message" -ForegroundColor Red
}

function Test-ProjectFiles {
    $requiredFiles = @(
        $PythonPath,
        $BackendEntry,
        $FrontendEntry,
        $ViteEntry,
        (Join-Path $ProjectRoot "ai\run_fire_smoke.py"),
        (Join-Path $ProjectRoot "ai\run_intrusion.py"),
        (Join-Path $ProjectRoot "ai\run_accident.py"),
        (Join-Path $ProjectRoot "storage\clips\traffic-sao-paulo.mp4"),
        $DetectorConsole
    )
    $missing = @($requiredFiles | Where-Object { -not (Test-Path -LiteralPath $_ -PathType Leaf) })
    if ($missing.Count -gt 0) {
        throw "Required project files are missing:`n - $($missing -join "`n - ")`nRestore the missing files or use the launcher from the project root."
    }

    if (-not (Get-Command node.exe -ErrorAction SilentlyContinue)) {
        throw "Node.js is not installed or node.exe is not on PATH. Install Node.js, reopen this window, then try again."
    }
    if (-not (Get-Command npm.cmd -ErrorAction SilentlyContinue)) {
        throw "npm is not installed or npm.cmd is not on PATH. Install Node.js with npm, reopen this window, then try again."
    }
    if (-not (Test-Path -LiteralPath (Join-Path $ProjectRoot "frontend\node_modules\react\package.json") -PathType Leaf)) {
        throw "Frontend dependencies are missing. Open a terminal in '$ProjectRoot\frontend' and run: npm install"
    }
}

function Read-LauncherState {
    if (-not (Test-Path -LiteralPath $StatePath -PathType Leaf)) {
        $script:TrackedProcesses = @()
        return
    }
    try {
        $state = Get-Content -LiteralPath $StatePath -Raw | ConvertFrom-Json
        $script:TrackedProcesses = @($state.processes | Where-Object { $null -ne $_ })
    } catch {
        throw "Could not read the process tracking file '$StatePath'. It was not changed. Inspect or move it before starting; refusing to start untracked processes."
    }
}

function Save-LauncherState {
    New-Item -ItemType Directory -Path $StateDirectory -Force | Out-Null
    $state = [ordered]@{
        projectRoot = $ProjectRoot
        updatedUtc = [DateTime]::UtcNow.ToString("o")
        processes = @($script:TrackedProcesses)
    }
    $temporaryPath = "$StatePath.tmp"
    $state | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath $temporaryPath -Encoding UTF8
    Move-Item -LiteralPath $temporaryPath -Destination $StatePath -Force | Out-Null
}

function Get-ProcessSnapshot {
    try {
        return @(Get-CimInstance Win32_Process -ErrorAction Stop)
    } catch {
        throw "Windows process details are unavailable; refusing unsafe PID-based process management. $($_.Exception.Message)"
    }
}

function Test-TrackedProcess([object]$Record, [object[]]$Snapshot) {
    if (-not $Record.pid -or -not $Record.executablePath -or -not $Record.commandMarker -or -not $Record.startTimeUtc) {
        return $false
    }
    $process = $Snapshot | Where-Object { [int]$_.ProcessId -eq [int]$Record.pid } | Select-Object -First 1
    if ($null -eq $process -or -not $process.ExecutablePath -or -not $process.CommandLine) {
        return $false
    }
    if (-not [string]::Equals(
        [IO.Path]::GetFullPath($process.ExecutablePath),
        [IO.Path]::GetFullPath([string]$Record.executablePath),
        [StringComparison]::OrdinalIgnoreCase
    )) {
        return $false
    }
    if ($process.CommandLine.IndexOf([string]$Record.commandMarker, [StringComparison]::OrdinalIgnoreCase) -lt 0) {
        return $false
    }
    try {
        $processStartUtc = (Get-Process -Id ([int]$Record.pid) -ErrorAction Stop).StartTime.ToUniversalTime()
        $expectedStartUtc = [DateTime]::Parse([string]$Record.startTimeUtc).ToUniversalTime()
        return [Math]::Abs(($processStartUtc - $expectedStartUtc).TotalSeconds) -lt 5
    } catch {
        return $false
    }
}

function Get-ActiveTrackedProcesses {
    $snapshot = Get-ProcessSnapshot
    $active = @()
    foreach ($record in $script:TrackedProcesses) {
        if (Test-TrackedProcess $record $snapshot) {
            $active += $record
        }
    }
    $script:TrackedProcesses = $active
    return $active
}

function Stop-TrackedRecord([object]$Record) {
    $snapshot = Get-ProcessSnapshot
    if (-not (Test-TrackedProcess $Record $snapshot)) {
        Write-Host "PID $($Record.pid) is no longer the tracked $($Record.kind) process; leaving it untouched." -ForegroundColor Yellow
        return $true
    }

    $rootId = [int]$Record.pid
    $descendants = @()
    $frontier = @($rootId)
    while ($frontier.Count -gt 0) {
        $children = @($snapshot | Where-Object { [int]$_.ParentProcessId -in $frontier })
        $nextFrontier = @()
        foreach ($child in $children) {
            if ([int]$child.ProcessId -notin $descendants) {
                $descendants += [int]$child.ProcessId
                $nextFrontier += [int]$child.ProcessId
            }
        }
        $frontier = $nextFrontier
    }

    $stopOrder = @($descendants)
    [array]::Reverse($stopOrder)
    foreach ($processId in $stopOrder) {
        Stop-Process -Id $processId -Force -ErrorAction SilentlyContinue
    }
    Stop-Process -Id $rootId -Force -ErrorAction SilentlyContinue
    Start-Sleep -Milliseconds 500
    $snapshot = Get-ProcessSnapshot
    if (Test-TrackedProcess $Record $snapshot) {
        Write-Failure "Windows did not stop tracked $($Record.kind) process (PID $rootId)."
        return $false
    }
    Write-Info "Stopped tracked $($Record.kind) process (PID $rootId)."
    return $true
}

function Test-PortInUse([int]$Port) {
    $listeners = @(Get-NetTCPConnection -State Listen -LocalPort $Port -ErrorAction SilentlyContinue)
    return $listeners.Count -gt 0
}

function Test-BackendReady {
    try {
        $response = Invoke-RestMethod -Uri "$BackendUrl/api/health" -Method Get -TimeoutSec 3
        return $response.status -eq "online" -and $response.database -eq "connected"
    } catch {
        return $false
    }
}

function Test-FrontendReady {
    try {
        $response = Invoke-WebRequest -Uri $FrontendUrl -Method Get -TimeoutSec 3 -UseBasicParsing
        return $response.StatusCode -eq 200 -and
            $response.Content.Contains("/@vite/client") -and
            $response.Content.Contains("/src/main.jsx")
    } catch {
        return $false
    }
}

function Get-LogTail([string]$Path) {
    if (Test-Path -LiteralPath $Path -PathType Leaf) {
        return (Get-Content -LiteralPath $Path -Tail 30 -ErrorAction SilentlyContinue) -join "`n"
    }
    return "(No log file was created.)"
}

function Start-TrackedProcess(
    [string]$Kind,
    [string]$ExecutablePath,
    [string[]]$Arguments,
    [string]$WorkingDirectory,
    [string]$CommandMarker,
    [string]$StdoutPath,
    [string]$StderrPath,
    [string]$WindowStyle = "Minimized"
) {
    $process = Start-Process `
        -FilePath $ExecutablePath `
        -ArgumentList $Arguments `
        -WorkingDirectory $WorkingDirectory `
        -RedirectStandardOutput $StdoutPath `
        -RedirectStandardError $StderrPath `
        -PassThru `
        -WindowStyle $WindowStyle

    Start-Sleep -Milliseconds 300
    $snapshot = Get-ProcessSnapshot
    $started = $snapshot | Where-Object { [int]$_.ProcessId -eq $process.Id } | Select-Object -First 1
    if ($null -eq $started -or -not $started.CommandLine -or
        $started.CommandLine.IndexOf($CommandMarker, [StringComparison]::OrdinalIgnoreCase) -lt 0) {
        throw "$Kind process did not stay running or could not be verified. Output: $StdoutPath; $StderrPath"
    }

    $startTimeUtc = (Get-Process -Id $process.Id -ErrorAction Stop).StartTime.ToUniversalTime().ToString("o")
    $record = [pscustomobject]@{
        kind = $Kind
        pid = [int]$process.Id
        executablePath = [IO.Path]::GetFullPath($ExecutablePath)
        commandMarker = $CommandMarker
        startTimeUtc = $startTimeUtc
        stdoutPath = $StdoutPath
        stderrPath = $StderrPath
    }
    $script:TrackedProcesses += $record
    $script:NewProcesses += $record
    Save-LauncherState
    Write-Info "$Kind started (PID $($process.Id)). Logs: $StdoutPath and $StderrPath"
    return $record
}

function Wait-ForService([string]$Kind, [scriptblock]$ReadyCheck, [object]$ProcessRecord) {
    $deadline = [DateTime]::UtcNow.AddSeconds(60)
    while ([DateTime]::UtcNow -lt $deadline) {
        if (& $ReadyCheck) {
            Write-Info "$Kind is ready."
            return
        }
        $snapshot = Get-ProcessSnapshot
        if (-not (Test-TrackedProcess $ProcessRecord $snapshot)) {
            $stdout = Get-LogTail $ProcessRecord.stdoutPath
            $stderr = Get-LogTail $ProcessRecord.stderrPath
            throw "$Kind exited before becoming ready.`n--- stdout ---`n$stdout`n--- stderr ---`n$stderr"
        }
        Start-Sleep -Seconds 2
    }
    $stdout = Get-LogTail $ProcessRecord.stdoutPath
    $stderr = Get-LogTail $ProcessRecord.stderrPath
    throw "$Kind did not become ready within 60 seconds.`n--- stdout ---`n$stdout`n--- stderr ---`n$stderr"
}

function Get-DetectorSelection {
    Write-Host ""
    Write-Host "Choose what to start:" -ForegroundColor Cyan
    Write-Host "  1. Fire/Smoke"
    Write-Host "  2. Intrusion"
    Write-Host "  3. Car Accident (prerecorded traffic video)"
    Write-Host "  4. Dashboard Only"
    do {
        $selection = Read-Host "Enter 1, 2, 3, or 4"
        if ($selection -in @("1", "2", "3", "4")) {
            return $selection
        }
        Write-Host "Please enter 1, 2, 3, or 4." -ForegroundColor Yellow
    } while ($true)
}

function Find-RunningProjectDetector([object[]]$Snapshot) {
    $detectorNames = @("run_fire_smoke.py", "run_intrusion.py", "run_accident.py")
    foreach ($process in $Snapshot) {
        if (-not $process.ExecutablePath -or -not $process.CommandLine) {
            continue
        }
        $isPython = [IO.Path]::GetFileName($process.ExecutablePath) -match "^pythonw?\.exe$"
        if (-not $isPython) {
            continue
        }
        $usesProjectEnvironment = [string]::Equals(
            [IO.Path]::GetFullPath($process.ExecutablePath),
            [IO.Path]::GetFullPath($PythonPath),
            [StringComparison]::OrdinalIgnoreCase
        )
        $commandReferencesProject = $process.CommandLine.IndexOf($ProjectRoot, [StringComparison]::OrdinalIgnoreCase) -ge 0
        if (-not $usesProjectEnvironment -and -not $commandReferencesProject) {
            continue
        }
        foreach ($detectorName in $detectorNames) {
            if ($process.CommandLine.IndexOf($detectorName, [StringComparison]::OrdinalIgnoreCase) -ge 0) {
                return [pscustomobject]@{
                    pid = [int]$process.ProcessId
                    name = $detectorName
                }
            }
        }
    }
    return $null
}

function Start-Detector([string]$Selection) {
    if ($Selection -eq "4") {
        Write-Info "Dashboard-only mode selected; no detector was started."
        return
    }

    $active = Get-ActiveTrackedProcesses
    $runningDetector = $active | Where-Object { $_.kind -like "detector-*" } | Select-Object -First 1
    if ($null -ne $runningDetector) {
        throw "A detector started by this launcher is already active (PID $($runningDetector.pid)). Stop it with stop_sentinel.bat before starting another detector."
    }
    $runningProjectDetector = Find-RunningProjectDetector (Get-ProcessSnapshot)
    if ($null -ne $runningProjectDetector) {
        throw "A Sentinel detector already appears to be running outside this launcher ($($runningProjectDetector.name), PID $($runningProjectDetector.pid)). Stop it before starting another detector."
    }

    $detectors = @{
        "1" = @{ name = "Fire/Smoke"; file = "ai\run_fire_smoke.py"; kind = "detector-fire-smoke" }
        "2" = @{ name = "Intrusion"; file = "ai\run_intrusion.py"; kind = "detector-intrusion" }
        "3" = @{
            name = "Car Accident (prerecorded demo)"
            file = "ai\run_accident.py"
            kind = "detector-accident"
            arguments = @("--video", (Join-Path $ProjectRoot "storage\clips\traffic-sao-paulo.mp4"))
        }
    }
    $detector = $detectors[$Selection]
    $scriptPath = Join-Path $ProjectRoot $detector.file
    $detectorArguments = @()
    if ($detector.ContainsKey("arguments")) {
        $detectorArguments = @($detector.arguments)
    }
    $detectorArgumentsBase64 = [Convert]::ToBase64String(
        [Text.Encoding]::UTF8.GetBytes((ConvertTo-Json -InputObject $detectorArguments -Compress))
    )
    $consoleLog = Join-Path $LogDirectory ("detector-" + $detector.kind.Replace("detector-", "") + "-" + (Get-Date -Format "yyyyMMdd-HHmmss") + ".log")
    $quotedArgs = @(
        "-NoLogo", "-NoProfile", "-ExecutionPolicy", "Bypass",
        "-File", ('"' + $DetectorConsole + '"'),
        "-PythonPath", ('"' + $PythonPath + '"'),
        "-ScriptPath", ('"' + $scriptPath + '"'),
        "-LogPath", ('"' + $consoleLog + '"'),
        "-DetectorName", ('"' + $detector.name + '"'),
        "-DetectorArgumentsBase64", $detectorArgumentsBase64
    )
    $process = Start-Process `
        -FilePath $PowerShellPath `
        -ArgumentList $quotedArgs `
        -WorkingDirectory $ProjectRoot `
        -PassThru `
        -WindowStyle Normal
    Start-Sleep -Milliseconds 500
    $snapshot = Get-ProcessSnapshot
    $started = $snapshot | Where-Object { [int]$_.ProcessId -eq $process.Id } | Select-Object -First 1
    $commandMarker = "sentinel_detector_console.ps1"
    if ($null -eq $started -or -not $started.CommandLine -or
        $started.CommandLine.IndexOf($commandMarker, [StringComparison]::OrdinalIgnoreCase) -lt 0) {
        throw "Could not verify the $($detector.name) detector console. See $consoleLog if it was created."
    }
    $record = [pscustomobject]@{
        kind = $detector.kind
        pid = [int]$process.Id
        executablePath = [IO.Path]::GetFullPath($PowerShellPath)
        commandMarker = $commandMarker
        startTimeUtc = (Get-Process -Id $process.Id -ErrorAction Stop).StartTime.ToUniversalTime().ToString("o")
        stdoutPath = $consoleLog
        stderrPath = $consoleLog
    }
    $script:TrackedProcesses += $record
    $script:NewProcesses += $record
    Save-LauncherState
    Write-Info "$($detector.name) detector started in its own visible console (PID $($process.Id))."
    Write-Info "Detector output is also saved to $consoleLog"
}

function Invoke-Startup {
    Test-ProjectFiles
    New-Item -ItemType Directory -Path $LogDirectory -Force | Out-Null

    $mutex = New-Object System.Threading.Mutex($false, "Local\SentinelAI-ProjectLauncher")
    if (-not $mutex.WaitOne(0)) {
        $mutex.Dispose()
        throw "Another Sentinel AI launcher is already starting. Wait for it to finish or close that launcher window."
    }
    $script:StateMutex = $mutex

    Read-LauncherState
    $priorStateRecords = @($script:TrackedProcesses)
    $activeRecords = Get-ActiveTrackedProcesses
    foreach ($record in $priorStateRecords) {
        if ($activeRecords.pid -contains $record.pid -and $script:TrackedProcesses.pid -notcontains $record.pid) {
            $script:TrackedProcesses += $record
        }
    }
    Save-LauncherState

    if (Test-BackendReady) {
        Write-Info "Backend health check is already responding. Reusing it without taking ownership."
    } else {
        if (Test-PortInUse 8000) {
            throw "Port 8000 is already occupied, but it is not a healthy Sentinel backend. Stop the conflicting service yourself, then retry."
        }
        $timestamp = Get-Date -Format "yyyyMMdd-HHmmss"
        $backendOut = Join-Path $LogDirectory "backend-$timestamp.out.log"
        $backendErr = Join-Path $LogDirectory "backend-$timestamp.err.log"
        $backendRecord = Start-TrackedProcess `
            "backend" $PythonPath `
            @("-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8000") `
            (Join-Path $ProjectRoot "backend") "app.main:app" $backendOut $backendErr
        Wait-ForService "Backend" { Test-BackendReady } $backendRecord
    }

    if (Test-FrontendReady) {
        Write-Info "Frontend is already responding as the Sentinel Vite app. Reusing it without taking ownership."
    } else {
        if (Test-PortInUse 5173) {
            throw "Port 5173 is already occupied, but it is not the Sentinel Vite app. Stop the conflicting service yourself, then retry."
        }
        $timestamp = Get-Date -Format "yyyyMMdd-HHmmss"
        $frontendOut = Join-Path $LogDirectory "frontend-$timestamp.out.log"
        $frontendErr = Join-Path $LogDirectory "frontend-$timestamp.err.log"
        $nodePath = (Get-Command node.exe).Source
        $viteRelativePath = "node_modules\vite\bin\vite.js"
        $frontendRecord = Start-TrackedProcess `
            "frontend" $nodePath `
            @($viteRelativePath, "--host", "127.0.0.1", "--port", "5173", "--strictPort") `
            (Join-Path $ProjectRoot "frontend") "vite.js" $frontendOut $frontendErr
        Wait-ForService "Frontend" { Test-FrontendReady } $frontendRecord
    }

    Start-Process $FrontendUrl
    Write-Info "Dashboard opened in your default browser: $FrontendUrl"
    Write-Info "Server logs are saved under $LogDirectory"

    $selection = Get-DetectorSelection
    Start-Detector $selection
    Write-Info "To stop only processes started by this launcher, double-click stop_sentinel.bat."
}

function Invoke-Stop {
    $mutex = New-Object System.Threading.Mutex($false, "Local\SentinelAI-ProjectLauncher")
    if (-not $mutex.WaitOne(0)) {
        $mutex.Dispose()
        throw "The Sentinel AI launcher is currently starting or stopping. Wait for that operation to finish and retry."
    }
    $script:StateMutex = $mutex
    if (-not (Test-Path -LiteralPath $StatePath -PathType Leaf)) {
        Write-Info "No launcher process tracking file exists; nothing will be stopped."
        return
    }
    Read-LauncherState
    if ($script:TrackedProcesses.Count -eq 0) {
        Write-Info "No processes are tracked by this launcher."
        return
    }

    $toStop = @($script:TrackedProcesses)
    [array]::Reverse($toStop)
    $remaining = @()
    foreach ($record in $toStop) {
        if (-not (Stop-TrackedRecord $record)) {
            $remaining += $record
        }
    }
    $script:TrackedProcesses = $remaining
    Save-LauncherState
    if ($remaining.Count -gt 0) {
        throw "Some launcher-owned processes could not be stopped. Their PIDs remain tracked in '$StatePath'; review the process and retry."
    }
    Write-Info "Launcher-owned processes have been stopped. Reused external services were left running."
}

try {
    if ($Mode -eq "Check") {
        Test-ProjectFiles
        Write-Info "Project files, .venv Python, Node.js, npm, and frontend dependencies are ready."
        exit 0
    }
    if ($Mode -eq "Stop") {
        Invoke-Stop
        exit 0
    }

    Invoke-Startup
    exit 0
} catch {
    Write-Failure $_.Exception.Message
    if ($script:NewProcesses.Count -gt 0) {
        Write-Info "Startup failed; stopping only the processes created during this attempt."
        $rollbackOrder = @($script:NewProcesses)
        [array]::Reverse($rollbackOrder)
        foreach ($record in $rollbackOrder) {
            Stop-TrackedRecord $record | Out-Null
            $script:TrackedProcesses = @($script:TrackedProcesses | Where-Object { [int]$_.pid -ne [int]$record.pid })
        }
        Save-LauncherState
    }
    exit 1
} finally {
    if ($null -ne $script:StateMutex) {
        $script:StateMutex.ReleaseMutex()
        $script:StateMutex.Dispose()
    }
}
