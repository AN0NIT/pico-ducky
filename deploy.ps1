<#
.SYNOPSIS
    Deploys CircuitPython libraries and Pico-Ducky scripts to a Raspberry Pi Pico / Pico 2 W,
    or wipes the board using a universal nuke UF2 file.

.DESCRIPTION
    Supports two modes:
      - Insert (default): Flashes CircuitPython if not already present on the target drive,
        copies the required Adafruit CircuitPython libraries (adafruit_hid, asyncio,
        adafruit_wsgi, adafruit_debouncer.mpy, adafruit_ticks.mpy) to <DestinationDrive>\lib,
        and deploys the Pico-Ducky Python scripts (*.py) to <DestinationDrive>.
      - Nuke: Prompts for confirmation and copies the universal nuke UF2 file to
        <DestinationDrive> to erase the Pico's flash storage.

.PARAMETER Mode
    Operation mode: "Insert" (default) or "Nuke".

.PARAMETER DestinationDrive
    Target drive letter or mount path for the Pico (RPI-RP2 or CIRCUITPY). Default: "D:\".

.PARAMETER BundleLibDir
    Path to the extracted Adafruit CircuitPython Bundle "lib" directory.

.PARAMETER CircuitPythonUf2
    Path to the CircuitPython .uf2 firmware file for your Pico board.

.PARAMETER NukeUf2
    Path to the flash_nuke.uf2 (universal nuke) file used in Nuke mode.

.PARAMETER RepoDir
    Path to the local pico-ducky repository directory. Defaults to the script's directory.

.EXAMPLE
    .\deploy.ps1 -Mode Insert -DestinationDrive "E:\" -BundleLibDir "C:\Downloads\adafruit-circuitpython-bundle-10.x-mpy\lib" -CircuitPythonUf2 "C:\Downloads\adafruit-circuitpython-raspberry_pi_pico2_w-en_US-10.0.3.uf2"

.EXAMPLE
    .\deploy.ps1 -Mode Nuke -DestinationDrive "E:\" -NukeUf2 "C:\Downloads\flash_nuke.uf2"
#>

param (
    [Parameter(Mandatory = $false, Position = 0)]
    [ValidateSet("Insert", "Nuke")]
    [string]$Mode = "Insert",

    [Parameter(Mandatory = $false)]
    [string]$DestinationDrive = "D:\",

    [Parameter(Mandatory = $false)]
    [string]$BundleLibDir = (Join-Path $PSScriptRoot "circuit_python_files\lib"),

    [Parameter(Mandatory = $false)]
    [string]$CircuitPythonUf2 = (Join-Path $PSScriptRoot "circuit_python_files\circuitpython.uf2"),

    [Parameter(Mandatory = $false)]
    [string]$NukeUf2 = (Join-Path $PSScriptRoot "circuit_python_files\flash_nuke.uf2"),

    [Parameter(Mandatory = $false)]
    [string]$RepoDir = $PSScriptRoot
)

$LibDestination = Join-Path $DestinationDrive "lib"

if ($Mode -eq "Nuke") {
    Write-Host "`n!! DANGER ZONE !!" -ForegroundColor Red
    Write-Host "This will completely erase all scripts and data stored on your Pico!" -ForegroundColor Red

    $Confirmation = Read-Host "Are you absolutely sure you want to run the NUKE file? (y/N)"
    if ($Confirmation -notmatch "^[yY]$") {
        Write-Host "[CANCELLED] Operation cancelled by user. No changes were made." -ForegroundColor Gray
        return
    }

    if (-not (Test-Path -Path $DestinationDrive)) {
        Write-Error "[ERROR] Target drive '$DestinationDrive' is not mounted. Connect Pico in BOOTSEL (RPI-RP2) mode."
        return
    }

    Write-Host "`n[WARNING] Mode: NUKE triggered. Wiping Pico storage..." -ForegroundColor Yellow

    if (Test-Path -Path $NukeUf2) {
        Copy-Item -Path $NukeUf2 -Destination $DestinationDrive -Force
        Write-Host "[OK] Nuke UF2 successfully copied to $DestinationDrive" -ForegroundColor Green
        Write-Host "[INFO] The board will reboot into RPI-RP2 bootloader mode in a moment." -ForegroundColor Cyan
    } else {
        Write-Error "[ERROR] Could not find '$NukeUf2'. Pass -NukeUf2 <path> or place the file there."
    }
    return
}

