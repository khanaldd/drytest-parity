# One entry point for everything, on Windows. The commands are the same as in run.sh.
#
#   .\run.ps1 setup-tools                install the Python environment and the browser (once)
#   .\run.ps1 doctor                     show what is installed and what is still missing
#   .\run.ps1 demo                       full self-check: no LLM key, no Android device needed
#   .\run.ps1 test-code                  run the unit tests
#
# The real workflow, once an LLM key is in the .env file:
#   .\run.ps1 bootstrap                  build the test server and snapshot it
#   .\run.ps1 setup --platform web       sign in on the web once
#   .\run.ps1 setup --platform android   sign in on the Android app once (needs the emulator)
#   .\run.ps1 learn                      run the journeys on the web; store them as references
#   .\run.ps1 test --target android      run them on the Android app and compare
#   .\run.ps1 watch                      follow the live log of the newest run (in a second window)
#
# Results: results\<app>\runs\run1, run2, ... (log.txt, reports, screenshots); memory: results\<app>\memory
#
# Any other arguments go straight to the tool: .\run.ps1 --help
#
# Runs in Windows PowerShell 5.1 and in PowerShell 7. If scripts are blocked on this machine:
#   powershell -ExecutionPolicy Bypass -File .\run.ps1 <command>

$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot
$env:PARITY_ROOT = $PSScriptRoot
$env:PYTHONPATH = "src"
$env:PYTHONUTF8 = "1"
$Python = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"

# Tools that are installed in their usual place but not on PATH. Added for this process only.
$AndroidSdk = $env:ANDROID_HOME
if (-not $AndroidSdk) { $AndroidSdk = $env:ANDROID_SDK_ROOT }
if (-not $AndroidSdk) { $AndroidSdk = Join-Path $env:LOCALAPPDATA "Android\Sdk" }
$ExtraPaths = @(
    (Join-Path $env:LOCALAPPDATA "Programs\gitea"),
    (Join-Path $AndroidSdk "platform-tools"),
    (Join-Path $AndroidSdk "emulator")
)
foreach ($Dir in $ExtraPaths) {
    if (Test-Path -LiteralPath $Dir) { $env:Path = "$Dir;$env:Path" }
}

function Find-SystemPython {
    # The "python3" alias in WindowsApps is a stub that opens the Microsoft Store, so avoid it.
    $Launcher = Get-Command py -ErrorAction SilentlyContinue
    if ($Launcher) { return [pscustomobject]@{ Exe = $Launcher.Source; Args = [string[]]@("-3") } }
    $Candidate = Get-Command python -ErrorAction SilentlyContinue
    if ($Candidate -and $Candidate.Source -notlike "*\WindowsApps\*") {
        return [pscustomobject]@{ Exe = $Candidate.Source; Args = [string[]]@() }
    }
    return $null
}

function Invoke-SetupTools {
    $System = Find-SystemPython
    if ($null -eq $System) {
        Write-Error "python is required (3.11 or newer). Install it from https://www.python.org/downloads/windows/"
        exit 3
    }
    if (-not (Test-Path -LiteralPath $Python)) {
        $VenvArgs = [string[]]($System.Args + @("-m", "venv", ".venv"))
        & $System.Exe $VenvArgs
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    }
    & $Python -m pip install --quiet --upgrade pip
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    & $Python -m pip install --quiet playwright anthropic openai pytest pillow
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    & $Python -m playwright install chromium
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    if (-not (Test-Path -LiteralPath ".env")) {
        Copy-Item -LiteralPath ".env.example" -Destination ".env"
        Write-Output "Created .env. Put your LLM key there."
    }
    if (-not (Get-Command gitea -ErrorAction SilentlyContinue)) {
        Write-Output "note: the Gitea server is not installed. Download gitea-<version>-windows-amd64.exe from"
        Write-Output "      https://github.com/go-gitea/gitea/releases and save it as $env:LOCALAPPDATA\Programs\gitea\gitea.exe"
    }
    Write-Output "Tools are ready. Next: .\run.ps1 doctor"
}

if ($args.Count -gt 0 -and $args[0] -eq "setup-tools") {
    Invoke-SetupTools
    exit 0
}

if (-not (Test-Path -LiteralPath $Python)) {
    Write-Error "the Python environment is missing. Run: .\run.ps1 setup-tools"
    exit 3
}

# PowerShell reads an unquoted "none,full" as a list of two values, and turning that list into
# text would give "none full". Join such a list with commas again, so the tool gets "none,full"
# exactly as typed (as with run.sh).
function ConvertTo-ToolArgs([object[]]$Items) {
    return [string[]]@($Items | ForEach-Object { if ($_ -is [array]) { $_ -join "," } else { "$_" } })
}

if ($args.Count -gt 0 -and $args[0] -eq "test-code") {
    # Skip "test-code" itself. (A range like 1..0 would count backwards, so avoid it.)
    $Rest = ConvertTo-ToolArgs @($args | Select-Object -Skip 1)
    & $Python -m pytest $Rest
    exit $LASTEXITCODE
}

$Forward = ConvertTo-ToolArgs $args
& $Python -m parity $Forward
exit $LASTEXITCODE
