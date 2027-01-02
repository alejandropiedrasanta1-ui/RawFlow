#!/bin/bash
# Crea dist/RawFlow.app y el instalador de un clic «Instalar RawFlow.app» (dentro lleva RawFlow.app):
# doble clic → se elige el disco y todo queda en una carpeta: la app, sus datos, la IA y los eventos (rawflow/mac/instalador.py).
set -e
cd "$(dirname "$0")"
MINIMO=14.4                                # el macOS más antiguo en que funciona: lo que pide Qt 6.12.1 (también en mac/instalar.sh). tools/mac_minimo.py lo comprueba
[ -x .venv/bin/python ] || python3 -m venv .venv
.venv/bin/python -m pip install --upgrade -r requirements.txt pyinstaller -q   # (5.01) al día, como en Windows

# Icono: se dibuja con el mismo código de la app (rawflow/widgets.py)
rm -rf build/RawFlow.iconset && mkdir -p build/RawFlow.iconset
QT_QPA_PLATFORM=offscreen .venv/bin/python - <<'EOF'
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication
app = QApplication([])
from rawflow.widgets import app_icon
ic = app_icon()
for s in (16, 32, 128, 256, 512):
    for k, suf in ((1, ""), (2, "@2x")):
        pm = ic.pixmap(256).scaled(s * k, s * k, Qt.AspectRatioMode.KeepAspectRatio,
                                   Qt.TransformationMode.SmoothTransformation)
        pm.save(f"build/RawFlow.iconset/icon_{s}x{s}{suf}.png")
