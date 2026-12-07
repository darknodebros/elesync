; EleSync's per-user Windows installer.  It deliberately installs under the
; current user's Local AppData, so a family member can install it without an
; administrator password or a Python installation.
;
; Look: the app's default theme -- warm graphite, one brass accent, a serif
; display face, flat surfaces, no dividing lines. The wizard images and the icon
; are drawn by scripts/build_installer_art.py; rerun it after changing the logo.

#ifndef MyAppVersion
  #define MyAppVersion "0.0.0-dev"
#endif

; Custom wizard background colours, PNG wizard images and the dark style need
; Inno Setup 6.7. An older compiler would silently build the old grey wizard.
#if Ver < EncodeVer(6, 7, 0)
  #error EleSync's installer needs Inno Setup 6.7 or newer.
#endif

[Setup]
AppId={{6B3D2A3C-70D5-4C98-8EE4-9D61CA81FC3B}
AppName=EleSync
AppVersion={#MyAppVersion}
AppPublisher=EleSync
AppPublisherURL=https://github.com/darknodebros/EleSync
DefaultDirName={localappdata}\Programs\EleSync
DefaultGroupName=EleSync
DisableProgramGroupPage=yes
DisableReadyPage=yes
DisableWelcomePage=no
OutputDir=..\..\dist\installer
OutputBaseFilename=EleSync-Setup
SetupIconFile=..\..\assets\elesync.ico
; One image per Windows display scaling step; Setup picks the closest size.
WizardImageFile=..\..\assets\installer\wizard-*.png
WizardSmallImageFile=..\..\assets\installer\small-*.png
WizardStyle=modern dark hidebevels includetitlebar
WizardBackColor=#100f0d
WizardImageBackColor=#100f0d
WizardSmallImageBackColor=#100f0d
Compression=lzma2/ultra64
SolidCompression=yes
LanguageDetectionMethod=uilanguage
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
UninstallDisplayIcon={app}\app\EleSync.exe
ArchitecturesInstallIn64BitMode=x64compatible

[LangOptions]
; The serif display face of the app (Palatino ships with every Windows).
WelcomeFontName=Palatino Linotype
WelcomeFontSize=20

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"
Name: "spanish"; MessagesFile: "compiler:Languages\Spanish.isl"
Name: "french"; MessagesFile: "compiler:Languages\French.isl"
Name: "german"; MessagesFile: "compiler:Languages\German.isl"
Name: "brazilianportuguese"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Messages]
english.WelcomeLabel1=Your AI memories, in one private place
english.WelcomeLabel2=EleSync installs just for you, on this computer. You do not need an administrator password, Python or an account.%n%nIt takes about a minute.
english.SelectDirLabel3=EleSync's program files go in this folder. Your memories are kept apart from them, in a folder you pick next.
english.FinishedHeadingLabel=EleSync is ready
english.FinishedLabel=EleSync is installed. You can open it any time from the Start menu.%n%nThe first time it opens, it walks you through bringing in your AI history.
english.FinishedLabelNoIcons=EleSync is installed.%n%nThe first time it opens, it walks you through bringing in your AI history.
english.ClickFinish=
english.ClickNext=
english.WizardSelectDir=Choose where to install
english.SelectDirDesc=Where EleSync's program files go.
english.SelectDirBrowseLabel=Most people can keep this folder.
english.WizardInstalling=Installing
english.InstallingLabel=Please wait while EleSync is set up on this computer.
english.WizardReady=Ready to install
english.ReadyLabel1=EleSync is ready to install. Your memories stay where they are.
english.ReadyLabel2b=Click Install to continue.

[CustomMessages]
VaultTitle=Choose where your memories live
VaultSubtitle=EleSync keeps everything in one private folder on this computer.
VaultHint=Pick a folder you back up, such as Documents. You can move it later from the app.
VaultLabel=Folder
VaultMissing=Choose a folder for your memories before continuing.
VaultCreateFailed=EleSync could not create that folder. Please choose another location.
VaultSaveFailed=EleSync could not save your folder choice. Please try again.
OpenNow=Open EleSync now
ContinueButton=Continue

[Files]
Source: "..\..\dist\EleSync-windows\*"; DestDir: "{app}\app"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\..\dist\ele-windows\*"; DestDir: "{app}\command"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\..\LICENSE"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\EleSync"; Filename: "{app}\app\EleSync.exe"

[Run]
Filename: "{app}\app\EleSync.exe"; Description: "{cm:OpenNow}"; Flags: nowait postinstall skipifsilent

[Code]
var
  VaultPage: TInputDirWizardPage;
  ClientPage: TOutputMsgWizardPage;
  ClientCheckList: TNewCheckListBox;
  AssistantInfo: TNewStaticText;
  { True when config.json was already there before this run: an upgrade, or a
    machine where the app has run before. The app keeps vault_dir,
    first_run_setup, update_check and its other settings in that file, so the
    installer must leave it exactly as it is. }
  KeepExistingConfig: Boolean;

function ConfigFilePath: String;
begin
  Result := ExpandConstant('{userappdata}\EleSync\config.json');
end;

{ Text colours from the app's theme. Inno colours are $BBGGRR. The dark style
  paints its own font colour unless seFont is taken out of StyleElements. }
const
  ColorText = $DBE7ED;  { --text  #ede7db }
  ColorText2 = $9EADB5; { --text2 #b5ad9e }

procedure Tint(Label_: TNewStaticText; Color: TColor);
begin
  Label_.StyleElements := Label_.StyleElements - [seFont];
  Label_.Font.Color := Color;
end;

{ Serif page titles and quieter subtitles, as in the app. Set once: the labels
  are shared by every page. }
procedure StyleWizard;
begin
  Tint(WizardForm.WelcomeLabel1, ColorText);
  Tint(WizardForm.WelcomeLabel2, ColorText2);
  Tint(WizardForm.FinishedHeadingLabel, ColorText);
  Tint(WizardForm.FinishedLabel, ColorText2);
  Tint(WizardForm.PageNameLabel, ColorText);
  Tint(WizardForm.PageDescriptionLabel, ColorText2);
  WizardForm.PageNameLabel.Font.Name := 'Palatino Linotype';
  WizardForm.PageNameLabel.Font.Size := 13;
  WizardForm.PageNameLabel.Font.Style := [];
  { The serif is taller than the default bold title: give it room and push
    the subtitle down so the two never overlap. }
  WizardForm.PageNameLabel.Height := ScaleY(26);
  WizardForm.PageDescriptionLabel.Top :=
    WizardForm.PageNameLabel.Top + WizardForm.PageNameLabel.Height + ScaleY(2);
  WizardForm.WelcomeLabel1.Font.Style := [];
  WizardForm.FinishedHeadingLabel.Font.Style := [];
end;

procedure InitializeWizard;
begin
  { Decided once, before any page runs, so the fresh-install write below does
    not turn a Back-then-Next on the vault page into an upgrade. }
  KeepExistingConfig := FileExists(ConfigFilePath);
  StyleWizard;

  { After the program folder, so the last question before installing is the
    one that matters most: where the memories live. }
  VaultPage := CreateInputDirPage(wpSelectDir,
    CustomMessage('VaultTitle'),
    CustomMessage('VaultSubtitle'),
    CustomMessage('VaultHint'),
    False, '');
  VaultPage.Add(CustomMessage('VaultLabel'));
  VaultPage.Values[0] := ExpandConstant('{userdocs}\EleSync Vault');

  { AI connections belong in the finished dashboard, where the user can
    authorize each provider. The installer must stay focused on installation. }
  Exit;

  { The installer only offers the primary local consumer app. Online AI services
    are shown as available in the dashboard because they require user authorization
    and a public HTTPS connection; they must never be silently configured here. }
  ClientPage := CreateOutputMsgPage(VaultPage.ID,
    'Connect your AI apps',
    'EleSync can connect your private project context to the AI services you choose.',
    'Claude Desktop is the optional local connection available during installation. ChatGPT, Claude, Gemini, Grok, Perplexity, Copilot, and DeepSeek are available from the Connect AI page after installation. Online AI services need their own authorization and cannot be wired silently by the installer.'#13#10#13#10'Leave Claude Desktop unchecked to connect everything later from the Connect AI page.');

  { TNewCheckListBox handles DPI scaling, row height, and checkbox+label
    alignment automatically — individual TNewCheckBox controls overlap and
    misalign on high-DPI displays. }
  ClientCheckList := TNewCheckListBox.Create(ClientPage);
  ClientCheckList.Parent := ClientPage.Surface;
  ClientCheckList.Top := ScaleY(0);
  ClientCheckList.Left := ScaleX(0);
  ClientCheckList.Width := ClientPage.SurfaceWidth;
  ClientCheckList.Height := ScaleY(58);
  ClientCheckList.BorderStyle := bsNone;
  ClientCheckList.WantTabs := False;
  ClientCheckList.TabOrder := 0;

  { Order matches the onboard --target flags below. Indices are 0-based.
    AddCheckBox(Caption, SubItem, Level, Checked, Enabled, HasChildren,
                CheckWhenParentChecked, Object) — 8 params. }
  ClientCheckList.AddCheckBox('Claude Desktop', '', 0, False, True, False, False, nil);

  AssistantInfo := TNewStaticText.Create(ClientPage);
  AssistantInfo.Parent := ClientPage.Surface;
  AssistantInfo.Top := ScaleY(68);
  AssistantInfo.Left := ScaleX(4);
  AssistantInfo.Width := ClientPage.SurfaceWidth - ScaleX(8);
  AssistantInfo.Height := ScaleY(58);
  AssistantInfo.AutoSize := False;
  AssistantInfo.Caption := 'Available after installation from Connect AI:' + #13#10 +
    'ChatGPT  •  Claude  •  Gemini  •  Grok  •  Perplexity  •  Copilot  •  DeepSeek' + #13#10 +
    'Online assistants require your authorization and a secure HTTPS connection.';
end;

{ On an upgrade the app keeps the vault it already uses; the page's Documents
  default would otherwise point it at an empty folder. The vault can still be
  changed from the app. Silent installs honour this too. }
function ShouldSkipPage(PageID: Integer): Boolean;
begin
  Result := KeepExistingConfig and (PageID = VaultPage.ID);
end;

function NextButtonClick(CurPageID: Integer): Boolean;
var
  VaultPath: String;
  ConfigJson: String;
begin
  Result := True;
  if CurPageID <> VaultPage.ID then
    Exit;
  { ShouldSkipPage already hides this page on upgrades; never rewrite the
    app's settings even if it is reached some other way. }
  if KeepExistingConfig then
    Exit;
  VaultPath := RemoveBackslashUnlessRoot(Trim(VaultPage.Values[0]));
  if VaultPath = '' then
  begin
    MsgBox(CustomMessage('VaultMissing'), mbError, MB_OK);
    Result := False;
    Exit;
  end;
  if not ForceDirectories(VaultPath + '\notes') then
  begin
    MsgBox(CustomMessage('VaultCreateFailed'), mbError, MB_OK);
    Result := False;
    Exit;
  end;
  if not ForceDirectories(ExtractFileDir(ConfigFilePath)) then
  begin
    MsgBox(CustomMessage('VaultSaveFailed'), mbError, MB_OK);
    Result := False;
    Exit;
  end;
  { JSON accepts forward slashes on Windows and avoids needing to escape paths. }
  StringChangeEx(VaultPath, '\', '/', True);
  { first_run_setup stays true — the dashboard's first-run dialog still handles
    passcode/USB. The AI client wiring happens post-install via [Run]. }
  ConfigJson := '{"vault_dir": "' + VaultPath + '", "first_run_setup": true}' + #13#10;
  if not SaveStringToFile(ConfigFilePath, ConfigJson, False) then
  begin
    MsgBox(CustomMessage('VaultSaveFailed'), mbError, MB_OK);
    Result := False;
  end;
end;

{ After install, wire MCP config for each ticked client using the bundled
  `ele onboard --target <target>` command. This is idempotent — re-running
  the installer won't clobber existing config (wire_client_config backs up
  and preserves other servers). Errors are non-fatal: a failed wire just
  means the user connects that client manually later. }
procedure WireSelectedClients;
var
  ResultCode: Integer;
  EleExe: String;
  VaultPath: String;
  Targets: array of String;
  Idx: Integer;
begin
  { Retained for compatibility with older installer sources; no AI client is
    configured during installation anymore. }
  Exit;
  EleExe := ExpandConstant('{app}\command\ele.exe');
  VaultPath := Trim(VaultPage.Values[0]);
  if VaultPath = '' then
    Exit;

  { Indices match the AddCheckBox order in InitializeWizard. }
  Targets := ['claude-desktop'];
  for Idx := 0 to GetArrayLength(Targets) - 1 do
  begin
    if ClientCheckList.Checked[Idx] then
    begin
      Exec(EleExe, '--vault "' + VaultPath + '" onboard --target ' + Targets[Idx], '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
    end;
  end;
end;

procedure CurPageChanged(CurPageID: Integer);
begin
  { Setup has already set the right Next / Install / Finish caption for this
    page; only the first page gets a friendlier word. }
  if CurPageID = wpWelcome then
    WizardForm.NextButton.Caption := CustomMessage('ContinueButton')
  { With the Ready page off, Next on the vault page starts the install. }
  else if CurPageID = VaultPage.ID then
    WizardForm.NextButton.Caption := SetupMessage(msgButtonInstall);
end;

{ Wire MCP config for the ticked AI clients after files are copied. This runs
  before the "Open EleSync now" checkbox in [Run], so the config is in place
  before the app starts. }
procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssPostInstall then
  begin
    WireSelectedClients;
  end;
end;
