// =============================================================================================================================
// La ventana del instalador de RawFlow (24-dic-2026, el usuario: «hazlo así el instalador», con la captura del de Comprobantes).
// Es la misma ventana de Comprobantes Cinema Productions (C# + WPF, el .NET Framework 4 que ya trae Windows) con las piezas de RawFlow.
//
// Se explica con movimiento y casi sin texto:
//   1. ¿Dónde?       un tanque por disco, lleno hasta donde está ocupado; el icono salta al que se señala
//   2. La carpeta    ahí caen el programa, la tarjeta de memoria, las fotos y los ajustes; debajo, su ruta
//   3. Instalando    el botón se vuelve una mancha que cruza la ventana y todo llueve dentro de la carpeta
//   4. Listo.        las fotos salen de la carpeta y se revelan, del RAW a la entrega; se cuentan los eventos y las fotos
//   5. No se pudo.   la mancha se retira y todo sale volando de la carpeta
//
// Aquí solo se elige y se enseña. Quien instala sigue siendo RawFlow.iss (Inno Setup): al abrir el instalador a mano saca esta ventana y
// espera; ella lo vuelve a lanzar en silencio con la carpeta elegida, igual que hace RawFlow al actualizarse sola (Equipo.cs, Instalacion).
// Termina con 0 si se enseñó y con 3 si no se pudo: entonces sale el asistente de siempre.
//
//   --instalador <exe> --version 5.45 --nombre RawFlow --ficha <clave del registro>       lo que le pasa RawFlow.iss
//   --mira <carpeta>                                     dice en JSON qué haría con esa carpeta, sin abrir nada (pruebas)
//   --cuadros <carpeta> --demo <cuál> [--solo 60,120]    dibuja una instalación simulada, 30 cuadros por segundo (solo con /define:PRUEBAS)
//   --azar <semilla> [--veces 100]                       esa ventana con sucesos, clics y teclas en cualquier orden: 0 = nunca se pierde (ídem)
//   --graba <carpeta> --teclas "2:Right 3:Return"        la ventana de verdad, fotografiada mientras se pulsan esas teclas (ídem)
// La compila compila.ps1 con el csc.exe de .NET Framework (C# 5).
// =============================================================================================================================
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using System.Web.Script.Serialization;
using System.Windows;
using System.Windows.Input;
using System.Windows.Interop;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Shell;
using System.Windows.Threading;

// ---------------------------------------------------------------------------------------------------------- letras
// Montserrat Black para lo grande y Poppins para lo chico, incluidas en el .exe (las dos libres: el código de RawFlow es público). Se dibuja
// letra por letra para poder juntarlas y ensancharlas; lo que no tengan (una carpeta en otro alfabeto) sale en Segoe UI.
class Letra
{
    readonly GlyphTypeface g;
    static readonly GlyphTypeface otra = Sistema();
    readonly double junto;
    public readonly double Ancha;                 // cuánto se ensancha (los números, como los de la captura)

    public Letra(string recurso, double junto, double ancha = 1)
    {
        this.junto = junto;
        Ancha = ancha;
        try { g = new GlyphTypeface(new Uri("pack://application:,,,/" + recurso)); }
        catch { g = otra; }
    }

    static GlyphTypeface Sistema()
    {
        GlyphTypeface t;
        new Typeface(new FontFamily("Segoe UI"), FontStyles.Normal, FontWeights.SemiBold, FontStretches.Normal).TryGetGlyphTypeface(out t);
        return t;
    }

    GlyphTypeface Para(string s)
    {
        foreach (char c in s) if (!g.CharacterToGlyphMap.ContainsKey(c)) return otra;
        return g;
    }

    // Sin el hueco que quedaría tras la última letra: así centrar es centrar
    public double Ancho(string s, double px)
    {
        GlyphTypeface f = Para(s);
        double w = s.Length > 0 ? -junto * px : 0;
        foreach (char c in s) { ushort i; f.CharacterToGlyphMap.TryGetValue(c, out i); w += (f.AdvanceWidths[i] + junto) * px; }
        return w * Ancha;
    }

    public double Hueco(double px) { return junto * px * Ancha; }

    public GlyphRun Corrida(string s, double px, double x, double baseY)
    {
        if (s.Length == 0) return null;
        GlyphTypeface f = Para(s);
        var ind = new ushort[s.Length];
        var av = new double[s.Length];
        for (int k = 0; k < s.Length; k++)
        {
            ushort i;
            f.CharacterToGlyphMap.TryGetValue(s[k], out i);
            ind[k] = i;
            av[k] = (f.AdvanceWidths[i] + junto) * px;
        }
#pragma warning disable 618
        return new GlyphRun(f, 0, false, px, ind, new Point(x, baseY), av, null, null, null, null, null, null);
#pragma warning restore 618
    }

    // Una ruta se corta en medio: importan el disco y la última carpeta
    public string Recorta(string s, double px, double ancho)
    {
        if (Ancho(s, px) <= ancho) return s;
        for (int quita = 1; quita < s.Length - 4; quita++)
        {
            int a = Math.Max(3, (s.Length - quita) / 3);
            string r = s.Substring(0, a) + "…" + s.Substring(a + quita);
            if (Ancho(r, px) <= ancho) return r;
        }
        return s;
    }
}

class Zona { public string Id; public Rect R; public Action Al; }

enum Escena { Discos, Carpeta, Instalando, Listo, Error }

// Algo que va cayendo dentro de la carpeta
class Caida { public double T0, X, Giro; public int Tipo, N; }

// Una foto: como salió de la cámara y como se entrega; y pequeña, en papel
class Foto { public BitmapSource Cruda, Final, Chica; }

static class Extra
{
    // Girar, agrandar y poner en su sitio, de una vez
    public static Matrix Girado(this Matrix m, double grados, double k, double x, double y)
    {
        m.Rotate(grados); m.Scale(k, k); m.Translate(x, y);
        return m;
    }
}

// ---------------------------------------------------------------------------------------------------------- lo que se ve
class Lienzo : FrameworkElement
{
    public const double W = 1080, H = 640, M = 56;
    static readonly Color VERDE = C(0x0B7A63), ROSA = C(0xC81F66), INDIGO = C(0x34479E), MANGO = C(0xFFC93D), TINTA = C(0x1B2140);
    static readonly Color[] COLORES = { VERDE, ROSA, INDIGO }, TENUES = { C(0xA6DDCF), C(0xFFC4DA), C(0xC7D1F7) };

    readonly Letra grande = new Letra("montserrat-black.ttf", -0.028), rotulo = new Letra("montserrat-black.ttf", -0.01), cifras = new Letra("montserrat-black.ttf", -0.034, 1.13), chica = new Letra("poppins-semibold.ttf", -0.004);
    readonly ImageSource icono = Icono();
    volatile Foto[] fotos = new Foto[0];

    // ---- lo que sabe
    public List<Disco> Discos = new List<Disco>();
    public Func<string, Juicio> Mira = delegate { return new Juicio { Listo = true }; };
    public Func<string, string> ElegirCarpeta = delegate { return null; };
    public Action<string, long, long> Instala = delegate { };
    public Action Cierra = delegate { }, Minimiza = delegate { }, Avisa = delegate { }, Luego = delegate { };
    public Func<string, Juicio> Remira = null;                    // lo mismo que Mira, contando con la RawFlow que se acaba de poner
    public Action<string> Abre = delegate { }, Copia = delegate { };
    public string Previa;                      // carpeta donde ya está RawFlow, o null
    public volatile string Ocupada;            // el evento que está procesando ahora mismo, o null
    public volatile bool Abierta;              // RawFlow está abierta
    public volatile string Ocupa;              // el programa que tiene abiertos sus archivos, o null
    public bool Quieto;                        // Windows tiene las animaciones apagadas

    public Escena Esc = Escena.Discos;
    Juicio juicio = new Juicio { Listo = true };
    double t, te;                              // reloj y momento en que empezó la escena
    int color;                                 // el del disco elegido
    Rect origen;                               // de dónde sale el telón
    double telon = -1; bool telonCierra;       // momento en que empezó a abrirse o cerrarse (-1: no hay)
    public double Avance;                      // 0 a 100, ya suavizado
    double meta, corte = 90, corte2 = 97; int paso; double tPaso; double fraccion = -1;
    public bool BajaIA; double tIA; bool dejada;       // descargando la IA (RawFlow ya está puesta), desde cuándo, y si se ha pedido dejarla para después
    string mensaje = "", detalle = "", queda = "";
    string arreglo = ""; bool solo;                             // qué se puede arreglar desde «Listo.» («repara», «ia» o nada), y si ya se ha pedido: no hay que pulsar «Instalar»
    class Pieza { public string Nombre; public double Va, Ve, Hecha = -9; }                     // lo que lleva (0 a 1), lo que se ve y cuándo acabó
    readonly List<Pieza> piezas = new List<Pieza>();
    int eventos, nfotos;
    readonly List<string[]> cosas = new List<string[]>();      // lo que se comprobó al final: { «ok» | «aviso» | «mal», qué, detalle }
    readonly Queue<string[]> cola = new Queue<string[]>();
    double despierto = 3;
    double ix = W - 150, iy = 96, ivx, ivy, cae = -1;          // el icono: dónde está, a qué velocidad y cuándo se soltó
    int encimaDe = -1;                                         // el disco que se señala
    readonly List<Caida> lluvia = new List<Caida>();
    double ultima, golpe = -9, copiado = -9, tapa = 1, sabido = -1; int caidas;      // (sabido: cuándo se supo si la carpeta vale)

    // ---- ratón y teclado
    public readonly List<Zona> Zonas = new List<Zona>();
    readonly Dictionary<string, double> encima = new Dictionary<string, double>();
    Point raton = new Point(-1, -1);
    string foco; bool conTeclado;
    public Point? Flecha;                      // el puntero que se dibuja en la demostración
    public double Pulsado;

    static Color C(uint hex) { return Color.FromRgb((byte)(hex >> 16), (byte)(hex >> 8), (byte)hex); }
    static Brush B(Color c, double alfa = 1) { var b = new SolidColorBrush(Color.FromArgb((byte)(Lim(alfa) * 255), c.R, c.G, c.B)); b.Freeze(); return b; }
    static double Lim(double x) { return x < 0 ? 0 : (x > 1 ? 1 : x); }
    static double Sal(double x) { x = 1 - Lim(x); return 1 - x * x * x * x; }                                         // sale deprisa y llega suave
    static double Vai(double x) { x = Lim(x); return x < 0.5 ? 8 * x * x * x * x : 1 - Math.Pow(-2 * x + 2, 4) / 2; }   // arranca y frena
    static double Mez(double a, double b, double u) { return a + (b - a) * u; }
    static Rect Mez(Rect a, Rect b, double u) { return new Rect(Mez(a.X, b.X, u), Mez(a.Y, b.Y, u), Mez(a.Width, b.Width, u), Mez(a.Height, b.Height, u)); }

