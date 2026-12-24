"""Lo que identifica a ESTE equipo, para ⚙ Ajustes › Soporte › «Este equipo».

(21-dic-2026, el usuario: «en ajustes página de soporte agregas el identificador de la PC, la IP de la PC, cosas únicas
para identificar esta PC, su huella».)

Todo se lee del propio equipo (Windows y su hardware) sin salir a internet. La IP pública es lo único que necesita
preguntar fuera (a api.ipify.org): solo con su botón, nunca sola.

La HUELLA («RF-7C1A-…») sale del hardware: UUID de la placa (SMBIOS), número de serie de la placa, procesador y número
de serie del disco del sistema. No cambia al reinstalar RawFlow ni Windows; sí al cambiar la placa o ese disco. Los
números de serie «de relleno» («System Serial Number», «To be filled by O.E.M.»…) no cuentan. El identificador de
Windows (MachineGuid) va aparte: cambia al reinstalar Windows.

(21-dic-2026, el usuario: «pule más la huella pública con más datos e información que los programas ven para
identificar las PCs».) Además se muestra lo que un programa lee para reconocer un PC (`SECCIONES`): los SID del equipo
y del usuario, el ID de producto y la fecha de instalación de Windows, el perfil de hardware (HwProfileGuid), los ID
de telemetría, de Windows Update y de publicidad, el ID del procesador, los módulos de memoria, todos los discos
internos y los números de serie de sus volúmenes, los adaptadores de red con su MAC de fábrica, la gráfica (su ID y su
UUID de NVIDIA), las pantallas (EDID), el TPM (y su clave EK) y el arranque seguro. La HUELLA no cambia: sale de lo
mismo que antes. Todo es de solo lectura; lo que no contesta o no existe queda vacío («—» en la tarjeta).

(22-dic-2026, el usuario: «continúa puliendo».) Cada fila dice qué es y cuándo cambia (`NOTAS`: la tarjeta la marca
con un punto de color y lo explica al pasar el ratón). Más datos: el tipo, el firmware y el identificador mundial de
cada disco (EUI o WWN), el GUID de cada volumen, el DUID de DHCPv6, el propietario registrado, el idioma y la zona
horaria, y la resolución de las pantallas. Lo de las unidades, el idioma y las pantallas sale de Windows sin otro
proceso (`_win_api`); si PowerShell no contesta, la placa, la BIOS y el sistema salen del registro y la tarjeta lo
avisa. Un «—» dice por qué cuando se sabe (el fabricante dejó «Default string»).
"""
from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import shutil
import socket
import subprocess
import sys
import threading
import time

PUBLIC_URL = "https://api.ipify.org"
_RELLENO = ("system serial number", "to be filled by o.e.m.", "to be filled by o.e.m", "to be filled by oem", "default string", "none", "n/a",
            "not specified", "not applicable", "0", "00000000", "0000000000", "123456789", "chassis serial number",
            "base board serial number", "system product name", "03000200-0400-0500-0006-000700080009",
            "ffffffff-ffff-ffff-ffff-ffffffffffff", "00000000-0000-0000-0000-000000000000",
            "system manufacturer", "system version", "sku", "default", "unknown", "not available", "no asset tag",
            "asset tag", "empty", "oem", "undefined")
_CACHE: dict[str, object] = {}
_MESES = ("ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic")

# Lo que se enseña en «Este equipo» y en «Copiar todo», por grupos: (título, ((clave, rótulo), …)). `vista` da el
# texto de cada clave. La tarjeta (app.py) y `text` salen de aquí: una fila nueva se añade solo en esta tabla.
SECCIONES = (
    ("Equipo y Windows", (
        ("nombre", "Nombre del equipo"), ("usuario", "Usuario"), ("dominio", "Grupo de trabajo o dominio"),
        ("sistema", "Sistema"), ("instalado", "Windows instalado el"),
        ("windows_id", "ID de Windows (MachineGuid)"), ("producto_id", "ID de producto de Windows"),
        ("sid_equipo", "SID del equipo"), ("sid_usuario", "SID del usuario"),
        ("perfil_hw", "Perfil de hardware (HwProfileGuid)"), ("hw_id", "ID de hardware de Windows"),
        ("sqm_id", "ID de telemetría (SQM)"), ("wu_id", "ID de Windows Update"),
        ("publicidad_id", "ID de publicidad"), ("propietario", "Propietario registrado"),
        ("region", "Idioma y zona horaria"))),
    ("Placa, BIOS y procesador", (
        ("equipo", "Fabricante y modelo"), ("uuid", "UUID de la placa (SMBIOS)"), ("placa", "Placa base"),
        ("placa_serie", "Nº de serie de la placa"), ("bios_serie", "Nº de serie de la BIOS"),
        ("chasis_serie", "Nº de serie del chasis"), ("bios", "BIOS"), ("cpu", "Procesador"),
        ("cpu_id", "ID del procesador"), ("memoria", "Memoria"), ("ram", "Módulos de memoria"))),
    ("Discos", (
        ("disco", "Disco del sistema"), ("disco_serie", "Nº de serie del disco"), ("discos", "Discos internos"),
        ("discos_id", "ID mundial de los discos (EUI/WWN)"), ("volumenes", "Nº de serie de los volúmenes"),
        ("vol_guid", "GUID de los volúmenes"))),
    ("Red", (
        ("ip", "IP local"), ("mac", "MAC (red)"), ("adaptadores", "Adaptadores de red (MAC de fábrica)"),
        ("duid", "DUID de DHCPv6"))),
    ("Gráfica y pantallas", (
        ("gpu", "Tarjeta gráfica"), ("gpu_id", "ID de la gráfica"), ("gpu_uuid", "UUID de la gráfica (NVIDIA)"),
        ("pantallas", "Pantallas"), ("resolucion", "Resolución de las pantallas"))),
    ("Seguridad", (
        ("tpm", "TPM"), ("tpm_ek", "Clave del TPM (EK pública, SHA-256)"), ("arranque_seguro", "Arranque seguro"))),
)

# De qué está hecha la HUELLA (`huella`), en su orden: no tocar, o cambia la de todos los equipos.
_HUELLA = ("uuid", "placa_serie", "bios_serie", "cpu", "disco_serie")

# Qué clase de dato es cada fila: (clave, lo que dice la leyenda de la tarjeta). El color lo pone app.py.
CLASES = (("huella", "forma la huella"), ("fijo", "grabado en el hardware"),
          ("windows", "lo pone Windows o un ajuste: puede cambiar"), ("comun", "igual en otros PC parecidos"))

