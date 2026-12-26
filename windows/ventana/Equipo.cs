// Lo que la ventana del instalador necesita saber del equipo (discos, la RawFlow que ya hay, si una carpeta vale) y lanzar el
// instalador de verdad. Sin dibujo: eso es Ventana.cs. C# 5 (el csc.exe de .NET Framework que trae Windows).
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Web.Script.Serialization;
using Microsoft.Win32;

class Disco
{
    public string Raiz, Nombre;
    public long Libre, Total;
    public string No;                                    // por qué no se puede (no cabe)
}

// Qué pasa si se elige una carpeta: dónde quedaría, por qué no vale (null: vale) y lo que conviene saber
class Juicio
{
    public string Ruta, No, Aviso;
    public bool Muda, Aqui;
    public long Traer;
    public volatile bool Listo;
}

// Las mismas comprobaciones que hace RawFlow.iss (PorQueNo y NextButtonClick), que las repite al instalar: aquí son para decirlo antes.
// Un cambio en una, también en la otra
static class Equipo
{
    public static string Nombre = "RawFlow", Version = "0.0", Instalador = "";
    public static string Ficha = @"Software\Microsoft\Windows\CurrentVersion\Uninstall\{8E0B6D0C-6C1B-4E7B-9B55-5A1F0C7A4D18}_is1";
    public static string Previa, VersionPrevia;          // la RawFlow que ya hay: su carpeta y su versión (null: ninguna)
    public const int MAX_RUTA = 80;                      // dentro de la IA local hay rutas de hasta 157 letras, y Windows admite 260
    public const long PROGRAMA = 1000000000;             // el sitio que se pide para el programa (ocupa unos 330 MB)

    static long fuera, enPrevia;                         // lo que RawFlow tiene hoy fuera de su carpeta, y en «Datos» de la que ya tiene
    static readonly ManualResetEvent pesado = new ManualResetEvent(false);

    // (del entorno antes que de Windows: así las pruebas ponen carpetas de mentira)
    static string Var(string v, Environment.SpecialFolder f)
    {
        string s = Environment.GetEnvironmentVariable(v);
        return string.IsNullOrEmpty(s) ? Environment.GetFolderPath(f) : s;
    }
    static string Local { get { return Var("LOCALAPPDATA", Environment.SpecialFolder.LocalApplicationData); } }
    static string Roaming { get { return Var("APPDATA", Environment.SpecialFolder.ApplicationData); } }
    public static string LaDeSiempre { get { return Path.Combine(Local, "Programs\\" + Nombre); } }

    public static void Lee()
    {
        using (RegistryKey k = Registry.CurrentUser.OpenSubKey(Ficha))
        {
            if (k == null) return;
            string c = ((k.GetValue("InstallLocation") as string) ?? "").Trim('"', ' ').TrimEnd('\\');
            if (c.Length < 3 || !Directory.Exists(c)) return;                     // (la borraron a mano)
            Previa = c;
            VersionPrevia = k.GetValue("DisplayVersion") as string;
        }
    }

    // Son miles de archivos: se pesa una vez, en otro hilo, nada más abrir
    public static void Pesa()
    {
        fuera = Peso(Path.Combine(Local, "RawFlow")) + Peso(Path.Combine(Roaming, "RawFlow"));
        enPrevia = Previa == null ? 0 : Peso(Path.Combine(Previa, "Datos"));
        pesado.Set();
    }

    static long Peso(string dir)
    {
        long n = 0;
        try
        {
            foreach (FileSystemInfo f in new DirectoryInfo(dir).EnumerateFileSystemInfos())
            {
                if ((f.Attributes & FileAttributes.ReparsePoint) != 0) continue;  // un enlace a otra carpeta
                var a = f as FileInfo;
                n += a != null ? a.Length : Peso(f.FullName);
            }
        }
        catch { }                                                                 // no existe, o no se deja leer
        return n;
    }

    public static bool Igual(string a, string b)
    {
        return a != null && b != null && string.Equals(a.TrimEnd('\\'), b.TrimEnd('\\'), StringComparison.OrdinalIgnoreCase);
    }

    public static bool Dentro(string ruta, string carpeta)
    {
        return ruta.StartsWith(carpeta.TrimEnd('\\') + "\\", StringComparison.OrdinalIgnoreCase);
    }

