; WhatsApp Group Adder installer (Inno Setup 6). Build with build_installer.ps1
#define AppName "WhatsApp Group Adder"
#ifndef AppVer
  #define AppVer "1.0.0"
#endif
#define AppExe "WhatsAppGroupAdder.exe"

[Setup]
AppId={{C4E9A1D7-52B8-4F36-9C0E-8A7D2B61F4A9}
AppName={#AppName}
AppVersion={#AppVer}
DefaultDirName={autopf}\{#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=dist
OutputBaseFilename=WhatsAppGroupAdder_Setup_{#AppVer}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
UninstallDisplayIcon={app}\{#AppExe}
CloseApplications=yes

[Files]
Source: "dist\{#AppExe}"; DestDir: "{app}"; Flags: ignoreversion

[Tasks]
Name: "desktopicon"; Description: "Create a &desktop shortcut"

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExe}"; Description: "Open {#AppName}"; Flags: nowait postinstall skipifsilent

[Code]
function InitializeSetup(): Boolean;
var
  Path: String;
  Key: String;
begin
  Key := 'SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\';
  if not (RegQueryStringValue(HKLM, Key + 'chrome.exe', '', Path) or
          RegQueryStringValue(HKCU, Key + 'chrome.exe', '', Path) or
          RegQueryStringValue(HKLM, Key + 'msedge.exe', '', Path) or
          RegQueryStringValue(HKCU, Key + 'msedge.exe', '', Path)) then
    SuppressibleMsgBox('Google Chrome or Microsoft Edge was not found. ' +
      'Install one of them before using the app.', mbInformation, MB_OK, IDOK);
  Result := True;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  { never delete anything in a silent uninstall; reports in Documents are always kept }
  if (CurUninstallStep = usPostUninstall) and (not UninstallSilent) then
    if MsgBox('Also remove the saved WhatsApp login from this computer?' + #13#10 +
              '(Recommended if other people use it. Reports in Documents are kept.)',
              mbConfirmation, MB_YESNO) = IDYES then
      DelTree(ExpandConstant('{localappdata}\WhatsAppGroupAdder'), True, True, True);
end;