    static ImageSource Icono()
    {
        try
        {
            using (Stream s = Assembly.GetExecutingAssembly().GetManifestResourceStream("RawFlow.ico"))
            {
                BitmapFrame m = null;
                foreach (BitmapFrame f in new IconBitmapDecoder(s, BitmapCreateOptions.None, BitmapCacheOption.OnLoad).Frames) if (m == null || f.PixelWidth > m.PixelWidth) m = f;
                m.Freeze();
                return m;
            }
        }
        catch { return null; }
    }
    public ImageSource ElIcono { get { return icono; } }

    // Las fotos que trae RawFlow (rawflow/fondo, con su licencia): cada una recortada a su hueco, «revelada» y como saldría de la cámara
    public void LeeFotos()
    {
        var fs = new List<Foto>();
        for (int i = 1; i <= 5; i++)
        {
            try
            {
                using (Stream s = Assembly.GetExecutingAssembly().GetManifestResourceStream("foto" + i + ".jpg"))
                {
                    var b = new BitmapImage();
                    b.BeginInit(); b.CacheOption = BitmapCacheOption.OnLoad; b.StreamSource = s; b.EndInit(); b.Freeze();
                    BitmapSource g = Recorta(b, FW / FH, 0.3);
                    fs.Add(new Foto { Final = Revela(g, 1.12, 1.05, 1), Cruda = Revela(g, 0.26, 0.56, 1.03), Chica = Recorta(b, 82.0 / 94, 0.3) });
                }
            }
            catch { }
        }
        fotos = fs.ToArray();
    }

    static BitmapSource Recorta(BitmapSource b, double forma, double alto)
    {
        int w = b.PixelWidth, h = b.PixelHeight, cw = w, ch = (int)(w / forma);
        if (ch > h) { ch = h; cw = (int)(h * forma); }
        var r = new CachedBitmap(new CroppedBitmap(b, new Int32Rect((w - cw) / 2, (int)((h - ch) * alto), cw, ch)), BitmapCreateOptions.None, BitmapCacheOption.OnLoad);
        r.Freeze();
        return r;
    }

    static BitmapSource Revela(BitmapSource b, double color, double contraste, double luz)
    {
        var c = new FormatConvertedBitmap(b, PixelFormats.Bgra32, null, 0);
        int w = c.PixelWidth, h = c.PixelHeight;
        var p = new byte[w * h * 4];
        c.CopyPixels(p, w * 4, 0);
        for (int i = 0; i < p.Length; i += 4)
        {
            double g = 0.114 * p[i] + 0.587 * p[i + 1] + 0.299 * p[i + 2];
            for (int j = 0; j < 3; j++) p[i + j] = (byte)Math.Max(0, Math.Min(255, (128 + (g + (p[i + j] - g) * color - 128) * contraste) * luz));
        }
        BitmapSource r = BitmapSource.Create(w, h, 96, 96, PixelFormats.Bgra32, null, p, w * 4);
        r.Freeze();
        return r;
    }

    // Una imagen ya encogida al tamaño exacto en pantalla: la tarjeta gráfica, al encogerla en vivo, deja puntitos
    readonly Dictionary<string, ImageSource> hechas = new Dictionary<string, ImageSource>();
    ImageSource A(ImageSource img, double ancho)
    {
        var b = img as BitmapSource;
        if (b == null) return img;
        PresentationSource v = PresentationSource.FromVisual(this);
        double dpi = v != null && v.CompositionTarget != null ? v.CompositionTarget.TransformToDevice.M11 : 1.5;
        double k = Math.Round(ancho * dpi * Math.Max(0.1, ActualWidth) / W) / b.PixelWidth;
        if (k >= 1 || k <= 0) return img;
        string clave = img.GetHashCode() + ":" + Math.Round(k, 4);
        ImageSource r;
        if (!hechas.TryGetValue(clave, out r))
        {
            var copia = new CachedBitmap(new TransformedBitmap(b, new ScaleTransform(k, k)), BitmapCreateOptions.None, BitmapCacheOption.OnLoad);
            copia.Freeze();
            hechas[clave] = r = copia;
        }
        return r;
    }

    public Lienzo()
    {
        Focusable = true;
        FocusVisualStyle = null;
        RenderOptions.SetBitmapScalingMode(this, BitmapScalingMode.HighQuality);
        Cursor = Cursors.Arrow;
    }

    // ================= El tiempo =================
    public void Encola(string tipo, string texto) { lock (cola) cola.Enqueue(new[] { tipo, texto }); }
    public void PonFraccion(double f) { Interlocked.Exchange(ref fraccion, f); }
    public void Despierta(double s) { despierto = Math.Max(despierto, t + s); }

    // Lo que se ha podido saber de la carpeta elegida: por qué no vale (null: vale) y si aún se está mirando
    string Impide { get { return !juicio.Listo ? null : juicio.No ?? (Ocupada != null ? "RawFlow está con «" + Ocupada + "». Cuando termine, sigue aquí mismo." : Ocupa != null ? Equipo.Estorba(Ocupa) : null); } }
    public string Elegida { get { return Esc == Escena.Carpeta && juicio.Listo ? juicio.Ruta : null; } }

    // Devuelve si hay que volver a dibujar
    public bool Mueve(double ahora)
    {
        double dt = Math.Min(0.1, Math.Max(0, ahora - t));
        t = ahora;
        lock (cola) while (cola.Count > 0) { string[] e = cola.Dequeue(); Suceso(e[0], e[1]); }
        bool mueve = t < despierto || Esc == Escena.Instalando || telon >= 0 || !juicio.Listo;
        if (sabido < 0 && juicio.Listo) { sabido = t; Despierta(1); }
        if (Esc == Escena.Instalando)
        {
            // de lo que va diciendo quien instala; si un paso no dice nada, el número se acerca poco a poco al final de ese paso
            double f = 0.92 * (1 - Math.Exp(-(t - tPaso) / (paso == 1 ? 9.0 : 1.2)));
            if ((paso <= 2 || BajaIA) && fraccion >= 0) f = paso == 1 ? Math.Max(fraccion, Math.Min(f, 0.25)) : fraccion;
            double[] de = { 0, 1, corte, corte2, 98 };
            meta = Math.Max(meta, paso >= 4 ? 100 : Mez(de[paso], de[paso + 1], f));
            // sigue de cerca al avance real, sin saltos: nunca más de 55 puntos por segundo
            Avance += Math.Min(55 * dt, (meta - Avance) * Math.Min(1, dt * 5) + (paso >= 4 ? 14 * dt : 0));
            if (Avance > 99.6 && paso >= 4) { Avance = 100; Previa = juicio.Ruta; Entra(Escena.Listo, 4); Avisa(); }
        }
        if (Esc == Escena.Discos) { MueveIcono(dt); mueve |= encimaDe >= 0 || Math.Abs(ivx) + Math.Abs(ivy) > 1; }
        if (Esc == Escena.Instalando) Llueve(dt);
        if (Esc == Escena.Listo) mueve |= !Quieto && t - te < PASE;                    // (luego se queda en una foto ya revelada)
        if (Esc == Escena.Carpeta)
        {
            double q = Impide != null ? 0 : 1;                                         // si ahí no se puede, la carpeta se cierra
            if (Math.Abs(tapa - q) > 0.004) { tapa += (q - tapa) * Math.Min(1, dt * 12); mueve = true; } else tapa = q;
        }
        if (solo && telon < 0 && Esc == Escena.Carpeta && juicio.Listo)
        {
            if (Impide != null) solo = false;
            else if (t - Math.Max(te, sabido) > Dur(0.9)) Empieza();                     // (un momento para ver a qué carpeta va)
            mueve = true;
        }
        foreach (Pieza p in piezas) p.Ve += (p.Va - p.Ve) * Math.Min(1, dt * 6);
        if (telon >= 0 && t - telon > Dur(telonCierra ? 0.42 : 0.5))
        {
            telon = -1; cae = -1; mueve = true;
            if (!telonCierra) { tapa = Impide != null ? 0 : 1; Entra(Escena.Carpeta, 2.6); }
        }
        foreach (Zona z in Zonas)
        {
            double v; encima.TryGetValue(z.Id, out v);
            double q = z.R.Contains(raton) || (conTeclado && foco == z.Id) ? 1 : 0;
            if (Math.Abs(v - q) > 0.004) { encima[z.Id] = v + (q - v) * Math.Min(1, dt * 14); mueve = true; }
            else encima[z.Id] = q;
        }
        return mueve;
    }

    double Dur(double s) { return Quieto ? 0.001 : s; }

    // El icono salta al disco que se señala, como con un resorte; en reposo espera donde ya está RawFlow (o arriba)
    void MueveIcono(double dt)
    {
        encimaDe = -1;
        int casa = -1;
        for (int i = 0; i <= Discos.Count; i++)
        {
            string id = i == Discos.Count ? "otra" : "disco" + i;
            Zona z = Zonas.Find(q => q.Id == id);
            if (z != null && (conTeclado ? foco == id : z.R.Contains(raton))) encimaDe = i;
            if (i < Discos.Count && Aqui(Discos[i])) casa = i;
        }
        int a = encimaDe >= 0 ? encimaDe : casa;
        double X = a >= 0 ? Col(a).X + Col(a).Width / 2 : W - 150, Y = a >= 0 ? CY - 12 : 96;
        if (cae >= 0) return;
        if (Quieto) { ix = X; iy = Y; return; }
        for (int n = 0; n < 4; n++)                            // en pasos cortos: el resorte no se dispara si un cuadro tarda
        {
            double h = dt / 4;
            ivx += ((X - ix) * 190 - ivx * 19) * h; ix += ivx * h;
            ivy += ((Y - iy) * 190 - ivy * 15) * h; iy += ivy * h;
        }
    }

    // Mientras copia, las piezas del programa; mientras trae lo que ya había, fotos y tarjetas
    void Llueve(double dt)
    {
        const double DURA = 0.62;
        for (int i = lluvia.Count - 1; i >= 0; i--) if (t - lluvia[i].T0 > DURA) { golpe = t; lluvia.RemoveAt(i); }
        if (Quieto || t - te < 0.75 || Avance > 96 || t - ultima < (BajaIA ? 0.7 : paso == 2 ? 0.16 : 0.19)) return;
        ultima = t;
        int k = caidas++;
        int[] piezas = { 4, 5, 8, 6, 7, 5, 4, 3 }, tuyo = { 2, 1, 2, 8, 2, 3 };
        lluvia.Add(new Caida { T0 = t, N = k, X = ((k * 73) % 150) - 75, Giro = ((k * 47) % 60) - 30, Tipo = paso == 2 ? tuyo[k % tuyo.Length] : paso == 3 ? 0 : piezas[k % piezas.Length] });
    }

    void Entra(Escena e, double despiertaS) { Esc = e; te = t; foco = null; Despierta(despiertaS); }