    // Lo que habría que copiar: lo de RawFlow que hoy está en OTRO disco (en el mismo se mueve de golpe)
    static long PorTraer(string dir)
    {
        pesado.WaitOne(30000);
        string aqui = Path.GetPathRoot(dir);
        long n = Igual(Path.GetPathRoot(Local), aqui) ? 0 : fuera;
        return n + (Previa == null || Igual(Path.GetPathRoot(Previa), aqui) ? 0 : enPrevia);
    }

    public static bool TieneRawFlow(string dir)
    {
        return (File.Exists(dir + "\\RawFlow.exe") && Directory.Exists(dir + "\\_internal")) || File.Exists(dir + "\\Datos\\ajustes.ini") || Igual(dir, Previa);
    }

    static bool Vacia(string dir)
    {
        try { foreach (string x in Directory.EnumerateFileSystemEntries(dir)) return x == null; return true; }
        catch (DirectoryNotFoundException) { return true; }
        catch { return false; }
    }

    // Lo que propone cada disco: donde ya está, la carpeta de siempre o «RawFlow» en la raíz
    public static string Propone(string raiz)
    {
        if (Previa != null && Igual(Path.GetPathRoot(Previa), raiz)) return Previa;
        return Igual(Path.GetPathRoot(LaDeSiempre), raiz) ? LaDeSiempre : Path.Combine(raiz, Nombre);
    }

    // Una carpeta con otras cosas no se mezcla: RawFlow va en la suya, dentro de esa
    static string Destino(string elegida)
    {
        string c = Path.GetFullPath(elegida);
        if (Igual(c, Path.GetPathRoot(c))) return Path.Combine(Path.GetPathRoot(c), Nombre);
        c = c.TrimEnd('\\');
        return TieneRawFlow(c) || Igual(c, LaDeSiempre) || Vacia(c) ? c : Path.Combine(c, Nombre);
    }

    static string PorQueNo(string dir, long traer)
    {
        string raiz = Path.GetPathRoot(dir);
        if (raiz.StartsWith("\\\\")) return "Una carpeta de red no vale. Elige un disco del equipo.";
        if (Previa != null && Dentro(dir, Previa)) return "Esa carpeta está dentro de la que ya tiene RawFlow. Elige otra.";
        if (dir.Length > MAX_RUTA) return "Esa ruta es demasiado larga. Elige una más corta, como «" + raiz + Nombre + "».";
        var d = new DriveInfo(raiz);
        if (d.DriveType == DriveType.Removable) return "Es un USB o una tarjeta, y RawFlow los expulsa. Elige un disco del equipo.";
        if (d.DriveType != DriveType.Fixed) return "Ese no es un disco del equipo. Elige otro.";
        if (!d.IsReady) return "Ese disco no se deja leer. Elige otro.";
        if (!SirveFormato(d)) return "Ese disco está en " + d.DriveFormat + " y hace falta NTFS. Elige otro.";
        foreach (string v in new[] { "OneDrive", "OneDriveConsumer", "OneDriveCommercial" })
        {
            string nube = Environment.GetEnvironmentVariable(v);
            if (!string.IsNullOrEmpty(nube) && Dentro(dir, nube) && !Igual(dir, Previa)) return "Ahí OneDrive lo subiría todo a internet. Elige otra carpeta.";
        }
        long falta = traer + PROGRAMA;
        if (d.AvailableFreeSpace < falta) return "No cabe: quedan " + Tamano(d.AvailableFreeSpace) + " y hacen falta " + Tamano(falta) + ". Elige otro disco.";
        if (!TieneRawFlow(dir) && !Igual(dir, LaDeSiempre) && !Vacia(dir)) return "Ahí ya hay una carpeta «" + Path.GetFileName(dir) + "» con otras cosas. Elige otra.";
        return SeDeja(dir) ? null : "Ahí Windows pide permisos de administrador. Elige otra carpeta.";
    }

    static bool SirveFormato(DriveInfo d) { return d.DriveFormat == "NTFS" || d.DriveFormat == "ReFS"; }

