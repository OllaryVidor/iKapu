[Setup]
AppId=iKapu
AppName=iKapu
AppVersion={#Version}
AppVerName=iKapu {#Version}
AppPublisher=OllaryVidor
AppPublisherURL=https://github.com/OllaryVidor/iKapu
VersionInfoVersion={#Version}
DefaultDirName={localappdata}\Programs\iKapu
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
AppMutex=iKapu.single_instance
DisableDirPage=yes
DisableProgramGroupPage=yes
DisableReadyPage=yes
WizardStyle=modern dynamic
SetupIconFile=setup.ico
WizardSmallImageFile=setup_small.png
WizardImageFile=setup_large.png
UninstallDisplayIcon={app}\iKapu.exe
UninstallDisplayName=iKapu
OutputDir=..\build\release
OutputBaseFilename=iKapu-{#Version}-setup
Compression=lzma2/max
SolidCompression=yes

[Messages]
SetupWindowTitle=%1 Setup
WizardSelectTasks=Install iKapu
SelectTasksDesc=Copy photos and videos from your iPhone to your PC
SelectTasksLabel2=Click Install to continue.
FinishedHeadingLabel=iKapu is ready
FinishedLabelNoIcons=iKapu is installed on your PC.
FinishedLabel=iKapu is installed. You can open it from the Start menu.
ClickFinish=

[Tasks]
Name: desktopicon; Description: "Create a desktop shortcut"

[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\dist\iKapu\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\iKapu"; Filename: "{app}\iKapu.exe"
Name: "{autodesktop}\iKapu"; Filename: "{app}\iKapu.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\iKapu.exe"; Description: "Open iKapu"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
Type: filesandordirs; Name: "{app}\_internal"
Type: filesandordirs; Name: "{app}\_internal.old"
Type: filesandordirs; Name: "{app}\_internal.new"
Type: files; Name: "{app}\iKapu.exe*"
Type: dirifempty; Name: "{app}"

[Code]
procedure CurPageChanged(CurPageID: Integer);
begin
  if CurPageID = wpSelectTasks then
    WizardForm.NextButton.Caption := SetupMessage(msgButtonInstall);
end;
