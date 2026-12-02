; Inno Setup — ISCC.exe installer\JarvisOS.iss
#define MyAppName "JarvisOS"
#define MyAppVersion "3.1"
#define MyAppPublisher "Guilherme"
#define MyAppExeName "JarvisOS.exe"

[Setup]
AppId={{A1B2C3D4-JARVIS-OS-WINDOWS-EDITION}}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
DefaultDirName={autopf}\JarvisOS
DefaultGroupName=JarvisOS
OutputDir=..\dist_installer
OutputBaseFilename=JarvisOS_Setup
Compression=lzma
SolidCompression=yes
ArchitecturesInstallIn64BitMode=x64

[Tasks]
Name: "startup24h"; Description: "Iniciar J.A.R.V.I.S. 24h"; Flags: unchecked
Name: "shellmode"; Description: "Modo Shell OS no proximo logon (HKCU)"; Flags: unchecked

[Files]
Source: "..\dist\JarvisOS\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs

[Icons]
Name: "{group}\JarvisOS"; Filename: "{app}\{#MyAppExeName}"

[Run]
Filename: "{app}\install_24h.ps1"; Flags: shellexec; Tasks: startup24h
Filename: "powershell.exe"; Parameters: "-ExecutionPolicy Bypass -File ""{app}\ATIVAR_BOOT_JARVIS.ps1"""; Tasks: shellmode