    void Suceso(string tipo, string texto)
    {
        if (tipo == "PASO") { int n = int.Parse(texto); if (n > paso) { paso = n; tPaso = t; if (n == 2) PonFraccion(0); } }
        else if (tipo == "CORTE") { string[] c = texto.Split(' '); corte = double.Parse(c[0], CultureInfo.InvariantCulture); corte2 = c.Length > 1 ? double.Parse(c[1], CultureInfo.InvariantCulture) : 97; }
        else if (tipo == "IA") { BajaIA = texto == "1"; if (BajaIA) { tIA = t; PonFraccion(0); } }
        else if (tipo == "DETALLE") detalle = texto;
        else if (tipo == "CUENTA") { string[] c = texto.Split('\t'); eventos = int.Parse(c[0]); nfotos = int.Parse(c[1]); }
        else if (tipo == "COSA") cosas.Add(texto.Split('\t'));
        else if (tipo == "QUEDA") queda = texto;
        else if (tipo == "ARREGLO") arreglo = texto;
        else if (tipo == "PIEZAS") LasPiezas(texto);
        else if (tipo == "FIN") { if (paso < 4) { paso = 4; tPaso = t; } detalle = ""; }
        else if (tipo == "FALLO") { mensaje = texto; Entra(Escena.Error, 3.6); Avisa(); }
        else if (tipo == "NOABRE") { queda = texto; Despierta(1); }
    }

    void LasPiezas(string texto)
    {
        foreach (string x in texto.Split(','))
        {
            string[] c = x.Split('=');
            int n;
            if (c.Length != 2 || !int.TryParse(c[1], out n)) continue;
            Pieza p = piezas.Find(q => q.Nombre == c[0]);
            if (p == null) piezas.Add(p = new Pieza { Nombre = c[0], Va = -1 });
            if (n >= 1000 && p.Va >= 0 && p.Va < 1) { p.Hecha = t; lluvia.Add(new Caida { T0 = t, N = caidas++, X = 0, Giro = 20, Tipo = 0 }); }      // (acabada: cae en la carpeta)
            else if (n >= 1000 && p.Va < 0) p.Ve = 1;                                                // (ya estaba)
            p.Va = Math.Max(p.Va, n / 1000.0);
        }
    }

    // ================= Lo que se puede hacer =================
    // Primero el icono cae dentro del disco; luego el disco se abre y llena la ventana
    void Toca(int i, string carpeta, Rect desde)
    {
        if (telon >= 0) return;
        juicio = Mira(carpeta); sabido = -1;
        color = i % 3;
        origen = desde;
        cae = t;
        telon = t + Dur(0.3); telonCierra = false;
        Despierta(1);
    }

    void OtraCarpeta(Rect desde)
    {
        string c = ElegirCarpeta(juicio.Ruta ?? Previa);
        if (c == null) return;
        if (Esc == Escena.Discos) { Toca(Discos.Count, c, desde); return; }
        juicio = Mira(c); sabido = -1;
        tapa = 1;
        Entra(Escena.Carpeta, 2.6);
    }

    void Vuelve()
    {
        if (telon >= 0) return;
        if (Esc == Escena.Error) { Avance = meta = 0; origen = new Rect(M, H, W - 2 * M, 1); }
        Entra(Escena.Discos, 1);
        te = t - 5;                            // los discos ya están puestos: no vuelven a subir
        telon = t; telonCierra = true; cae = -1;
    }

    // (1-ene-2027) «Reparar» o «Seguir con la IA»: se vuelve a mirar la carpeta y, si vale, empieza solo (si no, ahí se ve por qué)
    void Repara(Rect desde)
    {
        if (telon >= 0) return;
        juicio = (Remira ?? Mira)(juicio.Ruta); sabido = -1;
        origen = desde;
        telon = t; telonCierra = false; solo = true;
        Despierta(1);
    }

    Rect boton = new Rect(440, 532, 200, 68);  // el de «Instalar»: de ahí nace la mancha
    void Empieza()
    {
        solo = false;
        if (!juicio.Listo || Impide != null) return;
        arreglo = ""; piezas.Clear();
        Avance = meta = 0; paso = 0; tPaso = t; fraccion = -1; detalle = queda = ""; eventos = nfotos = 0; BajaIA = dejada = false; cosas.Clear();
        lluvia.Clear(); caidas = 0; ultima = t;
        Entra(Escena.Instalando, 1);
        Instala(juicio.Ruta, juicio.Traer, juicio.IA);
    }

    // ================= Dibujo =================
    DrawingContext dc;
    Rect manto; double mantoR; Color mantoTinta;       // el telón o la mancha de este cuadro, y el color del texto encima

    void Texto(Letra l, string s, double px, double x, double y, Brush b)
    {
        GlyphRun r = l.Corrida(s, px, l.Ancha == 1 ? x : 0, y);
        if (r == null) return;
        if (l.Ancha != 1) dc.PushTransform(new MatrixTransform(l.Ancha, 0, 0, 1, x, 0));
        dc.DrawGlyphRun(b, r);
        if (l.Ancha != 1) dc.Pop();
    }

    void Centrado(Letra l, string s, double px, double x, double y, Brush b) { Texto(l, s, px, x - l.Ancho(s, px) / 2, y, b); }

    // Un texto que sube desde su propio renglón (como los de un telón de cine)
    void Sube(Letra l, string s, double px, double x, double y, Brush b, double a)
    {
        if (a <= 0) return;
        if (a >= 1) { Texto(l, s, px, x, y, b); return; }
        double alto = px * 1.3;
        dc.PushClip(new RectangleGeometry(new Rect(x - px, y - px, l.Ancho(s, px) + 2 * px, alto)));
        Texto(l, s, px, x, y + (1 - a) * alto, b);
        dc.Pop();
    }

    // Un texto largo en varios renglones, tan grande como quepa
    void Parrafo(string s, double px, double x, double y, double ancho, double alto, Brush b, double desde)
    {
        List<string> rs;
        for (; ; px -= 1)
        {
            rs = new List<string>();
            string r = "";
            foreach (string p in s.Split(' '))
            {
                string v = r.Length > 0 ? r + " " + p : p;
                if (r.Length > 0 && chica.Ancho(v, px) > ancho) { rs.Add(r); r = p; } else r = v;
            }
            rs.Add(r);
            if (rs.Count * px * 1.4 <= alto || px <= 11) break;
        }
        for (int i = 0; i < rs.Count; i++) Sube(chica, chica.Recorta(rs[i], px, ancho), px, x, y + i * px * 1.4, b, Sal((desde - i * 0.07) / Dur(0.6)));
    }

    void Rec(Color c, double alfa, Rect r, double radio) { if (r.Width > 0 && r.Height > 0) dc.DrawRoundedRectangle(B(c, alfa), null, r, radio, radio); }
    static Pen Pluma(Color c, double alfa, double g) { return new Pen(B(c, alfa), g) { StartLineCap = PenLineCap.Round, EndLineCap = PenLineCap.Round, LineJoin = PenLineJoin.Round }; }

    double Encima(string id) { double v; return encima.TryGetValue(id, out v) ? v : 0; }

    void Zona(string id, Rect r, Action al) { if (telon < 0) Zonas.Add(new Zona { Id = id, R = r, Al = al }); }

    void Foco(string id, Rect r, double radio, Color c)
    {
        if (!conTeclado || foco != id) return;
        r.Inflate(5, 5);
        dc.DrawRoundedRectangle(null, new Pen(B(c), 3), r, radio + 5, radio + 5);
    }

    // Un botón de pastilla. principal: mango; si no, blanco translúcido (o tinta, sobre mango)
    Rect Pastilla(string id, string s, double x, double y, double px, bool principal, Color sobre, Action al, double a = 1)
    {
        Letra l = principal ? rotulo : chica;
        double alto = Math.Round(px * 2.5), an = l.Ancho(s, px) + alto * 1.02, e = Encima(id);
        var r = new Rect(x, y, an, alto);
        dc.PushOpacity(a);
        dc.PushTransform(new TranslateTransform(0, (1 - a) * 18));
        var g = r;
        if (principal) g.Inflate(2.5 * e, 2.5 * e);
        Rec(principal ? (sobre == MANGO ? TINTA : MANGO) : sobre == MANGO ? TINTA : Colors.White, principal ? 1 : (sobre == MANGO ? 0.1 : 0.18) + 0.12 * e, g, g.Height / 2);
        Texto(l, s, px, x + (an - l.Ancho(s, px)) / 2, y + alto / 2 + px * 0.355, B(principal == (sobre == MANGO) ? Colors.White : principal || sobre == MANGO ? TINTA : Colors.White));
        Foco(id, r, alto / 2, sobre == MANGO ? TINTA : Colors.White);
        dc.Pop(); dc.Pop();
        if (a > 0.5) Zona(id, r, al);
        return r;
    }

    // Un botón redondo con dibujo. 0: volver a los discos · 1: otra carpeta
    void Redondo(string id, int dibujo, double x, double y, double d, Action al, double a, bool sobreMango = false)
    {
        Color c = sobreMango ? TINTA : Colors.White;
        double e = Encima(id);
        dc.PushOpacity(a);
        dc.DrawEllipse(B(c, (sobreMango ? 0.1 : 0.18) + 0.13 * e), null, new Point(x + d / 2, y + d / 2), d / 2 + 2 * e, d / 2 + 2 * e);
        if (dibujo == 0)
        {
            Pen p = Pluma(c, 1, 3.4);
            double cx = x + d / 2 - 2 - 3 * e, cy = y + d / 2;
            dc.DrawLine(p, new Point(cx + 4, cy - 9), new Point(cx - 5, cy));
            dc.DrawLine(p, new Point(cx - 5, cy), new Point(cx + 4, cy + 9));
        }
        else
        {
            dc.PushTransform(new MatrixTransform(0.092, 0, 0, 0.092, x + d / 2, y + d / 2 + 10));
            Rec(c, 0.55, new Rect(-150, -224, 124, 80), 26);
            Rec(c, 0.55, new Rect(-150, -198, 300, 198), 30);
            dc.DrawGeometry(B(c), null, Hoja(300, 300 + 60 * e, 150 - 34 * e, 30));
            dc.Pop();
        }
        Foco(id, new Rect(x, y, d, d), d / 2, c);
        dc.Pop();
        if (a > 0.5) Zona(id, new Rect(x, y, d, d), al);
    }

    protected override void OnRender(DrawingContext d)
    {
        dc = d;
        Zonas.Clear();
        manto = Rect.Empty;
        dc.PushTransform(new ScaleTransform(ActualWidth / W, ActualHeight / H));
        dc.PushClip(new RectangleGeometry(new Rect(0, 0, W, H)));
        if (Esc == Escena.Discos) PintaDiscos();
        else if (Esc == Escena.Carpeta) PintaCarpeta();
        else if (Esc == Escena.Instalando) PintaInstalando();
        else if (Esc == Escena.Listo) PintaListo();
        else PintaError();
        if (telon >= 0 && t >= telon)
        {
            double u = Vai((t - telon) / Dur(telonCierra ? 0.42 : 0.5));
            if (telonCierra) u = 1 - u;
            manto = Mez(origen, new Rect(0, 0, W, H), u); mantoR = Mez(26, 0, u); mantoTinta = Colors.White;
            Rec(COLORES[color], 1, manto, mantoR);
        }
        Barra();
        if (Flecha != null) PintaFlecha(Flecha.Value);
        dc.Pop(); dc.Pop();
    }

