[CmdletBinding()]
param(
    [string]$ProjectPath = "",
    [string]$BasePython = "",
    [ValidateRange(10, 600)]
    [int]$TimeoutSeconds = 90
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$workspace = (Resolve-Path -LiteralPath (
    Join-Path $PSScriptRoot "..\.."
)).Path
$runnerPath = Join-Path $PSScriptRoot "interactive_runner.py"
$requirementsPath = Join-Path $PSScriptRoot "requirements.txt"
$defaultProject = Join-Path $workspace (
    "tests\fixtures\media\linked_av_project.movix.json"
)
if ([string]::IsNullOrWhiteSpace($ProjectPath)) {
    $ProjectPath = $defaultProject
}
$resolvedProject = (Resolve-Path -LiteralPath $ProjectPath).Path

$gitCommand = Get-Command git.exe -ErrorAction Stop
$gitExecutable = $gitCommand.Source
$branch = (& $gitExecutable -C $workspace branch --show-current).Trim()
if ($LASTEXITCODE -ne 0 -or $branch -ne "main") {
    throw "Windows SSH UI regression only runs from branch main."
}

if ([string]::IsNullOrWhiteSpace($BasePython)) {
    $reportedPythonOutput = & python.exe -c (
        "import sys; print(sys.executable)"
    )
    if ($LASTEXITCODE -ne 0) {
        throw "Cannot resolve a real base Python interpreter."
    }
    $reportedPython = [string]($reportedPythonOutput | Select-Object -Last 1)
    $reportedPython = $reportedPython.Trim()
    if ([string]::IsNullOrWhiteSpace($reportedPython)) {
        throw "Cannot resolve a real base Python interpreter."
    }
    $BasePython = $reportedPython
}
$resolvedBasePython = (Resolve-Path -LiteralPath $BasePython).Path
if ([IO.Path]::GetFileName($resolvedBasePython) -ne "python.exe") {
    throw "BasePython must resolve to a real python.exe."
}

$currentIdentity = [Security.Principal.WindowsIdentity]::GetCurrent().Name
$identityParts = $currentIdentity.Split("\", 2)
$interactiveExplorers = @()
foreach ($explorer in Get-CimInstance `
    Win32_Process `
    -Filter "Name='explorer.exe'" `
    -ErrorAction SilentlyContinue) {
    $owner = Invoke-CimMethod `
        -InputObject $explorer `
        -MethodName GetOwner `
        -ErrorAction SilentlyContinue
    if (
        $null -ne $owner -and
        $owner.ReturnValue -eq 0 -and
        $owner.Domain -ieq $identityParts[0] -and
        $owner.User -ieq $identityParts[1]
    ) {
        $interactiveExplorers += $explorer
    }
}
if ($interactiveExplorers.Count -eq 0) {
    throw (
        "The current account has no interactive Explorer session. " +
        "Log in and keep that Windows desktop unlocked before running."
    )
}

$runId = "windows-ssh-ui-{0}-{1}" -f (
    (Get-Date).ToUniversalTime().ToString("yyyyMMddTHHmmssZ")
), ([Guid]::NewGuid().ToString("N").Substring(0, 8))
$runRoot = Join-Path $workspace ("tests\.tmp\" + $runId)
$venvRoot = Join-Path $runRoot ".venv"
$osTemp = Join-Path $runRoot "os-temp"
$pycache = Join-Path $runRoot "pycache"
$configPath = Join-Path $runRoot "config.json"
$reportPath = Join-Path $runRoot "report.json"
$preInstallFingerprintPath = Join-Path $runRoot "git-pre-install.json"
$postInstallFingerprintPath = Join-Path $runRoot "git-post-install.json"
$finalFingerprintPath = Join-Path $runRoot "git-controller-final.json"
$summaryPath = Join-Path $runRoot "controller-summary.json"
$taskName = "Movix-SSH-UI-{0}" -f $runId

New-Item -ItemType Directory -Path $osTemp -Force | Out-Null
New-Item -ItemType Directory -Path $pycache -Force | Out-Null

$savedEnvironment = @{}
foreach ($name in @("TMP", "TEMP", "TMPDIR", "PYTHONPYCACHEPREFIX")) {
    $savedEnvironment[$name] = [Environment]::GetEnvironmentVariable(
        $name,
        "Process"
    )
}
$env:TMP = $osTemp
$env:TEMP = $osTemp
$env:TMPDIR = $osTemp
$env:PYTHONPYCACHEPREFIX = $pycache

$taskRegistered = $false
$failureMessage = $null
$report = $null
$taskLastResult = $null

function Invoke-GitFingerprint {
    param(
        [Parameter(Mandatory = $true)]
        [string]$PythonExecutable,
        [Parameter(Mandatory = $true)]
        [string]$OutputPath
    )

    & $PythonExecutable $runnerPath `
        --fingerprint-output $OutputPath `
        --workspace $workspace `
        --git-executable $gitExecutable
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $OutputPath)) {
        throw "Cannot capture the current working-tree fingerprint."
    }
    return Get-Content -LiteralPath $OutputPath -Raw | ConvertFrom-Json
}

try {
    $preInstall = Invoke-GitFingerprint `
        -PythonExecutable $resolvedBasePython `
        -OutputPath $preInstallFingerprintPath

    & $resolvedBasePython -m venv --system-site-packages $venvRoot
    if ($LASTEXITCODE -ne 0) {
        throw "Cannot create the run-local virtual environment."
    }
    $venvPython = Join-Path $venvRoot "Scripts\python.exe"
    $venvMovix = Join-Path $venvRoot "Scripts\movix.exe"
    if (-not (Test-Path -LiteralPath $venvPython)) {
        throw "The run-local python.exe was not created."
    }

    & $venvPython -m pip install `
        --disable-pip-version-check `
        --no-input `
        --requirement $requirementsPath
    if ($LASTEXITCODE -ne 0) {
        throw "Cannot install the UIA harness dependency."
    }
    & $venvPython -m pip install `
        --disable-pip-version-check `
        --no-input `
        --no-build-isolation `
        --no-deps `
        --force-reinstall `
        $workspace
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $venvMovix)) {
        throw "Cannot install the current Movix working tree into the run venv."
    }

    & $venvPython -c (
        "import movix, pywinauto, PySide6; " +
        "print('interactive prerequisites importable')"
    )
    if ($LASTEXITCODE -ne 0) {
        throw "The SSH session cannot import Movix, PySide6, and pywinauto."
    }

    $postInstall = Invoke-GitFingerprint `
        -PythonExecutable $venvPython `
        -OutputPath $postInstallFingerprintPath
    if ($postInstall.fingerprint -ne $preInstall.fingerprint) {
        throw "The working tree changed while the run venv was being created."
    }

    $config = [ordered]@{
        schema_version = 1
        run_id = $runId
        workspace = $workspace
        project_path = $resolvedProject
        launcher = $venvMovix
        git_executable = $gitExecutable
        artifact_dir = $runRoot
        timeout_seconds = $TimeoutSeconds
        expected_git_fingerprint = $preInstall.fingerprint
    }
    $utf8WithoutBom = New-Object Text.UTF8Encoding($false)
    [IO.File]::WriteAllText(
        $configPath,
        ($config | ConvertTo-Json -Depth 4),
        $utf8WithoutBom
    )

    $arguments = '"{0}" --config "{1}"' -f $runnerPath, $configPath
    $action = New-ScheduledTaskAction `
        -Execute $venvPython `
        -Argument $arguments `
        -WorkingDirectory $workspace
    $principal = New-ScheduledTaskPrincipal `
        -UserId $currentIdentity `
        -LogonType Interactive `
        -RunLevel Limited
    $settings = New-ScheduledTaskSettingsSet `
        -ExecutionTimeLimit (New-TimeSpan -Seconds ($TimeoutSeconds + 30)) `
        -AllowStartIfOnBatteries `
        -DontStopIfGoingOnBatteries
    $definition = New-ScheduledTask `
        -Action $action `
        -Principal $principal `
        -Settings $settings
    Register-ScheduledTask `
        -TaskName $taskName `
        -InputObject $definition | Out-Null
    $taskRegistered = $true
    Start-ScheduledTask -TaskName $taskName

    $deadline = [DateTime]::UtcNow.AddSeconds($TimeoutSeconds + 35)
    while ([DateTime]::UtcNow -lt $deadline) {
        $task = Get-ScheduledTask -TaskName $taskName
        if ((Test-Path -LiteralPath $reportPath) -and $task.State -ne "Running") {
            break
        }
        Start-Sleep -Milliseconds 500
    }
    $taskInfo = Get-ScheduledTaskInfo -TaskName $taskName
    $taskLastResult = $taskInfo.LastTaskResult
    if (-not (Test-Path -LiteralPath $reportPath)) {
        throw "The interactive task did not produce report.json before timeout."
    }
    $report = Get-Content -LiteralPath $reportPath -Raw | ConvertFrom-Json
    if ($taskLastResult -ne 0 -or $report.status -ne "VERIFIED") {
        $runnerError = if ($null -ne $report.error) {
            $report.error
        } else {
            "interactive runner returned a conflict"
        }
        throw "Interactive UIA regression failed: $runnerError"
    }

    $controllerFinal = Invoke-GitFingerprint `
        -PythonExecutable $venvPython `
        -OutputPath $finalFingerprintPath
    if ($controllerFinal.fingerprint -ne $preInstall.fingerprint) {
        throw "The working tree changed before controller cleanup."
    }
} catch {
    $failureMessage = $_.Exception.Message
} finally {
    if ($taskRegistered) {
        try {
            $task = Get-ScheduledTask -TaskName $taskName -ErrorAction Stop
            if ($task.State -eq "Running") {
                Stop-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
            }
            Unregister-ScheduledTask `
                -TaskName $taskName `
                -Confirm:$false `
                -ErrorAction Stop
        } catch {
            if ($null -eq $failureMessage) {
                $failureMessage = "Cannot remove scheduled task: $($_.Exception.Message)"
            }
        }
    }

    foreach ($name in $savedEnvironment.Keys) {
        $value = $savedEnvironment[$name]
        if ($null -eq $value) {
            Remove-Item -LiteralPath ("Env:" + $name) -ErrorAction SilentlyContinue
        } else {
            [Environment]::SetEnvironmentVariable($name, $value, "Process")
        }
    }

    $resolvedRunRoot = [IO.Path]::GetFullPath($runRoot)
    $resolvedAllowedRoot = [IO.Path]::GetFullPath(
        (Join-Path $workspace "tests\.tmp")
    )
    if (-not $resolvedRunRoot.StartsWith(
        $resolvedAllowedRoot + [IO.Path]::DirectorySeparatorChar,
        [StringComparison]::OrdinalIgnoreCase
    )) {
        throw "Refusing cleanup outside tests/.tmp."
    }
    foreach ($directory in @($venvRoot, $osTemp, $pycache)) {
        if (Test-Path -LiteralPath $directory) {
            Remove-Item -LiteralPath $directory -Recurse -Force
        }
    }
    foreach ($file in @(
        $configPath,
        $preInstallFingerprintPath,
        $postInstallFingerprintPath,
        $finalFingerprintPath,
        (Join-Path $runRoot "runtime.json")
    )) {
        if (Test-Path -LiteralPath $file) {
            Remove-Item -LiteralPath $file -Force
        }
    }
}

$summary = [ordered]@{
    schema_version = 1
    run_id = $runId
    status = if ($null -eq $failureMessage) { "VERIFIED" } else { "CONFLICT" }
    authority = "technical SSH regression evidence; not physical GUI acceptance"
    project_name = [IO.Path]::GetFileName($resolvedProject)
    task_removed = -not [bool](
        Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
    )
    task_last_result = $taskLastResult
    report_file = if (Test-Path -LiteralPath $reportPath) {
        "report.json"
    } else {
        $null
    }
    screenshot_file = if (Test-Path -LiteralPath (
        Join-Path $runRoot "workspace.png"
    )) {
        "workspace.png"
    } else {
        $null
    }
    error = $failureMessage
}
$utf8WithoutBom = New-Object Text.UTF8Encoding($false)
[IO.File]::WriteAllText(
    $summaryPath,
    ($summary | ConvertTo-Json -Depth 4),
    $utf8WithoutBom
)

if ($null -ne $failureMessage) {
    Write-Error "$failureMessage Artifacts: $runRoot"
    exit 1
}

Write-Output "VERIFIED: Windows SSH UI regression completed."
Write-Output "Artifacts: $runRoot"
exit 0
