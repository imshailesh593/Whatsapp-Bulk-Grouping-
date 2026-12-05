# Builds dist\WhatsAppGroupAdder.exe and dist\WhatsAppGroupAdder_Setup_<ver>.exe
param([string]$Version = "1.0.0")
Set-Location $PSScriptRoot
cmd /c "build_exe.bat"
if ($LASTEXITCODE -ne 0) { throw "Building the app failed" }
$iscc = @("$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe", "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
          "$env:ProgramFiles\Inno Setup 6\ISCC.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $iscc) { throw "Inno Setup 6 not found. Install: winget install JRSoftware.InnoSetup" }
& $iscc "/DAppVer=$Version" installer.iss
if ($LASTEXITCODE -ne 0) { throw "Building the installer failed" }
