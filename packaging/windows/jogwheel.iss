; Inno Setup script for JogWheel one-click Windows installer
#ifndef AppVersion
  #define AppVersion "0.3.2"
#endif

[Setup]
AppId={{8D6B9B4C-2F3E-4E91-9A7D-3C1F5E8B4201}
AppName=JogWheel
AppVersion={#AppVersion}
AppPublisher=Neptune CE
AppPublisherURL=https://github.com/CypherRSA/JogWheel
AppSupportURL=https://github.com/CypherRSA/JogWheel/releases
AppUpdatesURL=https://github.com/CypherRSA/JogWheel/releases
DefaultDirName={localappdata}\Programs\JogWheel
DefaultGroupName=JogWheel
AllowNoIcons=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=..\..\dist
OutputBaseFilename=JogWheel-Setup-{#AppVersion}
SetupIconFile=jogwheel.ico
UninstallDisplayIcon={app}\JogWheel.exe
Compression=lzma2/normal
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "..\..\dist\JogWheel\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\JogWheel"; Filename: "{app}\JogWheel.exe"
Name: "{group}\Uninstall JogWheel"; Filename: "{uninstallexe}"
Name: "{autodesktop}\JogWheel"; Filename: "{app}\JogWheel.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\JogWheel.exe"; Description: "Launch JogWheel"; Flags: nowait postinstall skipifsilent
Filename: "{app}\JogWheel.exe"; Flags: nowait skipifnotsilent
