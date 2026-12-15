# Positron V2.5 Launch Script (Windows 11)
$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $RepoRoot

if (-not (Test-Path ".venv\Scripts\python.exe")) {
    throw "Virtual environment not found. Run scripts\install.ps1 first."
}

& .\.venv\Scripts\python.exe -m positron @args
