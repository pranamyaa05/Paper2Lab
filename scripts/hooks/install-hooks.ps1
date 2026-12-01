#!/usr/bin/env pwsh
$ErrorActionPreference = "Stop"
$RepoRoot = (git rev-parse --show-toplevel).Trim()
$HookSrc = Join-Path $RepoRoot "scripts/hooks/prepare-commit-msg"
$HookDst = Join-Path $RepoRoot ".git/hooks/prepare-commit-msg"
Copy-Item -Force $HookSrc $HookDst
Write-Host "Installed wHACKiest prepare-commit-msg hook -> $HookDst"
