# Compila RawFlow para Windows y crea su instalador:
#   dist\windows\RawFlow\RawFlow.exe                             (el programa; no necesita Python)
#   ..\INSTALADORES\WINDOWS\RawFlow <versión> para Windows (Instalador).exe  (lo único que hay que llevar a la PC)
# Necesita: Python 3.15 (py) e Inno Setup 6.7 o más nuevo (fondo propio del asistente; https://jrsoftware.org/isdl.php).
# Las librerías se bajan solas, las últimas.
# No toca dist\RawFlow ni build\RawFlow (son los del Mac).
# -Prueba: sin pasar las pruebas y dejando el instalador en dist\windows (no toca INSTALADORES): para probarlo.
param([switch]$Prueba)

$ErrorActionPreference = 'Stop'
$raiz = Split-Path -Parent $PSScriptRoot
Set-Location $raiz
function Paso([string]$t) { Write-Host ''; Write-Host "==> $t" -ForegroundColor Green }

$ver = [regex]::Match((Get-Content 'rawflow\__init__.py' -Raw), '__version__\s*=\s*"([^"]+)"').Groups[1].Value
if (-not $ver) { throw 'No se pudo leer la versión de rawflow\__init__.py' }
# (5.01) cada parte como número: «5.01» daba (5, 01, 0, 0) y PyInstaller no lo acepta (un 0 delante no vale en Python)
$n = @(@($ver.Split('.') | ForEach-Object { [int]$_ }) + 0, 0, 0)[0..3] -join ', '
Write-Host "RawFlow $ver · compilación para Windows" -ForegroundColor Yellow

Paso 'Entorno de compilación (.venv-win) con las librerías más nuevas...'
$vpy = Join-Path $raiz '.venv-win\Scripts\python.exe'
# Python 3.15 (30-nov-2026, a petición: «Python moderno»). Con 3.15 «from concurrent.futures import ThreadPoolExecutor»
# llega perezoso y fallaba la Selección IA ('lazy_import' object is not callable): ahora se importa de
# concurrent.futures.thread. Probado ese día con 3.15.2: las 48 + 96 pruebas, Boda/XV y la Selección IA con fotos reales.
# (El Mac también, desde la 4.60: publicar.yml compila los dos con 3.15. Solo la IA local del Mac sigue en 3.14.)
$pyv = '3.15'
if ((Test-Path $vpy) -and ((& $vpy -c "import sys; print('%d.%d' % sys.version_info[:2])") -ne $pyv)) {
    Remove-Item -Recurse -Force (Join-Path $raiz '.venv-win')
}
if (-not (Test-Path $vpy)) {
    if ($env:RAWFLOW_PYTHON) { & $env:RAWFLOW_PYTHON -m venv .venv-win }      # GitHub: el Python que prepara la compilación
    else { py "-$pyv" -m venv .venv-win }
}
if (-not (Test-Path $vpy)) { throw "Falta Python $pyv (https://www.python.org/downloads/)" }
& $vpy -m pip install --upgrade --disable-pip-version-check -q pip -r requirements.txt pyinstaller
if ($LASTEXITCODE -ne 0) { throw 'pip no pudo instalar las librerías' }
& $vpy -c "import PySide6, psutil, PyInstaller, cv2, numpy; print('    PySide6', PySide6.__version__, '· psutil', psutil.__version__, '· PyInstaller', PyInstaller.__version__, '· OpenCV', cv2.__version__, '· numpy', numpy.__version__)"
if ($LASTEXITCODE -ne 0) { throw 'Falta alguna librería (PySide6, psutil, PyInstaller, OpenCV o numpy)' }
foreach ($m in 'face_detection_yunet_2023mar.onnx', 'face_landmarker.task', 'mobilenet_v3_large.tflite',
              'face_recognition_sface_2021dec_int8.onnx') {
    if (-not (Test-Path "rawflow\modelos\$m")) { throw "Falta el modelo de la Selección IA: rawflow\modelos\$m (ver rawflow\modelos\LEEME.txt)" }
}