# Qué es cada fila, quién la lee y cuándo cambia: {clave: (clase, explicación)}. Una fila nueva de `SECCIONES` lleva
# aquí la suya (una prueba lo exige).
NOTAS = {
    "nombre": ("windows", "El nombre con el que este PC se presenta en la red. Se cambia en Configuración › Sistema › "
                          "Acerca de."),
    "usuario": ("windows", "La cuenta de Windows con la que está abierta la sesión."),
    "dominio": ("comun", "El grupo de trabajo o el dominio de la red. «WORKGROUP» es el de casi todos los PC de casa."),
    "sistema": ("comun", "Edición, versión y compilación de Windows. Cambia con cada actualización."),
    "instalado": ("windows", "Cuándo se instaló este Windows. Las actualizaciones grandes la ponen al día de la "
                             "actualización."),
    "windows_id": ("windows", "MachineGuid: lo crea Windows al instalarse y es lo que más leen los programas con "
                              "licencia por equipo. Cambia al reinstalar Windows; al clonar el disco se copia."),
    "producto_id": ("windows", "El «Id. del producto» de Configuración › Sistema › Acerca de. Sale de la licencia de "
                               "Windows; no es la clave."),
    "sid_equipo": ("windows", "El identificador de seguridad de este Windows: todas sus cuentas empiezan por él. "
                              "Cambia al reinstalar."),
    "sid_usuario": ("windows", "El identificador de tu cuenta: el del equipo y un número (1001, 1002…)."),
    "perfil_hw": ("windows", "HwProfileGuid: lo crea Windows para este hardware. Lo leen juegos y sistemas "
                             "antitrampas. Cambia al reinstalar."),
    "hw_id": ("comun", "Sale del fabricante, el modelo y la BIOS: es el mismo en todos los PC con esta placa y esta "
                       "versión de BIOS."),
    "sqm_id": ("windows", "El «Id. del dispositivo» de Configuración › Sistema › Acerca de. Lo usa la telemetría de "
                          "Microsoft. Cambia al reinstalar."),
    "wu_id": ("windows", "El número con el que este PC se presenta a Windows Update. Cambia al reinstalar."),
    "publicidad_id": ("windows", "Lo ven las aplicaciones de la Tienda para la publicidad. Se apaga o se renueva en "
                                 "Configuración › Privacidad y seguridad › General."),
    "propietario": ("windows", "El nombre o el correo que se dio al instalar Windows. Lo puede leer cualquier programa."),
    "region": ("comun", "El idioma, el país y la zona horaria: los ven los programas y las páginas web. Sirven para "
                        "acotar, no para distinguir un PC de su vecino."),
    "equipo": ("comun", "Fabricante y modelo según la BIOS. En un PC montado por piezas suele venir a medias o de "
                        "relleno."),
    "uuid": ("huella", "El número único que el fabricante graba en la placa (SMBIOS). Lo leen casi todos los programas "
                       "con licencia por equipo. Solo cambia al cambiar la placa."),
    "placa": ("comun", "Fabricante y modelo de la placa base."),
    "placa_serie": ("huella", "Grabado en la placa por el fabricante. Solo cambia al cambiar la placa."),
    "bios_serie": ("huella", "El número de serie del equipo. En los PC de marca es el de la etiqueta; en los montados "
                             "por piezas suele venir de relleno."),
    "chasis_serie": ("fijo", "El número de serie de la caja. Solo lo traen los PC de marca y los portátiles."),
    "bios": ("comun", "Fabricante, versión y fecha de la BIOS. Cambia al actualizarla."),
    "cpu": ("huella", "El modelo del procesador. Entra en la huella, aunque es igual en todos los del mismo modelo."),
    "cpu_id": ("comun", "La firma del modelo (CPUID): familia, modelo y revisión. No es un número de serie: es igual "
                        "en todos los procesadores iguales."),
    "memoria": ("comun", "La memoria instalada."),
    "ram": ("fijo", "Cada módulo, con el número de serie que le puso el fabricante. Cambia al cambiar o añadir "
                    "módulos."),
    "disco": ("comun", "El modelo del disco donde está Windows."),
    "disco_serie": ("huella", "El número de serie de fábrica del disco de Windows. No cambia al formatear; sí al "
                              "cambiar de disco."),
    "discos": ("fijo", "Los discos internos, con su tipo, su número de serie y su firmware. Las memorias y los discos "
                       "USB no cuentan."),
    "discos_id": ("fijo", "El identificador mundial de cada disco (EUI-64 en los NVMe, WWN en los SATA): no se repite "
                          "en ningún otro. Lo leen los juegos con antitrampas."),
    "volumenes": ("windows", "El número que recibe cada unidad al formatearla. Lo leen muchos programas antiguos. "
                             "Cambia al formatear."),
    "vol_guid": ("windows", "El nombre interno que este Windows da a cada unidad. Cambia al reinstalar Windows."),
    "ip": ("windows", "La dirección de este PC en tu red. La reparte el router: puede cambiar."),
    "mac": ("windows", "La dirección física con la que este PC sale a la red ahora mismo. Se puede cambiar desde "
                       "Windows."),
    "adaptadores": ("fijo", "Cada tarjeta de red con la dirección que le grabó el fabricante: esa no se cambia desde "
                            "Windows."),
    "duid": ("windows", "El número con el que este PC se presenta al router en las redes IPv6. Lo crea Windows: "
                        "cambia al reinstalar."),
    "gpu": ("comun", "El modelo de la tarjeta gráfica."),
    "gpu_id": ("comun", "Fabricante, chip y ensamblador de la gráfica, y la versión de su controlador. Igual en todas "
                        "las tarjetas del mismo modelo."),
    "gpu_uuid": ("fijo", "El número único de ESTA tarjeta: el que NVIDIA da a cualquier programa. Solo cambia al "
                         "cambiar de tarjeta."),
    "pantallas": ("fijo", "Lo que cada pantalla dice de sí misma por el cable (EDID): marca, modelo, número de serie "
                          "y año."),
    "resolucion": ("comun", "El tamaño y la frecuencia de cada pantalla. Lo ven los programas y las páginas web."),
    "tpm": ("comun", "El chip de seguridad: versión, fabricante y firmware."),
    "tpm_ek": ("fijo", "La huella de la clave que el fabricante graba en el chip TPM: única en el mundo. Con ella "
                       "certifica Windows el equipo. No cambia al reinstalar."),
    "arranque_seguro": ("comun", "Si el PC solo arranca sistemas firmados. Algunos juegos lo exigen activado."),
}


