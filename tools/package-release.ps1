#Requires -Version 5.1
# SPDX-License-Identifier: MIT
# NOTE: Keep this script strictly ASCII-only (Windows PowerShell 5.1 ANSI parsing).
[CmdletBinding()]
param(
    [string]$Version = '0.2.0',
    [switch]$BuildNative,
    [string]$OutputDir = ''
)

$ErrorActionPreference = 'Stop'
$repoRoot = [IO.Path]::GetFullPath((Split-Path -Parent $PSScriptRoot))
$tag = if ($Version.StartsWith('v')) { $Version } else { 'v' + $Version }
$releaseRoot = [IO.Path]::GetFullPath((Join-Path $repoRoot 'build\release'))

if ([string]::IsNullOrWhiteSpace($OutputDir)) {
    $OutputDir = Join-Path $releaseRoot $tag
} else {
    $OutputDir = [IO.Path]::GetFullPath($OutputDir)
}

function Assert-X64Dll {
    param([string]$Path)
    $bytes = [IO.File]::ReadAllBytes($Path)
    if ($bytes.Length -lt 64 -or $bytes[0] -ne 0x4d -or $bytes[1] -ne 0x5a) {
        throw "Artifact is not a PE DLL: $Path"
    }
    $offset = [BitConverter]::ToInt32($bytes, 0x3c)
    if ($offset -lt 0 -or $offset -gt ($bytes.Length - 26)) {
        throw "Invalid PE header offset: $Path"
    }
    if ([BitConverter]::ToUInt32($bytes, $offset) -ne 0x00004550 -or
        [BitConverter]::ToUInt16($bytes, $offset + 4) -ne 0x8664 -or
        ([BitConverter]::ToUInt16($bytes, $offset + 22) -band 0x2000) -eq 0 -or
        [BitConverter]::ToUInt16($bytes, $offset + 24) -ne 0x020b) {
        throw "Artifact must be a Windows x64 PE32+ DLL: $Path"
    }
}

function Resolve-Dumpbin {
    $vswhere = Join-Path ${env:ProgramFiles(x86)} 'Microsoft Visual Studio\Installer\vswhere.exe'
    if (-not (Test-Path -LiteralPath $vswhere -PathType Leaf)) {
        throw 'vswhere.exe not found.'
    }
    $vs = & $vswhere -latest -prerelease -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
    if ([string]::IsNullOrWhiteSpace($vs)) {
        throw 'MSVC x64 toolset not found.'
    }
    $msvc = Get-ChildItem -LiteralPath (Join-Path $vs 'VC\Tools\MSVC') -Directory |
        Sort-Object { [version]$_.Name } -Descending | Select-Object -First 1
    if (-not $msvc) {
        throw 'MSVC compiler directory not found.'
    }
    $dumpbin = Join-Path $msvc.FullName 'bin\Hostx64\x64\dumpbin.exe'
    if (-not (Test-Path -LiteralPath $dumpbin -PathType Leaf)) {
        throw "dumpbin.exe not found: $dumpbin"
    }
    return $dumpbin
}

function Copy-FileChecked {
    param([string]$Source, [string]$Destination)
    $parent = Split-Path -Parent $Destination
    if (-not (Test-Path -LiteralPath $parent -PathType Container)) {
        New-Item -ItemType Directory -Path $parent -Force | Out-Null
    }
    Copy-Item -LiteralPath $Source -Destination $Destination -Force
    $srcHash = (Get-FileHash -LiteralPath $Source -Algorithm SHA256).Hash
    $dstHash = (Get-FileHash -LiteralPath $Destination -Algorithm SHA256).Hash
    if ($srcHash -ne $dstHash) {
        throw "Copied payload hash mismatch: $Destination"
    }
}

if ($BuildNative) {
    & (Join-Path $repoRoot 'build.ps1') -Target All
    if ($LASTEXITCODE -ne 0) {
        throw "Build/test failed with exit code $LASTEXITCODE"
    }
}

$dllSource = Join-Path $repoRoot 'build\native\GakuAutoTools.dll'
if (-not (Test-Path -LiteralPath $dllSource -PathType Leaf)) {
    throw "Missing built DLL: $dllSource (pass -BuildNative or run build.ps1 first)"
}

Assert-X64Dll -Path $dllSource
$dumpbin = Resolve-Dumpbin
$exportsOut = & $dumpbin /EXPORTS $dllSource | Out-String
if ($LASTEXITCODE -ne 0 -or $exportsOut -notmatch '\bGakuPlugin_Query\b' -or $exportsOut -notmatch '\bGakuPlugin_QueryMetadata\b') {
    throw 'GakuAutoTools.dll is missing required GakuPlugin_Query* exports.'
}
$dependentsOut = & $dumpbin /DEPENDENTS $dllSource | Out-String
if ($LASTEXITCODE -ne 0) {
    throw 'Cannot inspect GakuAutoTools.dll dependents.'
}
if ($dependentsOut -match '(?i)\b(?:vcruntime|msvcp|ucrtbase|ucrtbased)[^\s]*\.dll') {
    throw "Dynamic CRT dependency violates /MT contract: $($Matches[0])"
}