    // Arriba: qué es, y cerrar o minimizar (mientras instala, solo minimizar)
    void Barra()
    {
        if (icono != null) dc.DrawImage(A(icono, 26), new Rect(M - 2, 21, 26, 26));
        BarraDe(Esc == Escena.Discos || Esc == Escena.Listo ? TINTA : Colors.White);
        if (!manto.IsEmpty)
        {
            Color fondo = mantoTinta == TINTA ? MANGO : COLORES[color];
            dc.PushClip(new RectangleGeometry(manto, mantoR, mantoR));
            Rec(fondo, 1, new Rect(M + 28, 16, 190, 36), 0);
            Rec(fondo, 1, new Rect(W - 96, 12, 90, 44), 0);
            BarraDe(mantoTinta);
            dc.Pop();
        }
        if (Esc != Escena.Instalando) Zonas.Add(new Zona { Id = "cierra", R = Boton(0), Al = Cierra });
        Zonas.Add(new Zona { Id = "minimiza", R = Boton(Esc == Escena.Instalando ? 0 : 1), Al = Minimiza });
    }

    static Rect Boton(int i) { return new Rect(W - 48 - i * 40, 16, 36, 36); }

    void BarraDe(Color c)
    {
        Texto(chica, "RawFlow " + Equipo.Version, 14.5, M + 33, 39, B(c));
        Pen pluma = Pluma(c, 1, 1.6);
        bool instala = Esc == Escena.Instalando;
        for (int i = instala ? 1 : 0; i < 2; i++)
        {
            Rect r = Boton(instala ? 0 : i);
            string id = i == 0 ? "cierra" : "minimiza";
            Rec(c, 0.12 * Encima(id), r, 18);
            double x = r.X + 18, y = r.Y + 18;
            if (i == 0) { dc.DrawLine(pluma, new Point(x - 5, y - 5), new Point(x + 5, y + 5)); dc.DrawLine(pluma, new Point(x + 5, y - 5), new Point(x - 5, y + 5)); }
            else dc.DrawLine(pluma, new Point(x - 5.5, y + 4), new Point(x + 5.5, y + 4));
            Foco(id, r, 18, c);
        }
    }

    // ---- 1. ¿Dónde?
    const double CY = 214, CA = 378;
    Rect Col(int i)
    {
        const double hueco = 10, mas = 150;
        int n = Discos.Count;
        double an = n == 0 ? 0 : (W - 2 * M - mas - hueco * n) / n;
        return new Rect(M + i * (an + hueco), CY, i < n ? an : mas, CA);
    }

    bool Aqui(Disco d) { return Previa != null && Equipo.Igual(Path.GetPathRoot(Previa), d.Raiz); }

    void PintaDiscos()
    {
        double s = t - te;
        Rec(Colors.White, 1, new Rect(0, 0, W, H), 0);
        Sube(grande, "¿Dónde?", 87, M - 5, 141, B(TINTA), Sal((s - 0.05) / Dur(0.6)));
        int n = Discos.Count;
        for (int i = 0; i <= n; i++)
        {
            double a = Sal((s - 0.12 - i * 0.07) / Dur(0.75));
            bool otra = i == n;
            string id = otra ? "otra" : "disco" + i;
            Rect c = Col(i);
            double e = Encima(id);
            Disco disco = otra ? null : Discos[i];
            bool cabe = otra || disco.No == null;
            double hunde = telon >= 0 && !telonCierra && c == origen ? 10 * Math.Sin(Math.PI * Lim((t - cae - 0.16) / 0.2)) : 0;
            dc.PushTransform(new TranslateTransform(0, (1 - a) * (H - CY + 20) - 7 * e + hunde));
            var g = new Rect(c.X, c.Y, c.Width, c.Height + 7 * e);
            Rec(otra ? MANGO : cabe ? COLORES[i % 3] : C(0xB9BED6), 1, g, 26);
            if (otra) Mas(c, e);
            else Tanque(disco, g, i, e, Sal((s - 0.45 - i * 0.07) / Dur(1.1)));
            Foco(id, c, 26, TINTA);
            dc.Pop();
            Rect rr = c; int ii = i;
            if (a > 0.9) Zona(id, c, otra ? (Action)(() => OtraCarpeta(rr)) : () => Toca(ii, Equipo.Propone(disco.Raiz), rr));    // (también el que no cabe: ahí se dice por qué)
        }
        // el icono, que se suelta dentro del disco elegido
        double u = cae >= 0 ? Lim((t - cae) / Dur(0.26)) : 0, entra = Sal((s - 0.3) / Dur(0.5));
        double vuela = Math.Max(-22, Math.Min(22, ivx * 0.022));
        double flota = Quieto ? 0 : Math.Sin(t * 2.2) * 3;
        if (telonCierra && telon >= 0) return;
        dc.PushOpacity(entra * (1 - Lim((u - 0.75) / 0.25)));
        Cosa(0, ix, iy + flota * (1 - u) - 26 * Math.Sin(Math.PI * Lim(u * 1.6)) * (1 - u) + u * u * 210, vuela, 0.96 * entra * (1 - 0.35 * u), 0);
        dc.Pop();
    }

    // Un disco: lleno hasta donde está ocupado, con el nivel moviéndose cuando se señala
    void Tanque(Disco k, Rect r, int i, double e, double sube)
    {
        double x = r.X + 22, w = r.Width - 44;
        dc.PushClip(new RectangleGeometry(r, 26, 26));
        double lleno = k.Total > 0 ? 1 - (double)k.Libre / k.Total : 0;
        double nivel = r.Bottom - r.Height * lleno * sube, ola = (Quieto ? 0 : 2.5 + 6 * e) * (0.4 + 0.6 * sube);
        for (int capa = 0; capa < 2; capa++)
        {
            var g = new StreamGeometry();
            using (StreamGeometryContext q = g.Open())
            {
                q.BeginFigure(new Point(r.X, r.Bottom), true, true);
                for (double px = 0; px <= r.Width + 7; px += 8)
                    q.LineTo(new Point(r.X + px, nivel + capa * 7 + ola * Math.Sin(px / 34 + t * (2.6 + capa) + i * 1.7 + capa * 2)), true, false);
                q.LineTo(new Point(r.Right + 8, r.Bottom), true, false);
            }
            g.Freeze();
            dc.DrawGeometry(B(TINTA, capa == 0 ? 0.14 : 0.18), null, g);
        }
        double pl = Math.Min(165, w * 1.08);
        Texto(grande, k.Raiz.Substring(0, 1), pl, x - pl * 0.06, r.Y + 62 + pl * 0.72, B(Colors.White));
        string libre = Equipo.Tamano(k.Libre);
        double p = Math.Min(31, 31 * w / Math.Max(w, rotulo.Ancho(libre, 31)));
        Texto(rotulo, libre, p, x - 1, r.Y + CA - 28, B(Colors.White));
        dc.Pop();
    }

    // «Otra carpeta»: el + gira y se vuelve una carpeta
    void Mas(Rect r, double e)
    {
        double L = 62, cx = r.X + r.Width / 2, cy = r.Y + r.Height / 2, v = Vai(e);
        Pen p = Pluma(TINTA, 1 - v, 11);
        dc.PushTransform(new RotateTransform(90 * v, cx, cy));
        dc.DrawLine(p, new Point(cx - L / 2, cy), new Point(cx + L / 2, cy));
        dc.DrawLine(p, new Point(cx, cy - L / 2), new Point(cx, cy + L / 2));
        dc.Pop();
        if (v > 0.01) { dc.PushOpacity(v); LaCarpeta(cx, cy + 42, 0.3 * (0.7 + 0.3 * v), e, 0, null, TINTA, false); dc.Pop(); }
    }

    // ================= Piezas =================
    // Trapecio con esquinas redondas, con el centro de la base en (0, 0)
    static Geometry Hoja(double abajo, double arriba, double alto, double rad)
    {
        var g = new StreamGeometry();
        using (StreamGeometryContext q = g.Open())
        {
            double a = abajo / 2, b = arriba / 2, i = (b - a) * rad / alto;
            q.BeginFigure(new Point(-a + rad, 0), true, true);
            q.QuadraticBezierTo(new Point(-a, 0), new Point(-a - i, -rad), true, false);
            q.LineTo(new Point(-b + i, -alto + rad), true, false);
            q.QuadraticBezierTo(new Point(-b, -alto), new Point(-b + rad, -alto), true, false);
            q.LineTo(new Point(b - rad, -alto), true, false);
            q.QuadraticBezierTo(new Point(b, -alto), new Point(b - i, -alto + rad), true, false);
            q.LineTo(new Point(a + i, -rad), true, false);
            q.QuadraticBezierTo(new Point(a, 0), new Point(a - rad, 0), true, false);
        }
        g.Freeze();
        return g;
    }

    // Una tarjeta de memoria, con su esquina cortada
    static readonly Geometry TARJETA = Geometry.Parse("M-28,-56 L14,-56 Q22,-56 27,-51 L37,-40 Q42,-35 42,-27 L42,42 Q42,56 28,56 L-28,56 Q-42,56 -42,42 L-42,-42 Q-42,-56 -28,-56 Z");
    static readonly Geometry ASPA = Geometry.Parse("M13,-7.5 L13,7.5 L0,27 A27,27 0 0 0 23.4,13.5 Z");

    // La carpeta: (cx, cy) es el centro de su base. «dentro» dibuja lo que queda entre el fondo y la tapa
    void LaCarpeta(double cx, double cy, double k, double abre, double aplasta, Action dentro, Color tapaC, bool conIcono)
    {
        Color fondo = tapaC == TINTA ? C(0x3B4270) : TENUES[color];
        if (dentro != null) dc.DrawEllipse(B(TINTA, 0.13), null, new Point(cx, cy + 5), 158 * k * (1 + aplasta), 13 * k);
        dc.PushTransform(new MatrixTransform(k * (1 + aplasta * 0.7), 0, 0, k * (1 - aplasta), cx, cy));
        Rec(fondo, 1, new Rect(-150, -224, 124, 80), 20);
        Rec(fondo, 1, new Rect(-150, -198, 300, 198), 22);
        if (dentro != null) dentro();
        dc.DrawGeometry(B(tapaC), null, Hoja(300, 300 + 34 * abre, 168 - 40 * abre, 24));
        if (conIcono && icono != null) dc.DrawImage(A(icono, 56 * k), new Rect(-28, -112 + 26 * abre, 56, 56 - 7 * abre));
        dc.Pop();
    }