def real(v) -> str:
    """El valor tal cual, o "" si es de relleno (los fabricantes dejan «System Serial Number» y similares)."""
    s = "".join(c for c in str(v or "") if c.isprintable()).strip()   # (un USB daba «0000000005\x06\x18»)
    if not s or s.lower() in _RELLENO or s.rstrip(". ").lower() in _RELLENO:
        return ""
    return s.rstrip(". ")                          # (los discos NVMe acaban su número de serie en «.»)


def _fecha(ts) -> str:
    """«25-nov-2026 14:39» de unos segundos desde 1970; "" si no vale."""
    try:
        t = time.localtime(int(ts))
        return f"{t.tm_mday}-{_MESES[t.tm_mon - 1]}-{t.tm_year} {t.tm_hour:02d}:{t.tm_min:02d}" if int(ts) > 0 else ""
    except (ValueError, OverflowError, OSError, TypeError):
        return ""


def _mac(v) -> str:
    """«10:11:22:AA:BB:CC» de «101122AABBCC» o «10-11-…»; "" si no son 12 cifras hexadecimales (o todo ceros)."""
    h = "".join(c for c in str(v or "").upper() if c in "0123456789ABCDEF")
    return ":".join(h[i:i + 2] for i in range(0, 12, 2)) if len(h) == 12 and h.strip("0") else ""


def _lista(v) -> list:
    """ConvertTo-Json da un objeto suelto cuando solo hay uno: siempre una lista de diccionarios."""
    if isinstance(v, dict) and isinstance(v.get("value"), list) and "Count" in v:   # (PowerShell 5: {value, Count})
        v = v["value"]
    return [x for x in (v if isinstance(v, list) else [v]) if isinstance(x, dict)]


# ------------------------------------------------------------------ red
def ips() -> list[tuple[str, str, str]]:
    """[(interfaz, IPv4, MAC)] de las conexiones activas (sin la de bucle ni las de 169.254, «sin red»)."""
    out = []
    try:
        import psutil
        stats = psutil.net_if_stats()
        for name, addrs in psutil.net_if_addrs().items():
            st = stats.get(name)
            if st is not None and not st.isup:
                continue
            v4 = [a.address for a in addrs if a.family == socket.AF_INET]
            mac = next((a.address for a in addrs if a.family == getattr(psutil, "AF_LINK", -1)), "")
            for ip in v4:
                if ip.startswith(("127.", "169.254.")):
                    continue
                out.append((name, ip, mac.replace("-", ":").upper()))
    except Exception:  # noqa: BLE001
        pass
    return out


def main_ip() -> str:
    """La IP con la que este equipo sale a la red (la de la ruta por defecto). Un «connect» UDP no envía nada."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 9))            # (TEST-NET: nunca se envía ningún paquete)
            return s.getsockname()[0]
    except OSError:
        return ""


def public_ip(timeout: float = 6.0) -> str:
    """La IP pública (preguntando a api.ipify.org). SOLO con el botón «Ver IP pública». "" si no hay red."""
    import urllib.request
    try:
        with urllib.request.urlopen(urllib.request.Request(PUBLIC_URL, headers={"User-Agent": "RawFlow"}),
                                    timeout=timeout) as r:
            t = r.read(64).decode("ascii", "replace").strip()
            return t if all(c.isdigit() or c in ".:abcdefABCDEF" for c in t) and t else ""
    except Exception:  # noqa: BLE001
        return ""


# ------------------------------------------------------------------ Windows y hardware
# Una sola pregunta a Windows (CIM), sin comillas dobles (va como argumento) y con la respuesta en ASCII (los «ó» de
# «Conexión de red Bluetooth» van como \u00f3: así no depende de la página de códigos de la consola).
# Medido el 21-dic-2026 (i7-14700F): cada clase contesta en 15-150 ms. Se evita lo lento: Get-Partition/Get-Disk
# (1,3 s: el disco del sistema sale de Win32_DiskDrive, con el MISMO número de serie; lo de antes queda de reserva),
# Win32_Processor entero (1,1 s; pidiendo solo ProcessorId, 0,1 s), Get-NetAdapter (1,5 s; su clase, 0,15 s) y
# Win32_Tpm (5 s para decir que hace falta ser administrador: el TPM se lee del registro, ver `_tpm`).
# (22-dic-2026) MSFT_PhysicalDisk, preguntado por su clase, 19-34 ms (el tipo y el identificador mundial de cada
# disco); MSFT_Disk, 0,2-0,75 s: fuera. Las unidades ya no se preguntan aquí (`_win_api`: 2 ms).
_PS = r"""
$ErrorActionPreference = 'SilentlyContinue'
function Q($c, $f, $ns) {
  $a = @{ ClassName = $c; OperationTimeoutSec = 4 }
  if ($f) { $a.Filter = $f }
  if ($ns) { $a.Namespace = $ns }
  Get-CimInstance @a
}
function T($b) { (-join ($b | Where-Object { $_ } | ForEach-Object { [char]$_ })).Trim() }
$sd = if ($env:SystemDrive) { $env:SystemDrive } else { 'C:' }
$map = @(Q Win32_LogicalDiskToPartition | ForEach-Object {
  if ($_.Antecedent.DeviceID -match 'Disk #(\d+)') { [ordered]@{ l = $_.Dependent.DeviceID; d = [int]$Matches[1] } } })
$dd = @(Q Win32_DiskDrive | Select-Object Index, Model, SerialNumber, Size, InterfaceType, MediaType, FirmwareRevision)
$n = ($map | Where-Object { $_.l -eq $sd } | Select-Object -First 1).d
$s = if ($null -ne $n) { $dd | Where-Object { $_.Index -eq $n } | Select-Object -First 1 } else { $null }
$disco = if ($s) { [ordered]@{ Model = $s.Model; SerialNumber = $s.SerialNumber } } else { $null }
if (-not $disco) {
  $c = Get-Partition -DriveLetter $sd.Substring(0, 1) | Select-Object -First 1
  $d = if ($c) { Get-Disk -Number $c.DiskNumber } else { $null }
  if ($d) { $disco = [ordered]@{ Model = $d.FriendlyName; SerialNumber = $d.SerialNumber }; $n = $d.Number }
}
$red = @(Q MSFT_NetAdapter $null 'root\StandardCimv2' |
  Where-Object { $_.HardwareInterface -or $_.PnPDeviceID -like 'BTH\*' } | ForEach-Object {
    [ordered]@{ n = $_.Name; d = $_.InterfaceDescription; f = $_.PermanentAddress; a = @($_.NetworkAddresses)[0] } })
