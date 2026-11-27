#Requires -Version 5.1
# SPDX-License-Identifier: MIT
# NOTE: Keep this script ASCII-only (Windows PowerShell 5.1 ANSI parsing).
[CmdletBinding()]
param(
    [ValidateSet('Runtime', 'Tests', 'All')]
    [string]$Target = 'All',
    [string]$OutputRoot = '',
    [string]$WindowsSdkRoot = '',
    [string]$VisualStudioPath = '',
    [switch]$Deploy,
    [string]$DeployDir = ''
)

$ErrorActionPreference = 'Stop'
$repo = $PSScriptRoot
if ([string]::IsNullOrWhiteSpace($OutputRoot)) {
    $OutputRoot = Join-Path $repo 'build'
}
$OutputRoot = [IO.Path]::GetFullPath($OutputRoot)
New-Item -ItemType Directory -Path $OutputRoot -Force | Out-Null

$vs = $VisualStudioPath
if ([string]::IsNullOrWhiteSpace($vs)) {
    $vswhere = Join-Path ${env:ProgramFiles(x86)} 'Microsoft Visual Studio\Installer\vswhere.exe'
    if (-not (Test-Path -LiteralPath $vswhere)) { throw 'vswhere.exe not found.' }
    $vs = & $vswhere -latest -prerelease -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
    if ([string]::IsNullOrWhiteSpace($vs)) { throw 'MSVC x64 toolset not found.' }
}

if ($Target -in @('Runtime', 'All')) {
    $pathValue = (($env:Path -split ';') | Where-Object { $_ } | Select-Object -Unique) -join ';'
    foreach ($key in @('PATH', 'Path', 'path')) { [Environment]::SetEnvironmentVariable($key, $null, 'Process') }
    $env:Path = $pathValue

    $msbuild = Join-Path $vs 'MSBuild\Current\Bin\MSBuild.exe'
    $toolset = if ([IO.File]::Exists((Join-Path $vs 'MSBuild\Microsoft\VC\v180\Platforms\x64\PlatformToolsets\v145\Toolset.props'))) { 'v145' } else { 'v143' }
    $nativeOutput = Join-Path $OutputRoot 'native'
    $nativeObjects = Join-Path $OutputRoot 'obj\native'
    New-Item -ItemType Directory -Path $nativeOutput, $nativeObjects -Force | Out-Null

    & $msbuild (Join-Path $repo 'GakuAutoTools.vcxproj') '/p:Configuration=Release' '/p:Platform=x64' "/p:PlatformToolset=$toolset" `
        "/p:OutDir=$nativeOutput/" "/p:IntDir=$nativeObjects/" '/nologo' '/verbosity:minimal'
    if ($LASTEXITCODE -ne 0) { throw ('GakuAutoTools runtime build failed: ' + $LASTEXITCODE) }

    $dllPath = Join-Path $nativeOutput 'GakuAutoTools.dll'
    if (-not (Test-Path -LiteralPath $dllPath -PathType Leaf)) {
        throw ('Built DLL missing: ' + $dllPath)
    }

    if ($Deploy) {
        if ([string]::IsNullOrWhiteSpace($DeployDir)) {
            if (-not [string]::IsNullOrWhiteSpace($env:GAKU_LOADER_PLUGINS)) {
                $DeployDir = $env:GAKU_LOADER_PLUGINS
            } elseif (-not [string]::IsNullOrWhiteSpace($env:GAKU_GAME_ROOT)) {
                $DeployDir = Join-Path $env:GAKU_GAME_ROOT 'GakuLoader\plugins'
            } else {
                foreach ($candRoot in @('F:\Games\gakumas', 'C:\Games\gakumas', 'D:\Games\gakumas', (Join-Path $env:LOCALAPPDATA 'DMMGamePlayer\gakumas'))) {
                    if (-not [string]::IsNullOrWhiteSpace($candRoot)) {
                        $candPlugins = Join-Path $candRoot 'GakuLoader\plugins'
                        if (Test-Path -LiteralPath $candPlugins -PathType Container) {
                            $DeployDir = $candPlugins
                            break
                        }
                    }
                }
            }
        }
        if ([string]::IsNullOrWhiteSpace($DeployDir) -or -not (Test-Path -LiteralPath $DeployDir -PathType Container)) {
            throw ('Deploy directory not found. Pass -DeployDir <GakuLoader/plugins> or set GAKU_LOADER_PLUGINS / GAKU_GAME_ROOT.')
        }
        $dstPath = Join-Path $DeployDir 'GakuAutoTools.dll'
        Copy-Item -LiteralPath $dllPath -Destination $dstPath -Force
        Write-Host ('Deployed GakuAutoTools.dll -> ' + $dstPath) -ForegroundColor Cyan
    }
}

if ($Target -in @('Tests', 'All')) {
    & (Join-Path $repo 'tests\run_tests.ps1') -OutputRoot $OutputRoot -VisualStudioPath $vs -WindowsSdkRoot $WindowsSdkRoot
    if ($LASTEXITCODE -ne 0) { throw ('GakuAutoTools tests failed: ' + $LASTEXITCODE) }
}

Write-Host ('GakuAutoTools build target completed: ' + $Target) -ForegroundColor Green
