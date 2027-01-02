; Instalador de RawFlow para Windows (Inno Setup 6.7 o más nuevo). Lo compila «windows\build_windows.ps1»:
;   ISCC /DAppVer=4.86 windows\RawFlow.iss  →  dist\windows\RawFlow 4.86 para Windows (Instalador).exe
;   (el script lo deja luego en ..\INSTALADORES\WINDOWS)
; Se instala solo para el usuario (sin permisos de administrador) y no necesita Python ni internet.
; (4-dic-2026) Más profesional: oscuro como la app, con bienvenida, imagen lateral con los 8 pasos, datos de versión
; completos en el .exe, registro de instalación y textos claros de qué se conserva al actualizar o quitar.
; (9-dic-2026) Pulido: todo el asistente con el fondo de RawFlow (también la barra de título y el desinstalador),
; imágenes nítidas en cada escala de Windows, al actualizar dice de qué versión a cuál y no pregunta lo que ya sabe,
; y si RawFlow está abierto (quizá con un evento) pregunta antes de cerrarlo.
; (24-dic-2026, el usuario: «necesito que el instalador seleccione dónde se va a instalar todo, sin excepción, que no salga
; nada de esa carpeta que escoja, o disco diferente») Pregunta la carpeta (o el disco) y ahí va TODO: el programa y, en
; «Datos», los ajustes, los registros, las cuentas y la IA local con sus modelos. Lo que una RawFlow de antes tenía repartido
; lo trae al acabar «RawFlow.exe --mudar» (rawflow/carpeta.py). Se puede volver a pasar para cambiar de disco.
; (28-dic-2026, «pule el instalador para que lo descargue») Con el programa puesto, la ventana baja la IA local (RawFlow.exe --poner-ia). En
; silencio y con el asistente de Inno, no.
; Al desinstalar SOLO se borra lo de RawFlow, por su nombre: nunca la carpeta entera (podría haber algo tuyo dentro).
; (28-dic-2026, el usuario: «que se instale en una carpeta con todo adentro sin excepciones y donde escoja; hazlo como Tráiler XV
; automático») El mismo reparto: <carpeta>\Programa, \Datos, \EVENTOS y la marca RawFlow.casa. Se propone «C:\RawFlow» (antes, una carpeta
; escondida en AppData, donde JPEGmini rechaza las fotos). Una instalada antes se actualiza donde está y con el .exe donde estaba.
; (24-dic-2026, el usuario: «hazlo así el instalador», con la captura del de Comprobantes) Abierto a mano, sale la ventana de
; windows\ventana: ella pregunta, vuelve a lanzar este mismo instalador en silencio con lo elegido y enseña por dónde va (InitializeSetup).
; En silencio (las actualizaciones de la propia RawFlow) todo sigue como siempre. Si esa ventana no se puede enseñar, o con /CLASICO=1,
; sale el asistente de Inno.
;
; /DPRUEBA: para probarlo sin tocar la RawFlow de verdad (otra ficha, otro nombre, sin accesos directos y sin abrirse).

#ifndef AppVer
  #define AppVer "0.0"
#endif
#ifdef PRUEBA
  #define AppName "RawFlow PRUEBA"
  #define AppGuid "8E0B6D0C-6C1B-4E7B-9B55-5A1F0C7APRUEBA"
#else
  #define AppName "RawFlow"
  #define AppGuid "8E0B6D0C-6C1B-4E7B-9B55-5A1F0C7A4D18"
#endif
#ifndef Origen
  #define Origen "..\dist\windows\RawFlow"
#endif
#ifndef Ventana
  #define Ventana "..\build\windows\Instalar RawFlow.exe"
#endif
#define AppYear GetDateTimeString('yyyy', '', '')