if (-not $red) {
  $red = @(Q Win32_NetworkAdapter 'PhysicalAdapter=True' | ForEach-Object {
    [ordered]@{ n = $_.NetConnectionID; d = $_.Name; f = $_.MACAddress; a = $_.MACAddress } })
}
$vc = @(Q Win32_VideoController | Select-Object Name, PNPDeviceID, DriverVersion)
$r = [ordered]@{
  placa = Q Win32_BaseBoard | Select-Object -First 1 Manufacturer, Product, SerialNumber
  bios = Q Win32_BIOS | Select-Object -First 1 SerialNumber, SMBIOSBIOSVersion, Manufacturer
  producto = Q Win32_ComputerSystemProduct | Select-Object -First 1 UUID, Vendor, Name
  equipo = Q Win32_ComputerSystem | Select-Object -First 1 Manufacturer, Model, Domain, PartOfDomain
  chasis = Q Win32_SystemEnclosure | Select-Object -First 1 SerialNumber
  cpu = Get-CimInstance Win32_Processor -Property ProcessorId -OperationTimeoutSec 4 | Select-Object -First 1 ProcessorId
  ram = @(Q Win32_PhysicalMemory | Select-Object Manufacturer, PartNumber, SerialNumber, Capacity)
  disco = $disco
  disco_n = $n
  discos = $dd
  mapa = $map
  fisicos = @(Q MSFT_PhysicalDisk $null 'root\Microsoft\Windows\Storage' |
    Select-Object DeviceId, UniqueId, UniqueIdFormat, MediaType, BusType, SerialNumber)
  red = $red
  gpu = @($vc | ForEach-Object { $_.Name })
  gpus = $vc
  pantallas = @(Q WmiMonitorID $null 'root\wmi' | ForEach-Object {
    [ordered]@{ f = T $_.ManufacturerName; m = T $_.UserFriendlyName; s = T $_.SerialNumberID; a = $_.YearOfManufacture } })
  os = Q Win32_OperatingSystem | Select-Object -First 1 Caption, Version, BuildNumber
  sid_usuario = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
  sid_cuenta = (Q Win32_UserAccount 'LocalAccount=True' | Select-Object -First 1).SID
}
$j = $r | ConvertTo-Json -Depth 4 -Compress
[regex]::Replace($j, '[^\x20-\x7E]', { param($m) '\u{0:x4}' -f [int][char]$m.Value })
"""
_SIN_VENTANA = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _nvidia() -> list[str]:
    """El UUID de cada gráfica NVIDIA («GPU-1a2b3c4d-…», el que da NVML a cualquier programa); [] si no hay. Solo
    pregunta al controlador (70 ms): no pone la tarjeta a trabajar."""
    exe = shutil.which("nvidia-smi")
    if not exe:
        return []
    try:
        r = subprocess.run([exe, "--query-gpu=uuid", "--format=csv,noheader"], capture_output=True, timeout=4,
                           stdin=subprocess.DEVNULL, encoding="utf-8", errors="replace", creationflags=_SIN_VENTANA)
        return [x.strip() for x in (r.stdout or "").splitlines() if x.strip().upper().startswith("GPU-")]
    except Exception:  # noqa: BLE001
        return []


def _windows_hw() -> dict:
    """Lo que hay que preguntar con OTRO proceso (sin ventana): PowerShell y, a la vez, nvidia-smi. {} si no contesta;
    lo demás (registro) se lee igual."""
    uu: list[str] = []
    t = threading.Thread(target=lambda: uu.extend(_nvidia()), daemon=True, name="huella-nvidia")
    t.start()
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", _PS], capture_output=True,
                           stdin=subprocess.DEVNULL, encoding="utf-8", errors="replace", timeout=25,
                           creationflags=_SIN_VENTANA)
        hw = json.loads(r.stdout or "{}") or {}
    except Exception:  # noqa: BLE001
        hw = {}
    if not isinstance(hw, dict):
        hw = {}
    t.join(5)
    hw["gpu_uuid"] = list(uu)
    return hw


def _win_api() -> dict:
    """Lo que Windows da sin otro proceso (kernel32 y user32; 3 ms, medido el 22-dic-2026): {"vol": [(«C:», número de
    serie, nombre de volumen «\\\\?\\Volume{…}\\»)] de las unidades fijas, "modos": [«3440×1440 a 60 Hz»] (la pantalla
    principal, primero), "idioma": «es-GT»}. Cada parte por separado; {} fuera de Windows."""
    out: dict[str, object] = {}
    try:
        import ctypes
        from ctypes import wintypes
        k32, u32 = ctypes.windll.kernel32, ctypes.windll.user32
    except Exception:  # noqa: BLE001      (no es Windows)
        return out
    try:
        k32.GetLogicalDrives.restype = wintypes.DWORD
        mask, vol = k32.GetLogicalDrives(), []
        for i in range(26):
            raiz = f"{chr(65 + i)}:\\"
            if not (mask >> i) & 1 or k32.GetDriveTypeW(raiz) != 3:   # (3: disco fijo; ni memorias, ni red, ni lector)
                continue
            serie, nombre = wintypes.DWORD(0), ctypes.create_unicode_buffer(64)
            ok = k32.GetVolumeInformationW(raiz, None, 0, ctypes.byref(serie), None, None, None, 0)
            k32.GetVolumeNameForVolumeMountPointW(raiz, nombre, 64)
            vol.append((raiz[:2], f"{serie.value:08X}" if ok else "", nombre.value))
        out["vol"] = vol
    except Exception:  # noqa: BLE001
        pass
    try:
        class _Modo(ctypes.Structure):             # (DEVMODEW, con la parte de pantalla de su unión)
            _fields_ = [("nombre", wintypes.WCHAR * 32), ("v1", wintypes.WORD), ("v2", wintypes.WORD),
                        ("tam", wintypes.WORD), ("extra", wintypes.WORD), ("campos", wintypes.DWORD),
                        ("x", wintypes.LONG), ("y", wintypes.LONG), ("giro", wintypes.DWORD), ("fijo", wintypes.DWORD),
                        ("c1", ctypes.c_short * 5), ("papel", wintypes.WCHAR * 32), ("ppp", wintypes.WORD),
                        ("bits", wintypes.DWORD), ("ancho", wintypes.DWORD), ("alto", wintypes.DWORD),
                        ("marcas", wintypes.DWORD), ("hz", wintypes.DWORD), ("resto", wintypes.DWORD * 8)]

        class _Salida(ctypes.Structure):           # (DISPLAY_DEVICEW)
            _fields_ = [("cb", wintypes.DWORD), ("nombre", wintypes.WCHAR * 32), ("texto", wintypes.WCHAR * 128),
                        ("estado", wintypes.DWORD), ("id", wintypes.WCHAR * 128), ("clave", wintypes.WCHAR * 128)]
        modos = []
        for n in range(32):
            s = _Salida()
            s.cb = ctypes.sizeof(s)
            if not u32.EnumDisplayDevicesW(None, n, ctypes.byref(s), 0):
                break
            m = _Modo()
            m.tam = ctypes.sizeof(m)
            if s.estado & 1 and u32.EnumDisplaySettingsW(s.nombre, -1, ctypes.byref(m)) and m.ancho and m.alto:
                modos.append((not s.estado & 4, n,    # (1: forma parte del escritorio; 4: es la principal)
                              f"{m.ancho}×{m.alto}" + (f" a {m.hz} Hz" if m.hz > 1 else "")))
        out["modos"] = [t for *_o, t in sorted(modos)]
    except Exception:  # noqa: BLE001
        pass
    try:
        b = ctypes.create_unicode_buffer(85)
        if k32.GetUserDefaultLocaleName(b, 85):
            out["idioma"] = b.value
    except Exception:  # noqa: BLE001
        pass
    return out


def _utc() -> str:
    """«UTC-06:00»: el desfase de ahora mismo (con el horario de verano, si toca)."""
    try:
        seg = int(time.localtime().tm_gmtoff or 0)
    except (AttributeError, TypeError, ValueError, OSError):
        return ""
    return f"UTC{'-' if seg < 0 else '+'}{abs(seg) // 3600:02d}:{abs(seg) % 3600 // 60:02d}"


def _reg(path: str, name: str) -> str:
    """Un valor del registro, como texto: de HKLM o, con «HKCU\\» delante, del usuario. Los binarios, en hexadecimal."""
    try:
        import winreg
        root = winreg.HKEY_LOCAL_MACHINE
        if path.upper().startswith("HKCU\\"):
            root, path = winreg.HKEY_CURRENT_USER, path[5:]
        with winreg.OpenKey(root, path, 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as k:
            v = winreg.QueryValueEx(k, name)[0]
            return v.hex() if isinstance(v, bytes) else str(v)
    except (OSError, ImportError):
        return ""


def _tpm() -> tuple[str, str]:
    """(«TPM 2.0 · INTC · firmware 600.18.1040.2765», SHA-256 de su clave EK pública), del registro: no pide ser
    administrador. La EK es la clave única que el fabricante graba en el chip; se da su SHA-256 tal como Windows la
    guarda (`EkPub`). ("", "") sin TPM o apagado."""
    base = r"SYSTEM\CurrentControlSet\Services\TPM"
    man, fw = _reg(base + r"\WMI", "TaskManufacturerId"), _reg(base + r"\WMI", "TaskFirmwareVersion")
    inst = _reg(base + r"\Enum", "0").upper()
    if not (man or fw or inst):
        return "", ""
    try:
        fab = "".join(c for c in int(man).to_bytes(4, "big").decode("ascii", "ignore") if c.isalnum())
    except (ValueError, OverflowError):
        fab = ""
    try:
        ek = bytes.fromhex(_reg(base + r"\WMI\Endorsement", "EkPub"))
    except ValueError:
        ek = b""
    return (" · ".join(x for x in ("TPM 2.0" if "MSFT0101" in inst else "TPM", fab, f"firmware {fw}" if fw else "") if x),
            hashlib.sha256(ek).hexdigest().upper() if ek else "")


def _uno(v) -> dict:
    return (_lista(v) or [{}])[0]


def _windows(d: dict[str, object]) -> None:
    """Añade a `d` todo lo de Windows y su hardware. Cada dato por separado: el que falta queda vacío."""
    hw = _windows_hw()
    api = _win_api()
    placa, bios, prod, disco, so = (_uno(hw.get(k)) for k in ("placa", "bios", "producto", "disco", "os"))
    eq, chasis, cpu = (_uno(hw.get(k)) for k in ("equipo", "chasis", "cpu"))
    nt, cpu0 = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion", r"HARDWARE\DESCRIPTION\System\CentralProcessor\0"
    rb = r"HARDWARE\DESCRIPTION\System\BIOS"       # (lo que Windows copia de la BIOS al arrancar: la reserva)

    def txt(v) -> str:
        return " ".join(str(v or "").split())

    def de_bios(name: str) -> str:
        v = txt(_reg(rb, name))
        return v if real(v) else ""                # (sin lo de relleno, y con su punto final: «… Inc.»)

    if not any(hw.get(k) for k in ("placa", "bios", "producto", "discos", "os", "red")):
        d["aviso"] = ("Windows no contestó a la consulta del hardware (PowerShell): faltan los números de serie, los "
                      "discos, la red y las pantallas.")
    gpu = hw.get("gpu") or []
    build = str(so.get("BuildNumber") or "").strip()
    if not build and _reg(nt, "CurrentBuildNumber").strip().isdigit():
        build = _reg(nt, "CurrentBuildNumber").strip()
    ubr = _reg(nt, "UBR")
    nombre = txt(so.get("Caption")).replace("Microsoft ", "") or txt(_reg(nt, "ProductName"))
    if nombre.startswith("Windows 10") and build.isdigit() and int(build) >= 22000:
        nombre = "Windows 11" + nombre[10:]        # (el registro de Windows 11 sigue diciendo «Windows 10 Pro»)
    d.update({
        "windows_id": _reg(r"SOFTWARE\Microsoft\Cryptography", "MachineGuid"),
        "uuid": real(prod.get("UUID")),
        "placa": " ".join(x for x in (txt(placa.get("Manufacturer")), txt(placa.get("Product"))) if x)
                 or " ".join(x for x in (de_bios("BaseBoardManufacturer"), de_bios("BaseBoardProduct")) if x),
        "placa_serie": real(placa.get("SerialNumber")),
        "bios_serie": real(bios.get("SerialNumber")),
        "disco": txt(disco.get("Model")),
        "disco_serie": real(disco.get("SerialNumber")),
        "cpu": _reg(cpu0, "ProcessorNameString").strip() or platform.processor(),
        "gpu": ", ".join(str(g).strip() for g in (gpu if isinstance(gpu, list) else [gpu]) if str(g).strip()),
        "sistema": " · ".join(x for x in (
            nombre, _reg(nt, "DisplayVersion"),
            f"compilación {build}" + (f".{ubr}" if ubr.isdigit() else "") if build else "") if x),
    })
    # por qué queda vacío lo que queda vacío: lo que el fabricante dejó escrito en su lugar («Default string»)
    crudo = (("uuid", prod.get("UUID")), ("placa_serie", placa.get("SerialNumber")),
             ("bios_serie", bios.get("SerialNumber")), ("chasis_serie", chasis.get("SerialNumber")),
             ("disco_serie", disco.get("SerialNumber")))
    d["relleno"] = {k: x[:40] for k, v in crudo for x in ["".join(c for c in txt(v) if c.isprintable())]
                    if x and not real(v)}
    # ---- lo que ven los programas, además (21-dic-2026)
    fecha = _reg(rb, "BIOSReleaseDate").split("/")                                       # «10/16/2026»
    d["bios"] = " · ".join(x for x in (
        txt(bios.get("Manufacturer")) or de_bios("BIOSVendor"),
        txt(bios.get("SMBIOSBIOSVersion")) or de_bios("BIOSVersion"),
        f"{int(fecha[1])}-{_MESES[int(fecha[0]) - 1]}-{fecha[2]}"
        if len(fecha) == 3 and all(x.isdigit() for x in fecha) and 1 <= int(fecha[0]) <= 12 else "") if x)
    d["equipo"] = " ".join(x for x in (
        real(prod.get("Vendor")) or real(eq.get("Manufacturer")) or de_bios("SystemManufacturer"),
        real(prod.get("Name")) or real(eq.get("Model")) or de_bios("SystemProductName")) if x)
    dom = txt(eq.get("Domain"))
    d["dominio"] = f"{dom} ({'dominio' if eq.get('PartOfDomain') else 'grupo de trabajo'})" if dom else ""
    d["chasis_serie"] = real(chasis.get("SerialNumber"))
    d["producto_id"] = real(_reg(nt, "ProductId"))
    d["instalado"] = _fecha(_reg(nt, "InstallDate"))
    d["sid_usuario"] = txt(hw.get("sid_usuario"))
    cuenta = txt(hw.get("sid_cuenta")) or ("" if eq.get("PartOfDomain") else d["sid_usuario"])
    d["sid_equipo"] = cuenta.rsplit("-", 1)[0] if cuenta.upper().startswith("S-1-5-21-") and cuenta.count("-") == 7 \
        else ""                                    # (el SID de una cuenta local sin su último número es el del equipo)
    d["perfil_hw"] = _reg(r"SYSTEM\CurrentControlSet\Control\IDConfigDB\Hardware Profiles\0001", "HwProfileGuid")
    d["hw_id"] = _reg(r"SYSTEM\CurrentControlSet\Control\SystemInformation", "ComputerHardwareId")
    d["sqm_id"] = _reg(r"SOFTWARE\Microsoft\SQMClient", "MachineId")
    d["wu_id"] = _reg(r"SOFTWARE\Microsoft\Windows\CurrentVersion\WindowsUpdate", "SusClientId")
    pub = r"HKCU\Software\Microsoft\Windows\CurrentVersion\AdvertisingInfo"
    d["publicidad_id"] = _reg(pub, "Id") or ("Desactivado" if _reg(pub, "Enabled") == "0" else "")
    d["propietario"] = " · ".join(x for x in (real(_reg(nt, "RegisteredOwner")),
                                              real(_reg(nt, "RegisteredOrganization"))) if x)
    zona = txt(_reg(r"SYSTEM\CurrentControlSet\Control\TimeZoneInformation", "TimeZoneKeyName"))
    d["region"] = " · ".join(x for x in (txt(api.get("idioma")), f"{zona} ({_utc()})" if zona and _utc() else zona) if x)
    duid = _reg(r"SYSTEM\CurrentControlSet\Services\Tcpip6\Parameters", "Dhcpv6DUID").upper()
    d["duid"] = "-".join(duid[i:i + 2] for i in range(0, len(duid), 2)) \
        if 8 <= len(duid) <= 44 and len(duid) % 2 == 0 and all(c in "0123456789ABCDEF" for c in duid) else ""
    modos = api.get("modos")
    d["resolucion"] = "  ·  ".join(txt(m) for m in (modos if isinstance(modos, list) else [])
                                   if isinstance(m, str) and txt(m))
    try:
        import psutil
        nuc, hilos = psutil.cpu_count(logical=False) or 0, psutil.cpu_count() or 0
    except Exception:  # noqa: BLE001
        nuc, hilos = 0, os.cpu_count() or 0
    d["cpu_id"] = " · ".join(x for x in (
        real(cpu.get("ProcessorId")), _reg(cpu0, "Identifier"),
        ", ".join(x for x in (f"{nuc} núcleos" if nuc else "", f"{hilos} hilos" if hilos else "") if x)) if x)
    d["ram"] = [" · ".join(x for x in (gb(_int(m.get("Capacity"))), txt(m.get("Manufacturer")),
                                      txt(m.get("PartNumber")), f"nº {real(m.get('SerialNumber'))}"
                                      if real(m.get("SerialNumber")) else "") if x) for m in _lista(hw.get("ram"))]
    # discos internos (los USB y las memorias no son del equipo) y el número de serie de sus volúmenes
    fuera = {_int(x.get("Index"), -1) for x in _lista(hw.get("discos"))
             if txt(x.get("InterfaceType")).upper() in ("USB", "1394")
             or any(w in txt(x.get("MediaType")).lower() for w in ("removable", "external"))}
    sis = _int(hw.get("disco_n"), -1)
    dentro = [k for k in sorted(_lista(hw.get("discos")), key=lambda k: _int(k.get("Index")))
              if _int(k.get("Index"), -1) not in fuera]
    fis = {_int(f.get("DeviceId"), -1): f for f in _lista(hw.get("fisicos"))}

    def fisico(k: dict) -> dict:
        """Lo que el almacenamiento de Windows sabe de ese disco (mismo número y, si los dos lo dan, misma serie)."""
        f = fis.get(_int(k.get("Index"), -2)) or {}
        a, b = real(f.get("SerialNumber")), real(k.get("SerialNumber"))
        return {} if a and b and a != b else f

    def clase(k: dict) -> str:
        f = fisico(k)
        return " ".join(x for x in ({3: "HDD", 4: "SSD"}.get(_int(f.get("MediaType"))),
                                    {3: "ATA", 8: "RAID", 10: "SAS", 11: "SATA", 17: "NVMe"}.get(_int(f.get("BusType"))))
                        if x)

    d["discos"] = [" · ".join(x for x in (
        txt(k.get("Model")), f"{_int(k.get('Size')) / 1e9:.0f} GB" if _int(k.get("Size")) else "", clase(k),
        f"nº {real(k.get('SerialNumber'))}" if real(k.get("SerialNumber")) else "",
        f"firmware {txt(k.get('FirmwareRevision'))}" if txt(k.get("FirmwareRevision")) else "",
        "disco del sistema" if _int(k.get("Index"), -2) == sis else "") if x) for k in dentro]
    # el identificador mundial (EUI-64, WWN): solo si lo es (formatos 2, 3 y 8; el 0 es un texto del controlador)
    d["discos_id"] = [" · ".join(x for x in (txt(k.get("Model")), u) if x) for k in dentro
                      for u in [txt(fisico(k).get("UniqueId"))]
                      if u and " " not in u and len(u) <= 64 and _int(fisico(k).get("UniqueIdFormat"), -1) in (2, 3, 8)]
    donde = {txt(m.get("l")).upper(): _int(m.get("d"), -1) for m in _lista(hw.get("mapa"))}
    vols = api.get("vol")
    vols = [(txt(v[0]).upper(), txt(v[1]).upper(), txt(v[2])) for v in (vols if isinstance(vols, list) else [])
            if isinstance(v, (list, tuple)) and len(v) == 3]
    vols = [v for v in vols if v[0] and donde.get(v[0], -1) not in fuera]      # (sin las de los discos USB)
    d["volumenes"] = "  ·  ".join(f"{u} {s[:4]}-{s[4:]}" for u, s, _g in vols if len(s) == 8)
    d["vol_guid"] = [f"{u} {m.group(1).lower()}" for u, _s, g in vols
                     for m in [re.search(r"\{([0-9A-Fa-f-]{36})\}", g)] if m]
    d["adaptadores"] = [" · ".join(x for x in (txt(a.get("n")), txt(a.get("d")), _mac(a.get("f")) or _mac(a.get("a")))
                                   if x) + (f" (ahora usa {_mac(a.get('a'))})" if _mac(a.get("f")) and _mac(a.get("a"))
                                            and _mac(a.get("a")) != _mac(a.get("f")) else "")
                        for a in sorted(_lista(hw.get("red")), key=lambda a: (                 # (Bluetooth, al final)
                            "bluetooth" in f"{a.get('n')} {a.get('d')}".lower(), txt(a.get("n")).lower()))
                        if _mac(a.get("f")) or _mac(a.get("a"))]
    d["gpu_id"] = [" · ".join(x for x in (
        (re.search(r"VEN_\w{4}&DEV_\w{4}(?:&SUBSYS_\w{8})?", txt(g.get("PNPDeviceID")).upper()) or [""])[0]
        or txt(g.get("PNPDeviceID")),
        f"controlador {txt(g.get('DriverVersion'))}" if txt(g.get("DriverVersion")) else "") if x)
        for g in _lista(hw.get("gpus")) if txt(g.get("PNPDeviceID")) or txt(g.get("DriverVersion"))]
    d["gpu_uuid"] = [txt(u) for u in (hw.get("gpu_uuid") or []) if txt(u)]
    d["pantallas"] = [" · ".join(x for x in (
        " ".join(y for y in (txt(p.get("f")), txt(p.get("m"))) if y),
        f"nº {real(p.get('s'))}" if real(p.get("s")) else "", str(_int(p.get("a")) or "")) if x)
        for p in _lista(hw.get("pantallas")) if txt(p.get("f")) or txt(p.get("m")) or real(p.get("s"))]
    d["tpm"], d["tpm_ek"] = _tpm()
    d["arranque_seguro"] = {"1": "Activado", "0": "Desactivado"}.get(
        _reg(r"SYSTEM\CurrentControlSet\Control\SecureBoot\State", "UEFISecureBootEnabled"), "")
    for k in ("ram", "discos", "discos_id", "vol_guid", "adaptadores", "gpu_id", "gpu_uuid", "pantallas"):
        d[k] = [x for x in d[k] if x]              # (una línea sin nada que decir no es una fila)


def _int(v, default: int = 0) -> int:
    try:
        return int(v)
    except (TypeError, ValueError):
        return default


def _mac_hw() -> dict:
    out = {}
    try:
        t = subprocess.run(["ioreg", "-rd1", "-c", "IOPlatformExpertDevice"], capture_output=True, text=True,
                           timeout=10).stdout
        import re
        for key, rx in (("uuid", r'"IOPlatformUUID" = "([^"]+)"'), ("serie", r'"IOPlatformSerialNumber" = "([^"]+)"')):
            m = re.search(rx, t)
            if m:
                out[key] = m.group(1)
        out["cpu"] = subprocess.run(["sysctl", "-n", "machdep.cpu.brand_string"], capture_output=True, text=True,
                                    timeout=5).stdout.strip()
    except Exception:  # noqa: BLE001
        pass
    return out


def collect(fresh: bool = False) -> dict[str, object]:
    """Todo lo que identifica a este equipo. En Windows tarda ~0,85 s (mediana de 7, 21-dic-2026; la de la 5.42, con
    la tercera parte de datos, 2,8 s): llamar desde otro hilo. Se guarda en memoria; `fresh` lo lee otra vez («Volver
    a leer»). Además de las filas lleva "tardo" (segundos), "relleno" (ver `vacios`) y, si algo no contestó, "aviso"."""
    if _CACHE and not fresh:
        return dict(_CACHE)
    t0 = time.perf_counter()
    d: dict[str, object] = {"nombre": socket.gethostname() or os.environ.get("COMPUTERNAME", ""),
                            "usuario": os.environ.get("USERNAME") or os.environ.get("USER", ""),
                            "ip": main_ip(), "redes": ips()}
    try:
        import psutil
        d["memoria"] = int(psutil.virtual_memory().total)
    except Exception:  # noqa: BLE001
        d["memoria"] = 0
    if sys.platform == "win32":
        try:
            _windows(d)
        except Exception:  # noqa: BLE001      (un dato raro no deja la tarjeta vacía: queda lo leído hasta ahí)
            pass
    elif sys.platform == "darwin":
        hw = _mac_hw()
        d.update({"uuid": real(hw.get("uuid")), "placa_serie": real(hw.get("serie")), "cpu": hw.get("cpu", ""),
                  "sistema": f"macOS {platform.mac_ver()[0]}"})
    d["huella"] = huella(d)
    d["tardo"] = round(time.perf_counter() - t0, 2)
    _CACHE.clear()
    _CACHE.update(d)
    return dict(d)


def huella(d: dict) -> str:
    """«RF-7C1A-93F0-2B6E-D415»: del hardware (UUID de la placa, su número de serie, procesador y disco del
    sistema); "" si no hay nada con qué hacerla."""
    parts = [str(d.get(k) or "").strip().upper() for k in _HUELLA]
    if not any(parts[:3]) and not parts[4]:
        return ""
    h = hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest().upper()[:16]
    return "RF-" + "-".join(h[i:i + 4] for i in range(0, 16, 4))


def gb(n: int) -> str:
    return f"{n / 1024 ** 3:.0f} GB" if n else ""


def vista(d: dict[str, object]) -> dict[str, str]:
    """El texto de cada fila de `SECCIONES` ("" = no se pudo leer o no existe); las listas, una por línea."""
    redes = d.get("redes") or []
    ip = str(d.get("ip") or "")
    out = {}
    for _titulo, filas in SECCIONES:
        for key, _rotulo in filas:
            x = d.get(key)
            out[key] = "\n".join(str(i) for i in x if i) if isinstance(x, (list, tuple)) else str(x or "").strip()
    out["ip"] = ip + "".join(f"  ·  {i} ({n})" for n, i, _m in redes if i != ip)
    out["mac"] = next((m for _n, i, m in redes if i == ip and m), "") or next((m for *_r, m in redes if m), "")
    out["memoria"] = gb(_int(d.get("memoria")))
    return out


def partir(v: str, tope: int = 48) -> str:
    """Para pintar un valor: una tira de más de `tope` letras seguidas no se puede cortar de línea y ensancha la tarjeta
    (la huella de la clave del TPM son 64: la tarjeta pedía 13 px más que el panel, medido el 21-dic-2026); va en
    trozos iguales, uno por línea. El dato y «Copiar todo» la llevan entera."""
    lineas = []
    for linea in str(v or "").split("\n"):
        palabras = []
        for p in linea.split(" "):
            if len(p) > tope:
                n = -(-len(p) // tope)                 # (en cuántos trozos)
                paso = -(-len(p) // n)
                p = "\n".join(p[i:i + paso] for i in range(0, len(p), paso))
            palabras.append(p)
        lineas.append(" ".join(palabras))
    return "\n".join(lineas)


def pintar(v: str) -> str:
    """El valor tal como se pinta: `partir` y, además, sin cortes de línea feos (un disco quedaba con «nº» al final de
    una línea y su número en la siguiente): «nº 0026…», «1024 GB», «60 Hz», «firmware X», «controlador X» y «disco
    del sistema» no se separan, y ninguna línea empieza por el punto que separa los datos. Solo cambia espacios por
    espacios que no cortan, y solo en los valores de varios datos (los demás van tal cual)."""
    s = partir(v)
    if " · " not in s:
        return s
    s = re.sub(r"(?<! ) · (?! )", "\u00a0· ", s)
    for a in ("nº ", "firmware ", "controlador "):
        s = s.replace(a, a[:-1] + "\u00a0")
    s = re.sub(r"(?<=\d) (?=(?:GB|Hz)\b)", "\u00a0", s)
    s = re.sub(r"(?<=\d) a (?=\d+\u00a0Hz)", "\u00a0a\u00a0", s)
    return s.replace("disco del sistema", "disco\u00a0del\u00a0sistema")


def vacios(d: dict[str, object]) -> dict[str, str]:
    """Por qué está vacía una fila, cuando se sabe: {clave: «el fabricante dejó «Default string»»}. Los programas leen
    ese mismo relleno, igual en miles de equipos: no les sirve para distinguir este."""
    r = d.get("relleno")
    return {str(k): f"el fabricante dejó «{v}»" for k, v in r.items() if v} if isinstance(r, dict) else {}


def resumen(d: dict[str, object]) -> str:
    """«41 de 45 datos · leídos en 0.8 s», y debajo el aviso si algo no contestó. En el Mac, solo cuántos (allí la
    mayoría de las filas no existe)."""
    v = vista(d)
    n = sum(1 for x in v.values() if x)
    if not n:
        return "No se pudieron leer los datos de este equipo."
    s = f"{n} de {len(v)} datos" if sys.platform == "win32" else f"{n} datos"
    t = d.get("tardo")
    if isinstance(t, (int, float)) and t > 0:
        s += f" · leídos en {t:.1f} s"
    return s + (f"\n{d['aviso']}" if d.get("aviso") else "")


def text(d: dict[str, object], public: str = "") -> str:
    """Todo en texto (para «Copiar todo»), por grupos; lo que no se pudo leer no sale."""
    v = vista(d)
    lines = [f"Huella del equipo: {d.get('huella') or '—'}",
             f"Nombre del equipo: {d.get('nombre') or '—'} (usuario {d.get('usuario') or '—'})",
             f"IP local: {d.get('ip') or '—'}" + (f" · IP pública: {public}" if public else "")]
    for name, ip, mac in d.get("redes") or []:
        lines.append(f"  {name}: {ip}" + (f" · MAC {mac}" if mac else ""))
    for titulo, filas in SECCIONES:
        grupo = []
        for key, rotulo in filas:
            if key in ("nombre", "usuario", "ip", "mac") or not v.get(key):      # (ya van arriba)
                continue
            partes = v[key].split("\n")
            grupo += [f"{rotulo}: {partes[0]}"] if len(partes) == 1 else [f"{rotulo}:"] + [f"  {p}" for p in partes]
        if grupo:
            lines += ["", titulo.upper()] + grupo
    return "\n".join(lines)