    // ¿Se puede escribir ahí? Se prueba de verdad y no queda rastro
    static bool SeDeja(string dir)
    {
        string e = dir;
        while (e != null && !Directory.Exists(e)) e = Path.GetDirectoryName(e);
        if (e == null) return false;
        string p = Path.Combine(e, "prueba de RawFlow " + Process.GetCurrentProcess().Id);
        try
        {
            Directory.CreateDirectory(p);
            File.WriteAllText(p + "\\x", "x");
            return true;
        }
        catch { return false; }
        finally { try { if (Directory.Exists(p)) Directory.Delete(p, true); } catch { } }
    }

    public static Juicio Mira(string elegida)
    {
        var j = new Juicio();
        Mira(elegida, j);
        return j;
    }

    public static void Mira(string elegida, Juicio j)
    {
        try
        {
            j.Ruta = elegida;
            j.Ruta = Destino(elegida);
            j.Aqui = Igual(j.Ruta, Previa);
            j.Muda = Previa != null && !j.Aqui;
            j.Traer = PorTraer(j.Ruta);
            j.No = PorQueNo(j.Ruta, j.Traer);
            if (Compara(VersionPrevia, Version) > 0) j.Aviso = "Ya tienes la " + VersionPrevia + ", que es más nueva.";
            else if (j.Traer >= PROGRAMA) j.Aviso = "Se trae también todo lo que ya tienes: " + Tamano(j.Traer) + ".";
        }
        catch (Exception e) { j.No = "Esa carpeta no se deja usar (" + e.Message.TrimEnd('.') + "). Elige otra."; }
        j.Listo = true;
    }

    public static List<Disco> Discos()
    {
        var ds = new List<Disco>();
        foreach (DriveInfo d in DriveInfo.GetDrives())
        {
            try
            {
                if (d.DriveType != DriveType.Fixed || !d.IsReady || !SirveFormato(d) || d.TotalSize < 4L << 30) continue;
                ds.Add(new Disco { Raiz = d.Name, Nombre = d.VolumeLabel, Libre = d.AvailableFreeSpace, Total = d.TotalSize });
            }
            catch { }                                                             // un disco que se quita justo ahora
        }
        // caben cinco: donde ya está y los que tienen más sitio, por su letra (los demás, en «otra carpeta»)
        ds.Sort((a, b) => { int c = EsDe(b).CompareTo(EsDe(a)); return c != 0 ? c : b.Libre.CompareTo(a.Libre); });
        if (ds.Count > 5) ds.RemoveRange(5, ds.Count - 5);
        ds.Sort((a, b) => string.CompareOrdinal(a.Raiz, b.Raiz));
        return ds;
    }

    static bool EsDe(Disco d) { return Previa != null && Igual(Path.GetPathRoot(Previa), d.Raiz); }

    // El que no tiene sitio sale en gris (se sabe en cuanto termina de pesarse lo que habría que traer)
    public static void MiraSitio(List<Disco> ds)
    {
        foreach (Disco d in ds)
            if (!EsDe(d) && d.Libre < PorTraer(d.Raiz) + PROGRAMA) d.No = "No cabe";
    }

    public static string Tamano(long b)
    {
        double g = b / 1073741824.0;
        if (g >= 1000) return (g / 1024).ToString("0.0", CultureInfo.InvariantCulture) + " TB";
        if (g >= 1) return Math.Floor(g).ToString("0", CultureInfo.InvariantCulture) + " GB";
        return Math.Ceiling(b / 1048576.0).ToString("0", CultureInfo.InvariantCulture) + " MB";
    }

    public static int Compara(string a, string b)
    {
        if (string.IsNullOrEmpty(a) || string.IsNullOrEmpty(b)) return 0;
        string[] p = a.Split('.'), q = b.Split('.');
        for (int i = 0; i < 4; i++)
        {
            int x = 0, y = 0;
            if (i < p.Length) int.TryParse(p[i], out x);
            if (i < q.Length) int.TryParse(q[i], out y);
            if (x != y) return x - y;
        }
        return 0;
    }

