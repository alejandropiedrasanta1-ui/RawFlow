"""Las fotos que el usuario devolvió de «Fotos malas» / «Descartadas»: dónde se equivoca la Selección IA.

7-dic-2026 (el usuario: «aplica todo», mejora 4). RawFlow apunta cada foto apartada con sus medidas
(seleccion_apartadas.jsonl) y cada una que tú recuperas (seleccion_correcciones.jsonl), junto a registro.log.
Esto las resume por motivo y enseña las medidas que deciden (Gemma, CLIP, nitidez de la cara) para afinar umbrales.

    .venv-win\\Scripts\\python.exe tools\\correcciones.py            (todas)
    .venv-win\\Scripts\\python.exe tools\\correcciones.py movida     (solo un tipo de motivo)
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from rawflow import seleccion as S  # noqa: E402


def main() -> None:
    tipo = sys.argv[1] if len(sys.argv) > 1 else ""
    corr = S._read(S.CORRECCIONES_FILE)
    todas = S._read(S.APARTADAS_FILE)
    print(f"{len(todas)} fotos apartadas anotadas · {len(corr)} que recuperaste")
    por = {}
    for r in todas:
        por.setdefault(S.kind(r.get("motivo", "")) or "otras", [0, 0])[0] += 1
    for r in corr:
        por.setdefault(S.kind(r.get("motivo", "")) or "otras", [0, 0])[1] += 1
    for k, (n, c) in sorted(por.items(), key=lambda kv: -kv[1][1]):
        print(f"  {k:<15} apartadas {n:>5} · recuperadas {c:>4} ({100 * c / max(1, n):.0f} %)")
    print()
    for r in corr:
        if tipo and tipo not in (S.kind(r.get("motivo", "")) or "otras"):
            continue
        f = r.get("fila") or {}
        nitn = [c.get("nitn") for c in f.get("caras") or [] if c.get("nitn") is not None]
        print(f"{r.get('t')}  {r.get('foto')}  ·  {r.get('motivo')}\n    {r.get('carpeta')}\n    gemma_borrosa "
              f"{f.get('gemma_borrosa')}  clip_borrosa {f.get('clip_borrosa')}  nitz {f.get('nitz')}  "
              f"caras {len(f.get('caras') or [])}  nitn máx {max(nitn) if nitn else None}")


if __name__ == "__main__":
    main()
