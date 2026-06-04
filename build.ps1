$ErrorActionPreference = "Stop"

python -m PyInstaller ScheduleTodo.spec --clean --noconfirm

Write-Host ""
Write-Host "Build complete:"
Write-Host "  dist\ScheduleTodo\ScheduleTodo.exe"
