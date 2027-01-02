// Un «Luminar Neo» de mentira para probar rawflow/pasos/luminar_mac.py en un Mac de verdad (tests/mac_luminar.py): los mismos rótulos, menús,
// selectores de carpeta de macOS y «Exportar», y nada más. No edita: «CINEMA AJUSTE» oscurece y calienta la foto, para que se note que se aplicó.
import AppKit

let W: CGFloat = 1180, H: CGFloat = 700

final class Foto { let url: URL; var hecha = false; init(_ u: URL) { url = u } }

final class Lienzo: NSView {
  var fotos: [Foto] = [], sel = Set<Int>(), carpeta = "", catalogo = "", copiado = false
  var panel = 0            // 0 nada · 1 «Preajustes» · 2 «Mis preajustes»
  var exporta = false
  var falta = FileManager.default.fileExists(atPath: "/tmp/rawflow-luminar/falta")       // (1-ene-2027) no encuentra su último catálogo
  var zonas: [(NSRect, () -> Void)] = []
  override var isFlipped: Bool { true }
  override var acceptsFirstResponder: Bool { true }

  func texto(_ s: String, _ x: CGFloat, _ y: CGFloat, _ t: CGFloat = 17, pulsa: (() -> Void)? = nil) {
    let a: [NSAttributedString.Key: Any] = [.font: NSFont.systemFont(ofSize: t, weight: .medium), .foregroundColor: NSColor.white]
    let n = NSString(string: s), z = n.size(withAttributes: a)
    n.draw(at: NSPoint(x: x, y: y), withAttributes: a)
    if let f = pulsa { zonas.append((NSRect(x: x - 8, y: y - 6, width: z.width + 16, height: z.height + 12), f)) }
  }

  override func draw(_ r: NSRect) {
    zonas = []
    let w = bounds.width, h = bounds.height
    NSColor(white: 0.12, alpha: 1).setFill(); bounds.fill()
    texto("Catálogo", w * 0.03, 14); texto("Editar", w * 0.12, 14)
    texto("Acciones", w * 0.72, 14)
    texto("Exportar", w * 0.88, 14) { self.exporta.toggle() }
    if falta {
      texto("No se ha encontrado el catálogo Luminar", w * 0.3, h * 0.4, 20)
      texto("Crear nuevo catálogo…", w * 0.3, h * 0.52, 20) { self.nuevo(nil) }
      return
    }
    texto("Preajustes", w * 0.82, h * 0.13) { self.panel = max(1, self.panel) }
    if panel >= 1 { texto("Mis preajustes", w * 0.82, h * 0.24) { self.panel = 2 } }
    if panel >= 2 { texto("CINEMA AJUSTE", w * 0.82, h * 0.34) { for i in self.sel { self.fotos[i].hecha = true } } }
    if fotos.isEmpty { texto("Aún no hay fotos", w * 0.36, h * 0.45, 24); return }
    texto(carpeta, w * 0.03, h * 0.16)
    let lado = w * 0.17
    for (i, f) in fotos.enumerated() {
      let q = NSRect(x: w * 0.2 + CGFloat(i % 3) * (lado + 14), y: h * 0.16 + CGFloat(i / 3) * (lado * 0.7 + 14), width: lado, height: lado * 0.7)
      (sel.contains(i) ? NSColor.systemBlue : NSColor.gray).setFill(); q.insetBy(dx: -4, dy: -4).fill()
      NSImage(contentsOf: f.url)?.draw(in: q, from: .zero, operation: .sourceOver, fraction: 1, respectFlipped: true, hints: nil)
      zonas.append((q, { self.sel = [i] }))
    }
    if exporta {
      let q = NSRect(x: w * 0.62, y: 44, width: w * 0.36, height: 150)
      zonas = zonas.filter { !$0.0.intersects(q) }
      NSColor(white: 0.22, alpha: 1).setFill(); q.fill()
      texto("\(sel.count) \(sel.count == 1 ? "seleccionada" : "seleccionadas")", q.minX + 20, q.minY + 16)
      texto("JPEG · 100 % de calidad", q.minX + 20, q.minY + 58) { self.exporta = false; self.exportar() }
      texto("TIFF · 16 bits", q.minX + 20, q.minY + 100)
    }
  }

  override func mouseDown(with e: NSEvent) {
    let p = convert(e.locationInWindow, from: nil)
    if let z = zonas.reversed().first(where: { $0.0.contains(p) }) { z.1() } else if !fotos.isEmpty && !exporta { sel = [0] }
    needsDisplay = true
  }
  override func keyDown(with e: NSEvent) { if e.keyCode == 53 { exporta = false; needsDisplay = true } }