Paso 'Pruebas (si alguna falla, no se compila)...'
# Como en build_mac.sh. Simulan DxO, Imagen, Bridge y Retouch4me (RAWFLOW_SIN_APPS): no tocan programas ni fotos
# reales y pasan también sin esos programas instalados (como en el servidor de GitHub). Las solo-Mac salen «saltadas».
$qpa = $env:QT_QPA_PLATFORM
$env:QT_QPA_PLATFORM = 'offscreen'
$env:PYTHONIOENCODING = 'utf-8'      # la consola de GitHub (cp1252) no sabe escribir «✓» ni «✗»
$fallo = $false
$tandas = @('tests\test_duplicados.py', 'tests\pruebas_rawflow.py') | Where-Object { -not $Prueba }
# (22-dic-2026) En el PC, las dos a la vez (cada una usa su carpeta temporal): un minuto menos (240 → 182 s). En
# GitHub, una tras otra: tiene pocos núcleos y hay pruebas que miden tiempos.
# (31-dic-2026) Y en el PC, además, las dos con la interfaz nueva, que es la que se usa: hasta hoy solo se pasaban con la antigua. De dos en dos:
# las cuatro a la vez saturaban el PC y fallaban, cada vez una, las que miden tiempos.
$vueltas = if ($env:GITHUB_ACTIONS) { @('') } else { @('', 'nueva') }
foreach ($cual in $vueltas) {
    if (-not $tandas) { break }
    $env:RAWFLOW_INTERFAZ = if ($cual) { $cual } else { $null }
    if ($cual) { Write-Host "--- con la interfaz $cual" }
    $aparte = $null
    if (-not $env:GITHUB_ACTIONS) {
        $salida = [IO.Path]::GetTempFileName()
        $aparte = Start-Process -FilePath $vpy -ArgumentList $tandas[0] -NoNewWindow -PassThru `
            -RedirectStandardOutput $salida -RedirectStandardError "$salida.err"
        $null = $aparte.Handle       # sin esto, Windows PowerShell no sabe luego con qué código terminó
    }
    foreach ($t in $(if ($aparte) { $tandas[1] } else { $tandas })) {
        & $vpy $t
        if ($LASTEXITCODE -ne 0) { $fallo = $true }
    }
    if ($aparte) {
        $aparte.WaitForExit()
        Write-Host "--- $($tandas[0])"
        Get-Content $salida, "$salida.err" -Encoding utf8 | Write-Host
        Remove-Item $salida, "$salida.err" -ErrorAction SilentlyContinue
        if ($aparte.ExitCode -ne 0) { $fallo = $true }
    }
}
$env:RAWFLOW_INTERFAZ = $null
$env:QT_QPA_PLATFORM = $qpa
if ($fallo) { throw 'PRUEBAS FALLIDAS: no se compila' }

Paso 'Icono (todos los tamaños) e imágenes del instalador...'
& $vpy tools\hacer_icono.py
if ($LASTEXITCODE -ne 0) { throw 'No se pudo generar el icono' }

Paso 'Compilando RawFlow.exe...'
$vi = Join-Path $raiz 'build\windows\version.txt'
@"
VSVersionInfo(
  ffi=FixedFileInfo(filevers=($n), prodvers=($n), mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[
    StringFileInfo([StringTable('0C0A04B0', [
      StringStruct('CompanyName', 'RawFlow'),
      StringStruct('FileDescription', 'RawFlow'),
      StringStruct('FileVersion', '$ver'),
      StringStruct('InternalName', 'RawFlow'),
      StringStruct('OriginalFilename', 'RawFlow.exe'),
      StringStruct('ProductName', 'RawFlow'),
      StringStruct('ProductVersion', '$ver')])]),
    VarFileInfo([VarStruct('Translation', [0x0C0A, 1200])])
  ]
)
"@ | Set-Content $vi -Encoding utf8
$qm = Join-Path $raiz '.venv-win\Lib\site-packages\PySide6\translations\qtbase_es.qm'   # botones «Sí / No» en español
& $vpy -m PyInstaller --noconfirm --clean --windowed --name RawFlow --log-level WARN `
    --icon "$raiz\rawflow\RawFlow.ico" --version-file $vi `
    --distpath 'dist\windows' --workpath 'build\windows\work' --specpath 'build\windows' `
    --add-data "$raiz\rawflow\cineslide_run.py;rawflow" --add-data "$raiz\rawflow\clip_run.py;rawflow" --add-data "$raiz\rawflow\gemma_run.py;rawflow" --add-data "$raiz\rawflow\nivelar_dino_run.py;rawflow" --add-data "$raiz\rawflow\etiquetas_run.py;rawflow" --add-data "$raiz\rawflow\r4m_worker.js;rawflow" `
    --add-data "$qm;PySide6/translations" `
    --add-data "$raiz\rawflow\fonts;rawflow/fonts" --collect-data qtawesome --hidden-import qtawesome `
    --add-data "$raiz\rawflow\fondo;rawflow/fondo" `
    --add-data "$raiz\rawflow\preajustes_base;rawflow/preajustes_base" `
    --add-data "$raiz\rawflow\modelos;rawflow/modelos" --hidden-import cv2 --hidden-import numpy `
    --collect-submodules rawflow --collect-submodules winrt --collect-binaries winrt `
    --exclude-module tkinter --exclude-module unittest --exclude-module pydoc `
    --exclude-module PySide6.QtOpenGL --exclude-module PySide6.QtOpenGLWidgets --exclude-module PySide6.QtDataVisualization `
    --exclude-module PySide6.QtQuick --exclude-module PySide6.QtQml --exclude-module PySide6.QtPdf `
    RawFlow.py
if ($LASTEXITCODE -ne 0 -or -not (Test-Path 'dist\windows\RawFlow\RawFlow.exe')) { throw 'No salió RawFlow.exe' }

# (9-dic-2026) Más ligero: fuera lo que RawFlow nunca usa (medido: 317 → 242 MB sin comprimir y arranca sin cargar
# QtDataVisualization ni QtOpenGL, que qtpy —lo usa QtAwesome— importaba solo «por si acaso»):
#  · Qt 3D/OpenGL/QML/PDF y el teclado virtual (los traían el complemento del teclado táctil y el de imágenes PDF)
#  · las traducciones de Qt a otros idiomas (RawFlow va en español: queda qtbase_es.qm)
#  · el FFmpeg de OpenCV (39 MB): solo sirve para leer vídeo y la Selección IA lee fotos
# Comprobado con RawFlow.exe --seleccion (OpenCV y los 3 modelos), --ocr y la ventana arrancando sin pantalla.
$int = 'dist\windows\RawFlow\_internal'
$sobra = @('Qt6VirtualKeyboard', 'Qt6Quick', 'Qt6Qml', 'Qt6QmlMeta', 'Qt6QmlModels', 'Qt6QmlWorkerScript', 'Qt6OpenGL', 'Qt6Pdf') |
    ForEach-Object { "$int\PySide6\$_.dll" }
$sobra += "$int\PySide6\plugins\platforminputcontexts\qtvirtualkeyboardplugin.dll", "$int\PySide6\plugins\imageformats\qpdf.dll"
$sobra += Get-ChildItem "$int\cv2" -Filter 'opencv_videoio_ffmpeg*.dll' | ForEach-Object FullName
$sobra += Get-ChildItem "$int\PySide6\translations" -File | Where-Object { $_.Name -notlike '*_es.qm' } | ForEach-Object FullName
$sobra | Where-Object { Test-Path $_ } | Remove-Item -Force
# (28-dic-2026) la lista de lo que queda: el instalador comprueba al acabar que no falta ninguna pieza (rawflow\nucleo\comprobar.py)
& $vpy tools\piezas.py $int
if ($LASTEXITCODE -ne 0) { throw 'No se pudo hacer la lista de piezas' }
Write-Host ("    {0:N0} MB sin comprimir" -f ((Get-ChildItem 'dist\windows\RawFlow' -Recurse -File | Measure-Object Length -Sum).Sum / 1MB))

Paso 'La ventana del instalador (windows\ventana)...'
& "$PSScriptRoot\ventana\compila.ps1" -Salida (Join-Path $raiz 'build\windows\Instalar RawFlow.exe') -Version $ver

Paso 'Creando el instalador...'
$iscc = @("$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe", "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe", "$env:ProgramFiles\Inno Setup 6\ISCC.exe") |
    Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $iscc) { throw 'Falta Inno Setup 6 (https://jrsoftware.org/isdl.php). RawFlow.exe sí quedó en dist\windows\RawFlow.' }
& $iscc /Qp "/DAppVer=$ver" 'windows\RawFlow.iss'
if ($LASTEXITCODE -ne 0) { throw "Inno Setup terminó con el código $LASTEXITCODE" }

$exe = Get-Item "dist\windows\RawFlow $ver para Windows (Instalador).exe"
# (30-nov-2026) ..\INSTALADORES lleva SOLO el instalador más nuevo. (7-dic-2026, el usuario: «ordena tu carpeta con
# los instaladores y en la otra el programa») Va en INSTALADORES\WINDOWS. (24-dic-2026, el usuario: «al compilar, el
# instalador anterior va a la Papelera») Primero se deja el nuevo en su sitio y solo entonces se quitan los anteriores.
$inst = Join-Path (Split-Path -Parent $raiz) 'INSTALADORES'
if (Test-Path (Join-Path $inst 'WINDOWS')) { $inst = Join-Path $inst 'WINDOWS' }
if ((Test-Path $inst) -and -not $Prueba) {
    Move-Item -LiteralPath $exe.FullName -Destination $inst -Force
    $exe = Get-Item -LiteralPath (Join-Path $inst $exe.Name)
    Add-Type -AssemblyName Microsoft.VisualBasic
    $viejos = @(Get-ChildItem $inst, 'dist\windows' -File -Filter 'RawFlow * para Windows (Instalador).exe' |
        Where-Object { $_.FullName -ne $exe.FullName })
    foreach ($v in $viejos) {
        try {
            # (abierto en otro programa: se avisa y se deja; si no, Windows sacaría un aviso y la compilación se quedaría esperando)
            [IO.File]::Open($v.FullName, 'Open', 'ReadWrite', 'None').Dispose()
            [Microsoft.VisualBasic.FileIO.FileSystem]::DeleteFile($v.FullName, 'OnlyErrorDialogs', 'SendToRecycleBin')
            Write-Host "    A la Papelera: $($v.Name)"
        } catch {
            Write-Host "    No se pudo quitar $($v.Name) (¿está abierto?): bórralo a mano." -ForegroundColor Yellow
        }
    }
}
Paso ("Listo: {0}  ({1:N0} MB)" -f $exe.FullName, ($exe.Length / 1MB))
