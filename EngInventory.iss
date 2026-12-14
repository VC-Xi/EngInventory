[Setup]
AppName=EngInventory
AppVersion=1.0
AppPublisher=School of Engineering
DefaultDirName={autopf}\EngInventory
DefaultGroupName=EngInventory
UninstallDisplayIcon={app}\EngInventory.exe
SetupIconFile=assets\eac_logo.ico
OutputDir=installer
OutputBaseFilename=EngInventory-Setup
Compression=lzma2
SolidCompression=yes
PrivilegesRequired=admin
WizardStyle=modern

[Files]
Source: "dist\EngInventory\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{group}\EngInventory"; Filename: "{app}\EngInventory.exe"
Name: "{autodesktop}\EngInventory"; Filename: "{app}\EngInventory.exe"; Tasks: desktopicon

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; Flags: unchecked

[Run]
Filename: "{app}\EngInventory.exe"; Description: "Launch EngInventory"; Flags: nowait postinstall skipifsilent