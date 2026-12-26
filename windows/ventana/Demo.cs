// Dibuja una instalación simulada cuadro por cuadro (30 por segundo), sin abrir ninguna ventana ni instalar nada: para ver el diseño y para
// las pruebas. Solo se compila con /define:PRUEBAS (compila.ps1 -Pruebas); el instalador que se publica no la lleva.
//   --cuadros <carpeta> --demo nuevo|mudar|actualizar|lleno|evento|error|queda [--solo 60,120,…] [--ancho 1080]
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
        var i = new Instalacion { Evento = (a, b) => { byte[] d = new System.Text.UTF8Encoding(false).GetBytes(a + "\t" + b + "\n"); lock (s) { s.Write(d, 0, d.Length); s.Flush(); } } };
        return i.Ejecutar(carpeta, 0) ? 0 : 1;
    }

    static void Guarda(Lienzo l, int ancho, string f)
    {
        var bmp = new RenderTargetBitmap(ancho, ancho * 640 / 1080, 96.0 * ancho / l.ActualWidth, 96.0 * ancho / l.ActualWidth, PixelFormats.Pbgra32);
        bmp.Render(l);
        var cod = new JpegBitmapEncoder { QualityLevel = 93 };
        cod.Frames.Add(BitmapFrame.Create(bmp));
        using (var fs = File.Create(f)) cod.Save(fs);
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
        bool nuevo = cual == "nuevo";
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
                                   Aviso = nuevo || aqui ? null : "Se trae también todo lo que ya tienes: 25 GB." };
        string elegido = aqui ? "disco0" : "disco2";
        double T = 0, instala = -1;
        l.Instala = (c, traer) => instala = T;
        l.Measure(new Size(Lienzo.W, Lienzo.H));
        l.Arrange(new Rect(0, 0, Lienzo.W, Lienzo.H));
        // el puntero: (cuándo llega, a qué, si hace clic)
        var guion = new List<Tuple<double, string, bool>> { Tuple.Create(2.3, aqui ? "otra" : "disco0", false), Tuple.Create(3.5, elegido, true) };
        if (cual != "lleno") guion.Add(Tuple.Create(cual == "evento" ? 9.6 : 6.6, "instala", true));
        var pos = new Point(900, 700);
        int hechos = 0, dejar = 0;
        double fin = cual == "error" ? 15 : cual == "lleno" ? 7 : 20, clic = -9, tDe = 1.4;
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
                if (s > 0.7) { l.Encola("CORTE", trae ? "18" : "90"); l.Encola("PASO", "1"); }
                if (!trae || s < 2.4) l.PonFraccion(copia);
                if (trae && s >= 2.4) { l.Encola("PASO", "2"); l.PonFraccion(muda); l.Encola("DETALLE", (muda * 25.1).ToString("0.0", CultureInfo.InvariantCulture) + " GB de 25.1 GB"); }
                if (cual == "error" && s > 3.9) { l.Encola("FALLO", "El disco se desconectó. Conéctalo y prueba otra vez."); instala = -1; l.PonFraccion(-1); }
                else if (s > (trae ? 5.7 : 4.6))
                {
                    l.Encola("PASO", "3");
                    if (!nuevo) l.Encola("CUENTA", "14\t6441");
                    if (cual == "queda") l.Encola("QUEDA", "Falta traer algo: «IA local»: otro programa la está usando. No se perdió nada; pasa otra vez este instalador para traerlo.");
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
