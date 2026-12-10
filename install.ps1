<#
.SYNOPSIS
  Maria's installer for Windows.

.DESCRIPTION
  One line, in PowerShell:

    irm https://raw.githubusercontent.com/KernelErlang/Maria/main/install.ps1 | iex

  or double-click "Install Maria.bat" in a downloaded copy of the repository.

  With options (the one-line form cannot take them):

    & ([scriptblock]::Create((irm https://raw.githubusercontent.com/KernelErlang/Maria/main/install.ps1))) -Uninstall

  Where things go (each can be changed by the environment variable named):
    program    %LOCALAPPDATA%\Programs\Maria           MARIA_INSTALL_DIR  (a private Python environment)
    launcher   %LOCALAPPDATA%\Programs\Maria\bin\maria.cmd, added to your user PATH
    shortcuts  Start menu and desktop: "Maria"
    her data   %APPDATA%\Maria and %LOCALAPPDATA%\Maria (never touched by this script)

  Running it again updates Maria in place. Nothing here needs administrator rights.

.PARAMETER Uninstall
  Remove Maria's program, launcher, PATH entry and shortcuts. Her memories and settings are kept.
.PARAMETER Ref
  Branch, tag or commit to install (default: main; env MARIA_REF).
.PARAMETER From
  Install from this folder or archive URL instead (env MARIA_SOURCE).
.PARAMETER Extras
  Optional parts: pdf, desktop or all (default: all; env MARIA_EXTRAS).
.PARAMETER NoShortcut
  Do not add Start menu and desktop shortcuts.
.PARAMETER Launch
  Start Maria when the installation is done.
.PARAMETER Yes
  Answer yes to questions (installing Python with winget). Env MARIA_YES=1 does the same.
#>
[CmdletBinding()]
param(
  [switch]$Uninstall,
  [string]$Ref = $(if ($env:MARIA_REF) { $env:MARIA_REF } else { 'main' }),
  [string]$From = $env:MARIA_SOURCE,
  [string]$Extras = $(if ($env:MARIA_EXTRAS) { $env:MARIA_EXTRAS } else { 'all' }),
  [switch]$NoShortcut,
  [switch]$Launch,
  [switch]$Yes
)

# Everything below runs in its own scope: run as "irm ... | iex", it must leave nothing behind in your session
# (no preferences, variables or functions).
& {
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'      # Invoke-WebRequest is many times slower with its progress bar
try { [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12 } catch { }

$Repo = if ($env:MARIA_REPO) { $env:MARIA_REPO } else { 'KernelErlang/Maria' }
$InstallDir = if ($env:MARIA_INSTALL_DIR) { $env:MARIA_INSTALL_DIR } else { Join-Path $env:LOCALAPPDATA 'Programs\Maria' }
$Venv = Join-Path $InstallDir 'venv'
$VenvPython = Join-Path $Venv 'Scripts\python.exe'
$VenvMaria = Join-Path $Venv 'Scripts\maria.exe'
$BinDir = Join-Path $InstallDir 'bin'
$Shim = Join-Path $BinDir 'maria.cmd'
$Marker = Join-Path $InstallDir '.maria-installer'
$StartMenuLink = Join-Path ([Environment]::GetFolderPath('Programs')) 'Maria.lnk'
$DesktopLink = Join-Path ([Environment]::GetFolderPath('Desktop')) 'Maria.lnk'
if ($env:MARIA_YES -eq '1') { $Yes = $true }
if ($env:MARIA_UNINSTALL -eq '1') { $Uninstall = $true }

function Say([string]$Text) { Write-Host "* $Text" -ForegroundColor DarkYellow }
function Note([string]$Text) { Write-Host "  $Text" -ForegroundColor Gray }
function Warn([string]$Text) { Write-Host "! $Text" -ForegroundColor Red }
function Fail([string]$Text) { Write-Host "x $Text" -ForegroundColor Red; throw "Maria's installer stopped: $Text" }

# Run a program and return its exit code, without PowerShell turning its error output into a terminating error.
function Invoke-Native([string]$Exe, [string[]]$Arguments, [switch]$Quiet) {
  $saved = $ErrorActionPreference
  $ErrorActionPreference = 'Continue'
  try {
    # Output goes to the screen, never into this function's result: only the exit code is returned.
    if ($Quiet) { & $Exe @Arguments *> $null } else { & $Exe @Arguments | Out-Host }
    return [int]$LASTEXITCODE
  } catch {
    return 1
  } finally {
    $ErrorActionPreference = $saved
  }
}

function Get-NativeOutput([string]$Exe, [string[]]$Arguments) {
  $saved = $ErrorActionPreference
  $ErrorActionPreference = 'Continue'
  try {
    $out = & $Exe @Arguments 2> $null
    if ($LASTEXITCODE -ne 0) { return $null }
    return (($out | Out-String).Trim())
  } catch {
    return $null
  } finally {
    $ErrorActionPreference = $saved
  }
}

# -- the user PATH (read and written raw, so entries such as %USERPROFILE%\bin keep working) --------------------------
function Get-UserPath {
  $key = [Microsoft.Win32.Registry]::CurrentUser.OpenSubKey('Environment')
  try { return [string]$key.GetValue('Path', '', [Microsoft.Win32.RegistryValueOptions]::DoNotExpandEnvironmentNames) }
  finally { $key.Close() }
}

function Set-UserPath([string]$Value) {
  $key = [Microsoft.Win32.Registry]::CurrentUser.OpenSubKey('Environment', $true)
  try { $key.SetValue('Path', $Value, [Microsoft.Win32.RegistryValueKind]::ExpandString) }
  finally { $key.Close() }
  # Tell Explorer the environment changed, so new terminals see it without signing out.
  [Environment]::SetEnvironmentVariable('MARIA_INSTALLER_REFRESH', '1', 'User')
  [Environment]::SetEnvironmentVariable('MARIA_INSTALLER_REFRESH', $null, 'User')
}

function Test-OurShortcut([string]$Path) {
  if (-not (Test-Path -LiteralPath $Path)) { return $false }
  try {
    $link = (New-Object -ComObject WScript.Shell).CreateShortcut($Path)
    return $link.TargetPath -like "$InstallDir*"
  } catch { return $false }
}

# -- uninstall ----------------------------------------------------------------------------------------------------------
if ($Uninstall) {
  Say 'Letting Maria go from this machine...'
  if (Test-Path -LiteralPath $VenvMaria) { [void](Invoke-Native $VenvMaria @('stop') -Quiet) }
  foreach ($link in @($StartMenuLink, $DesktopLink)) {
    if (Test-OurShortcut $link) { Remove-Item -LiteralPath $link -Force; Note "removed $link" }
  }
  $parts = @((Get-UserPath) -split ';' | Where-Object { $_ -and ($_.TrimEnd('\') -ne $BinDir.TrimEnd('\')) })
  if (((Get-UserPath) -split ';') -contains $BinDir) { Set-UserPath ($parts -join ';'); Note "removed $BinDir from your PATH" }
  if (Test-Path -LiteralPath $Marker) {
    Remove-Item -LiteralPath $InstallDir -Recurse -Force
    Note "removed $InstallDir"
  } elseif (Test-Path -LiteralPath $InstallDir) {
    Warn "$InstallDir was not made by this installer; it was left alone."
  }
  Say "Done. Her memories and settings are kept in $env:APPDATA\Maria and $env:LOCALAPPDATA\Maria;"
  Note 'delete those folders yourself if you wish her to forget everything.'
  return
}

# -- Python ------------------------------------------------------------------------------------------------------------
Say "Preparing Maria's lodgings..."
$versionCheck = 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)'

function Find-Python {
  # The py launcher knows every python.org install; 3.12 first, as the most widely supported by optional parts.
  if (Get-Command py -ErrorAction SilentlyContinue) {
    foreach ($v in @('3.12', '3.13', '3.11', '3.14')) {
      $exe = Get-NativeOutput 'py' @("-$v", '-c', 'import sys; print(sys.executable)')
      if ($exe -and (Test-Path -LiteralPath $exe)) { return $exe }
    }
  }
  # "python" may be the Microsoft Store's stand-in, which only opens the Store: asking for its version tells them apart.
  foreach ($name in @('python3', 'python')) {
    if (Get-Command $name -ErrorAction SilentlyContinue) {
      if ((Invoke-Native $name @('-c', $versionCheck) -Quiet) -eq 0) {
        $exe = Get-NativeOutput $name @('-c', 'import sys; print(sys.executable)')
        if ($exe) { return $exe }
      }
    }
  }
  foreach ($dir in @('Python312', 'Python313', 'Python311', 'Python314')) {
    $exe = Join-Path $env:LOCALAPPDATA "Programs\Python\$dir\python.exe"
    if (Test-Path -LiteralPath $exe) { return $exe }
  }
  return $null
}

$Python = Find-Python
if (-not $Python) {
  Warn 'Maria needs Python 3.11 or newer, and none was found.'
  $winget = Get-Command winget -ErrorAction SilentlyContinue
  if ($winget) {
    $answer = 'y'
    if (-not $Yes) { $answer = Read-Host '  Install Python 3.12 from python.org now, with winget? [Y/n]' }
    if ($answer -eq '' -or $answer -match '^[Yy]') {
      [void](Invoke-Native 'winget' @('install', '--exact', '--id', 'Python.Python.3.12', '--scope', 'user',
                                       '--accept-package-agreements', '--accept-source-agreements'))
      $Python = Find-Python
    }
  }
  if (-not $Python) {
    Note 'Install Python 3.12 from https://www.python.org/downloads/windows/ (tick "Add python.exe to PATH"),'
    Note 'then run this installer again.'
    Fail 'Python 3.11 or newer is needed.'
  }
}
Note "using $Python"

# -- where the program comes from -----------------------------------------------------------------------------------------
function Test-Checkout([string]$Dir) {
  if (-not $Dir) { return $false }
  $toml = Join-Path $Dir 'pyproject.toml'
  return (Test-Path -LiteralPath $toml) -and (Select-String -LiteralPath $toml -SimpleMatch 'name = "maria-agent"' -Quiet)
}

$Source = $From
if (-not $Source) {
  if (Test-Checkout $PSScriptRoot) { $Source = $PSScriptRoot }
  elseif (Test-Checkout (Get-Location).Path) { $Source = (Get-Location).Path }
  else { $Source = "https://github.com/$Repo/archive/$Ref.zip" }
}
if ($Source -match '^(https?://|git\+)') {
  $Spec = "maria-agent @ $Source"
  Note "from $Source"
} else {
  if (-not (Test-Path -LiteralPath $Source -PathType Container)) { Fail "No such folder: $Source" }
  if (-not (Test-Checkout $Source)) { Fail "$Source does not hold Maria (no pyproject.toml for maria-agent)." }
  $Source = (Resolve-Path -LiteralPath $Source).Path
  $Spec = $Source
  Note "from the folder $Source"
}

# -- the private environment -------------------------------------------------------------------------------------------
New-Item -ItemType Directory -Force -Path $InstallDir | Out-Null
Set-Content -LiteralPath $Marker -Value "Made by Maria's installer. Remove with: install.ps1 -Uninstall" -Encoding UTF8
if ((Test-Path -LiteralPath $VenvPython) -and ((Invoke-Native $VenvPython @('-c', 'import sys') -Quiet) -ne 0)) {
  Note 'The old environment no longer runs (was Python removed or upgraded?); building a new one.'
  Remove-Item -LiteralPath $Venv -Recurse -Force
}
if (-not (Test-Path -LiteralPath $VenvPython)) {
  if ((Invoke-Native $Python @('-m', 'venv', $Venv)) -ne 0) { Fail "$Python could not create a virtual environment." }
}

Say 'Gathering her things (this can take a minute)...'
$pipFlags = @('-m', 'pip', 'install', '--quiet', '--disable-pip-version-check')
[void](Invoke-Native $VenvPython ($pipFlags + @('--upgrade', 'pip')) -Quiet)
# pip skips a web address whose version is already installed, so an update would change nothing: after installing
# (and upgrading what she needs), Maria herself is always reinstalled from the source.
function Install-Core([string]$Requirement) {
  if ((Invoke-Native $VenvPython ($pipFlags + @('--upgrade', $Requirement))) -ne 0) { return 1 }
  return (Invoke-Native $VenvPython ($pipFlags + @('--force-reinstall', '--no-deps', $Requirement)))
}
if ((Install-Core $Spec) -ne 0) {
  if ($Source -like 'https://github.com/*/archive/*' -and (Get-Command git -ErrorAction SilentlyContinue)) {
    Note 'The archive could not be fetched (a private repository?); trying git, which can use your own login.'
    $Spec = "maria-agent @ git+https://github.com/$Repo.git@$Ref"
    if ((Install-Core $Spec) -ne 0) {
      Fail "Maria could not be installed. Is the repository reachable, and does '$Ref' exist?"
    }
  } elseif ($Source -like 'https://github.com/*') {
    Fail 'Maria could not be downloaded. If the repository is private, download it and double-click "Install Maria.bat".'
  } else {
    Fail "Maria could not be installed from $Source."
  }
}

# Optional parts (PDF reading, her own window) come from Maria's own metadata and are installed on their own,
# so one that cannot be built for this Python never stops the rest.
$listExtras = @'
import importlib.metadata as md, re, sys
wanted = set(sys.argv[1].split(","))
names = []
for requirement in md.requires("maria-agent") or []:
    spec, _, marker = requirement.partition(";")
    found = re.search(r'extra\s*==\s*"([^"]+)"', marker)
    if found and found.group(1) in wanted and spec.strip() not in names:
        names.append(spec.strip())
print("\n".join(names))
'@
$extrasFile = Join-Path $InstallDir 'list-extras.py'
Set-Content -LiteralPath $extrasFile -Value $listExtras -Encoding UTF8
$optional = @((Get-NativeOutput $VenvPython @($extrasFile, $Extras)) -split "`r?`n" | Where-Object { $_ })
Remove-Item -LiteralPath $extrasFile -Force
if ($optional.Count -gt 0) {
  if ((Invoke-Native $VenvPython ($pipFlags + @('--upgrade') + $optional)) -ne 0) {
    Warn "Optional parts ($($optional -join ', ')) could not be installed; Maria works without them."
  }
}
$Version = Get-NativeOutput $VenvMaria @('--version')
if (-not $Version) { Fail "Maria was installed but does not start; run `"$VenvMaria`" --version to see why." }
$Version = ($Version -split "`r?`n")[-1] -replace '^maria\s+', ''

# -- the launcher and PATH -----------------------------------------------------------------------------------------------
New-Item -ItemType Directory -Force -Path $BinDir | Out-Null
Set-Content -LiteralPath $Shim -Encoding ASCII -Value @(
  '@echo off',
  'rem maria-installer: starts Maria. Run the installer again to update her, or with -Uninstall to remove her.',
  '"%~dp0..\venv\Scripts\maria.exe" %*'
)
$userPath = Get-UserPath
if (-not (($userPath -split ';') -contains $BinDir)) {
  $joined = if ($userPath) { "$($userPath.TrimEnd(';'));$BinDir" } else { $BinDir }
  Set-UserPath $joined
  Note "added $BinDir to your PATH"
}
if (-not (($env:Path -split ';') -contains $BinDir)) { $env:Path = "$env:Path;$BinDir" }

# -- shortcuts ----------------------------------------------------------------------------------------------------------
if (-not $NoShortcut) {
  # No double quotes inside arguments: Windows PowerShell 5.1 strips them on the way to a program.
  $iconSource = Get-NativeOutput $VenvPython @('-c', 'import maria, pathlib; print(pathlib.Path(maria.__file__).parent.joinpath(''static'', ''art'', ''maria.ico''))')
  $icon = Join-Path $InstallDir 'maria.ico'
  if ($iconSource -and (Test-Path -LiteralPath $iconSource)) { Copy-Item -LiteralPath $iconSource -Destination $icon -Force }
  $shell = New-Object -ComObject WScript.Shell
  foreach ($path in @($StartMenuLink, $DesktopLink)) {
    if ((Test-Path -LiteralPath $path) -and -not (Test-OurShortcut $path)) {
      Warn "$path exists and was not made by this installer; it was left alone."
      continue
    }
    New-Item -ItemType Directory -Force -Path (Split-Path -Parent $path) | Out-Null
    $link = $shell.CreateShortcut($path)
    $link.TargetPath = $VenvMaria
    $link.Arguments = 'serve --desktop'
    $link.WorkingDirectory = $env:USERPROFILE
    $link.Description = 'Maria, a private AI companion. Closing her window lets her rest.'
    $link.WindowStyle = 7          # her console starts minimised; her own window is what you see
    if (Test-Path -LiteralPath $icon) { $link.IconLocation = "$icon,0" }
    $link.Save()
  }
  Note 'added Maria to the Start menu and the desktop'
}

Say "Maria $Version is installed."
Note 'Open her from the Start menu or the desktop, or type  maria  in a new terminal.'
Note 'Update: run this installer again.   Remove: run it with -Uninstall.'

if ($Launch) {
  Say 'Waking her...'
  Start-Process -FilePath $VenvMaria -ArgumentList @('serve', '--desktop') -WindowStyle Minimized
}
}