    // 0 el programa · 1 una tarjeta de memoria · 2 una foto · 3 los ajustes · 4 a 7 piezas · 8 un diafragma
    void Cosa(int tipo, double x, double y, double giro, double k, int n)
    {
        dc.PushTransform(new MatrixTransform(Matrix.Identity.Girado(giro, k, x, y)));
        Color otro = COLORES[(color + 1 + n % 2) % 3];
        if (tipo == 0)
        {
            for (int i = 6; i > 0; i--) Rec(TINTA, 0.022, new Rect(-42 - i * 1.6, -42 - i * 1.6 + 5, 84 + i * 3.2, 84 + i * 3.2), 20 + i * 1.6);
            if (icono != null) dc.DrawImage(A(icono, 92 * LK), new Rect(-46, -46, 92, 92));
        }
        else if (tipo == 1)
        {
            dc.DrawGeometry(B(otro), null, TARJETA);
            for (int i = 0; i < 4; i++) Rec(MANGO, 1, new Rect(-31 + i * 13, -47, 8, 17), 3);
            Centrado(rotulo, "RAW", 24, 0, 11, B(Colors.White));
            Rec(Colors.White, 0.3, new Rect(-28, 32, 56, 8), 4);
            Rec(MANGO, 1, new Rect(-28, 32, 18 + (n * 13) % 38, 8), 4);
        }
        else if (tipo == 2)
        {
            Rec(TINTA, 0.05, new Rect(-50, -62, 104, 132), 8);
            Rec(Colors.White, 1, new Rect(-49, -65, 98, 130), 7);
            if (fotos.Length > 0) dc.DrawImage(A(fotos[n % fotos.Length].Chica, 82 * LK), new Rect(-41, -57, 82, 94));
        }
        else if (tipo == 3)
        {
            Rec(MANGO, 1, new Rect(-28, -63, 80, 108), 9);
            Rec(Colors.White, 1, new Rect(-40, -54, 80, 108), 9);
            Rec(TINTA, 0.85, new Rect(-27, -39, 32, 9), 4.5);
            for (int i = 0; i < 3; i++)
            {
                double yy = -12 + i * 22, v = -25 + 50 * ((0.25 + i * 0.37 + n * 0.13) % 1);
                Rec(TINTA, 0.15, new Rect(-27, yy - 3, 54, 6), 3);
                Rec(COLORES[i], 1, new Rect(-27, yy - 3, v + 27, 6), 3);
                dc.DrawEllipse(B(COLORES[i]), null, new Point(v, yy), 7.5, 7.5);
                dc.DrawEllipse(Brushes.White, null, new Point(v, yy), 3.2, 3.2);
            }
        }
        else if (tipo == 4) Rec(otro, 1, new Rect(-24, -24, 48, 48), 13);
        else if (tipo == 5) dc.DrawEllipse(Brushes.White, null, new Point(0, 0), 23, 23);
        else if (tipo == 6) Rec(TINTA, 1, new Rect(-30, -13, 60, 26), 13);
        else if (tipo == 7) { dc.PushTransform(new RotateTransform(90)); dc.DrawGeometry(B(otro), null, Hoja(56, 14, 46, 6)); dc.Pop(); }
        else
        {
            dc.DrawEllipse(B(MANGO), null, new Point(0, 0), 36, 36);
            dc.DrawEllipse(B(TINTA), null, new Point(0, 0), 28, 28);
            for (int i = 0; i < 6; i++) { dc.PushTransform(new RotateTransform(60 * i)); dc.DrawGeometry(B(C(i % 2 == 0 ? 0x3A4270u : 0x4A527Fu)), null, ASPA); dc.Pop(); }
        }
        dc.Pop();
    }

    // Lo que asoma de la carpeta: cada cosa cae a su tiempo y se queda ahí
    static readonly double[,] ASOMA = { { -92, -190, -14 }, { -31, -214, -5 }, { 38, -216, 6 }, { 98, -190, 15 } };
    void Abanico(double s, double techo)
    {
        for (int i = 0; i < 4; i++)
        {
            double u = Quieto ? 1 : Lim((s - 0.25 - i * 0.24) / 0.44);
            if (u <= 0) continue;
            double y = Mez(techo, ASOMA[i, 1], u * u), d = Math.Max(0, s - 0.69 - i * 0.24);              // cae cada vez más rápido y bota
            double bota = Quieto ? 0 : 16 * Math.Exp(-7 * d) * Math.Sin(22 * d);
            Cosa(i, ASOMA[i, 0], y - bota, Mez(ASOMA[i, 2] * 4 + 20, ASOMA[i, 2], Sal(u)), 1, i == 2 ? 0 : i);
        }
    }

    double Aplasta(double s)
    {
        double a = 0;
        if (Quieto) return 0;
        for (int i = 0; i < 4; i++) { double d = s - 0.69 - i * 0.24; if (d > 0) a += 0.07 * Math.Exp(-9 * d) * Math.Cos(24 * d); }
        return a;
    }

    // ---- 2. La carpeta
    const double KX = W / 2, KY = 428, KK = 1.24;               // dónde está la carpeta aquí…
    const double LX = 838, LY = 586, LK = 1.2;                  // …y mientras se instala

    void PintaCarpeta()
    {
        double s = t - te;
        string no = Impide, ruta = rotulo.Recorta(juicio.Ruta ?? "", 25, W - 2 * M);
        Rec(COLORES[color], 1, new Rect(0, 0, W, H), 0);
        double llega = Quieto ? 1 : 1 - Math.Exp(-7 * s) * Math.Cos(9 * s), d = Math.Max(0, s - 0.5);
        double niega = no != null && !Quieto ? 13 * Math.Exp(-5 * d) * Math.Sin(34 * d) : 0;
        LaCarpeta(KX + niega, KY + (1 - llega) * 260, KK, tapa * (1 - 0.35 * Encima("instala")), no != null ? 0 : Aplasta(s), () => { if (no == null) Abanico(s, -480); }, Colors.White, true);
        double b = Sal((s - (no != null ? 0.25 : 0.7)) / Dur(0.5)), an = rotulo.Ancho(ruta, 25), x = KX - an / 2;
        Sube(rotulo, ruta, 25, x, 491, B(Colors.White), b);
        Rec(Colors.White, 0.35 + 0.65 * Encima("ruta"), new Rect(x, 501, an * b, 2), 1);
        if (b > 0.5) Zona("ruta", new Rect(x - 10, 462, an + 20, 46), () => OtraCarpeta(Rect.Empty));
        if (no != null)
        {
            double p = 18;
            while (chica.Ancho(no, p) > W - 2 * M && p > 11) p -= 0.5;
            Centrado(chica, no, p, KX, 545, B(MANGO, b));
            Redondo("vuelve", 0, KX - 62, 566, 56, Vuelve, b);
            Redondo("cambia", 1, KX + 6, 566, 56, () => OtraCarpeta(Rect.Empty), b);
            return;
        }
        if (solo) return;                                                        // (reparando: va a empezar él solo)
        b = juicio.Listo ? Math.Min(b, Sal((t - sabido) / Dur(0.5))) : 0;       // (si aún se está pesando lo que habría que traer, esperan)
        int v = Equipo.Compara(Equipo.Version, Equipo.VersionPrevia);
        string que = juicio.Muda ? "Mudar" : !juicio.Aqui ? "Instalar" : v > 0 ? "Actualizar" : v < 0 ? "Volver a la " + Equipo.Version : "Reinstalar";
        double ab = rotulo.Ancho(que, 26) + 65 * 1.02;
        boton = Pastilla("instala", que, KX - ab / 2, 533, 26, true, COLORES[color], Empieza, b);
        Redondo("vuelve", 0, boton.X - 68, 537.5, 56, Vuelve, b);
        Redondo("cambia", 1, boton.Right + 12, 537.5, 56, () => OtraCarpeta(Rect.Empty), b);
        string avisa = Abierta ? "RawFlow está abierto: se cerrará al empezar." : juicio.Aviso;
        if (avisa == null) return;
        double pa = 15;
        while (chica.Ancho(avisa, pa) > W - 2 * M && pa > 10) pa -= 0.5;
        Centrado(chica, avisa, pa, KX, 625, !Abierta && juicio.Justo ? B(MANGO, b) : B(Colors.White, 0.92 * b));
    }

    // ---- 3. Instalando: la mancha mango cruza la ventana, el número cambia de color al tocarla y todo llueve en la carpeta
    void PintaInstalando()
    {
        double s = t - te, u = Vai(s / Dur(0.65));
        Rec(COLORES[color], 1, new Rect(0, 0, W, H), 0);
        Rect m = Mez(boton, new Rect(0, 0, Math.Max(Avance / 100 * W, 12), H), u);
        double radio = Mez(boton.Height / 2, 0, u), entra = Sal((s - 0.35) / Dur(0.6));
        Numero(((int)Math.Floor(Avance)).ToString(), Colors.White, entra);
        PintaPiezas(Colors.White, COLORES[color]);
        manto = m; mantoR = radio; mantoTinta = TINTA;
        Rec(MANGO, 1, m, radio);
        dc.PushClip(new RectangleGeometry(m, radio, radio));
        Numero(((int)Math.Floor(Avance)).ToString(), TINTA, entra);
        PintaPiezas(TINTA, MANGO);
        dc.Pop();
        double d = t - golpe, rebote = Quieto || d < 0 ? 0 : 0.045 * Math.Exp(-9 * d) * Math.Cos(22 * d);
        LaCarpeta(Mez(KX, LX, u), Mez(KY, LY, u), Mez(KK, LK, u), 1, rebote, delegate
        {
            foreach (Caida c in lluvia)
            {
                double q = Lim((t - c.T0) / 0.62);
                Cosa(c.Tipo, c.X * (1 - 0.35 * q), Mez(-LY / LK - 90, -150, q * q), c.Giro * (1 - q) * 3, c.Tipo < 4 ? 0.86 : 1, c.N);
            }
            Abanico(9, 0);
        }, Colors.White, true);
        // la IA son muchos minutos: se puede dejar para otro día (RawFlow ya funciona sin ella)
        if (BajaIA && !dejada) Pastilla("luego", "Dejarla para después", M, 512, 17, true, MANGO, DejaIA, Sal((t - tIA - 1) / Dur(0.5)));
    }

