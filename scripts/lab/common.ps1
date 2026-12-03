# Shared helpers for the lab scripts. Everything here runs fixed commands; no user input is passed on.
$ErrorActionPreference = "Stop"
$env:WSL_UTF8 = "1"
$Distro = "Ubuntu"
$KeepAliveMarker = "2147483647"   # argument of the sleep that keeps the WSL distro running

function ConvertTo-WslPath([string]$Path) {
    $full = (Resolve-Path $Path).Path
    return "/mnt/" + $full.Substring(0, 1).ToLower() + $full.Substring(2).Replace("\", "/")
}
function Invoke-Lab([string]$Script, [string[]]$ScriptArgs = @()) {
    $linux = ConvertTo-WslPath (Join-Path $PSScriptRoot $Script)
    $previous = $ErrorActionPreference
    $ErrorActionPreference = "Continue"   # progress text on stderr is not a failure
    & wsl.exe -d $Distro -u root -- bash $linux @ScriptArgs | Out-Host
    $code = $LASTEXITCODE
    $ErrorActionPreference = $previous
    return $code
}
function Get-KeepAlive {
    Get-CimInstance Win32_Process -Filter "Name='wsl.exe'" | Where-Object { $_.CommandLine -like "*$KeepAliveMarker*" }
}
function Start-KeepAlive {
    # WSL stops a distro soon after its last Windows-side session ends, even with services running.
    if (-not (Get-KeepAlive)) {
        Start-Process -WindowStyle Hidden -FilePath wsl.exe -ArgumentList "-d $Distro -u root --exec /bin/sleep $KeepAliveMarker"
    }
}
function Stop-KeepAlive {
    Get-KeepAlive | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
}
function Test-LabInstalled {
    & wsl.exe -d $Distro -u root -- test -x /opt/UERANSIM/build/nr-ue
    return $LASTEXITCODE -eq 0
}