if (Test-Path -LiteralPath $OutputDir) {
    Remove-Item -LiteralPath $OutputDir -Recurse -Force
}
$stageDir = Join-Path $OutputDir 'staging'
New-Item -ItemType Directory -Path $stageDir -Force | Out-Null

# 1. Native plugin layout
Copy-FileChecked -Source $dllSource -Destination (Join-Path $stageDir 'GakuLoader\plugins\GakuAutoTools.dll')

# 2. Root files (placed under plugin-scoped directory to prevent cross-plugin ownership collisions) and embedded manifest
foreach ($rootFile in @('LICENSE', 'THIRD_PARTY_NOTICES.md', 'README.md', 'README.zh-CN.md')) {
    $src = Join-Path $repoRoot $rootFile
    if (-not (Test-Path -LiteralPath $src -PathType Leaf)) {
        throw "Missing required root file: $src"
    }
    Copy-FileChecked -Source $src -Destination (Join-Path $stageDir (Join-Path 'GakuLoader\plugins\GakuAutoTools' $rootFile))
}
Copy-FileChecked -Source (Join-Path $repoRoot 'mcp_config.example.json') -Destination (Join-Path $stageDir 'mcp_config.example.json')
Copy-FileChecked -Source (Join-Path $repoRoot 'gakuloader-plugin.json') -Destination (Join-Path $stageDir 'gakuloader-plugin.json')

# 3. Companion directories (python/, flows/, skills/, docs/, assets/) - exclude caches & tests
$dirSpecs = @(
    @{ Name = 'python'; ExcludeRegex = '(__pycache__|\.pyc$|^test_)' },
    @{ Name = 'flows';  ExcludeRegex = '' },
    @{ Name = 'skills'; ExcludeRegex = '' },
    @{ Name = 'docs';   ExcludeRegex = '' },
    @{ Name = 'assets'; ExcludeRegex = '' }
)

foreach ($spec in $dirSpecs) {
    $srcDir = Join-Path $repoRoot $spec.Name
    if (-not (Test-Path -LiteralPath $srcDir -PathType Container)) {
        throw "Missing required directory: $srcDir"
    }
    $prefixLen = $srcDir.TrimEnd('\').Length + 1
    foreach ($file in @(Get-ChildItem -LiteralPath $srcDir -Recurse -File -Force)) {
        $rel = $file.FullName.Substring($prefixLen)
        if ($spec.ExcludeRegex -and ($rel -match $spec.ExcludeRegex -or $file.Name -match $spec.ExcludeRegex)) {
            continue
        }
        Copy-FileChecked -Source $file.FullName -Destination (Join-Path $stageDir (Join-Path $spec.Name $rel))
    }
}

# 4. Emit standalone DLL & archive
$standaloneDll = Join-Path $OutputDir 'GakuAutoTools.dll'
Copy-FileChecked -Source $dllSource -Destination $standaloneDll

$zipName = "GakuAutoTools-$tag-win-x64.zip"
$zipPath = Join-Path $OutputDir $zipName
Add-Type -AssemblyName System.IO.Compression
Add-Type -AssemblyName System.IO.Compression.FileSystem
$stagePrefixLen = $stageDir.TrimEnd('\').Length + 1
$archive = [System.IO.Compression.ZipFile]::Open($zipPath, [System.IO.Compression.ZipArchiveMode]::Create)
try {
    foreach ($file in @(Get-ChildItem -LiteralPath $stageDir -Recurse -File -Force | Sort-Object FullName)) {
        $entryName = $file.FullName.Substring($stagePrefixLen).Replace('\', '/')
        [System.IO.Compression.ZipFileExtensions]::CreateEntryFromFile(
            $archive, $file.FullName, $entryName, [System.IO.Compression.CompressionLevel]::Optimal) | Out-Null
    }
} finally {
    $archive.Dispose()
}

Remove-Item -LiteralPath $stageDir -Recurse -Force

$checksumLines = @()
foreach ($artifact in @($standaloneDll, $zipPath)) {
    $info = Get-Item -LiteralPath $artifact
    $hash = (Get-FileHash -LiteralPath $artifact -Algorithm SHA256).Hash.ToLowerInvariant()
    $checksumLines += ("{0}  {1}" -f $hash, $info.Name)
    Write-Host ("Artifact: {0} ({1:N0} B) sha256={2}" -f $info.Name, $info.Length, $hash) -ForegroundColor Cyan
}
$checksumPath = Join-Path $OutputDir 'SHA256SUMS.txt'
[System.IO.File]::WriteAllLines($checksumPath, $checksumLines, [System.Text.Encoding]::ASCII)
Write-Host ("Packaged release artifacts in: {0}" -f $OutputDir) -ForegroundColor Green