    // (1-ene-2027) De qué está hecha la IA y cómo va cada parte: un aro que se cierra y, al acabar, su ✓
    void PintaPiezas(Color c, Color fondo)
    {
        if (!BajaIA || piezas.Count == 0) return;
        double x = M;
        for (int i = 0; i < piezas.Count; i++)
        {
            Pieza p = piezas[i];
            double entra = Sal((t - tIA - 0.25 - i * 0.07) / Dur(0.55)), an = 46 + chica.Ancho(p.Nombre, 15.5) + 17, h = t - p.Hecha;
            if (entra > 0)
            {
                bool hecha = p.Va >= 1, va = !hecha && p.Va > 0;
                double salta = Quieto || h > 1.2 ? 0 : 0.16 * Math.Exp(-5 * h) * Math.Cos(13 * h);
                dc.PushOpacity(entra);
                dc.PushTransform(new MatrixTransform(1 + salta, 0, 0, 1 + salta, -salta * (x + an / 2), -salta * 110 + (1 - entra) * -26));
                Rec(c, hecha ? 0.2 : va ? 0.16 : 0.08, new Rect(x, 90, an, 40), 20);
                var o = new Point(x + 23, 110);
                if (hecha)
                {
                    double k = Quieto ? 1 : Sal(h / 0.35);
                    dc.DrawEllipse(B(c), null, o, 9.5 * k, 9.5 * k);
                    Pen q = Pluma(fondo, 1, 2.3);
                    dc.DrawLine(q, new Point(o.X - 4.2, o.Y + 0.3), new Point(o.X - 1.1, o.Y + 3.3));
                    if (k > 0.5) dc.DrawLine(q, new Point(o.X - 1.1, o.Y + 3.3), new Point(o.X + 4.4, o.Y - 3.2));
                }
                else
                {
                    dc.DrawEllipse(null, Pluma(c, 0.3, 3), o, 8, 8);
                    if (p.Ve > 0.004) Arco(o, 8, p.Ve, Pluma(c, 1, 3));
                }
                Texto(chica, p.Nombre, 15.5, x + 42, 115.5, B(c, hecha || va ? 1 : 0.6));
                dc.Pop(); dc.Pop();
            }
            x += an + 8;
        }
    }

    void Arco(Point o, double r, double f, Pen p)
    {
        f = Math.Min(0.9999, f);
        double a = 2 * Math.PI * f;
        var g = new StreamGeometry();
        using (StreamGeometryContext x = g.Open())
        {
            x.BeginFigure(new Point(o.X, o.Y - r), false, false);
            x.ArcTo(new Point(o.X + r * Math.Sin(a), o.Y - r * Math.Cos(a)), new Size(r, r), 0, f > 0.5, SweepDirection.Clockwise, true, true);
        }
        g.Freeze();
        dc.DrawGeometry(null, p, g);
    }

    public void DejaIA()
    {
        if (!BajaIA || dejada) return;
        dejada = true;
        Luego();
    }

    // El número, y debajo cuánto lleva traído (solo si trae mucho: tarda unos minutos)
    void Numero(string n, Color c, double entra)
    {
        Sube(cifras, n, 264, M - 12, 416, B(c), entra);
        if (detalle.Length > 0) Texto(chica, detalle, 19, M, BajaIA ? 482 : 572, B(c, 0.85));
    }

    // ---- 4. Listo.
    const double FW = 230, FH = 296, VUELTA = 4.1, PASE = 0.45 + 0.9 + 14 * VUELTA + 2;
    void PintaListo()
    {
        const double PAUSA = 0.45;                                  // el 100 se queda un momento a la vista
        double s = t - te - PAUSA, asi = Math.Max(0, s);
        Rec(MANGO, 1, new Rect(0, 0, W, H), 0);
        double g = Quieto ? 1 : 1 - Math.Exp(-5 * asi) * Math.Cos(8.5 * asi);
        double salta = Quieto ? 0 : 0.09 * Math.Exp(-7 * asi) * Math.Sin(20 * asi);
        LaCarpeta(LX, LY, LK, 1, salta, delegate
        {
            Abanico(9, 0);
            if (asi <= 0 || fotos.Length == 0) return;
            const double an = FW + 18, al = FH + 18;                  // la foto sale de la carpeta, todavía en RAW, y se revela
            dc.PushTransform(new MatrixTransform(Matrix.Identity.Girado(4.5 * g, 1, 4, Mez(-60, -274, g))));
            for (int i = 7; i > 0; i--) Rec(TINTA, 0.026, new Rect(-an / 2 - i * 2, -al / 2 - i * 2 + 7, an + i * 4, al + i * 4), 8 + i * 2);
            Rec(Colors.White, 1, new Rect(-an / 2, -al / 2, an, al), 8);
            Revelado(asi, new Rect(-FW / 2, -FH / 2, FW, FH));
            dc.Pop();
        }, Colors.White, true);
        if (!Quieto && asi > 0 && asi < 2.4)
            for (int i = 0; i < 26; i++)                              // y saltan las piezas
            {
                double v = 330 + (i * i * 61 + i * 173) % 720, ang = (-90 + ((i * i * 29 + i * 71) % 130 - 65)) * Math.PI / 180;
                double x = LX + Math.Cos(ang) * v * asi * 0.9, y = LY - 220 + Math.Sin(ang) * v * asi + 620 * asi * asi;
                if (y < H + 60) Cosa(4 + i % 4, x, y, (i % 2 == 0 ? 1 : -1) * 260 * asi + i * 31, 0.42 + (i % 3) * 0.1, i);
            }
        if (s < 0.4)                                                  // el 100 se va, una cifra detrás de otra
        {
            dc.PushClip(new RectangleGeometry(new Rect(0, 206, 660, 222)));
            for (int i = 0; i < 3; i++)
            {
                double x = M - 12 + (i > 0 ? cifras.Ancho("100".Substring(0, i), 264) + cifras.Hueco(264) : 0);
                Texto(cifras, "100".Substring(i, 1), 264, x, 416 - 240 * Vai((s + 0.25 - i * 0.06) / Dur(0.5)), B(TINTA));
            }
            dc.Pop();
        }
        bool mal = cosas.Exists(c => c[0] == "mal");
        Sube(grande, mal ? "Casi." : "Listo.", 156, M - 11, cosas.Count > 0 ? 226 : 262, B(TINTA), Sal((s - 0.28) / Dur(0.7)));
        double px = M;
        if (cosas.Count > 0) Repaso(s - 0.75);
        else if (eventos > 0) px = Ficha(eventos, eventos == 1 ? "evento" : "eventos", true, px, s - 0.75);
        if (nfotos > 0 && cosas.Count == 0) Ficha(nfotos, nfotos == 1 ? "foto" : "fotos", false, px, s - 0.95);
        double b = Sal((s - 1.05) / Dur(0.5));
        if (queda.Length > 0) Parrafo(queda, 15, M, cosas.Count > 0 ? 480 : eventos > 0 ? 462 : 372, 540, 46, B(TINTA), s - 1.05);
        // algo no quedó bien: lo primero es repararlo; si solo falta la IA, abrir, y la descarga al lado
        bool roto = arreglo == "repara";
        Action abre = () => Abre(Equipo.Programa(juicio.Ruta) + "\\RawFlow.exe");
        Rect r1 = Rect.Empty, r2 = Rect.Empty;
        if (roto) r1 = Pastilla("repara", "Reparar", M, 526, 26, true, MANGO, () => Repara(r1), b);
        Rect q = roto ? Pastilla("abre", "Abrir así", r1.Right + 12, 537.5, 17, false, MANGO, abre, b) : Pastilla("abre", "Abrir", M, 526, 26, true, MANGO, abre, b);
        if (arreglo == "ia") q = r2 = Pastilla("repara", "Seguir con la IA", q.Right + 12, 537.5, 17, false, MANGO, () => Repara(r2), b);
        Redondo("ver", 1, q.Right + 12, 530.5, 56, () => Abre(juicio.Ruta), b, true);
    }

    // Lo que se ha comprobado, en renglones que entran uno tras otro: las IA van juntas; lo que no esté bien, con su nombre
    static readonly string[] MODELOS = { "CLIP", "SigLIP2 caras", "SigLIP2 ojos", "DINOv2", "Gemma 4" };
    void Repaso(double s)
    {
        var r = new List<string[]>();
        var bien = new List<string>();
        int nIA = 0, iIA = -1;
        foreach (string[] c in cosas)
        {
            if (Array.IndexOf(MODELOS, c[1]) >= 0)
            {
                nIA++;
                if (iIA < 0) { iIA = r.Count; r.Add(null); }
                if (c[0] == "ok") { string n = c[1].Split(' ')[0]; if (!bien.Contains(n)) bien.Add(n); nIA--; }
                continue;
            }
            if (c[1] == "La Selección" && c[0] == "ok") continue;                                    // (va dentro de «El programa»)
            r.Add(new[] { c[0], c[1] == "Todo en su carpeta" && c[0] == "ok" ? "Todo en " + c[2] : c[1] == "Los programas que usa" ? (c[0] == "ok" ? "Tus programas, todos puestos" : "Programas: " + c[2]) :
                c[0] == "ok" && c[1] != "La IA mira una foto" ? c[1] : c[1] + ": " + c[2] });
        }
        if (iIA >= 0) r[iIA] = new[] { nIA > 0 ? "mal" : "ok", "La IA: " + (bien.Count > 0 ? string.Join(" · ", bien.ToArray().Length > 0 ? bien.ToArray() : new string[0]) : "ninguna") + (nIA > 0 ? " (falta" + (nIA > 1 ? "n " : " ") + nIA + ")" : "") };
        if (eventos > 0) r.Add(new[] { "ok", eventos + (eventos == 1 ? " evento y " : " eventos y ") + Miles(nfotos) + " fotos, contigo" });
        for (int i = 0; i < r.Count && i < 7; i++)
        {
            double a = Sal((s - i * 0.09) / Dur(0.45)), y = 278 + i * 27;
            if (a <= 0) continue;
            dc.PushOpacity(a);
            dc.PushTransform(new TranslateTransform((1 - a) * -14, 0));
            bool ok = r[i][0] == "ok", no = r[i][0] == "mal";
            dc.DrawEllipse(B(ok ? VERDE : no ? ROSA : TINTA, ok || no ? 1 : 0.28), null, new Point(M + 9, y - 6), 9, 9);
            Pen p = Pluma(Colors.White, 1, 2.2);
            if (ok) { dc.DrawLine(p, new Point(M + 4.8, y - 5.8), new Point(M + 7.9, y - 2.8)); dc.DrawLine(p, new Point(M + 7.9, y - 2.8), new Point(M + 13.4, y - 9.2)); }
            else if (no) { dc.DrawLine(p, new Point(M + 5.8, y - 9.2), new Point(M + 12.2, y - 2.8)); dc.DrawLine(p, new Point(M + 12.2, y - 9.2), new Point(M + 5.8, y - 2.8)); }
            else dc.DrawLine(p, new Point(M + 5.2, y - 6), new Point(M + 12.8, y - 6));
            Texto(chica, chica.Recorta(r[i][1], 16.5, 545), 16.5, M + 30, y, B(TINTA));
            dc.Pop(); dc.Pop();
        }
    }