  @objc func nuevo(_ s: Any?) {
    let p = NSSavePanel(); p.nameFieldStringValue = "Sin título"
    if p.runModal() == .OK, let u = p.url {
      try? FileManager.default.createDirectory(at: u.deletingPathExtension().appendingPathExtension("luminarneo"), withIntermediateDirectories: true)
      falta = false; try? FileManager.default.removeItem(atPath: "/tmp/rawflow-luminar/falta"); catalogo = u.path; fotos = []; sel = []; carpeta = ""; print("CATALOGO \(u.path)"); fflush(stdout)
    }
    needsDisplay = true
  }
  @objc func anadir(_ s: Any?) {
    if falta { return }
    let p = NSOpenPanel(); p.canChooseDirectories = true; p.canChooseFiles = false; p.prompt = "Abrir"
    if p.runModal() == .OK, let u = p.url {
      let fs = ((try? FileManager.default.contentsOfDirectory(at: u, includingPropertiesForKeys: nil)) ?? []).filter { ["jpg", "jpeg"].contains($0.pathExtension.lowercased()) }
      fotos = fs.sorted { $0.lastPathComponent < $1.lastPathComponent }.map { Foto($0) }; carpeta = u.lastPathComponent; sel = []
      print("ANADIDAS \(fotos.count) de \(u.path)"); fflush(stdout)
    }
    needsDisplay = true
  }
  @objc func copiar(_ s: Any?) { copiado = sel.contains { fotos[$0].hecha }; print("COPIADO \(copiado)"); fflush(stdout) }
  @objc func pegar(_ s: Any?) { if copiado { for i in sel { fotos[i].hecha = true } }; print("PEGADO en \(sel.count)"); fflush(stdout); needsDisplay = true }
  override func selectAll(_ s: Any?) { sel = Set(fotos.indices); needsDisplay = true }

  func exportar() {
    let p = NSOpenPanel(); p.canChooseDirectories = true; p.canChooseFiles = false; p.canCreateDirectories = true; p.prompt = "Elegir"
    guard p.runModal() == .OK, let d = p.url else { return }
    print("EXPORTA \(sel.count) a \(d.path)"); fflush(stdout)
    let lista = sel.sorted().map { fotos[$0] }
    DispatchQueue.global().async {
      for f in lista {
        Thread.sleep(forTimeInterval: 0.4)
        guard let im = NSImage(contentsOf: f.url), let t = im.tiffRepresentation, let b = NSBitmapImageRep(data: t) else { continue }
        if f.hecha, let g = NSGraphicsContext(bitmapImageRep: b) {
          NSGraphicsContext.saveGraphicsState(); NSGraphicsContext.current = g
          NSColor(red: 0.5, green: 0.2, blue: 0, alpha: 0.4).setFill(); NSRect(x: 0, y: 0, width: b.pixelsWide, height: b.pixelsHigh).fill(using: .sourceOver)
          NSGraphicsContext.restoreGraphicsState()
        }
        try? b.representation(using: .jpeg, properties: [.compressionFactor: 0.95])?.write(to: d.appendingPathComponent(f.url.lastPathComponent))
      }
    }
  }
}

final class Delegado: NSObject, NSApplicationDelegate {
  var win: NSWindow!
  let v = Lienzo(frame: NSRect(x: 0, y: 0, width: W, height: H))
  func menu(_ t: String, _ items: [NSMenuItem]) -> NSMenuItem { let m = NSMenu(title: t); items.forEach { m.addItem($0) }; let i = NSMenuItem(title: t, action: nil, keyEquivalent: ""); i.submenu = m; return i }
  func op(_ t: String, _ a: Selector?, _ k: String = "") -> NSMenuItem { let i = NSMenuItem(title: t, action: a, keyEquivalent: k); if a != #selector(NSApplication.terminate(_:)) { i.target = v }; return i }
  func applicationDidFinishLaunching(_ n: Notification) {
    let m = NSMenu()
    m.addItem(menu("Luminar Neo", [op("Salir de Luminar Neo", #selector(NSApplication.terminate(_:)), "q")]))
    m.addItem(menu("Archivo", [menu("Catálogo", [op("Nuevo…", #selector(Lienzo.nuevo(_:))), op("Abrir…", nil)]), op("Añadir carpeta con imágenes…", #selector(Lienzo.anadir(_:)))]))
    m.addItem(menu("Edición", [op("Copiar ajustes", #selector(Lienzo.copiar(_:))), op("Pegar ajustes", #selector(Lienzo.pegar(_:))), op("Seleccionar todo", #selector(Lienzo.selectAll(_:)), "a")]))
    NSApp.mainMenu = m
    win = NSWindow(contentRect: v.frame, styleMask: [.titled, .closable, .resizable, .miniaturizable], backing: .buffered, defer: false)
    win.title = "Luminar Neo"; win.contentView = v; v.autoresizingMask = [.width, .height]; win.center(); win.makeKeyAndOrderFront(nil); win.makeFirstResponder(v)
    NSApp.activate(ignoringOtherApps: true)
  }
  func applicationShouldTerminate(_ s: NSApplication) -> NSApplication.TerminateReply {                  // (1-ene-2027) pregunta al salir
    if !FileManager.default.fileExists(atPath: "/tmp/rawflow-luminar/pregunta") { return .terminateNow }
    let a = NSAlert(); a.messageText = "¿Guardar los cambios?"
    a.addButton(withTitle: "Guardar"); a.addButton(withTitle: "No guardar"); a.addButton(withTitle: "Cancelar")
    return a.runModal() == .alertSecondButtonReturn ? .terminateNow : .terminateCancel
  }
  func applicationShouldTerminateAfterLastWindowClosed(_ a: NSApplication) -> Bool { true }
}

let app = NSApplication.shared
app.setActivationPolicy(.regular)
let d = Delegado()
app.delegate = d
app.run()
