# Clones this repository at HEAD into a temp folder, follows only the README, runs Demo A, asserts a permitted
# simulated action with an audit record. Result: results\clean_clone.json. Commit your work first.
$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)
python scripts/clean_clone_test.py
exit $LASTEXITCODE
