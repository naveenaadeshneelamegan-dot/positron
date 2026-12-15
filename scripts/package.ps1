# Positron V2.5 Optional Windows Packaging Script (PyInstaller)
# NOTE: Packaging is optional; install pyinstaller only when building an exe.
$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $RepoRoot

& .\.venv\Scripts\python.exe -m pip install pyinstaller
& .\.venv\Scripts\pyinstaller.exe `
    --noconfirm `
    --windowed `
    --name "Positron" `
    --paths "." `
    positron\__main__.py

Write-Host "Build output placed in dist\Positron\Positron.exe"
