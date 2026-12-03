# Stops the lab and lets WSL shut down again.
. (Join-Path $PSScriptRoot "common.ps1")
$code = Invoke-Lab "down.sh"
Stop-KeepAlive
exit $code
