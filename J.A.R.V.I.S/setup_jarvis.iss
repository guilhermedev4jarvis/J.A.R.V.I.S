[Setup]
AppName=J.A.R.V.I.S.
AppVersion=1.0
DefaultDirName={autopf}\Jarvis
DefaultGroupName=J.A.R.V.I.S.
SetupIconFile=config\jarvis.ico
OutputDir=instalador_final
OutputBaseFilename=Instalar_Jarvis
Compression=lzma2
SolidCompression=yes

[Files]
Source: "dist\Jarvis\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autodesktop}\J.A.R.V.I.S."; Filename: "{app}\Jarvis.exe"; IconFilename: "{app}\config\jarvis.ico"
Name: "{group}\J.A.R.V.I.S."; Filename: "{app}\Jarvis.exe"

[Run]
Filename: "{app}\Jarvis.exe"; Description: "Executar o J.A.R.V.I.S. agora"; Flags: nowait postinstall skipifsilent
