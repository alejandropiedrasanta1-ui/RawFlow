; Instalador de RawFlow para Windows (Inno Setup 6.7 o más nuevo). Lo compila «windows\build_windows.ps1»:
;   ISCC /DAppVer=4.86 windows\RawFlow.iss  →  dist\windows\RawFlow 4.86 para Windows (Instalador).exe
;   (el script lo deja luego en ..\INSTALADORES\WINDOWS)
; Se instala solo para el usuario (sin permisos de administrador) y no necesita Python ni internet.
; (4-dic-2026) Más profesional: oscuro como la app, con bienvenida, imagen lateral con los 8 pasos, datos de versión
; completos en el .exe, registro de instalación y textos claros de qué se conserva al actualizar o quitar.
; (9-dic-2026) Pulido: todo el asistente con el fondo de RawFlow (también la barra de título y el desinstalador),
; imágenes nítidas en cada escala de Windows, al actualizar dice de qué versión a cuál y no pregunta lo que ya sabe,
; y si RawFlow está abierto (quizá con un evento) pregunta antes de cerrarlo.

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
AppComments=Del RAW a la entrega: DxO, Selección IA, Imagen AI, Retouch4me, Luminar, CineSlide y JPEGmini en un solo paso.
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
; Oscuro como RawFlow (siempre, aunque Windows esté en claro), sin rayas entre zonas. (9-dic-2026) Con el negro de la
; app (theme.BG) en vez del gris de Inno, también en la barra de título y en el desinstalador.
WizardStyle=modern dark hidebevels includetitlebar
WizardBackColor=#0D0E11
WizardBackColorDynamicDark=#0D0E11
; Una imagen por escala de Windows (100 %…250 %): Inno elige la de su tamaño (tools\hacer_icono.py)
WizardImageFile=..\build\windows\lateral_*.png
WizardSmallImageFile=..\build\windows\esquina_*.png
WizardImageBackColor=#0D0E11
WizardSmallImageBackColor=#0D0E11
WizardSizePercent=110
ShowLanguageDialog=no
Compression=lzma2/max
SolidCompression=yes
CloseApplications=yes
; (9-dic-2026) avisa a Windows de que cambió el icono: el Escritorio, Inicio y la barra de tareas dejan el viejo
ChangesAssociations=yes
RestartApplications=no
SetupLogging=yes
; (9-dic-2026) Sin RedirectionGuard: este instalador no pide permisos de administrador, así que esa protección no
; evita nada aquí, y Inno 6.7 se la pasaba a la RawFlow que abre al terminar (la de cada actualización automática) y a
; los programas que ella abre (DxO, Bridge…): no podían seguir los enlaces y uniones de carpetas hechos sin permisos de
; administrador (como los de OneDrive) hasta volver a abrir RawFlow.
RedirectionGuard=no
OutputDir=..\dist\windows
OutputBaseFilename={#AppName} {#AppVer} para Windows (Instalador)

[Languages]
Name: "es"; MessagesFile: "compiler:Languages\Spanish.isl"

[Messages]
SetupWindowTitle=Instalar %1
WelcomeLabel1=Bienvenido a [name/ver]
WelcomeLabel2=RawFlow lleva tus fotos de la memoria a la entrega: copia, revela, aparta las malas, edita, retoca, da el ajuste final, hace la presentación y aligera las fotos.%n%nSe instala solo para tu usuario, sin permisos de administrador y sin internet.%n%nSi ya tienes RawFlow, se actualiza: tus eventos, tus fotos y tus ajustes se quedan como están.
FinishedHeadingLabel=RawFlow está listo
FinishedLabelNoIcons=[name/ver] quedó instalado.%n%nLos programas que usa (DxO PureRAW, Imagen AI, Adobe Bridge, Retouch4me, Luminar, CineSlide y JPEGmini) se instalan aparte, cada uno con su licencia; RawFlow los encuentra solo.
FinishedLabel=[name/ver] quedó instalado. Lo abres desde el menú Inicio o el Escritorio.%n%nLos programas que usa (DxO PureRAW, Imagen AI, Adobe Bridge, Retouch4me, Luminar, CineSlide y JPEGmini) se instalan aparte, cada uno con su licencia; RawFlow los encuentra solo.
ConfirmUninstall=¿Quitar RawFlow de este equipo?%n%nTus eventos, tus fotos y tus ajustes NO se borran.
ClickNext=Pulsa Siguiente para continuar o Cancelar para salir.
WizardSelectTasks=Accesos directos
SelectTasksDesc=¿Dónde quieres tener RawFlow a mano?
SelectTasksLabel2=RawFlow siempre queda en el menú Inicio. Elige si también lo quieres en el Escritorio y pulsa Instalar.
WizardInstalling=Instalando
InstallingLabel=Espera un momento mientras se instala [name] en tu equipo.
ClickFinish=Pulsa Finalizar para salir.
ExitSetupTitle=Salir de la instalación
ExitSetupMessage=La instalación no ha terminado. Si sales ahora, RawFlow no quedará instalado.%n%n¿Salir de todas formas?
UninstalledAll=RawFlow se quitó de este equipo. Tus eventos, fotos y ajustes siguen donde estaban.
; (9-dic-2026) Las que quedaban con el texto de Inno («en su sistema», «Por favor, presione…»)
WizardPreparing=Preparando la instalación
PreparingDesc=Comprobando que RawFlow no esté abierto antes de copiar los archivos.
CannotContinue=Pulsa Cancelar para salir.
StatusExtractFiles=Copiando RawFlow...
StatusCreateIcons=Creando los accesos directos...
StatusRunProgram=Terminando...
UninstallAppTitle=Quitar RawFlow
UninstallAppFullTitle=Quitar %1
WizardUninstalling=Quitando RawFlow
UninstallStatusLabel=Espera un momento mientras se quita %1 de este equipo.
StatusUninstalling=Quitando %1...
UninstalledMost=RawFlow se quitó de este equipo, pero algunos archivos no se pudieron borrar: puedes borrarlos a mano.%n%nTus eventos, fotos y ajustes siguen donde estaban.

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
; (9-dic-2026) la caché de iconos de Windows, renovada: si no, los accesos directos seguían con el icono viejo
Filename: "{sys}\ie4uinit.exe"; Parameters: "-show"; Flags: runhidden waituntilterminated skipifdoesntexist
Filename: "{app}\RawFlow.exe"; Description: "Abrir RawFlow ahora"; Flags: nowait postinstall skipifsilent
; Actualización desde la propia RawFlow (instalador en silencio): al terminar se vuelve a abrir sola. (23-dic-2026) Con /ABRIR=0, no:
; al abrirse cierra Retouch4me, Bridge o Imagen, y podía haber fotos procesándose fuera de ella.
Filename: "{app}\RawFlow.exe"; Flags: nowait; Check: AbrirAlAcabar

[UninstallDelete]
; Solo el programa: las fotos, los eventos y los ajustes (AppData\Roaming\RawFlow) no se tocan.
Type: filesandordirs; Name: "{app}"

[Code]
const
  // Donde Windows guarda la RawFlow instalada (AppId + «_is1»): de ahí sale la versión que ya había
  ClaveDesinstalar = 'Software\Microsoft\Windows\CurrentVersion\Uninstall\{8E0B6D0C-6C1B-4E7B-9B55-5A1F0C7A4D18}_is1';
  NL2 = #13#10#13#10;

var
  VersionPrevia: String;   // la RawFlow que ya estaba instalada ('' = instalación nueva)

// Mira o cierra la RawFlow INSTALADA (el .exe y la versión antigua, que corría con pythonw): nunca una que se esté
// probando desde el código en otra carpeta. 'contar' devuelve cuántos procesos hay; 'cerrar' los cierra.
function RawFlowAbierta(const Accion: String): Integer;
var
  R: Integer;
  Cmd: String;
begin
  // (el filtro de nombres va dentro de la consulta: 0,9 s en vez de 1,3 s, medido el 9-dic-2026)
  Cmd := '$a = ''' + ExpandConstant('{app}') + '''; $p = @(Get-CimInstance Win32_Process ' +
    '-Filter \"Name=''RawFlow.exe'' OR Name LIKE ''python%''\" | Where-Object { ' +
    '($_.Name -eq ''RawFlow.exe'' -and $_.ExecutablePath -like ($a + ''\*'')) -or ' +
    '($_.CommandLine -like (''*'' + $a + ''*RawFlow.py*'')) }); ';
  if Accion = 'cerrar' then
    Cmd := Cmd + '$p | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }; exit 0'
  else
    Cmd := Cmd + 'exit $p.Count';
  if not Exec(ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe'),
      '-NoProfile -NonInteractive -ExecutionPolicy Bypass -Command "' + Cmd + '"', '', SW_HIDE, ewWaitUntilTerminated, R) then
    R := 0;
  Result := R;
end;

function AbrirAlAcabar(): Boolean;
begin
  Result := WizardSilent and (ExpandConstant('{param:ABRIR|1}') <> '0');
end;

function SiCerrar(const Para: String): Boolean;
begin
  Result := SuppressibleMsgBox('RawFlow está abierto.' + NL2 +
    'Si está trabajando en un evento, espera a que termine: cerrarlo ahora lo detiene.' + NL2 +
    '¿Cerrar RawFlow y ' + Para + '?', mbConfirmation, MB_YESNO or MB_DEFBUTTON2, IDYES) = IDYES;
end;

procedure InitializeWizard();
var
  Previa, Esta: Int64;
  Titulo, Texto: String;
begin
  if not RegQueryStringValue(HKCU, ClaveDesinstalar, 'DisplayVersion', VersionPrevia) then
    VersionPrevia := '';
  if VersionPrevia = '' then
    Exit;
  if VersionPrevia = '{#AppVer}' then begin
    Titulo := 'Reinstalar RawFlow {#AppVer}';
    Texto := 'Ya tienes RawFlow {#AppVer}. Se vuelve a instalar igual: sirve si algo no va bien.';
  end else if StrToVersion(VersionPrevia, Previa) and StrToVersion('{#AppVer}', Esta) and
              (ComparePackedVersion(Previa, Esta) > 0) then begin
    Titulo := 'Volver a RawFlow {#AppVer}';
    Texto := 'Tienes RawFlow ' + VersionPrevia + ', que es más nueva que esta. Si sigues, vuelves a la {#AppVer}.';
  end else begin
    Titulo := 'Actualizar RawFlow';
    Texto := 'Tienes RawFlow ' + VersionPrevia + '. Se actualiza a la {#AppVer}.';
  end;
  WizardForm.WelcomeLabel1.Caption := Titulo;
  WizardForm.WelcomeLabel2.Caption := Texto + NL2 +
    'Tus eventos, tus fotos y tus ajustes se quedan como están, y los accesos directos también.';
end;

// Al actualizar no se pregunta otra vez por los accesos directos: se quedan como el usuario los eligió.
function ShouldSkipPage(PageID: Integer): Boolean;
begin
  Result := (PageID = wpSelectTasks) and (VersionPrevia <> '');
end;

// Sin página «Listo para instalar», el botón de la última página ya instala: que lo diga (antes decía «Siguiente»).
procedure CurPageChanged(CurPageID: Integer);
begin
  if CurPageID = wpSelectTasks then
    WizardForm.NextButton.Caption := '&Instalar'
  else if (CurPageID = wpWelcome) and (VersionPrevia <> '') then
    if VersionPrevia = '{#AppVer}' then
      WizardForm.NextButton.Caption := '&Reinstalar'
    else
      WizardForm.NextButton.Caption := '&Actualizar';
end;

// Antes de copiar: en silencio (la actualización que lanza la propia RawFlow, que ya esperó a estar libre) la cierra;
// si alguien abre el instalador a mano con RawFlow abierto, pregunta primero.
function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Result := '';
  if WizardSilent then begin
    RawFlowAbierta('cerrar');
    Exit;
  end;
  if RawFlowAbierta('contar') > 0 then begin
    if not SiCerrar('seguir con la instalación') then begin
      Result := 'RawFlow sigue abierto, así que no se cambió nada. Cuando termine lo que está haciendo, ciérralo y ' +
        'vuelve a abrir este instalador.';
      Exit;
    end;
    RawFlowAbierta('cerrar');
  end;
end;

function InitializeUninstall(): Boolean;
begin
  Result := UninstallSilent or (RawFlowAbierta('contar') = 0) or SiCerrar('quitarlo');
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usUninstall then
    RawFlowAbierta('cerrar');
end;