EOF
iconutil -c icns build/RawFlow.iconset -o build/RawFlow.icns
# (28-dic-2026) Las letras y el icono de la ventana del instalador: los mismos archivos que la de Windows
rm -rf build/letras && mkdir -p build/letras
cp windows/ventana/*.ttf windows/ventana/LICENCIA*.txt build/letras/ && cp build/RawFlow.iconset/icon_256x256.png build/letras/icono.png

# Ayudante nativo (OCR de pantalla + clics) para el paso de Imagen/Bridge
# ---- pruebas: si alguna falla (duplicados, nombres, proyectos…), no se compila
FALLO=0                                    # se pasan las dos tandas enteras para ver TODO lo que falla de una vez
if [ "${RAWFLOW_SIN_PRUEBAS:-0}" != "1" ]; then     # (2-ene-2027: solo para grabar el instalador; las pruebas las pasa a la vez el otro trabajo de probar-mac.yml)
  .venv/bin/python tests/test_duplicados.py || FALLO=1
  .venv/bin/python tests/pruebas_rawflow.py || FALLO=1
fi
# (1-ene-2027: en el Mac de prueba de GitHub se compila igual, para ver de una vez todo lo demás; termina en fallo lo mismo)
[ "$FALLO" = "0" ] || [ "${RAWFLOW_COMPILA_IGUAL:-0}" = "1" ] || { echo "PRUEBAS FALLIDAS: no se compila"; exit 1; }

# (31-dic-2026) sin -target salía para el macOS en que se compila (en GitHub, el 26): en un Mac con el 14 o el 15 no arrancaba, y sin él no hay evento
swiftc -O -target "$(uname -m)-apple-macosx$MINIMO" tools/rfui.swift -o build/rfui 2>/dev/null || { echo "rfui (ayudante nativo) no compila: no se sigue"; exit 1; }
cp build/rfui tools/rfui                # el mismo ayudante al abrir RawFlow desde el código

# (5.01) IA local del Mac (rawflow/ia_mac.py): los .py que corren con SU Python (CLIP, SigLIP2, Gemma y el ayudante),
# en una carpeta aparte («ia_py»): en la de la app, psutil y demás están compilados para el Python de la app
IA_PY=""
for f in __init__ carpeta core seleccion seleccion_win clip_win gemma_win clip_run gemma_run nivelar_dino_run etiquetas_run ia_mac ia_mac_run; do
  IA_PY="$IA_PY --add-data rawflow/$f.py:ia_py/rawflow"
done

.venv/bin/python -m PyInstaller --noconfirm --windowed --name RawFlow \
  --icon build/RawFlow.icns --add-binary "build/rfui:." --add-data "rawflow/cineslide_run.py:rawflow" --add-data "rawflow/r4m_worker.js:rawflow" \
  --add-data "rawflow/fonts:rawflow/fonts" \
  $IA_PY \
  --add-data "rawflow/fondo:rawflow/fondo" --add-data "build/letras:rawflow/mac/letras" \
  --add-data "rawflow/preajustes_base:rawflow/preajustes_base" \
  --add-data "rawflow/modelos/lugar_clip.json:rawflow/modelos" --add-data "rawflow/modelos/face_detection_yunet_2023mar.onnx:rawflow/modelos" \
  --hidden-import cv2 --hidden-import numpy \
  --collect-data qtawesome --hidden-import qtawesome --collect-submodules rawflow \
  --osx-bundle-identifier com.rawflow.app RawFlow.py

# Permiso para controlar UTM (botones de máquina virtual) y datos de versión
P=dist/RawFlow.app/Contents/Info.plist
/usr/libexec/PlistBuddy -c "Add :NSAppleEventsUsageDescription string RawFlow controla UTM para crear e instalar máquinas virtuales." "$P" 2>/dev/null \
  || /usr/libexec/PlistBuddy -c "Set :NSAppleEventsUsageDescription RawFlow controla UTM para crear e instalar máquinas virtuales." "$P"
# Sin App Nap: macOS no frena RawFlow aunque su ventana quede tapada o en segundo plano
/usr/libexec/PlistBuddy -c "Add :NSAppSleepDisabled bool true" "$P" 2>/dev/null \
  || /usr/libexec/PlistBuddy -c "Set :NSAppSleepDisabled true" "$P"
VERSION=$(.venv/bin/python -c "import rawflow; print(rawflow.__version__)")
/usr/libexec/PlistBuddy -c "Set :CFBundleShortVersionString $VERSION" "$P"
# (5.01) dicho a macOS, para que lo avise él (antes decía 12.0 y en un macOS 12-13 se abría y se cerraba sin decir nada)
/usr/libexec/PlistBuddy -c "Add :LSMinimumSystemVersion string $MINIMO" "$P" 2>/dev/null \
  || /usr/libexec/PlistBuddy -c "Set :LSMinimumSystemVersion $MINIMO" "$P"
.venv/bin/python tools/mac_minimo.py dist/RawFlow.app "$MINIMO"      # (y que ninguna pieza pida más: OpenCV 5.1 pedía el 15, y rfui el 26)

# Firma SIEMPRE con el mismo certificado local («RawFlow Firma Local», en el llavero):
# macOS reconoce que es la misma app y conserva los permisos en cada actualización.
# Si no existe (otro Mac), firma ad hoc.
ID=$(security find-identity -p codesigning 2>/dev/null | awk '/"RawFlow Firma Local"/ {print $2; exit}')
codesign --force --deep --sign "${ID:--}" dist/RawFlow.app
[ -n "$ID" ] && echo "Firmado con «RawFlow Firma Local»" || echo "AVISO: firma ad hoc (los permisos se pedirán de nuevo)"
codesign --verify --deep dist/RawFlow.app

rm -f dist/RawFlow-Mac.zip
ditto -c -k --sequesterRsrc --keepParent dist/RawFlow.app dist/RawFlow-Mac.zip

# ---- El instalador: «Instalar RawFlow.app» (su programa es mac/instalar.sh, que abre con «--instalador» la RawFlow.app que lleva dentro)
INST="dist/Instalar RawFlow.app"
rm -rf "$INST"
mkdir -p "$INST/Contents/MacOS" "$INST/Contents/Resources"
cp mac/instalar.sh "$INST/Contents/MacOS/instalar"
chmod 755 "$INST/Contents/MacOS/instalar"
cp build/RawFlow.icns "$INST/Contents/Resources/RawFlow.icns"
ditto dist/RawFlow.app "$INST/Contents/Resources/RawFlow.app"
VERSION_I=$(/usr/libexec/PlistBuddy -c "Print :CFBundleShortVersionString" "$P")
cat > "$INST/Contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleName</key><string>Instalar RawFlow</string>
  <key>CFBundleDisplayName</key><string>Instalar RawFlow</string>
  <key>CFBundleIdentifier</key><string>com.rawflow.instalador</string>
  <key>CFBundleExecutable</key><string>instalar</string>
  <key>CFBundleIconFile</key><string>RawFlow</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>$VERSION_I</string>
  <key>CFBundleVersion</key><string>$VERSION_I</string>
  <key>LSMinimumSystemVersion</key><string>$MINIMO</string>
  <key>LSUIElement</key><true/>
  <key>NSHighResolutionCapable</key><true/>
</dict></plist>
PLIST
# misma firma que RawFlow (la app de dentro ya va firmada; aquí se firma el instalador entero)
codesign --force --deep --sign "${ID:--}" "$INST"
codesign --verify --deep "$INST"
rm -f "dist/Instalar RawFlow (Mac).zip"
ditto -c -k --sequesterRsrc --keepParent "$INST" "dist/Instalar RawFlow (Mac).zip"

# ---- ../Instaladores, ordenada por sistema (lo de Mac en MAC, lo de Windows en WINDOWS, y aparte lo que solo usa
#      «Instalar máquina virtual» en este Mac):
#   Instaladores/MAC/Instalar RawFlow X (Mac).zip                    (dentro: «Instalar RawFlow.app», de un clic)
#   Instaladores/WINDOWS/RawFlow X para Windows (INSTALADOR).zip     ← lo ÚNICO que se copia a la PC
#   Instaladores/WINDOWS/Programas para Windows/                     (DxO, Imagen AI, Bridge, Retouch4me, CineSlide)
#   PROGRAMA/MAQUINA VIRTUAL MAC/                                    (código para la máquina, Python, ISO de Windows)
# Solo Mac (sin rehacer el de Windows):  RAWFLOW_WINDOWS=0 ./build_mac.sh
VER=$(/usr/libexec/PlistBuddy -c "Print :CFBundleShortVersionString" "$P")
IM="../INSTALADORES/MAC"
IW="../INSTALADORES/WINDOWS"
IV="MAQUINA VIRTUAL MAC"        # (4.26) junto al código, fuera de los instaladores
mkdir -p "$IM" "$IW/Programas para Windows" "$IV"
rm -f "$IM"/RawFlow*Mac.zip "$IM"/Instalar*RawFlow*.zip
cp "dist/Instalar RawFlow (Mac).zip" "$IM/Instalar RawFlow $VER (Mac).zip"
if [ "${RAWFLOW_WINDOWS:-1}" != "1" ]; then
  echo "Listo: Instaladores/MAC/Instalar RawFlow $VER (Mac).zip (Windows sin tocar)"
  exit "$FALLO"
fi
# código para la máquina virtual (C:\RawFlow dentro de Windows; no es para la PC)
rm -f "$IV"/RawFlow-*-Windows-codigo.zip
STAGE=$(mktemp -d)/RawFlow-$VER-Windows
mkdir -p "$STAGE"
cp -R rawflow RawFlow.py requirements.txt README.md "$STAGE/"
cp windows/build_windows.bat "windows/Abrir RawFlow (Windows).bat" "$STAGE/"
find "$STAGE" -name "__pycache__" -prune -exec rm -rf {} +
ZIP="$(cd "$IV" && pwd)/RawFlow-$VER-Windows-codigo.zip"
( cd "$(dirname "$STAGE")" && zip -qr "$ZIP" "$(basename "$STAGE")" )
rm -rf "$(dirname "$STAGE")"
# ---- instalador para una PC con Windows (sin máquina virtual, sin internet, sin administrador):
#   arriba SOLO «Instalar RawFlow.bat», «Desinstalar RawFlow.bat» y LEEME; lo demás (Python 3.14 x64 y ARM, PySide6
#   Essentials, psutil, RawFlow) dentro de «archivos (no tocar)»
WPY="$IV/Python para Windows"
[ -d "$WPY" ] || WPY="../INSTALADORES/Programas para Windows/1 Python (para RawFlow)"      # orden de antes
# OJO: el instalador de Windows de verdad («RawFlow X para Windows (Instalador).exe», con RawFlow.exe y sin Python)
# se compila EN WINDOWS con windows\build_windows.bat. Este zip antiguo (Python + librerías) ya solo se rehace si se
# pide a propósito:  RAWFLOW_INSTALADOR_ZIP=1 ./build_mac.sh
if [ -d "$WPY" ] && [ "${RAWFLOW_INSTALADOR_ZIP:-0}" = "1" ]; then
  NAME="RawFlow $VER para Windows (INSTALADOR)"
  IST=$(mktemp -d)/$NAME
  AR="$IST/archivos (no tocar)"
  mkdir -p "$AR/python" "$AR/RawFlow"
  cp windows/"Instalar RawFlow.bat" windows/"Desinstalar RawFlow.bat" windows/LEEME.txt "$IST/"
  cp windows/instalar.ps1 windows/requisitos-windows.txt "$AR/"
  for A in amd64 arm64; do
    if ls "$WPY"/python-*-$A.exe >/dev/null 2>&1; then
      cp "$WPY"/python-*-$A.exe "$AR/python/"
      mkdir -p "$AR/librerias-win_$A"
      cp "$WPY/librerias-win_$A"/pyside6_essentials-*.whl "$WPY/librerias-win_$A"/shiboken6-*.whl \
         "$WPY/librerias-win_$A"/psutil-*.whl "$AR/librerias-win_$A/"
    fi
  done
  cp -R rawflow RawFlow.py requirements.txt README.md "$AR/RawFlow/"
  find "$IST" -name "__pycache__" -prune -exec rm -rf {} +
  rm -f "$IW"/RawFlow*Windows*INSTALADOR*.zip "$IW"/RawFlow-*-Windows-Instalador.zip
  ZI="$(cd "$IW" && pwd)/$NAME.zip"
  ( cd "$(dirname "$IST")" && zip -qr "$ZI" "$(basename "$IST")" )
  rm -rf "$(dirname "$IST")"
  echo "Instalador de Windows: Instaladores/WINDOWS/$NAME.zip"
fi
echo "Listo: Instaladores/MAC/Instalar RawFlow $VER (Mac).zip (el de Windows se compila en Windows: windows/build_windows.bat)"
exit "$FALLO"
