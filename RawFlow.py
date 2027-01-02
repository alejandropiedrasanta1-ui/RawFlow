import os
import sys

# (22-dic-2026) Al cargarse, numpy reserva 32 MB por cada hilo que piensa usar (24 en un i7-14700F: 740 MB) para cuentas
# grandes que RawFlow no hace. Con 4 hilos son 100, y las suyas tardan lo mismo. Va antes de cualquier otro import.
os.environ.setdefault("OPENBLAS_NUM_THREADS", "4")

if __name__ == "__main__":
    from rawflow import carpeta
    carpeta.preparar()                          # (24-dic-2026) Windows: lo temporal, dentro de la carpeta de RawFlow
    if "--mudar" in sys.argv:                   # lo llama el instalador al acabar: trae ahí todo lo de antes
        sys.exit(carpeta.mudar(sys.argv))
    if "--comprobar" in sys.argv:               # y al final mira, pieza por pieza, que quedó todo y funciona
        from rawflow.nucleo import comprobar
        sys.exit(comprobar.main(sys.argv))
    if "--poner-ia" in sys.argv:                # y luego baja la IA local, si falta (28-dic-2026)
        from rawflow import ia_mac
        sys.exit(ia_mac.poner(sys.argv))
    if "--instalador" in sys.argv:              # Mac: «Instalar RawFlow.app» abre la RawFlow que lleva dentro, así (28-dic-2026)
        from rawflow.mac import instalador
        sys.exit(instalador.main(sys.argv))
    if "--escuchar" in sys.argv or "--bloqueo" in sys.argv:   # Windows (RawFlow.exe): escucha «Esc ×3» para cancelar
        from rawflow.winlock import main as escuchar        # (ya no bloquea ratón ni teclado; «--bloqueo» = nombre viejo)
        sys.exit(escuchar())
    if "--programas" in sys.argv:               # qué programas ve RawFlow en este equipo (JSON a un archivo)
        import json
        from rawflow import programas
        i = sys.argv.index("--programas")
        got = programas.found()
        for name, mod in (("Luminar", "luminar_win"), ("JPEGmini", "jpegmini_win")):   # (21-dic-2026) los 7, no 5
            try:
                import importlib
                got[name] = str(importlib.import_module(f"rawflow.{mod}").app_path() or "")
            except Exception:  # noqa: BLE001
                got[name] = ""
        txt = json.dumps(got, ensure_ascii=False)
        if len(sys.argv) > i + 1:
            open(sys.argv[i + 1], "w", encoding="utf-8").write(txt)
        else:
            print(txt)
        sys.exit(0)
    if "--ocr" in sys.argv:                     # Windows: ¿RawFlow puede leer la pantalla? (nº de rótulos a un archivo)
        from rawflow import winscreen
        i = sys.argv.index("--ocr")
        try:
            winscreen.dpi_aware()
            x, y, w, h = winscreen.virtual_rect()
            txt = f"OK {len(winscreen.ocr((0, 0, min(w, 1600), min(h, 900))))} rotulos"
        except Exception as e:  # noqa: BLE001
            txt = f"ERROR {type(e).__name__}: {e}"
        if len(sys.argv) > i + 1:
            open(sys.argv[i + 1], "w", encoding="utf-8").write(txt)
        else:
            print(txt)
        sys.exit(0 if txt.startswith("OK") else 1)
    if "--clip" in sys.argv:                    # Windows: ¿está el CLIP de la IA local? (con una foto, la mide)
        i = sys.argv.index("--clip")
        try:
            from rawflow import clip_win
            if not clip_win.available():
                txt = "NO hay CLIP en este equipo (la Selección IA sigue sin él)"
            else:
                txt = "OK CLIP disponible"
                if len(sys.argv) > i + 2:
                    from rawflow import seleccion_win
                    big, _ = seleccion_win.read_raw(sys.argv[i + 2])
                    c = clip_win.Clip.start()
                    c.add(0, clip_win.crop(big))
                    r = c.finish().get(0)
                    txt += f" borrosa={r['borrosa']} suelo={r['suelo']}" if r else " pero no contestó"
        except Exception as e:  # noqa: BLE001
            txt = f"ERROR {type(e).__name__}: {e}"
        if len(sys.argv) > i + 1:
            open(sys.argv[i + 1], "w", encoding="utf-8").write(txt)
        else:
            print(txt)
        sys.exit(0 if txt.startswith(("OK", "NO")) else 1)
    if "--seleccion" in sys.argv:               # ¿puede este equipo hacer la Selección IA? (resultado a un archivo;
        i = sys.argv.index("--seleccion")       # con una foto detrás, la analiza: solo la LEE)
        try:
            from rawflow import seleccion
            motor = seleccion.engine()
            txt = f"OK motor={motor or 'ninguno'}"
            if motor == "win":
                from rawflow import seleccion_win
                eng = seleccion_win.Engine()    # carga OpenCV y los tres modelos
                txt += " modelos=3"
                if len(sys.argv) > i + 2:
                    r = eng.analyze_file(sys.argv[i + 2], [])
                    txt += (f" foto={r['foto']} caras={len(r.get('caras', []))}"
                            f" hora={'si' if 't' in r else 'no'}" + (f" error={r['error']}" if r.get("error") else ""))
            elif not motor:
                from rawflow import seleccion_win
                txt = f"ERROR sin motor: {seleccion_win.available()[1]}"
        except Exception as e:  # noqa: BLE001
            txt = f"ERROR {type(e).__name__}: {e}"
        if len(sys.argv) > i + 1:
            open(sys.argv[i + 1], "w", encoding="utf-8").write(txt)
        else:
            print(txt)
        sys.exit(0 if txt.startswith("OK") else 1)
    from rawflow.app import main
    main()
