# Compila la ventana del instalador de RawFlow (Ventana.cs y Equipo.cs) con el csc.exe de .NET Framework, que ya viene con Windows,
# y le mete dentro sus letras, el icono y las fotos: queda un solo .exe de unos 600 KB que RawFlow.iss lleva dentro.
#   pwsh -File compila.ps1 -Salida "build\windows\Instalar RawFlow.exe" -Version 5.45
#   -Pruebas: con la demostración que dibuja cuadro por cuadro (Demo.cs); esa no se publica
param(
    [Parameter(Mandatory)][string]$Salida,
    [string]$Version = '0.0',
    [switch]$Pruebas
)
$ErrorActionPreference = 'Stop'
$raiz = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)          # PROGRAMA
$csc = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
if (-not (Test-Path $csc)) { throw 'Falta csc.exe de .NET Framework 4 (viene con Windows)' }
$Salida = [IO.Path]::GetFullPath([IO.Path]::Combine((Get-Location).Path, $Salida))
New-Item -ItemType Directory -Force (Split-Path $Salida) | Out-Null

$tmp = Join-Path ([IO.Path]::GetTempPath()) ('rawflow-ventana-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory $tmp | Out-Null
try {
    # Los datos del .exe (Propiedades › Detalles). La versión de .NET lleva cuatro números: «5.45» es 5.45.0.0
    $n = (@($Version.Split('.') | ForEach-Object { [int]$_ }) + 0, 0, 0)[0..3] -join '.'
    [IO.File]::WriteAllText("$tmp\datos.cs", @"
using System.Reflection;
[assembly: AssemblyTitle("Instalar RawFlow")]
[assembly: AssemblyDescription("Instalador de RawFlow")]
[assembly: AssemblyCompany("Cinema Productions")]
[assembly: AssemblyProduct("RawFlow")]
[assembly: AssemblyCopyright("Cinema Productions")]
[assembly: AssemblyVersion("$n")]
[assembly: AssemblyFileVersion("$n")]
"@, [Text.UTF8Encoding]::new($true))

    # Las letras van como recursos de WPF (pack://application:,,,/montserrat-black.ttf)
    $rw = [System.Resources.ResourceWriter]::new("$tmp\letras.resources")
    foreach ($l in 'montserrat-black.ttf', 'poppins-semibold.ttf') {
        $rw.AddResource($l, [IO.Stream][IO.MemoryStream]::new([IO.File]::ReadAllBytes("$PSScriptRoot\$l")), $true)
    }
    $rw.Close()

    # Las fotos que ya trae RawFlow (rawflow\fondo; autores y licencias, en su CREDITOS.txt)
    $recursos = @("/resource:$raiz\rawflow\RawFlow.ico,RawFlow.ico", "/resource:$tmp\letras.resources,instalador.g.resources")
    $i = 0
    foreach ($f in '02', '44', '26', '14', '24') { $i++; $recursos += "/resource:$raiz\rawflow\fondo\$f.jpg,foto$i.jpg" }

    $net = Split-Path $csc
    $refs = 'System.dll', 'System.Core.dll', 'System.Xaml.dll', 'System.Web.Extensions.dll', 'WPF\PresentationCore.dll', 'WPF\PresentationFramework.dll', 'WPF\WindowsBase.dll' |
        ForEach-Object { "/r:$net\$_" }
    $codigo = @("$PSScriptRoot\Ventana.cs", "$PSScriptRoot\Equipo.cs", "$tmp\datos.cs")
    $mas = @()
    if ($Pruebas) { $codigo += "$PSScriptRoot\Demo.cs"; $mas += '/define:PRUEBAS' }
    # (el .exe se llama «instalador» al compilar: tiene que coincidir con «instalador.g.resources»)
    & $csc /nologo /target:winexe /optimize+ /platform:x64 /codepage:65001 /nowarn:0649,1685,1701,1702 "/win32icon:$raiz\rawflow\RawFlow.ico" `
        "/win32manifest:$PSScriptRoot\ventana.manifest" @recursos @refs @mas "/out:$tmp\instalador.exe" @codigo
    if ($LASTEXITCODE) { throw 'csc no pudo compilar la ventana del instalador' }
    Copy-Item -LiteralPath "$tmp\instalador.exe" $Salida -Force
    Write-Host ('    {0} ({1:N0} KB)' -f (Split-Path $Salida -Leaf), ((Get-Item -LiteralPath $Salida).Length / 1KB))
} finally {
    Remove-Item -Recurse -Force $tmp -ErrorAction SilentlyContinue
}
