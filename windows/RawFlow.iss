; Instalador de RawFlow para Windows (Inno Setup 6.6 o más nuevo). Lo compila «build_windows.bat»:
;   ISCC /DAppVer=4.59 windows\RawFlow.iss  →  ..\INSTALADORES\RawFlow 4.59 para Windows (Instalador).exe
; Se instala solo para el usuario (sin permisos de administrador) y no necesita Python ni internet.
; (4-dic-2026) Más profesional: oscuro como la app, con bienvenida, imagen lateral con los 8 pasos, datos de versión
; completos en el .exe, registro de instalación y textos claros de qué se conserva al actualizar o quitar.

#ifndef AppVer
  #define AppVer "0.0"
#endif
#define AppName "RawFlow"
#define AppYear GetDateTimeString('yyyy', '', '')

[Setup]
AppId={{8E0B6D0C-6C1B-4E7B-9B55-5A1F0C7A4D18}
AppName={#AppName}
AppVersion={#AppVer}
AppVerName={#AppName} {#AppVer}
AppPublisher=Cinema Productions
AppCopyright=© {#AppYear} Cinema Productions
AppComments=Del RAW a la entrega: Selección IA, DxO, Imagen AI, Retouch4me, Luminar, CineSlide y JPEGmini en un solo paso.
; Datos del .exe del instalador (Propiedades → Detalles). Sin «.0.0» detrás: Inno completa con ceros, y con una
; versión de tres partes —4.20.1— «4.20.1.0.0» no compilaba.
VersionInfoVersion={#AppVer}
VersionInfoProductVersion={#AppVer}
VersionInfoProductName={#AppName}
VersionInfoProductTextVersion={#AppVer}
VersionInfoCompany=Cinema Productions
VersionInfoCopyright=© {#AppYear} Cinema Productions
VersionInfoDescription=Instalador de {#AppName} {#AppVer}
DefaultDirName={localappdata}\Programs\{#AppName}
DisableDirPage=yes
DisableProgramGroupPage=yes
DisableWelcomePage=no
DisableReadyPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
SetupIconFile=..\rawflow\RawFlow.ico
UninstallDisplayIcon={app}\RawFlow.exe
UninstallDisplayName={#AppName}
; Oscuro como RawFlow (siempre, aunque Windows esté en claro), sin rayas entre zonas
WizardStyle=modern dark hidebevels
WizardImageFile=..\build\windows\wizard.bmp
WizardSmallImageFile=..\build\windows\wizard_s.bmp
WizardImageBackColor=#0D0E11
WizardSizePercent=110
ShowLanguageDialog=no
Compression=lzma2/max
SolidCompression=yes
CloseApplications=yes
RestartApplications=no
SetupLogging=yes
OutputDir=..\dist\windows
OutputBaseFilename={#AppName} {#AppVer} para Windows (Instalador)

[Languages]
Name: "es"; MessagesFile: "compiler:Languages\Spanish.isl"

[Messages]
SetupWindowTitle=Instalar %1
WelcomeLabel1=Bienvenido a [name/ver]
WelcomeLabel2=RawFlow lleva tus fotos de la memoria a la entrega: copia, aparta las malas, revela, edita, retoca, da el ajuste final, hace la presentación y aligera las fotos.%n%nSe instala solo para tu usuario, sin permisos de administrador y sin internet.%n%nSi ya tienes RawFlow, se actualiza: tus eventos, tus fotos y tus ajustes se quedan como están.
FinishedHeadingLabel=RawFlow está listo
FinishedLabelNoIcons=[name/ver] quedó instalado.%n%nLos programas que usa (DxO PureRAW, Imagen AI, Adobe Bridge, Retouch4me, Luminar, CineSlide y JPEGmini) se instalan aparte, cada uno con su licencia; RawFlow los encuentra solo.
FinishedLabel=[name/ver] quedó instalado. Lo abres desde el menú Inicio o el Escritorio.%n%nLos programas que usa (DxO PureRAW, Imagen AI, Adobe Bridge, Retouch4me, Luminar, CineSlide y JPEGmini) se instalan aparte, cada uno con su licencia; RawFlow los encuentra solo.
ConfirmUninstall=¿Quitar RawFlow de este equipo?%n%nTus eventos, tus fotos y tus ajustes NO se borran.
ClickNext=Pulsa Siguiente para continuar o Cancelar para salir.
WizardSelectTasks=Accesos directos
SelectTasksDesc=¿Dónde quieres tener RawFlow a mano?
SelectTasksLabel2=RawFlow siempre queda en el menú Inicio. Elige si también lo quieres en el Escritorio y pulsa Siguiente.
WizardInstalling=Instalando
InstallingLabel=Espera un momento mientras se instala [name] en tu equipo.
ClickFinish=Pulsa Finalizar para salir.
ExitSetupTitle=Salir de la instalación
ExitSetupMessage=La instalación no ha terminado. Si sales ahora, RawFlow no quedará instalado.%n%n¿Salir de todas formas?
UninstalledAll=RawFlow se quitó de este equipo. Tus eventos, fotos y ajustes siguen donde estaban.

[Tasks]
Name: "desktopicon"; Description: "Crear un icono de RawFlow en el Escritorio"

[InstallDelete]
; Restos de la instalación antigua (Python + .venv) y de la versión anterior: se instala siempre en limpio.
Type: filesandordirs; Name: "{app}\.venv"
Type: filesandordirs; Name: "{app}\rawflow"
Type: filesandordirs; Name: "{app}\tests"
Type: filesandordirs; Name: "{app}\tools"
Type: filesandordirs; Name: "{app}\_internal"
Type: files; Name: "{app}\RawFlow.py"
Type: files; Name: "{app}\requirements.txt"
Type: files; Name: "{app}\README.md"

[Files]
Source: "..\dist\windows\RawFlow\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\RawFlow.exe"; WorkingDir: "{app}"; Comment: "Del RAW a la entrega"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\RawFlow.exe"; WorkingDir: "{app}"; Comment: "Del RAW a la entrega"; Tasks: desktopicon

[Run]
Filename: "{app}\RawFlow.exe"; Description: "Abrir RawFlow ahora"; Flags: nowait postinstall skipifsilent
; Actualización desde la propia RawFlow (instalador en silencio): al terminar se vuelve a abrir sola.
Filename: "{app}\RawFlow.exe"; Flags: nowait; Check: WizardSilent

[UninstallDelete]
; Solo el programa: las fotos, los eventos y los ajustes (AppData\Roaming\RawFlow) no se tocan.
Type: filesandordirs; Name: "{app}"

[Code]
// Cierra RawFlow si está abierto (el .exe y la versión antigua, que corría con pythonw) antes de copiar o de quitar.
// Solo la RawFlow INSTALADA (o la antigua con .venv): nunca una que se esté probando desde el código en otra carpeta.
procedure CerrarRawFlow();
var
  R: Integer;
  App: String;
begin
  App := ExpandConstant('{localappdata}\Programs\RawFlow');
  Exec(ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe'),
    '-NoProfile -ExecutionPolicy Bypass -Command "$a = ''' + App + '''; Get-CimInstance Win32_Process | Where-Object { ' +
    '($_.Name -eq ''RawFlow.exe'' -and $_.ExecutablePath -like ($a + ''\*'')) -or ' +
    '($_.Name -like ''python*.exe'' -and $_.CommandLine -like (''*'' + $a + ''*RawFlow.py*'')) } | ' +
    'ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"',
    '', SW_HIDE, ewWaitUntilTerminated, R);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  CerrarRawFlow();
  Result := '';
end;

function InitializeUninstall(): Boolean;
begin
  CerrarRawFlow();
  Result := True;
end;
