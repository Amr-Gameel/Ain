# Installs the latest Ain release on Windows (x64 or arm64):
#
#   irm https://raw.githubusercontent.com/Amr-Gameel/Ain/main/install.ps1 | iex
#
# Unpacks into %LOCALAPPDATA%\Ain\ain-<version>-windows-<arch> and puts that folder on the user's PATH.
# Set $env:AIN_VERSION = "v0.3.0" for a specific version.
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'

$repo = 'Amr-Gameel/Ain'
$arch = if ($env:PROCESSOR_ARCHITECTURE -eq 'ARM64' -or $env:PROCESSOR_ARCHITEW6432 -eq 'ARM64') { 'arm64' } else { 'x64' }
$tag = $env:AIN_VERSION
if (-not $tag) { $tag = (Invoke-RestMethod "https://api.github.com/repos/$repo/releases/latest").tag_name }
$version = $tag.TrimStart('v')
$name = "ain-$version-windows-$arch"
$root = Join-Path $env:LOCALAPPDATA 'Ain'
$dest = Join-Path $root $name

Write-Host "Downloading Ain $version (windows-$arch)..."
New-Item -ItemType Directory -Force -Path $root | Out-Null
$zip = Join-Path ([IO.Path]::GetTempPath()) "$name.zip"
Invoke-WebRequest "https://github.com/$repo/releases/download/$tag/$name.zip" -OutFile $zip
if (Test-Path $dest) { Remove-Item -Recurse -Force $dest }
Add-Type -AssemblyName System.IO.Compression.FileSystem
[IO.Compression.ZipFile]::ExtractToDirectory($zip, $root)
Remove-Item $zip

$userPath = [Environment]::GetEnvironmentVariable('Path', 'User')
$parts = @($userPath -split ';' | Where-Object { $_ -and ($_ -notlike "$root\ain-*") })
[Environment]::SetEnvironmentVariable('Path', (@($dest) + $parts) -join ';', 'User')
$env:Path = "$dest;$env:Path"

Write-Host "Ain $version installed in $dest and added to your PATH."
Write-Host "Open a new terminal; the readme in that folder shows how to run the examples."
