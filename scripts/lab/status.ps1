# Services, UE registration and PDU sessions, read from the running lab.
. (Join-Path $PSScriptRoot "common.ps1")
exit (Invoke-Lab "status.sh")
