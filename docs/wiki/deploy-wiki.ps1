<#
.SYNOPSIS
Deploys docs/wiki/*.md to the GitHub Wiki repository (VibeAudit.wiki.git).
NOTE: On a new GitHub repo, initialize the Wiki once in the GitHub Web UI ("Create the first page")
so GitHub provisions VibeAudit.wiki.git, then run this script.
#>
param(
    [string]$WikiRemote = "https://github.com/kirklasalle/VibeAudit.wiki.git"
)

$ErrorActionPreference = "Stop"
$wikiSrc = $PSScriptRoot
$tmpDir = Join-Path ([System.IO.Path]::GetTempPath()) ("vibeaudit-wiki-" + [Guid]::NewGuid().ToString("N"))

try {
    git clone $WikiRemote $tmpDir
    if ($LASTEXITCODE -ne 0) {
        throw "Failed to clone $WikiRemote. Ensure the first Wiki page has been created once in the GitHub Web UI."
    }

    Get-ChildItem -Path $wikiSrc -Filter "*.md" | ForEach-Object {
        Copy-Item -LiteralPath $_.FullName -Destination (Join-Path $tmpDir $_.Name) -Force
    }

    git -C $tmpDir add -A
    $status = git -C $tmpDir status --porcelain
    if (-not $status) {
        Write-Host "Wiki is already up to date."
        return
    }
    git -C $tmpDir commit -m "Sync VibeAudit Wiki from docs/wiki"
    git -C $tmpDir push origin HEAD
    Write-Host "Wiki deployed successfully to $WikiRemote"
}
finally {
    if (Test-Path $tmpDir) {
        Remove-Item -LiteralPath $tmpDir -Recurse -Force -ErrorAction SilentlyContinue
    }
}
