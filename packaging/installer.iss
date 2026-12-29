; Inno Setup-recept: maakt dist\nanoMixer-Setup.exe van dist\nanoMixer\ (zie build.bat).
#define AppExe "nanoMixer.exe"
#define Dist "..\dist\nanoMixer"
#define AppVersion GetStringFileInfo(Dist + "\" + AppExe, "ProductVersion")

[Setup]
; AppId nooit veranderen: hieraan herkent Windows een update van dezelfde app.
AppId={{6F0B3C0E-6C1B-4C0B-9E57-2B7D5A1F8E42}
AppName=nanoMixer
AppVersion={#AppVersion}
AppVerName=nanoMixer {#AppVersion}
AppPublisher=Maarten Van der Schueren
AppPublisherURL=https://github.com/Maarten522/nanomixer
VersionInfoVersion={#AppVersion}
DefaultDirName={autopf}\nanoMixer
DisableProgramGroupPage=yes
; Per gebruiker, dus geen adminrechten nodig.
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
LicenseFile=..\LICENSE
SetupIconFile=nanomixer.ico
UninstallDisplayIcon={app}\{#AppExe}
OutputDir=..\dist
OutputBaseFilename=nanoMixer-Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
; Sluit een draaiende nanoMixer zelf af bij een update.
CloseApplications=force
RestartApplications=no

[Languages]
Name: "nl"; MessagesFile: "compiler:Languages\Dutch.isl"
Name: "en"; MessagesFile: "compiler:Default.isl"

[CustomMessages]
nl.Autostart=Start nanoMixer samen met Windows
en.Autostart=Start nanoMixer with Windows
nl.StillRunning=Er draait nog een andere nanoMixer (waarschijnlijk de Python-versie).%n%nRechtsklik op het tray-icoon, kies Afsluiten en klik daarna op Opnieuw.
en.StillRunning=Another copy of nanoMixer is still running (probably the Python version).%n%nRight-click its tray icon, choose Afsluiten, then click Retry.
nl.RemoveData=Ook je nanoMixer-instellingen verwijderen?%n%nKies Nee als je nanoMixer later misschien opnieuw installeert.
en.RemoveData=Also remove your nanoMixer settings?%n%nChoose No if you might install nanoMixer again later.

[Tasks]
Name: "autostart"; Description: "{cm:Autostart}"
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; Flags: unchecked

[InstallDelete]
; Oude libraries van een vorige versie opruimen.
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "{#Dist}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs

[Icons]
Name: "{autoprograms}\nanoMixer"; Filename: "{app}\{#AppExe}"
Name: "{autodesktop}\nanoMixer"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Run]
; De app zet autostart zelf aan, nadat hij de instellingen van een oude Python-versie heeft overgenomen.
Filename: "{app}\{#AppExe}"; Parameters: "--enable-autostart"; Tasks: autostart
Filename: "{app}\{#AppExe}"; Description: "{cm:LaunchProgram,nanoMixer}"; Flags: nowait postinstall skipifsilent

[Code]
const
  RunKey = 'Software\Microsoft\Windows\CurrentVersion\Run';
  ApprovedKey = 'Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run';

procedure CurStepChanged(CurStep: TSetupStep);
begin
  { A second copy exits right away, so the old Python version has to be closed first. }
  if CurStep = ssPostInstall then
    while CheckForMutexes('Global\nanoMixerSingleInstance') do
      if SuppressibleMsgBox(CustomMessage('StillRunning'), mbInformation, MB_RETRYCANCEL, IDCANCEL) <> IDRETRY then
        Break;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Code: Integer;
  Value: String;
begin
  if CurUninstallStep = usUninstall then
  begin
    Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /IM {#AppExe}', '', SW_HIDE, ewWaitUntilTerminated, Code);
    Sleep(500);
    { Only remove autostart if it is ours; it may point at a copy run from source. }
    if RegQueryStringValue(HKCU, RunKey, 'nanoMixer', Value) then
      if Pos(Lowercase(ExpandConstant('{app}\')), Lowercase(Value)) > 0 then
      begin
        RegDeleteValue(HKCU, RunKey, 'nanoMixer');
        RegDeleteValue(HKCU, ApprovedKey, 'nanoMixer');
      end;
  end;
  if (CurUninstallStep = usPostUninstall) and DirExists(ExpandConstant('{userappdata}\nanoMixer')) then
    if SuppressibleMsgBox(CustomMessage('RemoveData'), mbConfirmation, MB_YESNO or MB_DEFBUTTON2, IDNO) = IDYES then
      DelTree(ExpandConstant('{userappdata}\nanoMixer'), True, True, True);
end;