# --- Insert Mode ---
Write-Host "[START] Mode: INSERT triggered. Deploying Pico-Ducky files..." -ForegroundColor Cyan

if (-not (Test-Path -Path $DestinationDrive)) {
    Write-Error "[ERROR] Target drive '$DestinationDrive' is missing. Connect Pico in BOOTSEL (RPI-RP2) or Setup Mode."
    return
}

# If the root drive exists but there's no lib directory, flash CircuitPython
if (-not (Test-Path -Path $LibDestination)) {
    Write-Host "[WARNING] CircuitPython filesystem not detected. Flashing OS..." -ForegroundColor Yellow

    if (Test-Path -Path $CircuitPythonUf2) {
        Write-Host "[WAIT] Copying CircuitPython UF2 file to Pico..." -ForegroundColor Yellow
        Copy-Item -Path $CircuitPythonUf2 -Destination $DestinationDrive -Force

        Write-Host "[WAIT] Waiting for Pico to reboot and mount CIRCUITPY drive..." -ForegroundColor Yellow
        $Timeout = 20
        $Counter = 0
        while (-not (Test-Path -Path $LibDestination) -and $Counter -lt $Timeout) {
            Start-Sleep -Seconds 1
            $Counter++
        }

        if (-not (Test-Path -Path $LibDestination)) {
            New-Item -ItemType Directory -Path $LibDestination | Out-Null
        }
    } else {
        Write-Error "[ERROR] CircuitPython firmware file not found at '$CircuitPythonUf2'. Pass -CircuitPythonUf2 <path>."
        return
    }
}

if (-not (Test-Path -Path $LibDestination)) {
    Write-Error "[ERROR] '$LibDestination' is still inaccessible. Ensure your GP0/GND setup jumper wire is attached."
    return
}

if (-not (Test-Path -Path $BundleLibDir)) {
    Write-Error "[ERROR] Adafruit bundle lib directory not found at '$BundleLibDir'. Pass -BundleLibDir <path>."
    return
}

# 1. Copy required library folders
Write-Host "[COPY] Copying library folders..." -ForegroundColor Cyan
foreach ($Folder in @("adafruit_hid", "asyncio", "adafruit_wsgi")) {
    $Src = Join-Path $BundleLibDir $Folder
    if (Test-Path -Path $Src) {
        Copy-Item -Path $Src -Destination $LibDestination -Recurse -Force
    } else {
        Write-Warning "[WARN] Missing library folder: $Src"
    }
}

# 2. Copy standalone library modules (.mpy)
Write-Host "[COPY] Copying library modules..." -ForegroundColor Cyan
foreach ($Module in @("adafruit_debouncer.mpy", "adafruit_ticks.mpy")) {
    $Src = Join-Path $BundleLibDir $Module
    if (Test-Path -Path $Src) {
        Copy-Item -Path $Src -Destination $LibDestination -Force
    } else {
        Write-Warning "[WARN] Missing library module: $Src"
    }
}

# 3. Copy core pico-ducky Python scripts to the root of the drive
Write-Host "[DEPLOY] Deploying Pico-Ducky scripts to $DestinationDrive..." -ForegroundColor Cyan
Copy-Item -Path (Join-Path $RepoDir "*.py") -Destination $DestinationDrive -Force
Copy-Item -Path (Join-Path $RepoDir "*.dd") -Destination $DestinationDrive -Force

Write-Host "[OK] Pico-Ducky files successfully deployed!" -ForegroundColor Green
