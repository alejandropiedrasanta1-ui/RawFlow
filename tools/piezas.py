"""Al compilar: la lista de piezas del programa ({archivo: bytes}), para que el instalador compruebe al acabar que no falta ninguna.
    python tools/piezas.py <carpeta _internal>            (28-dic-2026; la lee rawflow/nucleo/comprobar.py)"""
import json
import sys
from pathlib import Path

d = Path(sys.argv[1])
piezas = {p.relative_to(d).as_posix(): p.stat().st_size for p in sorted(d.rglob("*")) if p.is_file() and p.name != "piezas.json"}
(d / "piezas.json").write_text(json.dumps(piezas, ensure_ascii=False, indent=0), encoding="utf-8")
print(f"    {len(piezas)} piezas, {sum(piezas.values()) / 1e6:.0f} MB")