    // De RAW a entregada: a la izquierda del corte, la foto final; a la derecha, como salió de la cámara. Al llegar al borde vuelve y trae la siguiente
    void Revelado(double s, Rect r)
    {
        double v = Math.Max(0, s - 0.9), u;
        int n = (int)Math.Floor(v / VUELTA);
        double q = v - n * VUELTA;
        if (Quieto) { n = 0; q = 2; }
        bool vuelve = q > 2.8;
        u = vuelve ? 1 - Vai((q - 2.8) / 0.9) : Vai(q / 1.1);
        Foto a = fotos[n % fotos.Length], b = fotos[(vuelve ? n + 1 : n) % fotos.Length];
        double x = r.X + r.Width * u;
        dc.DrawImage(A(b.Cruda, FW * LK), r);
        dc.PushClip(new RectangleGeometry(new Rect(x, r.Y, r.Right - x, r.Height)));
        Rec(TINTA, 0.72, new Rect(r.Right - 66, r.Bottom - 38, 54, 26), 13);
        Centrado(rotulo, "RAW", 13, r.Right - 39, r.Bottom - 20.3, Brushes.White);
        dc.Pop();
        dc.PushClip(new RectangleGeometry(new Rect(r.X, r.Y, r.Width * u, r.Height)));
        dc.DrawImage(A(a.Final, FW * LK), r);
        dc.Pop();
        if (u < 0.002 || u > 0.998) return;
        double cy = r.Y + r.Height / 2;
        Rec(Colors.White, 1, new Rect(x - 1.5, r.Y, 3, r.Height), 0);
        dc.DrawEllipse(Brushes.White, null, new Point(x, cy), 15, 15);
        Pen p = Pluma(TINTA, 1, 2.6);
        for (int k = -1; k <= 1; k += 2) { dc.DrawLine(p, new Point(x + 4 * k, cy - 4.5), new Point(x + 8.5 * k, cy)); dc.DrawLine(p, new Point(x + 8.5 * k, cy), new Point(x + 4 * k, cy + 4.5)); }
    }

    // Una ficha que sube contando
    double Ficha(int total, string que, bool rosa, double x, double s)
    {
        double a = Quieto ? 1 : Lim(s / 0.5), g = Quieto ? 1 : s <= 0 ? 0 : 1 - Math.Exp(-7 * s) * Math.Cos(10 * s);
        string n = Miles((int)Math.Round(total * Sal(s / Dur(1.1))));
        double an = Math.Max(chica.Ancho(que, 14) + 36, Math.Max(118, rotulo.Ancho(Miles(total), 48) + 42));
        if (a > 0)
        {
            dc.PushOpacity(a);
            dc.PushTransform(new MatrixTransform(Matrix.Identity.Girado((rosa ? -3 : 3) * (1 - g), 0.7 + 0.3 * g, x + an / 2, 366 + 40 * (1 - g))));
            Rec(rosa ? ROSA : Colors.White, 1, new Rect(-an / 2, -56, an, 112), 20);
            Centrado(rotulo, n, 48, 0, 8, B(rosa ? Colors.White : TINTA));
            Centrado(chica, que, 14, 0, 36, B(rosa ? Colors.White : TINTA));
            dc.Pop(); dc.Pop();
        }
        return x + an + 12;
    }

    static string Miles(int n) { return n.ToString("#,0", CultureInfo.InvariantCulture); }

    // ---- 5. No se pudo: la mancha se devuelve, lo de la carpeta sale volando y cae, y la carpeta se cierra diciendo que no
    static readonly double[,] VUELAN = { { -330, 900, -230 }, { -95, 1040, 170 }, { 120, 1090, -190 }, { 250, 980, 210 } };
    void PintaError()
    {
        double s = t - te, d = Math.Max(0, s - 0.35);
        Rec(COLORES[color], 1, new Rect(0, 0, W, H), 0);
        double q = Avance / 100 * W * (1 - Vai(s / Dur(0.55)));
        if (q > 1) { manto = new Rect(0, 0, q, H); mantoR = 0; mantoTinta = TINTA; Rec(MANGO, 1, manto, 0); }
        Sube(grande, "No se", 110, M - 7, 226, B(Colors.White), Sal((s - 0.5) / Dur(0.6)));
        Sube(grande, "pudo.", 110, M - 7, 334, B(Colors.White), Sal((s - 0.58) / Dur(0.6)));
        Parrafo(mensaje, 20, M, 390, 572, 118, B(Colors.White), s - 0.8);
        LaCarpeta(LX + (Quieto ? 0 : 15 * Math.Exp(-4 * d) * Math.Sin(30 * d)), LY, LK, 1 - Sal((s - 0.15) / Dur(0.45)), 0, delegate
        {
            if (Quieto || s > 2.6) return;
            for (int i = 0; i < 4; i++)
            {
                double y = ASOMA[i, 1] - VUELAN[i, 1] * s + 760 * s * s;
                if (y < 130) Cosa(i, ASOMA[i, 0] + VUELAN[i, 0] * s, y, ASOMA[i, 2] + VUELAN[i, 2] * s, 1, i == 2 ? 0 : i);
            }
        }, Colors.White, true);
        double b = Sal((s - 1.1) / Dur(0.5));
        Rect r = Pastilla("vuelve", "Otro disco", M, 526, 26, true, COLORES[color], Vuelve, b);
        r = Pastilla("otravez", "Otra vez", r.Right + 12, 537.5, 17, false, COLORES[color], Empieza, b);
        Pastilla("copia", t - copiado < 2 ? "Copiado" : "Copiar detalles", r.Right + 10, 537.5, 17, false, COLORES[color], () => { Copia(mensaje); copiado = t; Despierta(2.2); }, b);
    }

    void PintaFlecha(Point p)
    {
        double e = 1 - 0.14 * Pulsado;
        if (Pulsado > 0) dc.DrawEllipse(B(TINTA, 0.16 * Pulsado), null, p, 26 * Pulsado, 26 * Pulsado);
        dc.PushTransform(new TranslateTransform(p.X, p.Y));
        dc.PushTransform(new ScaleTransform(1.25 * e, 1.25 * e));
        dc.DrawGeometry(Brushes.White, new Pen(B(TINTA), 1.5) { LineJoin = PenLineJoin.Round }, Geometry.Parse("M0,0 L0,19 L4.6,15 L7.6,21.6 L11,20 L8.1,13.7 L14,13.4 Z"));
        dc.Pop(); dc.Pop();
    }

    // ================= Ratón y teclado =================
    public Zona En(Point p) { for (int i = Zonas.Count - 1; i >= 0; i--) if (Zonas[i].R.Contains(p)) return Zonas[i]; return null; }
    public void Raton(Point p) { raton = p; conTeclado = false; Despierta(0.05); }
    public Point Centro(string id) { Zona z = Zonas.Find(x => x.Id == id); return z == null ? new Point(-1, -1) : new Point(z.R.X + z.R.Width * 0.5, z.R.Y + z.R.Height * 0.55); }

    Point Punto(MouseEventArgs e) { Point p = e.GetPosition(this); return new Point(p.X * W / ActualWidth, p.Y * H / ActualHeight); }

    protected override void OnMouseMove(MouseEventArgs e)
    {
        Raton(Punto(e));
        Cursor = En(raton) != null ? Cursors.Hand : Cursors.Arrow;
    }

    protected override void OnMouseLeave(MouseEventArgs e) { raton = new Point(-1, -1); Despierta(0.05); }

    Zona apretada;
    protected override void OnMouseLeftButtonDown(MouseButtonEventArgs e)
    {
        Raton(Punto(e));
        apretada = En(raton);
        if (apretada == null) { Window v = Window.GetWindow(this); if (v != null) v.DragMove(); }
        else CaptureMouse();
    }

    protected override void OnMouseLeftButtonUp(MouseButtonEventArgs e)
    {
        ReleaseMouseCapture();
        Zona z = En(Punto(e)), a = apretada;
        apretada = null;
        if (z != null && a != null && z.Id == a.Id) z.Al();
    }

    public void Tecla(Key k, bool atras)
    {
        Despierta(0.1);
        if (k == Key.Escape)
        {
            if (Esc == Escena.Carpeta || Esc == Escena.Error) Vuelve();
            else if (Esc != Escena.Instalando) Cierra();
            return;
        }
        if (telon >= 0 || Zonas.Count == 0) return;
        if (k == Key.Left || k == Key.Up) { k = Key.Tab; atras = true; }
        else if (k == Key.Right || k == Key.Down) { k = Key.Tab; atras = false; }
        int i = Zonas.FindIndex(z => z.Id == foco);
        if (k == Key.Tab)
        {
            conTeclado = true;
            i = i < 0 ? (atras ? Zonas.Count - 1 : 0) : (i + (atras ? -1 : 1) + Zonas.Count) % Zonas.Count;
            foco = Zonas[i].Id;
        }
        else if (k == Key.Enter || k == Key.Space)
        {
            int casa = Discos.FindIndex(Aqui);
            Zona z = i >= 0 ? Zonas[i] : Zonas.Find(x => x.Id == "instala" || x.Id == (arreglo == "repara" ? "repara" : "abre") || x.Id == "otravez" || x.Id == "disco" + casa);
            if (z != null) z.Al();
        }
    }
}

// ---------------------------------------------------------------------------------------------------------- la ventana
class Ventana : Window
{
    readonly Lienzo l = new Lienzo();
    readonly Stopwatch reloj = Stopwatch.StartNew();
    double visto;
    string tecnico = "";
    public bool Hecha;                          // ya quedó instalado: pase lo que pase, no hace falta el asistente de siempre

    [DllImport("dwmapi.dll")] static extern int DwmSetWindowAttribute(IntPtr h, int atributo, ref int valor, int tam);
    [DllImport("user32.dll")] static extern bool FlashWindow(IntPtr h, bool si);

