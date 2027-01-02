// Dibuja una instalación simulada cuadro por cuadro (30 por segundo), sin abrir ninguna ventana ni instalar nada: para ver el diseño y para
// las pruebas. Solo se compila con /define:PRUEBAS (compila.ps1 -Pruebas); el instalador que se publica no la lleva.
//   --azar <semilla> --veces 100      sucesos, clics y teclas en cualquier orden
//   --cuadros <carpeta> --demo nuevo|ia|mudar|actualizar|lleno|evento|error|queda [--solo 60,120,…] [--ancho 1080]
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Windows;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Threading;

static class Demo
{
    public static Dictionary<string, string> Opciones = new Dictionary<string, string>();

    // La ventana de verdad (sus discos, sus hilos y quien instale), fotografiada dos veces por segundo mientras se pulsan unas teclas
    //   --graba <carpeta> --teclas "2:Right 3:Return" [--ancho 1080]
    public static void Graba(Lienzo l)
    {
        string dir, v;
        if (!Opciones.TryGetValue("graba", out dir)) return;
        Directory.CreateDirectory(dir);
        int ancho = Opciones.TryGetValue("ancho", out v) ? int.Parse(v) : 1080;
        var teclas = new List<KeyValuePair<double, Key>>();
        if (Opciones.TryGetValue("teclas", out v))
            foreach (string x in v.Split(' '))
                teclas.Add(new KeyValuePair<double, Key>(double.Parse(x.Split(':')[0], CultureInfo.InvariantCulture), (Key)Enum.Parse(typeof(Key), x.Split(':')[1])));
        var reloj = Stopwatch.StartNew();
        double ultima = -1;
        var t = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(40) };
        t.Tick += delegate
        {
            double s = reloj.Elapsed.TotalSeconds;
            while (teclas.Count > 0 && s >= teclas[0].Key) { Key k = teclas[0].Value; teclas.RemoveAt(0); l.Tecla(k, false); }
            if (s - ultima < 0.5) return;
            ultima = s;
            Guarda(l, ancho, Path.Combine(dir, ((int)(s * 10)).ToString("0000") + ".jpg"));
        };
        t.Start();
    }

    // Lo que hace la ventana al pulsar «Instalar», sin ventana: lanza lo que diga --instalador y escribe cada cosa que cuenta
    public static int Instala(string carpeta)
    {
        Stream s = Console.OpenStandardOutput();
        string ia, deja;
        Opciones.TryGetValue("deja", out deja);                  // (al ver ese texto, «Dejarla para después»: con segundos fijos, un equipo cargado aún no había empezado)
        Instalacion i = null;
        i = new Instalacion { Evento = (a, b) =>
        {
            byte[] d = new System.Text.UTF8Encoding(false).GetBytes(a + "\t" + b + "\n");
            lock (s) { s.Write(d, 0, d.Length); s.Flush(); }
            if (deja != null && b.Contains(deja)) i.Luego();
        } };
        long gb = Opciones.TryGetValue("ia", out ia) ? long.Parse(ia) << 30 : 0;
        return i.Ejecutar(carpeta, 0, gb) ? 0 : 1;
    }

    static void Guarda(Lienzo l, int ancho, string f)
    {
        var bmp = new RenderTargetBitmap(ancho, ancho * 640 / 1080, 96.0 * ancho / l.ActualWidth, 96.0 * ancho / l.ActualWidth, PixelFormats.Pbgra32);
        bmp.Render(l);
        var cod = new JpegBitmapEncoder { QualityLevel = 93 };
        cod.Frames.Add(BitmapFrame.Create(bmp));
        using (var fs = File.Create(f)) cod.Save(fs);
    }

    class Mal : Exception { public Mal(string m) : base(m) { } }

    // (1-ene-2027) La ventana, al azar: lo mismo que arnes\\azar\\azar_instalador.py con la del Mac. Dice lo que falla y devuelve cuántas
    public static int Azar(int semilla, int veces)
    {
        int mal = 0;
        var vistas = new Dictionary<Escena, int>();
        for (int k = semilla; k < semilla + veces; k++)
        {
            var hechos = new List<string>();
            try { Una(new Random(k), hechos, vistas); }
            catch (Exception e)
            {
                mal++;
                if (hechos.Count > 12) hechos.RemoveRange(0, hechos.Count - 12);
                Console.WriteLine("MAL semilla " + k + ": " + (e is Mal ? e.Message : e.ToString()) + " · " + string.Join(" ", hechos.ToArray()));
            }
        }
        string v = "";
        foreach (KeyValuePair<Escena, int> x in vistas) v += " " + x.Key + "=" + x.Value;
        Console.WriteLine(veces + " ventanas · " + mal + " mal ·" + v);
        return mal;
    }

    static void Una(Random r, List<string> hechos, Dictionary<Escena, int> vistas)
    {
        const long G = 1L << 30;
        Func<double, bool> toca = p => r.NextDouble() < p;
        var l = new Lienzo { Quieto = toca(0.3) };
        Equipo.Version = "5.47"; Equipo.VersionPrevia = toca(0.5) ? null : "5.46";
        for (int i = 0, n = r.Next(1, 6); i < n; i++) l.Discos.Add(new Disco { Raiz = (char)('C' + i) + ":\\", Nombre = "D" + i, Libre = r.Next(1, 900) * G, Total = 931 * G, No = toca(0.2) ? "No cabe" : null });
        l.Previa = Equipo.VersionPrevia == null ? null : "C:\\RawFlow";
        var luego = new List<Juicio>();
        Func<string, Juicio> mira = c =>
        {
            var j = new Juicio { Ruta = c ?? "C:\\RawFlow", Muda = toca(0.3), Aqui = toca(0.3), IA = toca(0.5) ? 26 * G : 0, Aviso = toca(0.5) ? "Después se descarga la IA: 26 GB." : null, Justo = toca(0.2),
                                  No = toca(0.25) ? "No cabe: quedan 9 GB y hacen falta 25 GB. Elige otro disco." : null };
            if (toca(0.5)) luego.Add(j); else j.Listo = true;
            return j;
        };
        l.Mira = mira;
        if (toca(0.5)) l.Remira = mira;
        l.ElegirCarpeta = c => toca(0.4) ? null : "D:\\otra";
        // quien instala, en su orden y con sus fallos
        int fase = -1, pieza = 0; bool ia = false, dejada = false, falta = false; double va = 0; var ps = new double[5];
        string[] nombres = { "Motor", "CLIP", "SigLIP2", "DINOv2", "Gemma 4" };
        l.Instala = (c, traer, gb) =>
        {
            if (fase >= 0) throw new Mal("dos instalaciones a la vez");
            if (l.Ocupada != null) throw new Mal("empezó con un evento en marcha");
            fase = 0; ia = gb > 0; dejada = falta = false; pieza = 0; va = 0; ps = new double[5]; hechos.Add("INSTALA");
        };
        l.Luego = () => dejada = true;
        bool cerrada = false;
        l.Cierra = () => { if (l.Esc == Escena.Instalando) throw new Mal("se cerró a medias"); cerrada = true; };
        l.Measure(new Size(Lienzo.W, Lienzo.H));
        l.Arrange(new Rect(0, 0, Lienzo.W, Lienzo.H));
        double T = 0, ant = 0, sin = 0;
        Escena esc = l.Esc;
        for (int f = 0; f < 260 && !cerrada; f++)
        {
            double paso = new[] { 0.016, 0.1, 0.5, 1.5, 6 }[r.Next(5)];
            T += paso;
            if (luego.Count > 0 && toca(0.5)) { luego[0].Listo = true; luego.RemoveAt(0); }
            if (toca(0.03)) l.Ocupada = l.Ocupada == null && toca(0.5) ? "Boda - 12 dic 2026" : null;
            if (toca(0.05)) l.Abierta = !l.Abierta;
            if (toca(0.02)) l.Discos = l.Discos.GetRange(0, r.Next(1, l.Discos.Count + 1));
            if (fase >= 0 && toca(0.7))
            {
                if (toca(0.02)) { l.Encola("FALLO", toca(0.5) ? "El disco se desconectó." : new string('x', r.Next(1, 300)).Replace("xxxx", "xxx ")); fase = -1; }
                else if (fase == 0) { l.Encola("CORTE", ia ? "8 9" : "90"); l.Encola("PASO", "1"); l.PonFraccion(va += r.NextDouble() * 0.5); if (va >= 1) { fase = 1; va = 0; l.Encola("PASO", "2"); } }
                else if (fase == 1) { l.PonFraccion(Math.Min(1, va += r.NextDouble())); l.Encola("DETALLE", "1.2 GB de 3.0 GB"); if (va >= 1) { fase = ia ? 2 : 3; l.Encola("PASO", "3"); if (ia) l.Encola("IA", "1"); } }
                else if (fase == 2)
                {
                    if (dejada || pieza > 4 || toca(0.03))
                    {
                        falta = pieza <= 4; fase = 3; l.Encola("IA", "0"); l.Encola("DETALLE", ""); l.PonFraccion(1);
                        if (falta) l.Encola("QUEDA", "La IA va por 9.9 GB de 21.3 GB: la has dejado para después. Sigue donde iba, ahora o al abrir otra vez este instalador.");
                    }
                    else
                    {
                        ps[pieza] = Math.Min(1, ps[pieza] + r.NextDouble() * 0.6);
                        string s = "";
                        for (int i = 0; i < 5; i++) s += (i > 0 ? "," : "") + nombres[i] + "=" + (int)(ps[i] * 1000);
                        l.Encola("PIEZAS", s); l.PonFraccion((pieza + ps[pieza]) / 5); l.Encola("DETALLE", "IA local · 9.9 GB de 26.3 GB · 21 MB/s · quedan unos 9 min");
                        if (ps[pieza] >= 1) pieza++;
                    }
                }
                else
                {
                    bool roto = toca(0.3);
                    foreach (string x in new[] { "ok\tEl programa\t232 piezas", "ok\tTodo en su carpeta\tE:\\RawFlow", (roto ? "mal" : "ok") + "\tGemma 4\ta medias", "aviso\tLos programas que usa\taún falta instalar CineSlide" }) l.Encola("COSA", x);
                    if (roto) l.Encola("QUEDA", "No quedó bien: Gemma 4 (a medias). Pulsa «Reparar»: solo se repone eso.");
                    l.Encola("ARREGLO", roto ? "repara" : falta ? "ia" : "");
                    if (toca(0.5)) l.Encola("CUENTA", "14\t6441");
                    l.Encola("FIN", "");
                    fase = -1;
                }
            }
            l.Mueve(T);
            if (l.Esc == Escena.Instalando && esc == Escena.Instalando && l.Avance < ant - 0.001) throw new Mal("el avance bajó de " + ant + " a " + l.Avance);
            ant = l.Avance; esc = l.Esc;
            l.InvalidateVisual();
            l.UpdateLayout();
            int cuantas; vistas.TryGetValue(l.Esc, out cuantas); vistas[l.Esc] = cuantas + 1;
            foreach (Zona z in l.Zonas)
                if (z.R.Left < -1 || z.R.Top < -1 || z.R.Right > Lienzo.W + 1 || z.R.Bottom > Lienzo.H + 1) throw new Mal("«" + z.Id + "» se sale en " + l.Esc + ": " + z.R);
            bool salida = l.Zonas.Exists(z => z.Id != "cierra" && z.Id != "minimiza" && z.Id != "ruta");
            sin = salida || l.Esc == Escena.Instalando || luego.Count > 0 ? 0 : sin + 1;
            if (sin > 30) throw new Mal("sin salida en " + l.Esc);
            if (l.Zonas.Count > 0 && toca(0.5))
            {
                List<Zona> utiles = l.Zonas.FindAll(z => z.Id != "cierra" && z.Id != "minimiza" && z.Id != "vuelve" && z.Id != "cambia" && z.Id != "ruta" && z.Id != "otra");
                Zona q = utiles.Count > 0 && toca(0.8) ? utiles[r.Next(utiles.Count)] : l.Zonas[r.Next(l.Zonas.Count)];
                if (q.Id != "cierra") { hechos.Add(q.Id); q.Al(); }
            }
            else if (toca(0.3))
            {
                Key t = new[] { Key.Tab, Key.Left, Key.Right, Key.Enter, Key.Space, Key.Escape }[r.Next(l.Esc == Escena.Discos || l.Esc == Escena.Listo ? 5 : 6)];
                hechos.Add(t.ToString());
                l.Tecla(t, toca(0.3));
            }
            else l.Raton(new Point(r.Next((int)Lienzo.W), r.Next((int)Lienzo.H)));
        }
    }

    public static int Hace(string carpeta, Dictionary<string, string> o)
    {
        string cual, v;
        if (!o.TryGetValue("demo", out cual)) cual = "mudar";
        HashSet<int> solo = null;
        if (o.TryGetValue("solo", out v)) { solo = new HashSet<int>(); foreach (string x in v.Split(',')) solo.Add(int.Parse(x)); }
        int ancho = o.TryGetValue("ancho", out v) ? int.Parse(v) : 1620;
        Directory.CreateDirectory(carpeta);
        const long G = 1L << 30;
        const string SIEMPRE = @"C:\Users\Cliente\AppData\Local\Programs\RawFlow";
        bool ia = cual == "ia", nuevo = cual == "nuevo" || ia;
        Equipo.Version = "5.45";
        Equipo.VersionPrevia = nuevo ? null : "5.44";
        var l = new Lienzo();
        l.LeeFotos();
        l.Discos.Add(new Disco { Raiz = "C:\\", Nombre = "Disco local", Libre = 352 * G, Total = 953 * G });
        l.Discos.Add(new Disco { Raiz = "D:\\", Nombre = "Trabajos", Libre = 549 * G, Total = 931 * G });
        l.Discos.Add(new Disco { Raiz = "E:\\", Nombre = "Cinema", Libre = 88 * G, Total = 465 * G });
        if (cual == "lleno") { l.Discos[2].Libre = 9 * G; l.Discos[2].No = "No cabe"; }
        l.Previa = nuevo ? null : SIEMPRE;
        bool aqui = cual == "actualizar";
        l.Mira = c => new Juicio { Ruta = aqui ? SIEMPRE : @"E:\RawFlow", Muda = !nuevo && !aqui, Aqui = aqui, Traer = nuevo || aqui ? 0 : 25 * G, Listo = true,
                                   No = cual == "lleno" ? "No cabe: quedan 9 GB y hacen falta 25 GB. Elige otro disco." : null,
                                   IA = ia ? 26 * G : 0, Aviso = ia ? "Después se descarga la IA: 26 GB." : nuevo || aqui ? null : "Se trae también todo lo que ya tienes: 25 GB." };
        string elegido = aqui ? "disco0" : "disco2";
        double T = 0, instala = -1;
        l.Instala = (c, traer, gb) => instala = T;
        l.Measure(new Size(Lienzo.W, Lienzo.H));
        l.Arrange(new Rect(0, 0, Lienzo.W, Lienzo.H));
        // el puntero: (cuándo llega, a qué, si hace clic)
        var guion = new List<Tuple<double, string, bool>> { Tuple.Create(2.3, aqui ? "otra" : "disco0", false), Tuple.Create(3.5, elegido, true) };
        if (cual != "lleno") guion.Add(Tuple.Create(cual == "evento" ? 9.6 : 6.6, "instala", true));
        if (cual == "queda") guion.Add(Tuple.Create(17.0, "repara", true));
        var pos = new Point(900, 700);
        int hechos = 0, dejar = 0, veces = 0;
        double fin = cual == "error" ? 15 : cual == "lleno" ? 7 : cual == "queda" ? 26 : 20, clic = -9, tDe = 1.4;
        Point de = pos;
        bool trae = !nuevo && !aqui;
        for (int f = 0; f / 30.0 < fin; f++)
        {
            T = f / 30.0;
            if (cual == "evento") l.Ocupada = T < 7.5 ? "Boda - 12 dic 2026" : null;
            if (cual == "evento" && Math.Abs(T - 7.5) < 0.02) l.Despierta(1);
            if (hechos < guion.Count)
            {
                Tuple<double, string, bool> g = guion[hechos];
                Point a = l.Centro(g.Item2);
                double u = Math.Max(0, Math.Min(1, (T - tDe) / Math.Max(0.1, g.Item1 - 0.15 - tDe)));
                u = u * u * (3 - 2 * u);
                if (a.X >= 0) pos = new Point(de.X + (a.X - de.X) * u, de.Y + (a.Y - de.Y) * u);
                l.Raton(pos);
                if (T >= g.Item1)
                {
                    if (g.Item3) { Zona z = l.En(pos); if (z != null) z.Al(); clic = T; }
                    hechos++; de = pos; tDe = Math.Max(T + 0.1, g.Item1 + (g.Item3 ? 1.6 : 0.2));
                }
            }
            else if (T > clic + 0.8) { pos = new Point(pos.X, pos.Y + 14); l.Raton(pos); }
            l.Flecha = pos;
            l.Pulsado = Math.Max(0, 1 - Math.Abs(T - clic) / 0.22);
            if (instala >= 0)
            {
                double s = T - instala, copia = Math.Max(0, Math.Min(1, (s - 0.9) / (trae ? 1.2 : 3.6))), muda = Math.Max(0, Math.Min(1, (s - 2.4) / 3.2));
                if (s > 0.7) { l.Encola("CORTE", ia ? "8 9" : trae ? "18" : "90"); l.Encola("PASO", "1"); }
                double baja = Math.Max(0, Math.Min(1, (s - 3) / 5.5));
                if (ia && s >= 2.4 && s < 9)
                {
                    if (!l.BajaIA) { l.Encola("PASO", "2"); l.Encola("PASO", "3"); l.Encola("IA", "1"); }
                    l.PonFraccion(baja);
                    l.Encola("DETALLE", baja <= 0 ? "Preparando la descarga de la IA…" : "IA local · " + (baja * 26.3).ToString("0.0", CultureInfo.InvariantCulture) + " GB de 26.3 GB · 21 MB/s · quedan unos " + (int)Math.Ceiling(14 * (1 - baja)) + " min");
                }
                if (ia && s >= 3 && s < 9)
                {
                    double g = baja * 26.3, antes = 0; string ps = "";                    // (lo que pesa cada pieza, una detrás de otra)
                    foreach (string x in new[] { "Motor 5", "CLIP 1.6", "SigLIP2 4.7", "DINOv2 0.1", "Gemma_4 14.9" })
                    {
                        double pesa = double.Parse(x.Split(' ')[1], CultureInfo.InvariantCulture);
                        ps += (ps.Length > 0 ? "," : "") + x.Split(' ')[0].Replace('_', ' ') + "=" + (int)(1000 * Math.Max(0, Math.Min(1, (g - antes) / pesa)));
                        antes += pesa;
                    }
                    l.Encola("PIEZAS", ps);
                }
                else if (ia && s >= 9 && l.BajaIA) { l.Encola("IA", "0"); l.Encola("DETALLE", ""); }
                if (!ia && (!trae || s < 2.4) || ia && s < 2.4) l.PonFraccion(copia);
                if (trae && s >= 2.4) { l.Encola("PASO", "2"); l.PonFraccion(muda); l.Encola("DETALLE", (muda * 25.1).ToString("0.0", CultureInfo.InvariantCulture) + " GB de 25.1 GB"); }
                if (cual == "error" && s > 3.9) { l.Encola("FALLO", "El disco se desconectó. Conéctalo y prueba otra vez."); instala = -1; l.PonFraccion(-1); }
                else if (s > (ia ? 9.3 : trae ? 5.7 : 4.6))
                {
                    l.Encola("PASO", "3");
                    if (!nuevo) l.Encola("CUENTA", "14\t6441");
                    if (ia || cual == "mudar" || cual == "queda")
                        foreach (string x in new[] { "ok\tEl programa\t232 piezas", "ok\tTodo en su carpeta\tE:\\RawFlow", "ok\tLa Selección\tlista", "ok\tEl motor de la IA\tPython", "ok\tCLIP\tentero",
                            "ok\tSigLIP2 caras\tentero", "ok\tSigLIP2 ojos\tentero", "ok\tDINOv2\tentero", cual == "queda" && veces == 0 ? "mal\tGemma 4\ta medias" : "ok\tGemma 4\tentero", "ok\tLa IA mira una foto\tcontestó en 9 s",
                            "aviso\tLos programas que usa\taún falta instalar CineSlide" }) l.Encola("COSA", x);
                    if (++veces > 1) { l.Encola("FIN", ""); instala = -1; l.Mueve(T); continue; }                // (reparada)
                    if (cual == "queda") l.Encola("QUEDA", "Falta traer algo: «IA local»: otro programa la está usando. No se perdió nada: cierra lo que lo esté usando y pulsa «Reparar».");
                    if (cual == "queda") l.Encola("ARREGLO", "repara");
                    l.Encola("FIN", "");
                    instala = -1;
                }
            }
            l.Mueve(T);
            l.InvalidateVisual();
            l.UpdateLayout();
            if (solo != null && !solo.Contains(f)) continue;
            Guarda(l, ancho, Path.Combine(carpeta, f.ToString("0000") + ".jpg"));
            if (++dejar % 60 == 0) GC.Collect();
        }
        return 0;
    }
}
