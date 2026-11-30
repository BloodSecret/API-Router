param(
  [string]$Desktop = (Join-Path $env:USERPROFILE 'OneDrive\Desktop'),
  [string]$IconPath = ''
)
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$applicationDirectory = Join-Path $Desktop 'SelfCharm API Router'
$exePath = Join-Path $applicationDirectory 'APIRouter.exe'
if (-not $IconPath) {
  $bundledIcon = Join-Path $applicationDirectory 'API Router.ico'
  if (Test-Path -LiteralPath $bundledIcon) { $IconPath = $bundledIcon }
  else {
    $foundIcon = Get-ChildItem -LiteralPath $projectRoot -Filter 'API Router.ico' -File -Recurse | Select-Object -First 1
    if ($foundIcon) { $IconPath = $foundIcon.FullName }
  }
}
$shortcutPath = Join-Path $Desktop 'SelfCharm API Router.lnk'
if (-not (Test-Path -LiteralPath $shortcutPath)) { throw "Shortcut not found: $shortcutPath" }
if (-not (Test-Path -LiteralPath $exePath)) { throw "Application not found: $exePath" }
if (-not (Test-Path -LiteralPath $IconPath)) { throw "ICO not found: $IconPath" }
$resolvedExe = (Resolve-Path -LiteralPath $exePath).Path
$resolvedIcon = (Resolve-Path -LiteralPath $IconPath).Path
$backup = "$shortcutPath.$(Get-Date -Format 'yyyyMMdd-HHmmss').bak"
Copy-Item -LiteralPath $shortcutPath -Destination $backup
$shell = New-Object -ComObject WScript.Shell
$link = $shell.CreateShortcut($shortcutPath)
$link.TargetPath = $resolvedExe
$link.WorkingDirectory = Split-Path -Parent $resolvedExe
$link.IconLocation = "$resolvedIcon,0"
$link.Save()
Write-Output "Shortcut updated; backup: $backup"