    // ---- ¿está RawFlow abierta? ¿con un evento?
    // El evento que está procesando ahora (core.event_mark deja «evento_en_marcha.json» con su número de proceso), o null
    public static string Evento()
    {
        foreach (string d in new[] { Previa == null ? null : Previa + "\\Datos", Path.Combine(Local, "RawFlow"), Path.Combine(Roaming, "RawFlow") })
        {
            try
            {
                if (d == null || !File.Exists(d + "\\evento_en_marcha.json")) continue;
                var j = Json(File.ReadAllText(d + "\\evento_en_marcha.json", Encoding.UTF8)) as Dictionary<string, object>;
                using (Process p = Process.GetProcessById(Convert.ToInt32(j["pid"])))
                {
                    string n = p.ProcessName;                                     // (el número puede ser ya de otro programa)
                    if (n.StartsWith("RawFlow", StringComparison.OrdinalIgnoreCase) || n.StartsWith("python", StringComparison.OrdinalIgnoreCase))
                        return Convert.ToString(j["evento"]);
                }
            }
            catch { }                                                             // ese proceso ya no existe
        }
        return null;
    }

    public static bool Abierta()
    {
        bool si = false;
        foreach (Process p in Process.GetProcessesByName("RawFlow"))
        {
            try { string f = p.MainModule.FileName; si |= (Previa != null && Dentro(f, Previa)) || Dentro(f, LaDeSiempre); }
            catch { }
            finally { p.Dispose(); }
        }
        return si;
    }

    // ---- ¿quién tiene abiertos archivos de la RawFlow instalada?
    // El instalador no podría cambiarlos: se pararía a medias y la dejaría sin arrancar (9-dic-2026, con el Bridge que había abierto RawFlow).
    // Lo dice Restart Manager, el mismo de Inno Setup. Devuelve el nombre del programa, o null; la propia RawFlow no cuenta: se cierra sola
    [StructLayout(LayoutKind.Sequential)]
    struct RmProceso { public int Pid; public System.Runtime.InteropServices.ComTypes.FILETIME Desde; }

    [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
    struct RmPrograma
    {
        public RmProceso P;
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 256)] public string Nombre;
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 64)] public string Servicio;
        public int Tipo; public uint Estado, Sesion;
        [MarshalAs(UnmanagedType.Bool)] public bool Reiniciable;
    }

    [DllImport("rstrtmgr.dll", CharSet = CharSet.Unicode)] static extern int RmStartSession(out uint s, int marcas, StringBuilder clave);
    [DllImport("rstrtmgr.dll")] static extern int RmEndSession(uint s);
    [DllImport("rstrtmgr.dll", CharSet = CharSet.Unicode)]
    static extern int RmRegisterResources(uint s, uint nArchivos, string[] archivos, uint nProcesos, IntPtr procesos, uint nServicios, IntPtr servicios);
    [DllImport("rstrtmgr.dll")] static extern int RmGetList(uint s, out uint hacenFalta, ref uint hay, [In, Out] RmPrograma[] lista, ref uint motivos);

    public static string Ocupan(string carpeta)
    {
        var fs = new List<string>();
        foreach (string c in new[] { Previa, carpeta })
            try
            {
                if (c == null || !TieneRawFlow(c)) continue;
                fs.Add(c + "\\RawFlow.exe");
                fs.AddRange(Directory.GetFiles(c + "\\_internal", "*", SearchOption.AllDirectories));
            }
            catch { }
        uint s;
        if (fs.Count == 0 || RmStartSession(out s, 0, new StringBuilder(64)) != 0) return null;
        try
        {
            uint falta, hay = 16, motivos = 0;
            var lista = new RmPrograma[hay];
            if (RmRegisterResources(s, (uint)fs.Count, fs.ToArray(), 0, IntPtr.Zero, 0, IntPtr.Zero) != 0 || RmGetList(s, out falta, ref hay, lista, ref motivos) != 0) return null;
            for (int i = 0; i < hay; i++)
                try
                {
                    using (Process p = Process.GetProcessById(lista[i].P.Pid))
                        if (!p.ProcessName.Equals("RawFlow", StringComparison.OrdinalIgnoreCase)) return string.IsNullOrEmpty(lista[i].Nombre) ? p.ProcessName : lista[i].Nombre;
                }
                catch { }                                                         // ya se cerró
            return null;
        }
        finally { RmEndSession(s); }
    }

    public static string Estorba(string quien) { return "«" + quien + "» tiene abiertos archivos de RawFlow. Ciérralo y sigue aquí mismo."; }

    public static object Json(string s) { return new JavaScriptSerializer { MaxJsonLength = int.MaxValue }.DeserializeObject(s); }

    // Los eventos terminados y sus fotos, del historial que se acaba de traer (un evento repetido cuenta una vez; lo añadido después, suma)
    public static void Cuenta(string carpeta, out int eventos, out int fotos)
    {
        eventos = fotos = 0;
        try
        {
            var enteras = new Dictionary<string, int>();
            var sueltas = new Dictionary<string, int>();
            foreach (object o in (object[])Json(File.ReadAllText(carpeta + "\\Datos\\historial.json", Encoding.UTF8)))
            {
                var e = o as Dictionary<string, object>;
                object v;
                if (e == null || !e.TryGetValue("ok", out v) || !(v is bool) || !(bool)v) continue;
                string cual = Convert.ToString(e.TryGetValue("carpeta", out v) ? v : "").ToLowerInvariant();
                int n = e.TryGetValue("fotos", out v) && v != null ? Convert.ToInt32(v) : 0;
                bool parcial = e.TryGetValue("parcial", out v) && v is bool && (bool)v;
                if (!enteras.ContainsKey(cual)) { enteras[cual] = 0; sueltas[cual] = 0; }
                if (parcial) sueltas[cual] += n; else enteras[cual] = Math.Max(enteras[cual], n);
            }
            foreach (string k in enteras.Keys) { eventos++; fotos += enteras[k] + sueltas[k]; }
        }
        catch { }                                                                 // nueva: aún no hay historial
    }

    public static void Abrir(string que)
    {
        var p = new ProcessStartInfo(que);
        p.WorkingDirectory = Directory.Exists(que) ? que : Path.GetDirectoryName(que);
        p.UseShellExecute = true;
        using (Process.Start(p)) { }
    }
}

