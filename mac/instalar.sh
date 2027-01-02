#!/bin/bash
# El programa de «Instalar RawFlow.app» (lo arma build_mac.sh). (28-dic-2026) Solo abre la ventana del instalador, que es la propia RawFlow que
# viaja dentro (Contents/Resources/RawFlow.app) con «--instalador»: ahí se elige el disco y todo queda en una sola carpeta
# (rawflow/mac/instalador.py). Antes copiaba RawFlow a Aplicaciones sin preguntar.
#
# Se abre desde una copia de usar y tirar: descargado de internet, macOS lo tiene en cuarentena y de solo lectura, y así da igual que esté en
# Descargas, en un USB o en la carpeta donde se descomprimió. Lo que venga detrás («--actualizar <app>», «--en <carpeta>») se le pasa tal cual.

NOMBRE="RawFlow"
ORIGEN="$(cd "$(dirname "$0")/../Resources" 2>/dev/null && pwd)/$NOMBRE.app"
LSREG=/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister

aviso() {      # un aviso normal de macOS (sin Terminal)
  /usr/bin/osascript -e "display alert \"Instalar RawFlow\" message \"$1\" as critical buttons {\"Cerrar\"} default button 1" >/dev/null 2>&1
}

# (5.01) Qt 6.12 (la ventana de RawFlow) solo funciona desde macOS 14.4 (MINIMO en build_mac.sh): en uno anterior se abriría y se
# cerraría sin decir nada. Mejor decirlo aquí, antes de reemplazar la versión que ya funciona.
MACOS=$(/usr/bin/sw_vers -productVersion 2>/dev/null)
IFS=. read -r MA MI _ <<< "$MACOS"
if [ -n "$MACOS" ] && [ $(( MA * 100 + ${MI:-0} )) -lt 1404 ] 2>/dev/null; then
  aviso "Esta versión de RawFlow necesita macOS 14.4 (Sonoma) o más nuevo, y este Mac tiene macOS $MACOS. Actualiza macOS en Ajustes del Sistema › General › Actualización de software y vuelve a abrir este instalador."
  exit 1
fi

if [ ! -d "$ORIGEN" ]; then
  aviso "A este instalador le falta RawFlow dentro. Vuelve a descomprimir el zip entero y ábrelo otra vez."
  exit 1
fi

COPIA="$(/usr/bin/mktemp -d "${TMPDIR:-/tmp}/instalar-rawflow.XXXXXX")" || { aviso "No queda sitio en el disco para empezar."; exit 1; }
quita() { [ -x "$LSREG" ] && "$LSREG" -u "$COPIA/$NOMBRE.app" >/dev/null 2>&1; rm -rf "$COPIA"; }
trap quita EXIT
if ! /usr/bin/ditto "$ORIGEN" "$COPIA/$NOMBRE.app"; then
  aviso "No se pudo preparar el instalador. Mira si queda sitio en el disco (hace falta 1 GB)."
  exit 1
fi
/usr/bin/xattr -dr com.apple.quarantine "$COPIA/$NOMBRE.app" >/dev/null 2>&1
/usr/bin/open -n -W "$COPIA/$NOMBRE.app" --args --instalador "$@"
exit 0