    public Ventana()
    {
        Title = "Instalar " + Equipo.Nombre;
        WindowStyle = WindowStyle.None;
        ResizeMode = ResizeMode.CanMinimize;
        WindowStartupLocation = WindowStartupLocation.CenterScreen;
        Background = Brushes.White;
        UseLayoutRounding = true;
        TaskbarItemInfo = new TaskbarItemInfo();
        double k = Math.Min(1.15, Math.Min(SystemParameters.WorkArea.Width * 0.94 / Lienzo.W, SystemParameters.WorkArea.Height * 0.9 / Lienzo.H));
        Width = Lienzo.W * k;
        Height = Lienzo.H * k;
        Content = l;
        Icon = l.ElIcono;
        l.Quieto = !SystemParameters.ClientAreaAnimation;
        l.Discos = Equipo.Discos();
        l.Previa = Equipo.Previa;
        l.Mira = c => { var j = new Juicio { Ruta = c }; Aparte(() => { Equipo.Mira(c, j); }); return j; };
        l.Remira = c => { var j = new Juicio { Ruta = c }; Aparte(() => { Equipo.Lee(); Equipo.Pesa(); Equipo.Mira(c, j); }); return j; };
        l.ElegirCarpeta = c => Elegir.Carpeta(new WindowInteropHelper(this).Handle, c);
        l.Instala = Instala;
        l.Abre = Abre;
        l.Copia = m => { try { Clipboard.SetText("RawFlow " + Equipo.Version + " (antes " + (Equipo.VersionPrevia ?? "nada") + ")\r\n" + m + "\r\n\r\n" + tecnico); } catch { } };
        l.Cierra = Close;
        l.Minimiza = () => WindowState = WindowState.Minimized;
        l.Avisa = () => { if (!IsActive) FlashWindow(new WindowInteropHelper(this).Handle, true); };
        Aparte(l.LeeFotos);
        Aparte(() => { Equipo.Pesa(); Equipo.MiraSitio(l.Discos); });
        Aparte(Vigila);
        CompositionTarget.Rendering += delegate { Cuadro(); };
        // minimizada no se dibuja, pero el número tiene que seguir (se ve en la barra de tareas) y llegar al final
        var pulso = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(250) };
        pulso.Tick += delegate
        {
            if (reloj.Elapsed.TotalSeconds - visto > 0.2) Cuadro();
            TaskbarItemInfo.ProgressState = l.Esc == Escena.Instalando ? TaskbarItemProgressState.Normal : l.Esc == Escena.Error ? TaskbarItemProgressState.Error : TaskbarItemProgressState.None;
            TaskbarItemInfo.ProgressValue = l.Esc == Escena.Error ? 1 : l.Avance / 100;
        };
        pulso.Start();
#if PRUEBAS
        Demo.Graba(l);
#endif
        PreviewKeyDown += (s, e) => { l.Tecla(e.Key, (Keyboard.Modifiers & ModifierKeys.Shift) != 0); e.Handled = e.Key != Key.System; };
        Loaded += delegate { l.Focus(); Activate(); };
        Closing += (s, e) => { if (l.Esc == Escena.Instalando) { e.Cancel = true; l.DejaIA(); } };      // (cerrarla mientras baja la IA: se deja para después)
    }

    void Cuadro()
    {
        visto = reloj.Elapsed.TotalSeconds;
        if (l.Mueve(visto)) l.InvalidateVisual();
    }

    static void Aparte(Action a) { new Thread(() => a()) { IsBackground = true }.Start(); }

    // Mientras se elige: ¿RawFlow está abierta? ¿con un evento? ¿otro programa tiene abiertos sus archivos? (así no se deja empezar; al acabar, se puede)
    void Vigila()
    {
        while (true)
        {
            if (l.Esc == Escena.Discos) OtrosDiscos();
            string antes = l.Ocupada, ocupa = l.Ocupa, elegida = l.Elegida; bool abierta = l.Abierta;
            l.Ocupada = Equipo.Evento();
            l.Abierta = Equipo.Abierta();
            l.Ocupa = elegida == null ? null : Equipo.Ocupan(elegida);
            if (antes != l.Ocupada || ocupa != l.Ocupa || abierta != l.Abierta) Dispatcher.BeginInvoke((Action)(() => l.Despierta(1)));
            for (int i = 0; i < 6 && l.Elegida == elegida; i++) Thread.Sleep(250);           // (en cuanto se elige carpeta, se mira)
        }
    }

    // (1-ene-2027) Un disco que se conecta (o se quita) con el instalador ya abierto: sale solo
    static string Firma(List<Disco> ds) { return string.Join("|", ds.ConvertAll(d => d.Raiz + d.Nombre + (d.Libre >> 30)).ToArray()); }
    void OtrosDiscos()
    {
        List<Disco> ds = Equipo.Discos();
        if (ds.Count == 0 || Firma(ds) == Firma(l.Discos)) return;
        Equipo.MiraSitio(ds);
        Dispatcher.BeginInvoke((Action)(() => { if (l.Esc == Escena.Discos) { l.Discos = ds; l.Despierta(2); } }));
    }

    protected override void OnSourceInitialized(EventArgs e)
    {
        base.OnSourceInitialized(e);
        try { int redondo = 2; DwmSetWindowAttribute(new WindowInteropHelper(this).Handle, 33, ref redondo, 4); } catch { }   // Windows 11
    }

    void Instala(string carpeta, long traer, long ia)
    {
        var ins = new Instalacion { Evento = l.Encola, Fraccion = l.PonFraccion, Puesta = () => Hecha = true };
        l.Luego = ins.Luego;
        Aparte(delegate
        {
            Thread.Sleep(700);                                    // (la mancha termina de abrirse)
            if (ins.Ejecutar(carpeta, traer, ia)) Hecha = true;
            tecnico = ins.Tecnico;
        });
    }

    void Abre(string que)
    {
        try { Equipo.Abrir(que); }
        catch (Exception e) { l.Encola("NOABRE", "Windows no dejó abrir eso todavía (" + e.Message.TrimEnd('.') + "). Espera un momento y prueba otra vez."); return; }
        if (que.EndsWith(".exe", StringComparison.OrdinalIgnoreCase)) Close();
    }
}

// La ventana moderna de Windows para elegir una carpeta (la de WinForms es un árbol diminuto)
static class Elegir
{
    [ComImport, Guid("DC1C5A9C-E88A-4dde-A5A1-60F82A20AEF7")] class Dialogo { }

    [ComImport, Guid("42f85136-db7e-439c-85f1-e4075d135fc8"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IFileDialog
    {
        [PreserveSig] int Show(IntPtr padre);
        void SetFileTypes(uint n, IntPtr t);
        void SetFileTypeIndex(uint i);
        void GetFileTypeIndex(out uint i);
        void Advise(IntPtr e, out uint c);
        void Unadvise(uint c);
        void SetOptions(uint o);
        void GetOptions(out uint o);
        void SetDefaultFolder(IShellItem i);
        void SetFolder(IShellItem i);
        void GetFolder(out IShellItem i);
        void GetCurrentSelection(out IShellItem i);
        void SetFileName([MarshalAs(UnmanagedType.LPWStr)] string n);
        void GetFileName([MarshalAs(UnmanagedType.LPWStr)] out string n);
        void SetTitle([MarshalAs(UnmanagedType.LPWStr)] string t);
        void SetOkButtonLabel([MarshalAs(UnmanagedType.LPWStr)] string t);
        void SetFileNameLabel([MarshalAs(UnmanagedType.LPWStr)] string t);
        void GetResult(out IShellItem i);
    }

    [ComImport, Guid("43826d1e-e718-42ee-bc55-a1e261c37bfe"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IShellItem
    {
        void BindToHandler(IntPtr b, ref Guid h, ref Guid r, out IntPtr o);
        void GetParent(out IShellItem i);
        void GetDisplayName(uint tipo, [MarshalAs(UnmanagedType.LPWStr)] out string n);
    }

    [DllImport("shell32.dll", CharSet = CharSet.Unicode, PreserveSig = false)]
    static extern void SHCreateItemFromParsingName(string ruta, IntPtr b, [MarshalAs(UnmanagedType.LPStruct)] Guid r, out IShellItem i);

    public static string Carpeta(IntPtr padre, string empezar)
    {
        try
        {
            var d = (IFileDialog)new Dialogo();
            d.SetOptions(0x20 | 0x40 | 0x8);                    // carpetas, del sistema de archivos, sin cambiar la carpeta actual
            d.SetTitle("¿Dónde se queda RawFlow?");
            d.SetOkButtonLabel("Usar esta carpeta");
            string c = empezar;
            while (!string.IsNullOrEmpty(c) && !Directory.Exists(c)) c = Path.GetDirectoryName(c);
            if (!string.IsNullOrEmpty(c))
            {
                try { IShellItem i; SHCreateItemFromParsingName(c, IntPtr.Zero, typeof(IShellItem).GUID, out i); d.SetFolder(i); } catch { }
            }
            if (d.Show(padre) != 0) return null;
            IShellItem r; string ruta;
            d.GetResult(out r);
            r.GetDisplayName(0x80058000, out ruta);
            return ruta;
        }
        catch { return null; }
    }
}

// ---------------------------------------------------------------------------------------------------------- inicio
static class Programa
{
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern IntPtr FindWindow(string clase, string titulo);
    [DllImport("user32.dll")] static extern bool ShowWindow(IntPtr h, int como);
    [DllImport("user32.dll")] static extern bool SetForegroundWindow(IntPtr h);

    static Dictionary<string, string> Opciones(string[] args)
    {
        var o = new Dictionary<string, string>();
        for (int i = 0; i < args.Length; i++)
            if (args[i].StartsWith("--")) o[args[i].Substring(2)] = i + 1 < args.Length && !args[i + 1].StartsWith("--") ? args[++i] : "";
        return o;
    }

    static void Dice(object que)
    {
        byte[] b = new UTF8Encoding(false).GetBytes(new JavaScriptSerializer().Serialize(que) + "\n");
        using (Stream s = Console.OpenStandardOutput()) s.Write(b, 0, b.Length);
    }

    static int Corre(string[] args)
    {
        Dictionary<string, string> o = Opciones(args);
        string v;
        if (o.TryGetValue("version", out v)) Equipo.Version = v;
        if (o.TryGetValue("nombre", out v)) Equipo.Nombre = v;
        if (o.TryGetValue("ficha", out v)) Equipo.Ficha = v;
        if (o.TryGetValue("instalador", out v)) Equipo.Instalador = v;
#if PRUEBAS
        if (o.TryGetValue("cuadros", out v)) { new Application(); return Demo.Hace(v, o); }
        if (o.TryGetValue("azar", out v)) { new Application(); return Demo.Azar(int.Parse(v), o.ContainsKey("veces") ? int.Parse(o["veces"]) : 100); }
        Demo.Opciones = o;
        if (o.TryGetValue("instala", out v)) { Equipo.Lee(); return Demo.Instala(v); }
#endif
        Equipo.Lee();
        if (o.TryGetValue("mira", out v))
        {
            Equipo.Pesa();
            Juicio j = Equipo.Mira(v);
            var ds = new List<string>();
            foreach (Disco d in Equipo.Discos()) ds.Add(d.Raiz + "=" + Equipo.Propone(d.Raiz));
            int ev, fo;
            Equipo.Cuenta(j.Ruta, out ev, out fo);
            Dice(new Dictionary<string, object> { { "ruta", j.Ruta }, { "no", j.No }, { "aviso", j.Aviso }, { "muda", j.Muda }, { "aqui", j.Aqui }, { "traer", j.Traer }, { "ia", j.IA }, { "previa", Equipo.Previa },
                { "version_previa", Equipo.VersionPrevia }, { "discos", ds }, { "evento", Equipo.Evento() }, { "ocupan", Equipo.Ocupan(j.Ruta) }, { "eventos", ev }, { "fotos", fo } });
            return 0;
        }
        bool primero;
        using (new Mutex(true, Equipo.Nombre + ".Instalador", out primero))
        {
            if (!primero)                                           // ya hay un instalador abierto: ese, al frente
            {
                IntPtr otra = FindWindow(null, "Instalar " + Equipo.Nombre);
                if (otra != IntPtr.Zero) { ShowWindow(otra, 9); SetForegroundWindow(otra); }
                return 0;
            }
            Exception fallo = null;
            var app = new Application();
            app.DispatcherUnhandledException += (s, e) => { e.Handled = true; fallo = fallo ?? e.Exception; app.Shutdown(); };
            var ventana = new Ventana();
            app.Run(ventana);
            if (fallo != null && !ventana.Hecha) throw fallo;
            return 0;
        }
    }

    [STAThread]
    static int Main(string[] args)
    {
        try { return Corre(args); }
        catch (Exception e)
        {
            Console.Error.WriteLine(e);
            return 3;                                              // no se pudo enseñar: que salga el asistente de siempre
        }
    }
}
