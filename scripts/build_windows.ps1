Set-Location (Split-Path -Parent $PSScriptRoot)
& .\.venv\Scripts\python.exe -m PyInstaller --noconfirm --clean corebreak.spec
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
$smoke = Start-Process -FilePath "dist\Pinoselay.exe" -ArgumentList "--smoke" -PassThru
if (-not $smoke.WaitForExit(90000)) {
    Stop-Process -Id $smoke.Id -Force
    Write-Error "Pinoselay.exe --smoke did not exit"
    exit 1
}
if ($smoke.ExitCode -ne 0) { exit $smoke.ExitCode }
Write-Host "Launch dist\Pinoselay.exe"
Write-Host "This one file is the whole game. Saves stay in the player's AppData folder."