// ---------------------------------------------------------------------------------------------------------- instalar de verdad
// Lanza el instalador de siempre en silencio y cuenta por dónde va. Él deja en una carpeta temporal «copia.txt» (0 a 1000, mientras copia
// el programa) y «motivo.txt» (por qué no), y RawFlow.exe --mudar «mudanza.txt» («0 a 1000|texto» y al acabar «fin|lo que falte»)
class Instalacion
{
    public Action<string, string> Evento = delegate { };       // PASO / CORTE / DETALLE / CUENTA / QUEDA / FIN / FALLO
    public Action<double> Fraccion = delegate { };              // por dónde va el paso de ahora (0 a 1)
    public string Tecnico = "";                                 // el final del registro, si algo falla

    public bool Ejecutar(string carpeta, long traer)
    {
        string aqui = Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "avance"), registro = aqui + "\\instalacion.log";   // (junto a este .exe: en lo temporal de Inno, que lo borra al salir)
        try
        {
            string evento = Equipo.Evento();
            if (evento != null) throw new ApplicationException("RawFlow está con «" + evento + "». Espera a que termine y prueba otra vez.");
            string quien = Equipo.Ocupan(carpeta);
            if (quien != null) throw new ApplicationException(Equipo.Estorba(quien));
            Directory.CreateDirectory(aqui);
            // lo que pesa cada parte dice cuánto le toca del 0 al 100
            double corte = traer < 50000000 ? 90 : Math.Max(12, 97 * 400e6 / (400e6 + traer));
            Evento("CORTE", corte.ToString(CultureInfo.InvariantCulture));
            Evento("PASO", "1");
            var psi = new ProcessStartInfo(Equipo.Instalador, "/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /SP- /ABRIR=0 /DIR=\"" + carpeta + "\" /AVANCE=\"" + aqui + "\" /LOG=\"" + registro + "\"");
            psi.UseShellExecute = false;
            psi.WorkingDirectory = Path.GetTempPath();
            int codigo;
            string queda = "";
            using (Process p = Process.Start(psi))
            {
                while (!p.WaitForExit(120)) queda = Mira(aqui);
                queda = Mira(aqui);
                codigo = p.ExitCode;
            }
            if (codigo != 0) throw new ApplicationException(Motivo(carpeta, codigo, aqui, registro));
            if (!Lee(aqui + "\\mudanza.txt", Encoding.Default).StartsWith("fin|")) queda = "RawFlow no contestó";
            Evento("PASO", "3");
            try { File.Copy(registro, carpeta + "\\Datos\\instalacion.log", true); } catch { }
            int eventos, fotos;
            Equipo.Cuenta(carpeta, out eventos, out fotos);
            Evento("CUENTA", eventos + "\t" + fotos);
            if (queda.Length > 0) Evento("QUEDA", "Falta traer algo: " + queda.TrimEnd('.') + ". No se perdió nada; pasa otra vez este instalador para traerlo.");
            Evento("FIN", "");
            return true;
        }
        catch (Exception e)
        {
            if (Tecnico.Length == 0) Tecnico = Cola(registro);
            Evento("FALLO", e is ApplicationException ? e.Message : "Windows no dejó abrir el instalador (" + e.Message.TrimEnd('.') + "). Prueba otra vez.");
            return false;
        }
        finally { Limpia(aqui); }
    }

    static void Limpia(string dir)
    {
        for (int i = 0; i < 10; i++)
        {
            try { if (Directory.Exists(dir)) Directory.Delete(dir, true); return; }
            catch { Thread.Sleep(200); }                          // el instalador aún se está cerrando
        }
    }

    static string Lee(string f, Encoding e)
    {
        try
        {
            using (var fs = new FileStream(f, FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete))
            using (var r = new StreamReader(fs, e, true)) return r.ReadToEnd().Trim();
        }
        catch { return ""; }                                      // aún no existe, o lo están escribiendo
    }

    // Devuelve lo que dijo la mudanza al acabar ("" = todo bien, o aún no acaba)
    string Mira(string dir)
    {
        string m = Lee(dir + "\\mudanza.txt", Encoding.Default);
        int n, i = m.IndexOf('|');
        if (i < 0)
        {
            if (int.TryParse(Lee(dir + "\\copia.txt", Encoding.ASCII), out n)) Fraccion(n / 1000.0);
            return "";
        }
        Evento("PASO", "2");
        if (m.StartsWith("fin|")) { Fraccion(1); Evento("DETALLE", ""); return m.Substring(4).Trim(); }
        if (int.TryParse(m.Substring(0, i), out n)) { Fraccion(n / 1000.0); Evento("DETALLE", m.Substring(i + 1)); }
        return "";
    }

    string Cola(string f)
    {
        string s = Lee(f, Encoding.UTF8);
        return s.Length > 3000 ? s.Substring(s.Length - 3000) : s;
    }

    string Motivo(string carpeta, int codigo, string dir, string registro)
    {
        string dicho = Lee(dir + "\\motivo.txt", Encoding.UTF8);
        string cola = Cola(registro);
        Tecnico = "código " + codigo + "\n" + cola;
        if (dicho.Length > 0) return dicho;
        if (!Directory.Exists(Path.GetPathRoot(carpeta))) return "El disco se desconectó. Conéctalo y prueba otra vez.";
        foreach (Match m in Regex.Matches(cola, @"(?:fall[oó]|failed); (?:c[oó]digo|code) (\d+)", RegexOptions.IgnoreCase | RegexOptions.RightToLeft))
        {
            string n = m.Groups[1].Value;
            if (n == "112" || n == "39") return "Se llenó el disco. Libera espacio o elige otro.";
            if (n == "5" || n == "32" || n == "33") return "Windows no dejó cambiar un archivo: otro programa o el antivirus lo está usando. Prueba otra vez.";
            if (n == "21" || n == "55" || n == "1167") return "El disco se desconectó. Conéctalo y prueba otra vez.";
            if (n == "225") return "El antivirus bloqueó un archivo de RawFlow. Permítelo ahí y prueba otra vez.";
        }
        // (al mudarla, la de antes no se toca hasta el final; en su misma carpeta, el programa puede haber quedado a medias, sus datos no)
        bool muda = Equipo.Previa != null && !Equipo.Igual(carpeta, Equipo.Previa);
        return "La instalación se paró a medias (código " + codigo + "). " + (muda ? "La RawFlow que ya tienes sigue igual." : "Tus datos siguen intactos.") + " Prueba otra vez.";
    }
}