[Setup]
AppId={{{#AppGuid}}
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
DefaultDirName={code:CarpetaInicial}
; La carpeta se pregunta SIEMPRE, también al actualizar (sale la que ya tienes): así se cambia de disco. Las comprobaciones
; (USB, disco lleno, carpeta con otras cosas…) están en NextButtonClick; en silencio también se hacen.
DisableDirPage=no
AppendDefaultDirName=yes
DirExistsWarning=no
AllowRootDirectory=no
AllowNetworkDrive=no
AllowUNCPath=no
; «overwrite»: la ficha de desinstalar de la 5.44 y anteriores mandaba borrar la carpeta entera; se queda solo la de ahora
UninstallLogMode=overwrite
DisableProgramGroupPage=yes
DisableWelcomePage=no
DisableReadyPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
SetupIconFile=..\rawflow\RawFlow.ico
UninstallDisplayIcon={code:Programa}\RawFlow.exe
UninstallFilesDir={code:Programa}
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
; Sin SetupLogging (31-dic-2026): dejaba «Setup Log….txt» en la temporal de Windows, fuera de la carpeta. La ventana pide el suyo con /LOG y lo guarda en «Datos».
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
WelcomeLabel2=RawFlow lleva tus fotos de la memoria a la entrega: copia, revela, aparta las malas, edita, retoca, da el ajuste final, hace la presentación y aligera las fotos.%n%nTú eliges la carpeta o el disco, y ahí va todo: el programa, la IA, los ajustes, los registros y tus eventos. Nada queda fuera.%n%nSe instala solo para tu usuario, sin permisos de administrador y sin internet. Tus eventos y tus fotos no se tocan.
FinishedHeadingLabel=RawFlow está listo
FinishedLabelNoIcons=[name/ver] quedó instalado.%n%nLos programas que usa (DxO PureRAW, Imagen AI, Adobe Bridge, Retouch4me, Luminar, CineSlide y JPEGmini) se instalan aparte, cada uno con su licencia; RawFlow los encuentra solo.
FinishedLabel=[name/ver] quedó instalado. Lo abres desde el menú Inicio o el Escritorio.%n%nLos programas que usa (DxO PureRAW, Imagen AI, Adobe Bridge, Retouch4me, Luminar, CineSlide y JPEGmini) se instalan aparte, cada uno con su licencia; RawFlow los encuentra solo.
ConfirmUninstall=¿Quitar RawFlow de este equipo?%n%nTus eventos y tus fotos NO se borran.
WizardSelectDir=¿Dónde quieres RawFlow?
SelectDirDesc=Todo va en esta carpeta. Nada queda fuera.
SelectDirLabel3=Aquí van el programa, la IA con sus modelos, los ajustes, los registros y las fotos de cada evento (en «EVENTOS»).
SelectDirBrowseLabel=Elige un disco de la lista, o pulsa Examinar para otra carpeta.
DiskSpaceGBLabel=El programa ocupa [gb] GB; la IA local, si la tienes, 25 GB más.
DiskSpaceMBLabel=El programa ocupa [mb] MB; la IA local, si la tienes, 25 GB más.
ClickNext=Pulsa Siguiente para continuar o Cancelar para salir.
WizardSelectTasks=Accesos directos
SelectTasksDesc=¿Dónde quieres tener RawFlow a mano?
SelectTasksLabel2=RawFlow siempre queda en el menú Inicio. Elige si también lo quieres en el Escritorio y pulsa Instalar.
WizardInstalling=Instalando
InstallingLabel=Espera un momento mientras se instala [name] en tu equipo.
ClickFinish=Pulsa Finalizar para salir.
ExitSetupTitle=Salir de la instalación
ExitSetupMessage=La instalación no ha terminado. Si sales ahora, RawFlow no quedará instalado.%n%n¿Salir de todas formas?
UninstalledAll=RawFlow se quitó de este equipo. Tus eventos y tus fotos siguen donde estaban.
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
UninstalledMost=RawFlow se quitó de este equipo, pero algunos archivos no se pudieron borrar: puedes borrarlos a mano.%n%nTus eventos y tus fotos siguen donde estaban.

[Tasks]
#ifndef PRUEBA
Name: "desktopicon"; Description: "Crear un icono de RawFlow en el Escritorio"
#endif

[Dirs]
; Con esta carpeta RawFlow sabe que todo lo suyo va aquí (carpeta.raiz). Al desinstalar se pregunta si borrarla.
Name: "{app}\Datos"; Flags: uninsneveruninstall
; Las fotos de cada evento. Al desinstalar se quita solo si está vacía.
Name: "{app}\EVENTOS"; Flags: uninsneveruninstall; Check: ALaVista

[InstallDelete]
; La versión anterior: se instala siempre en limpio.
Type: filesandordirs; Name: "{code:Programa}\_internal"; Check: EsDeRawFlow
; Restos de la instalación antigua (Python + .venv), solo en su carpeta de siempre: en otra, «tools» o «README.md» serían tuyos.
Type: filesandordirs; Name: "{app}\.venv"; Check: EsLaDeSiempre
Type: filesandordirs; Name: "{app}\rawflow"; Check: EsLaDeSiempre
Type: filesandordirs; Name: "{app}\tests"; Check: EsLaDeSiempre
Type: filesandordirs; Name: "{app}\tools"; Check: EsLaDeSiempre
Type: files; Name: "{app}\RawFlow.py"; Check: EsLaDeSiempre
Type: files; Name: "{app}\requirements.txt"; Check: EsLaDeSiempre
Type: files; Name: "{app}\README.md"; Check: EsLaDeSiempre

[Files]
; La ventana, la primera: sale sola antes de instalar nada, y en un paquete comprimido de una pieza lo de delante es lo que sale deprisa
Source: "{#Ventana}"; Flags: dontcopy noencryption
; (sin «Datos»: si alguien abre el RawFlow.exe recién compilado, lo que deje ahí no es para nadie)
Source: "{#Origen}\*"; DestDir: "{code:Programa}"; Excludes: "\Datos"; Flags: ignoreversion recursesubdirs createallsubdirs

#ifndef PRUEBA
[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{code:Programa}\RawFlow.exe"; WorkingDir: "{code:Programa}"; Comment: "Del RAW a la entrega"
Name: "{autodesktop}\{#AppName}"; Filename: "{code:Programa}\RawFlow.exe"; WorkingDir: "{code:Programa}"; Comment: "Del RAW a la entrega"; Tasks: desktopicon

[Run]
; (9-dic-2026) la caché de iconos de Windows, renovada: si no, los accesos directos seguían con el icono viejo
Filename: "{sys}\ie4uinit.exe"; Parameters: "-show"; Flags: runhidden waituntilterminated skipifdoesntexist
Filename: "{code:Programa}\RawFlow.exe"; Description: "Abrir RawFlow ahora"; Flags: nowait postinstall skipifsilent
; Actualización desde la propia RawFlow (instalador en silencio): al terminar se vuelve a abrir sola. (23-dic-2026) Con /ABRIR=0, no:
; al abrirse cierra Retouch4me, Bridge o Imagen, y podía haber fotos procesándose fuera de ella.
Filename: "{code:Programa}\RawFlow.exe"; Flags: nowait; Check: AbrirAlAcabar
#endif

[UninstallDelete]
; SOLO lo de RawFlow, por su nombre. Nunca «{app}» entera: la carpeta la elige la persona y puede tener dentro cosas suyas.
; «Datos» (ajustes, IA…) solo si dice que sí: CurUninstallStepChanged. «EVENTOS» (sus fotos), jamás.
Type: filesandordirs; Name: "{code:Programa}\_internal"
Type: filesandordirs; Name: "{app}\Datos\temporal"

[Code]
const
  // Donde Windows guarda la RawFlow instalada (AppId + «_is1»): de ahí salen la versión y la carpeta que ya había
  ClaveDesinstalar = 'Software\Microsoft\Windows\CurrentVersion\Uninstall\{{#AppGuid}}_is1';
  NL2 = #13#10#13#10;
  // Dentro de la IA local hay rutas de hasta 157 letras y Windows admite 260: más larga, PyTorch no arrancaría
  MaxRuta = 80;
  GB = 1000000000;

var
  VersionPrevia: String;   // la RawFlow que ya estaba instalada ('' = instalación nueva)
  CarpetaPrevia: String;   // y su carpeta
  Discos: TNewComboBox;
  Raices: TStringList;     // la carpeta que propone cada disco de la lista
  Nota: TNewStaticText;
  Barra: TOutputProgressWizardPage;
  Fuera: Int64;            // lo que RawFlow tiene hoy fuera de su carpeta (-1 = aún sin medir: son miles de archivos, se mide una vez)
  EnPrevia: Int64;         // y lo que hay en la carpeta que ya tiene: «Datos», los eventos y los informes
  QuitarDatos: Boolean;
  Dicho: Integer;          // por dónde va la copia (0 a 1000), lo último que se le contó a la ventana

function TipoDeDisco(Raiz: String): Cardinal;
external 'GetDriveTypeW@kernel32.dll stdcall';
function LetrasDeDisco(): Cardinal;
external 'GetLogicalDrives@kernel32.dll stdcall setuponly';
function DatosDelDisco(Raiz, Nombre: String; NNombre: Cardinal; var Serie, Largo, Marcas: Cardinal; Sistema: String; NSistema: Cardinal): Boolean;
external 'GetVolumeInformationW@kernel32.dll stdcall setuponly';

// Dónde le deja notas a la ventana que lo lanzó: copia.txt, mudanza.txt y motivo.txt ('' = nadie las espera).
function Notas(): String;
begin
  Result := ExpandConstant('{param:AVANCE|}');
end;

// Por qué no se puede seguir. Se insiste: la ventana lee estos archivos a cada momento.
procedure Motivo(const S: String);
var
  I: Integer;
  L: TArrayOfString;
begin
  Log('No se puede seguir: ' + S);
  if Notas = '' then
    Exit;
  SetArrayLength(L, 1);
  L[0] := S;
  for I := 1 to 20 do
    if SaveStringsToUTF8File(Notas + '\motivo.txt', L, False) then
      Break
    else
      Sleep(50);
end;

procedure CurInstallProgressChanged(CurProgress, MaxProgress: Integer);
var
  N: Integer;
begin
  if (Notas = '') or (MaxProgress <= 0) then
    Exit;
  N := (Int64(CurProgress) * 1000) div MaxProgress;
  if (N >= Dicho + 5) or (N < Dicho) then
    if SaveStringToFile(Notas + '\copia.txt', IntToStr(N), False) then
      Dicho := N;
end;

// Abierto a mano: la ventana nueva (windows\ventana) lo hace todo, lanzando otra vez este instalador en silencio, y este solo espera.
// Termina con 0 si se enseñó: ya no hay nada más que hacer aquí. Con cualquier otra cosa sale el asistente de siempre.
function InitializeSetup(): Boolean;
var
  R: Integer;
begin
  Result := True;
  if WizardSilent or (ExpandConstant('{param:CLASICO|0}') <> '0') then
    Exit;
  try
    ExtractTemporaryFile(ExtractFileName('{#Ventana}'));
    if Exec(ExpandConstant('{tmp}\') + ExtractFileName('{#Ventana}'), '--instalador "' + ExpandConstant('{srcexe}') + '" --version {#AppVer} --nombre "{#AppName}" --ficha "' + ClaveDesinstalar + '"',
        ExpandConstant('{tmp}'), SW_SHOWNORMAL, ewWaitUntilTerminated, R) then
      Result := R <> 0;
    Log('La ventana terminó con ' + IntToStr(R));
  except
    Log('La ventana no se pudo enseñar: ' + GetExceptionMessage);
  end;
end;

function HastaCero(const S: String): String;
var
  I: Integer;
begin
  I := Pos(#0, S);
  if I > 0 then
    Result := Copy(S, 1, I - 1)
  else
    Result := S;
end;

// Nombre («CLIENTES») y sistema de archivos («NTFS») de un disco; False si no se puede leer.
function LeeDisco(const Raiz: String; var Nombre, Sistema: String): Boolean;
var
  Serie, Largo, Marcas: Cardinal;
begin
  SetLength(Nombre, 261);
  SetLength(Sistema, 261);
  Result := DatosDelDisco(Raiz, Nombre, 261, Serie, Largo, Marcas, Sistema, 261);
  Nombre := HastaCero(Nombre);
  Sistema := HastaCero(Sistema);
end;

function EnGB(const N: Int64): String;
begin
  Result := IntToStr((N + GB div 2) div GB) + ' GB';
end;

function LaDeSiempre(): String;
begin
  Result := ExpandConstant('{localappdata}\Programs\{#AppName}');
end;

// ¿Está dentro de una carpeta escondida o de sistema? Ahí JPEGmini rechaza las fotos (leído en su programa: AppData, ProgramData, Archivos
// de programa y Windows), y los eventos no se encontrarían. Lo mismo en carpeta.py (_de_windows) y en Equipo.cs (DeWindows).
function DeWindows(const Dir: String): Boolean;
var
  D: String;
begin
  D := Lowercase(AddBackslash(Dir));
  Result := (Pos(Lowercase(AddBackslash(GetEnv('LOCALAPPDATA'))), D) = 1) or (Pos(Lowercase(AddBackslash(GetEnv('APPDATA'))), D) = 1) or
    (Pos(Lowercase(AddBackslash(GetEnv('USERPROFILE'))) + 'appdata\', D) = 1) or (Pos(Lowercase(AddBackslash(GetEnv('ProgramData'))), D) = 1) or
    (Pos(Lowercase(AddBackslash(ExpandConstant('{commonpf32}'))), D) = 1) or (Pos(Lowercase(AddBackslash(ExpandConstant('{commonpf64}'))), D) = 1) or
    (Pos(Lowercase(AddBackslash(ExpandConstant('{win}'))), D) = 1);
end;

function ALaVista(): Boolean;
begin
  Result := not DeWindows(ExpandConstant('{app}'));
end;

// Lo que se propone la primera vez: «C:\RawFlow», a la vista. Si Windows no deja escribir en C:\ (equipos de empresa), la de antes.
function CarpetaInicial(Param: String): String;
begin
  Result := ExpandConstant('{sd}\{#AppName}');
  if not DirExists(Result) then
    if CreateDir(Result) then
      RemoveDir(Result)
    else
      Result := LaDeSiempre;
end;

// Dónde va el programa: en «Programa», dentro de la carpeta elegida. Si ahí ya hay una RawFlow de las de antes (hasta la 5.46), suelto, como
// estaba: cambiar el .exe de sitio rompería lo que la persona tenga anclado a la barra de tareas.
function Programa(Param: String): String;
begin
  Result := ExpandConstant('{app}');
  if not FileExists(Result + '\RawFlow.exe') and not FileExists(Result + '\unins000.exe') then
    Result := Result + '\Programa';
end;

function EsLaDeSiempre(): Boolean;
begin
  Result := CompareText(ExpandConstant('{app}'), LaDeSiempre) = 0;
end;

// ¿Esa carpeta ya es de RawFlow? (su programa, su marca, o sus datos si se desinstaló sin borrarlos)
function TieneRawFlow(const Dir: String): Boolean;
begin
  Result := (FileExists(Dir + '\RawFlow.exe') and DirExists(Dir + '\_internal')) or
    FileExists(Dir + '\Programa\RawFlow.exe') or FileExists(Dir + '\RawFlow.casa') or
    FileExists(Dir + '\Datos\ajustes.ini') or
    ((CarpetaPrevia <> '') and (CompareText(Dir, CarpetaPrevia) = 0));
end;

function EsDeRawFlow(): Boolean;
begin
  Result := TieneRawFlow(ExpandConstant('{app}')) or EsLaDeSiempre;
end;

function Vacia(const Dir: String): Boolean;
var
  F: TFindRec;
begin
  Result := True;
  if FindFirst(Dir + '\*', F) then
  try
    repeat
      if (F.Name <> '.') and (F.Name <> '..') then
        Result := False;
    until not Result or not FindNext(F);
  finally
    FindClose(F);
  end;
end;

function Pesa(const Dir: String): Int64;
var
  F: TFindRec;
begin
  Result := 0;
  if FindFirst(Dir + '\*', F) then
  try
    repeat
      if (F.Name <> '.') and (F.Name <> '..') and (F.Attributes and $400 = 0) then   // ($400: un enlace a otra carpeta)
        if F.Attributes and FILE_ATTRIBUTE_DIRECTORY <> 0 then
          Result := Result + Pesa(Dir + '\' + F.Name)
        else
          Result := Result + (Int64(F.SizeHigh) shl 32) + F.SizeLow;
    until not FindNext(F);
  finally
    FindClose(F);
  end;
end;

// Lo que habría que copiar si se elige el disco de Dir: lo de RawFlow que ahora está en OTRO disco (en el mismo, se mueve de golpe).
function PorTraer(const Dir: String): Int64;
var
  Aqui: String;
begin
  Aqui := ExtractFileDrive(Dir);
  if Fuera < 0 then
#ifdef PRUEBA
    Fuera := Pesa(GetEnv('LOCALAPPDATA') + '\RawFlow') + Pesa(GetEnv('APPDATA') + '\RawFlow') + Pesa(GetEnv('USERPROFILE') + '\Pictures\Catálogos Luminar RawFlow');
#else
    Fuera := Pesa(ExpandConstant('{localappdata}\RawFlow')) + Pesa(ExpandConstant('{userappdata}\RawFlow')) + Pesa(GetEnv('USERPROFILE') + '\Pictures\Catálogos Luminar RawFlow');
#endif
  Result := 0;
  if CompareText(ExtractFileDrive(ExpandConstant('{localappdata}')), Aqui) <> 0 then
    Result := Fuera;
  if (CarpetaPrevia <> '') and (CompareText(ExtractFileDrive(CarpetaPrevia), Aqui) <> 0) then begin
    if EnPrevia < 0 then
      EnPrevia := Pesa(CarpetaPrevia + '\Datos') + Pesa(CarpetaPrevia + '\EVENTOS') + Pesa(CarpetaPrevia + '\Informes');
    Result := Result + EnPrevia;
  end;
end;

// ¿Dir está dentro de Base?
function Dentro(const Dir, Base: String): Boolean;
begin
  Result := (Base <> '') and (CompareText(Copy(Dir, 1, Length(RemoveBackslash(Base)) + 1), RemoveBackslash(Base) + '\') = 0);
end;

// Por qué no vale una carpeta ('' = vale). La ventana mira lo mismo antes (PorQueNo, en windows\ventana\Equipo.cs): un cambio aquí, también allí.
// Carpetas que Dropbox, iCloud o Google Drive suben a internet (lo mismo en windows\ventana\Equipo.cs, NUBE)
function EnLaNube(const Dir: String): Boolean;
var
  D: String;
begin
  D := Lowercase(AddBackslash(Dir));
  Result := (Pos('\dropbox\', D) > 0) or (Pos('\dropbox (', D) > 0) or (Pos('\iclouddrive\', D) > 0) or (Pos('\icloud drive\', D) > 0) or
    (Pos('\google drive\', D) > 0) or (Pos('\mi unidad\', D) > 0) or (Pos('\my drive\', D) > 0);
end;

function PorQueNo(const Dir: String): String;
var
  Raiz, Nombre, Sistema, F: String;
  Tipo: Cardinal;
  Libre, Total, Falta: Int64;
  Habia: Boolean;
begin
  Result := '';
  Raiz := AddBackslash(ExtractFileDrive(Dir));
  if Dentro(Dir, CarpetaPrevia) then
    Result := 'Esa carpeta está dentro de la que ya tiene RawFlow. Elige otra.'
  else if (CompareText(Dir, CarpetaPrevia) <> 0) and (Dentro(Dir, GetEnv('OneDrive')) or Dentro(Dir, GetEnv('OneDriveConsumer')) or Dentro(Dir, GetEnv('OneDriveCommercial'))) then
    Result := 'Ahí OneDrive lo subiría todo a internet. Elige otra carpeta.'
  else if (CompareText(Dir, CarpetaPrevia) <> 0) and EnLaNube(Dir) then
    Result := 'Esa carpeta se sube sola a internet. Elige otra.'
  else if DeWindows(Dir) and not TieneRawFlow(Dir) and (CompareText(Dir, LaDeSiempre) <> 0) then
    Result := 'Esa carpeta es de Windows y está escondida: JPEGmini no acepta fotos de ahí. Elige otra, como «' + Raiz + '{#AppName}».';
  if Result <> '' then
    Exit;
  if Length(Dir) > MaxRuta then begin
    Result := 'Esa ruta es demasiado larga (' + IntToStr(Length(Dir)) + ' letras; el máximo son ' + IntToStr(MaxRuta) + '). Elige una más corta, como «' +
      Raiz + '{#AppName}».';
    Exit;
  end;
  Tipo := TipoDeDisco(Raiz);
  if Tipo = 2 then
    Result := 'El disco ' + Raiz + ' es un USB o una tarjeta. RawFlow los trata como memorias de la cámara y los expulsa: elige un disco del equipo.'
  else if Tipo <> 3 then
    Result := 'El disco ' + Raiz + ' no es un disco del equipo. Elige otro.'
  else if not LeeDisco(Raiz, Nombre, Sistema) then
    Result := 'El disco ' + Raiz + ' no se deja leer. Elige otro.'
  else if (CompareText(Sistema, 'NTFS') <> 0) and (CompareText(Sistema, 'ReFS') <> 0) then
    Result := 'El disco ' + Raiz + ' está en formato ' + Sistema + ' y la IA de RawFlow necesita NTFS. Elige otro disco.';
  if Result <> '' then
    Exit;
  if GetSpaceOnDisk64(Raiz, Libre, Total) then begin
    Falta := PorTraer(Dir) + GB;
    if Libre < Falta then begin
      Result := 'En ' + Raiz + ' hay ' + EnGB(Libre) + ' libres y hacen falta ' + EnGB(Falta) + ' (lo que RawFlow ya tiene en este equipo se trae a esa carpeta).';
      Exit;
    end;
  end;
  // ¿se puede escribir? (Archivos de programa pide administrador)
  Habia := DirExists(Dir);
  F := Dir + '\prueba de RawFlow.tmp';
  if not ForceDirectories(Dir) or not SaveStringToFile(F, 'x', False) then
    Result := 'Windows no deja escribir en «' + Dir + '». Elige otra carpeta, como «' + Raiz + '{#AppName}».';
  DeleteFile(F);
  if not Habia then
    RemoveDir(Dir);
end;

procedure DiceNota();
var
  Dir: String;
  N: Int64;
begin
  Dir := WizardForm.DirEdit.Text;
  Nota.Caption := '';
  if (VersionPrevia = '') and (Fuera = 0) then
    Exit;
  if (CarpetaPrevia <> '') and (CompareText(RemoveBackslashUnlessRoot(Dir), CarpetaPrevia) <> 0) then
    Nota.Caption := 'RawFlow se muda a esta carpeta, con todo lo suyo, y se quita de «' + CarpetaPrevia + '».'
  else if VersionPrevia <> '' then
    Nota.Caption := 'Es donde ya lo tienes. Si eliges otra, RawFlow se muda entero.';
  N := PorTraer(Dir);
  if N > GB then
    Nota.Caption := Nota.Caption + ' Hay que traer ' + EnGB(N) + ' (la IA, sus modelos y los eventos): tarda unos minutos.';
end;

procedure EligeDisco(Sender: TObject);
begin
  if Discos.ItemIndex >= 0 then
    WizardForm.DirEdit.Text := Raices[Discos.ItemIndex];
  DiceNota;
end;

procedure CambiaCarpeta(Sender: TObject);
var
  I, Va: Integer;
begin
  Va := -1;
  for I := 0 to Raices.Count - 1 do
    if CompareText(ExtractFileDrive(Raices[I]), ExtractFileDrive(WizardForm.DirEdit.Text)) = 0 then
      Va := I;
  Discos.ItemIndex := Va;
  DiceNota;
end;

// La lista de discos del equipo, encima de la carpeta: «D:  CLIENTES · 549 GB libres de 931 GB».
procedure PonDiscos();
var
  I: Integer;
  Letras, Bit: Cardinal;
  Raiz, Nombre, Sistema, Propone: String;
  Libre, Total: Int64;
begin
  Raices := TStringList.Create;
  Discos := TNewComboBox.Create(WizardForm);
  Discos.Parent := WizardForm.SelectDirPage;
  Discos.Style := csDropDownList;
  Discos.Left := WizardForm.DirEdit.Left;
  Discos.Top := WizardForm.DirEdit.Top;
  Discos.Width := WizardForm.DirEdit.Width;
  Letras := LetrasDeDisco;
  Bit := 1;
  for I := 0 to 25 do begin
    Raiz := Chr(65 + I) + ':\';
    if (Letras and Bit <> 0) and (TipoDeDisco(Raiz) = 3) and LeeDisco(Raiz, Nombre, Sistema) and
       ((CompareText(Sistema, 'NTFS') = 0) or (CompareText(Sistema, 'ReFS') = 0)) and GetSpaceOnDisk64(Raiz, Libre, Total) then begin
      if Nombre = '' then
        Nombre := 'Disco local';
      Propone := Raiz + '{#AppName}';                                    // (si está en la escondida de antes, se propone sacarla de ahí)
      if (CarpetaPrevia <> '') and not DeWindows(CarpetaPrevia) and (CompareText(ExtractFileDrive(CarpetaPrevia), Chr(65 + I) + ':') = 0) then
        Propone := CarpetaPrevia;
      Raices.Add(Propone);
      Discos.Items.Add(Chr(65 + I) + ':   ' + Nombre + '  ·  ' + EnGB(Libre) + ' libres de ' + EnGB(Total));
    end;
    Bit := Bit * 2;
  end;
  Discos.OnChange := @EligeDisco;
  // la carpeta y «Examinar», debajo de la lista
  WizardForm.DirEdit.Top := Discos.Top + Discos.Height + ScaleY(12);
  WizardForm.DirBrowseButton.Top := WizardForm.DirEdit.Top - ScaleY(1);
  Nota := TNewStaticText.Create(WizardForm);
  Nota.Parent := WizardForm.SelectDirPage;
  Nota.AutoSize := False;
  Nota.WordWrap := True;
  Nota.Left := WizardForm.DirEdit.Left;
  Nota.Top := WizardForm.DirEdit.Top + WizardForm.DirEdit.Height + ScaleY(12);
  Nota.Width := WizardForm.SelectDirPage.Width - Nota.Left;
  Nota.Height := ScaleY(52);
  WizardForm.DirEdit.OnChange := @CambiaCarpeta;
end;

// Un texto entre comillas simples para PowerShell (en una carpeta que elige la persona puede haber un apóstrofo).
function Entre(const S: String): String;
begin
  Result := S;
  StringChangeEx(Result, '''', '''''', True);
  Result := '''' + Result + '''';
end;

// Mira o cierra la RawFlow INSTALADA (el .exe, la versión antigua, que corría con pythonw, y el Python de su IA): nunca una que se
// esté probando desde el código en otra carpeta. 'contar' devuelve cuántos procesos hay; 'cerrar' los cierra.
function RawFlowAbierta(const Accion: String): Integer;
var
  R: Integer;
  Cmd, Ia: String;
begin
  // (el filtro de nombres va dentro de la consulta: 0,9 s en vez de 1,3 s, medido el 9-dic-2026)
  Cmd := '$as = @(' + Entre(ExpandConstant('{app}'));
  Ia := '$ia = @(' + Entre(ExpandConstant('{app}\Datos\IA local'));
  if CarpetaPrevia <> '' then begin                                  // (24-dic-2026) si se muda, también la de la carpeta anterior
    Cmd := Cmd + ', ' + Entre(CarpetaPrevia);
    Ia := Ia + ', ' + Entre(CarpetaPrevia + '\Datos\IA local');
  end;
#ifndef PRUEBA
  Ia := Ia + ', ' + Entre(ExpandConstant('{localappdata}\RawFlow\IA local'));
#endif
  Cmd := Cmd + '); ' + Ia + '); $o = [StringComparison]::OrdinalIgnoreCase; $p = @(Get-CimInstance Win32_Process ' +
    '-Filter \"Name=''RawFlow.exe'' OR Name LIKE ''python%''\" | Where-Object { $e = [string]$_.ExecutablePath; $c = [string]$_.CommandLine; ' +
    '$n = $_.Name; @($as | Where-Object { ($n -eq ''RawFlow.exe'' -and $e.StartsWith($_ + ''\'', $o)) -or ' +
    '($c.IndexOf($_ + ''\'', $o) -ge 0 -and $c.IndexOf(''RawFlow.py'', $o) -ge 0) }).Count -or ' +
    '(' + Entre(Accion) + ' -eq ''cerrar'' -and @($ia | Where-Object { $e.StartsWith($_ + ''\'', $o) }).Count) }); ';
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
  Fuera := -1;
  EnPrevia := -1;
  if not RegQueryStringValue(HKCU, ClaveDesinstalar, 'DisplayVersion', VersionPrevia) then
    VersionPrevia := '';
  if not RegQueryStringValue(HKCU, ClaveDesinstalar, 'InstallLocation', CarpetaPrevia) then
    CarpetaPrevia := '';
  CarpetaPrevia := RemoveBackslashUnlessRoot(RemoveQuotes(CarpetaPrevia));
  if (CarpetaPrevia <> '') and not DirExists(CarpetaPrevia) then       // (la borraron a mano)
    CarpetaPrevia := '';
  Barra := CreateOutputProgressPage('Trayendo lo que ya tienes', 'RawFlow junta aquí la IA, los ajustes y los registros que estaban repartidos por el equipo.');
  PonDiscos;
  if not WizardSilent and (CarpetaPrevia <> '') and DeWindows(CarpetaPrevia) then
    WizardForm.DirEdit.Text := ExpandConstant('{sd}\{#AppName}');
  if VersionPrevia = '' then
    Exit;
  if VersionPrevia = '{#AppVer}' then begin
    Titulo := 'Reinstalar RawFlow {#AppVer}';
    Texto := 'Ya tienes RawFlow {#AppVer}. Se vuelve a instalar igual: sirve si algo no va bien, o para cambiarlo de disco.';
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
    'Ahora eliges la carpeta o el disco donde va todo: el programa, la IA, los ajustes, los registros y los eventos. Lo que ya tienes se trae ahí solo.' + NL2 +
    'Los eventos que tengas en el Escritorio se quedan como están, y los accesos directos también.';
end;

// Al actualizar no se pregunta otra vez por los accesos directos: se quedan como el usuario los eligió.
function ShouldSkipPage(PageID: Integer): Boolean;
begin
  Result := (PageID = wpSelectTasks) and (VersionPrevia <> '');
end;

// Antes de aceptar la carpeta. Una con otras cosas dentro no se mezcla: RawFlow va en su propia carpeta, dentro de esa.
function NextButtonClick(CurPageID: Integer): Boolean;
var
  Dir, No: String;
begin
  Result := True;
  if CurPageID <> wpSelectDir then
    Exit;
  Dir := RemoveBackslashUnlessRoot(ExpandFileName(WizardDirValue));
  if DirExists(Dir) and not TieneRawFlow(Dir) and not Vacia(Dir) then begin
    if CompareText(Dir, LaDeSiempre) <> 0 then begin
      Dir := AddBackslash(Dir) + '{#AppName}';
      WizardForm.DirEdit.Text := Dir;
      if DirExists(Dir) and not TieneRawFlow(Dir) and not Vacia(Dir) then begin
        Motivo('En «' + Dir + '» ya hay otras cosas. Elige otra carpeta.');
        SuppressibleMsgBox('En «' + Dir + '» ya hay otras cosas. Elige otra carpeta.', mbError, MB_OK, IDOK);
        Result := False;
        Exit;
      end;
      if not WizardSilent then begin                                     // (se queda en la página: que se vea la ruta y se confirme)
        MsgBox('En esa carpeta ya hay otras cosas. Para no mezclarlas, RawFlow irá en la suya:' + NL2 + Dir + NL2 + 'Si te parece bien, sigue.', mbInformation, MB_OK);
        Result := False;
        Exit;
      end;
    end;
  end;
  No := PorQueNo(Dir);
  if No <> '' then begin
    Motivo(No);
    SuppressibleMsgBox(No, mbError, MB_OK, IDOK);
    Result := False;
  end;
end;

// Sin página «Listo para instalar», el botón de la última página ya instala: que lo diga (antes decía «Siguiente»).
procedure CurPageChanged(CurPageID: Integer);
begin
  if CurPageID = wpSelectDir then begin
    CambiaCarpeta(nil);
    if VersionPrevia <> '' then
      WizardForm.NextButton.Caption := '&Instalar';
  end else if CurPageID = wpSelectTasks then
    WizardForm.NextButton.Caption := '&Instalar'
  else if CurPageID = wpFinished then begin
    WizardForm.FinishedLabel.Caption := 'Todo RawFlow está en «' + ExpandConstant('{app}') + '».' + NL2 + WizardForm.FinishedLabel.Caption;
    WizardForm.FinishedLabel.AdjustHeight;
    WizardForm.RunList.Top := WizardForm.FinishedLabel.Top + WizardForm.FinishedLabel.Height + ScaleY(8);
  end;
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
  if RawFlowAbierta('contar') > 0 then
    if not SiCerrar('seguir con la instalación') then begin
      Result := 'RawFlow sigue abierto, así que no se cambió nada. Cuando termine lo que está haciendo, ciérralo y ' +
        'vuelve a abrir este instalador.';
      Exit;
    end;
  RawFlowAbierta('cerrar');
end;

// Con el programa ya en su sitio, él mismo trae lo que tenía repartido (o lo de la carpeta anterior) y va diciendo por dónde va.
procedure Mudar();
var
  Avance, Args, Antes, Texto, Va: String;
  Lee: AnsiString;
  R, I, Quieto: Integer;
  Ve: Boolean;
begin
  Ve := Notas = '';                                                  // (con la ventana, la barra la pone ella)
  if Ve then
    Avance := ExpandConstant('{tmp}\avance.txt')
  else
    Avance := Notas + '\mudanza.txt';
  Args := '--mudar --avance "' + Avance + '"';
  if (CarpetaPrevia <> '') and (CompareText(CarpetaPrevia, ExpandConstant('{app}')) <> 0) then
    Args := Args + ' --desde "' + CarpetaPrevia + '"';
#ifdef PRUEBA
  Args := Args + ' --prueba';
#endif
  Texto := '';
  if Ve then begin
    Barra.SetText('Preparando...', '');
    Barra.SetProgress(0, 1000);
    Barra.Show;
  end;
  try
    if not Exec(Programa('') + '\RawFlow.exe', Args, '', SW_HIDE, ewNoWait, R) then
      Texto := 'RawFlow no arrancó (' + SysErrorMessage(R) + ')'
    else begin
      Antes := '';
      Quieto := 0;
      repeat
        Sleep(150);
        Va := '';
        if LoadStringFromFile(Avance, Lee) then
          Va := String(Lee);
        if Va = Antes then
          Quieto := Quieto + 150
        else
          Quieto := 0;
        Antes := Va;
        I := Pos('|', Va);
        if Ve then begin
          if (I > 0) and (Copy(Va, 1, 4) <> 'fin|') then begin
            Barra.SetText('Trayendo la IA, los ajustes y los registros...', Copy(Va, I + 1, 200));
            Barra.SetProgress(StrToIntDef(Copy(Va, 1, I - 1), 0), 1000);
          end else
            Barra.SetProgress(Barra.ProgressBar.Position, 1000);       // (que la ventana siga viva)
        end;
        if (Quieto > 900000) or ((Va = '') and (Quieto > 120000)) then
          Va := 'fin|RawFlow dejó de contestar mientras traía sus cosas';
      until Copy(Va, 1, 4) = 'fin|';
      Texto := Copy(Va, 5, 600);
    end;
  finally
    if Ve then
      Barra.Hide;
  end;
  Log('Mudanza: ' + Texto);
  if Texto <> '' then
    SuppressibleMsgBox('RawFlow quedó instalado, pero no se pudo traer todo:' + NL2 + Texto + NL2 +
      'No se perdió nada: lo que falta sigue donde estaba y RawFlow lo usa desde ahí. Vuelve a pasar este instalador para traerlo.', mbInformation, MB_OK, IDOK);
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  L: TArrayOfString;
begin
  if CurStep <> ssPostInstall then
    Exit;
  // La marca: esta carpeta es de RawFlow, aunque se desinstale y solo queden tus eventos (al volver a instalar, se reconoce)
  SetArrayLength(L, 2);
  L[0] := 'Esta carpeta es de RawFlow. Dentro va todo: el programa, los datos y las fotos de cada evento (en «EVENTOS»).';
  L[1] := 'Puedes moverla entera a otro sitio. No borres este archivo.';
  SaveStringsToUTF8File(ExpandConstant('{app}\RawFlow.casa'), L, False);
  Mudar;
end;

function InitializeUninstall(): Boolean;
var
  D: String;
begin
  CarpetaPrevia := '';
  Result := UninstallSilent or (RawFlowAbierta('contar') = 0) or SiCerrar('quitarlo');
  D := ExpandConstant('{app}\Datos');
  QuitarDatos := Result and DirExists(D) and (UninstallSilent = False) and
    (MsgBox('¿Borrar también los datos de RawFlow?' + NL2 + 'Son los ajustes, el historial, los registros, las cuentas, los catálogos de Luminar y la IA local con sus modelos (' +
      EnGB(Pesa(D)) + '). Si piensas volver a instalarlo, di que no: los encontrará en «' + ExpandConstant('{app}') + '».' + NL2 +
      'Tus eventos y tus fotos no se tocan.', mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES);
end;

// Lo único que RawFlow deja en Bridge: su preajuste de exportación (rawflow\pasos\bridge_directo.py). (31-dic-2026)
procedure QuitarDeBridge;
var
  F: TFindRec;
  B: String;
begin
#ifdef PRUEBA
  B := GetEnv('APPDATA') + '\Adobe\';
#else
  B := ExpandConstant('{userappdata}\Adobe\');
#endif
  if FindFirst(B + 'Bridge *', F) then
    try
      repeat
        DeleteFile(B + F.Name + '\ExportPreset\RawFlow.xml');
      until not FindNext(F);
    finally
      FindClose(F);
    end;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usUninstall then
    RawFlowAbierta('cerrar')
  else if CurUninstallStep = usPostUninstall then begin
    QuitarDeBridge;
    if QuitarDatos then
      DelTree(ExpandConstant('{app}\Datos'), True, True, True);
    RemoveDir(ExpandConstant('{app}\Programa'));                       // (30-dic-2026: al reinstalar, Inno olvida que la creó él, y se quedaba vacía)
    RemoveDir(ExpandConstant('{app}\Datos'));                          // (RemoveDir solo quita carpetas vacías)
    RemoveDir(ExpandConstant('{app}\EVENTOS'));
    RemoveDir(ExpandConstant('{app}\Informes'));
    if not DirExists(ExpandConstant('{app}\Datos')) and not DirExists(ExpandConstant('{app}\EVENTOS')) and not DirExists(ExpandConstant('{app}\Informes')) then
      DeleteFile(ExpandConstant('{app}\RawFlow.casa'));
    RemoveDir(ExpandConstant('{app}'));
  end;
end;

// (31-dic-2026) El desinstalador trabaja desde una copia suya en la temporal («is-…-uninstall.tmp», 5 MB) que, sin permisos de administrador, Inno no puede
// borrar: quedaba una por cada vez. Al salir, se borra desde fuera, y solo si es esa carpeta.
procedure DeinitializeUninstall();
var
  D: String;
  R: Integer;
begin
  D := ExtractFileDir(ParamStr(0));
  if (Pos('\is-', Lowercase(D)) > 0) and (Copy(Lowercase(D), Length(D) - 13, 14) = '-uninstall.tmp') and (Pos('"', D) = 0) then
    Exec(ExpandConstant('{cmd}'), '/d /c ping -n 4 127.0.0.1 >nul & rd /s /q "' + D + '"', ExpandConstant('{win}'), SW_HIDE, ewNoWait, R);
end;
