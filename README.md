# RawFlow

Conectas la memoria (o arrastras una carpeta) → escribes el evento → pulsas **Empezar**. RawFlow hace
siempre la misma secuencia (en ⚙ › Pasos de este evento se apaga un paso):

1. **Mover** los RAW de la memoria (o de una carpeta arrastrada) a `Original` (copia nativa, verifica y borra de la
   memoria; varias memorias a la vez; al final las expulsa).
2. **DxO PureRAW** con el preajuste CINEMA → `Original/DNGs`.
3. **Selección IA** aparta las malas (desenfocadas, ojos cerrados, repetidas) en `Original/Fotos malas`, con su motivo
   (desde la 4.77 va después de DxO).
4. **Imagen AI** edita los DNG; Bridge exporta JPEG calidad máxima → `Original/Imagen AI` (comprobadas foto a foto).
5. **Retouch4me** (preajuste CINEMA, motor directo) → `Original/Retouch4me`.
6. **Luminar Neo** («CINEMA») → **`Fotos finales`** (1.jpg, 2.jpg… en el orden en que se tomaron).
7. **CineSlide** (tema 4 · Montón de fotos) → **`Presentación de fotos`**: `Presentación horizontal.mp4` y `vertical`.
8. **JPEGmini** aligera las de `Fotos finales` y **las reemplaza en su sitio** (mismos nombres y fechas, −60/−77 %).

**Desde el 4-dic-2026 (pedido) el evento tiene SOLO 3 carpetas** — todo lo intermedio va dentro de `Original`, y ya
no se hace álbum. **Desde el 14-dic-2026 (pedido), sin números delante** (los eventos de antes,
con «1 Original»…, se renombran solos al seguirlos o revisarlos):

    EVENTOS/Boda Ana y Luis/     (en la carpeta de RawFlow; hasta la 5.46, en el Escritorio)
        Original/                ← los RAW + Fotos buenas · Fotos malas · DNGs · Imagen AI · Retouch4me
        Fotos finales/           ← lo que se entrega: pasadas por todo, Luminar y al final JPEGmini
        Presentación de fotos/   ← los dos videos de CineSlide

**Al terminar (14-dic-2026, pedido)** en `Original` quedan solo los DNG de DxO, sueltos y con el nombre del evento:
`Boda Ana y Luis -1.dng`, `-2.dng`… — el número es el de SU foto final (`7.jpg` ↔ `-7.dng`, por los metadatos de la
final); su `.xmp` va con él y la carpeta `DNGs` desaparece (`core.rename_dngs`). Solo se renombra: nada se copia ni
se borra, y nunca se pisa un nombre que ya exista. Un evento terminado antes se ordena así al volver a abrirlo.

**Un DNG no se borra nunca (23-dic-2026, pedido: «los RAW sí elimínalos, lo que no debes son los DNG»).** Se borran los RAW
con su DNG comprobado entero y los JPEG de paso; los DNG de las fotos apartadas quedan en `Original/Fotos malas`, con su
motivo. Si recuperas una con el evento ya terminado (botón «Fotos malas»), pasa por Imagen, Retouch4me y Luminar ella sola y
sale como la siguiente final, sin tocar las entregadas.

Si un paso falla, **Reintentar desde el paso N** sigue desde ahí con la misma carpeta (RawFlow lo recuerda
aunque se cierre: al abrirla, ofrece retomar el evento que quedó a medias).
El paso 4 maneja Imagen y Bridge con la pantalla: deja el equipo desbloqueado y no toques nada.

## Dónde vive RawFlow (24-dic-2026; en el Mac, desde el 28-dic)
El instalador pregunta la carpeta o el disco, y **ahí va todo**:

    D:\RawFlow\                    ← la que elijas
        Programa\                  RawFlow.exe y lo suyo (en el Mac, RawFlow.app, sin subcarpeta)
        EVENTOS\, Informes\        tus eventos, y los informes para soporte
        Datos\                     ajustes.ini, registros, historial, diagnóstico, cuentas (cifradas), IA local y modelos (25 GB)
        Datos\temporal\            lo de usar y tirar

Se elige en una ventana que lo enseña todo (`windows/ventana/`): un tanque por disco, lleno hasta donde está ocupado, y «+» para otra
carpeta. Para cambiar de disco, se vuelve a pasar el instalador y se elige otra: RawFlow se muda entero. También se puede mover la
carpeta a mano. Fuera solo queda lo que Windows necesita para saber que existe: el acceso directo y su ficha en «Aplicaciones».
En el Mac es igual (`rawflow/mac/instalador.py`): `~/RawFlow` o `/Volumes/<disco>/RawFlow`; fuera, solo el icono del Dock, el aviso al conectar una memoria si se
pide, y la clave de Imagen en el Llavero.

## Abrir
**Desde el 30-nov-2026** la carpeta RAWFLOW tiene solo dos carpetas: **`INSTALADORES`** con el instalador más nuevo
(`RawFlow X para Windows (Instalador).exe`; `windows\build_windows.bat` lo deja ahí y manda los viejos a la Papelera;
desde el 4-dic-2026 también `Instalar RawFlow X (Mac).zip`, compilado en GitHub), y **`PROGRAMA`** con todo lo demás: el código, `Programas para Windows` (DxO, Imagen AI,
Bridge, Retouch4me, CineSlide), `MAQUINA VIRTUAL MAC` y los LEEME de `windows` y `mac`. Desde el 4-dic-2026 también
`PROPUESTAS` (los videos de diseño de las pantallas) y `PRUEBAS` (el evento de 10 fotos para pruebas reales): fuera de
esas dos carpetas no queda nada suelto. Lo de abajo es lo de antes.

Desde 4.26 la carpeta RAWFLOW es como sus hermanas (CINESLIDE, CINECAPTIONS): **`PROGRAMA`** (este código) e
**`INSTALADORES`** con solo la versión más nueva en **`WINDOWS`** (`RawFlow X para Windows (Instalador).exe` +
`Programas para Windows`) y **`MAC`** (`Instalar RawFlow X (Mac).zip`). Lo que usa «Instalar máquina virtual» en el
Mac (ISO de Windows, Python para Windows) está en `PROGRAMA/MAQUINA VIRTUAL MAC` (no va en Git); `vm_programas`
lo busca ahí y en el sitio de antes. Cada carpeta lleva su icono de Cinema Productions (`.cf` + `desktop.ini`).
- **Mac:** `INSTALADORES/MAC/Instalar RawFlow X (Mac).zip` → doble clic en «Instalar RawFlow»
  (o, con el código, doble clic en `mac/Abrir RawFlow (Mac).command`).
- **Windows (antes de 4.21):** copia `Instaladores/WINDOWS/RawFlow X para Windows (INSTALADOR).zip` a la PC (es lo único de
  RawFlow que necesita), descomprímelo y doble clic en **«Instalar RawFlow.bat»** (lo demás va dentro de
  «archivos (no tocar)»): sin internet y sin administrador (trae Python
  3.14 x64/ARM, PySide6 Essentials y psutil), deja RawFlow en `%LOCALAPPDATA%\Programs\RawFlow` con
  accesos directos en el Escritorio y en Inicio. Repetirlo actualiza; «Desinstalar RawFlow.bat» lo quita.
  (El `…-Windows-codigo.zip` es para «Instalar máquina virtual».)
- **Sin cierres inesperados (4.15):** al salir (ventana, ⌘Q o el Dock) RawFlow para y espera a todos sus hilos;
  un fallo inesperado queda escrito en `Application Support/RawFlow/fallos.log` en vez de cerrarla de golpe.

La primera vez tarda un minuto porque instala lo necesario (PySide6 y psutil).
Requiere Python 3.9 o más nuevo (en Windows instálalo desde python.org marcando
*Add python.exe to PATH*).

## Cómo funciona
Cada paso deja lo suyo dentro de la carpeta del evento (ver arriba: solo `1 Original` · `2 Fotos finales` ·
`3 Presentación de fotos`). Un evento de antes («2 DNGs», «3 Fotos finales», «4 Presentación de fotos», o los de
4.14-4.37) se reordena solo la primera vez que RawFlow lo toca: solo cambia carpetas de sitio, no copia ni borra
ninguna foto. Si tenía `5 Álbum de fotos`, esa carpeta se queda como estaba.

1. **Memorias conectadas:** aparece una tarjeta por cada USB, SD, CFexpress o disco
   externo. Se analiza al instante. Toca una tarjeta para excluirla.
   **Arrastrar (4.15):** suelta en la ventana cualquier carpeta de fotos (con sus subcarpetas, de
   cualquier disco) o fotos sueltas: cada carpeta es una tarjeta más. Nunca se expulsa. Si está en
   otro disco, sus fotos se **copian** (el original se queda); si está en el mismo, se mueven
   (instantáneo). Las fotos de eventos ya hechos que haya dentro no se tocan. Si sueltas un **evento
   de RawFlow**, ofrece «Seguir desde el paso N» (o «Revisar» si ya está terminado).
2. **Evento:** escribe el nombre. La fecha se detecta sola (el día con más fotos, con el reloj de la
   cámara corregido si hace falta: `nucleo/fecha.py`); puedes cambiarla.
3. **Empezar:** Paso 1 mueve los RAW a `Original` (verifica cada archivo antes de borrarlo
   de la memoria). Paso 2 DxO crea los DNG en `DNGs`. Al terminar se abre la carpeta.

Detalles:
- Formatos: DNG, CR2, CR3, CRW, NEF, NRW, ARW, SRF, SR2, RAF, ORF, RW2, RAW, RWL,
  PEF, SRW, X3F, 3FR, FFF, IIQ, MOS, MEF, MRW, KDC, DCR, ERF, GPR y más.
  JPG, HEIC y video se ignoran.
- Si dos cámaras generan el mismo nombre (`IMG_0001.CR3`), el segundo se guarda
  como `IMG_0001_1.CR3`. Nada se sobrescribe.
- Si vuelves a importar la misma memoria, las fotos que ya están se saltan.
- Cada RAW se borra de la memoria solo después de comprobar que su copia está completa y
  guardada. JPG y videos se quedan en la memoria.
- Solo salen dispositivos físicos: las imágenes de disco montadas (.dmg, .iso) no aparecen.
- La carpeta del evento se llama como escribas (evento o persona); si lo dejas vacío,
  con la fecha de las fotos. En Windows va en **EVENTOS**, dentro de la carpeta donde
  instalaste RawFlow; en el Mac, en el **Escritorio**.

## Imagen AI: paso 4 (opcional, necesita internet)
Con **«Editar con Imagen»** marcada, al terminar DxO RawFlow sube los DNG a **Imagen AI**
con tu perfil (por defecto *CLEAN & CRISP*, tipo *Bodas*, recortar · enderezar · máscara de
sujeto), espera la edición y descarga los JPEG finales:

    Escritorio/Quinceaños/Original/        ← RAW
    Escritorio/Quinceaños/DNGs/            ← DNG de DxO  +  .xmp de Imagen (Bridge / Camera Raw)
    Escritorio/Quinceaños/Fotos finales/   ← DSC01592.jpg … editadas por Imagen

Usa la **API oficial de Imagen** (sin clics ni ventanas). Pide tu clave API al soporte de
Imagen y pégala en **Configurar Imagen**; se guarda en el Llavero de macOS. Imagen cobra las
fotos como en su app. Si lo repites, solo procesa las que aún no estén en «Fotos finales».

## Selección IA, paso 3: fotos buenas y fotos malas (y fuera las repetidas), después de DxO
Desde la 4.77, justo después de **DxO** (antes, tras **Mover**), la IA del Mac (Vision de Apple, sin internet) mira la vista previa de cada RAW
(≈0,13 s por foto: 597 en 75 s) y separa, **dentro de `1 Original`**:

    1 Original/Fotos buenas/   ← las que siguen: DxO, Imagen, Bridge, Retouch4me y CineSlide SOLO usan estas
    1 Original/Fotos malas/    ← apartadas, con el motivo de cada una en motivos.txt (nunca se borra ninguna)

Así no se paga Imagen (cobra por foto) ni se gasta tiempo en una foto que no sirve.
- **Repetidas:** la misma pose disparada otra vez (≤5 s entre tomas y casi iguales para la IA: parecido ≤0,16;
  medido foto a foto, desde 0,18 ya es otro encuadre, gesto o momento). De cada grupo **se queda una, la mejor**:
  la que tiene menos gente con los ojos cerrados (cada persona comparada consigo misma, aunque la cámara se mueva
  un poco), luego la de mejor calidad de cara, la más nítida y la más estética. Todas las del grupo tienen que
  parecerse entre sí (una ráfaga que va cambiando no se junta entera). No son repetidas: un horquillado HDR (misma
  toma con distinta exposición), otro encuadre o gesto, ni lo disparado más de 5 s después.
- **Nunca se tira una toma buena (4.17):** una repetida solo se aparta si la que se queda es **igual o mejor para
  TODAS las personas**: si en la apartada alguien tiene los ojos abiertos (o más abiertos: comiendo pastel, riendo),
  la cara más nítida o claramente mejor, o se le ve la cara (en la otra la tapa un brazo o un teléfono), **se quedan
  las dos**. Si hay duda, se quedan las dos.
- **Cada persona, medida en grande (4.17):** ojos, nitidez, luz y calidad de cada cara se miden en la vista previa a
  tamaño completo que guarda el RAW (en una foto de grupo, ~230 px por cara en vez de ~50); el ojo se mide a lo largo
  de sus comisuras (una cabeza ladeada ya no hace parecer abierto un ojo cerrado). Si Vision no ve una cara en una
  toma (en una foto de 15 personas ve 7 en una y 10 en otra), la vuelve a buscar en su sitio. Cada persona se
  compara consigo misma: un movimiento de cámara lo tienen que confirmar al menos dos caras (el novio de una toma
  ya no se confunde con la novia de la otra al caminar).
- **Ojos cerrados, movida o mal expuesta:** solo si la toma **de al lado, casi igual**, tiene a **esa misma
  persona** bien. Nunca por mirar abajo, de perfil, un beso, el maquillaje con los ojos cerrados, noches con flash
  ni detalles (vestido, anillos, ramo): juzgar cada foto sola tiraba fotos buenas de boda.
- **Accidentales** (aunque estén solas): toma negra o blanca, al piso, a la pared, al techo o al cielo sin nadie
  ni ningún detalle, tomas fallidas sin ninguna cara a las que la IA da muy mala nota (disparo al techo, baile
  movido), y caras blancas o negras del todo.
- Medido con 1.077 fotos reales (JUTIAPA y 20 nov), revisadas cara a cara: 148 apartadas (144 repetidas, 1 parpadeo,
  1 negra, 2 fallidas). Frente a 4.16 se quedan 45 tomas que antes se tiraban, y en muchos grupos se queda ahora la
  mejor (la novia con los ojos abiertos en vez de a medio cerrar, la invitada mirando a la cámara).
- Topes por si una cámara rara confunde a la IA: si por comparación salieran más del 15 %, o las reglas finas a
  solas más del 5 %, esas no se aplican; si saliera repetida más de la mitad del evento, solo las clavadas (≤0,10).
- Si la IA falla, el evento NO se para: pasan todas como buenas.
- Para recuperar una: muévela a `Fotos buenas` y pulsa «Seguir» (RawFlow la procesa y no la vuelve a apartar).
- Se activa o desactiva con **doble clic en «Selección IA»**.
- **También en Windows (23-nov-2026).** En el Mac cada foto la mide la IA de Apple; en Windows no existe, así que
  RawFlow lleva dentro su propio motor (`rawflow/seleccion_win.py`: OpenCV con el detector de caras YuNet, la malla
  facial de MediaPipe y una huella MobileNetV3; modelos en `rawflow/modelos`, 15 MB, sin internet). Saca las mismas
  medidas en la misma escala (ojos: cerrados <0,12, abiertos ≥0,18; parecido: repetidas ≤0,16) y las reglas son
  las mismas de arriba. ≈0,17 s por foto. Calibrado mirando las fotos de dos eventos reales (892 NEF): aparta el
  13 % y el 20 % (en el Mac, 17 % y 9 % en los suyos). Lee la vista previa incrustada en NEF, ARW, CR2 y DNG.
  En Windows **no** se aplican dos reglas que dependen de la IA de Apple: la toma «fallida» (nota estética) y la
  toma «al piso / a la pared» (etiquetas de escena); las negras, blancas, repetidas y de ojos cerrados, sí.

## Después de la 5.50 (2-ene-2027, sin publicar): el instalador del Mac se cierra solo

- Al acabar bien dice «RawFlow ya está en tu Dock» (solo si macOS lo guardó de verdad) y se cierra a los 7 s; mover el ratón por encima le da otros 7. Con algo por arreglar («Reparar», «Seguir con la
  IA») se queda abierto. Antes solo se cerraba al pulsar «Abrir». Prueba 465.
- `tests/mac_video.py`: instala en un Mac de GitHub con el ratón, como una persona (Descargas → disco → carpeta → instalar → Dock), y graba la pantalla; es el trabajo «video» de `probar-mac.yml`.

## 5.50 (2-ene-2027): un video por cada opción de ⚙ › General (solo Windows)

- **Un video por cada opción de ⚙ › General, al pasar el ratón** (`ui/videos.py`): 19, de 5 a 8 s y en bucle, con fotos de bodas y XV. Los dibuja RawFlow al momento (menos de 1 ms por cuadro): no
  hay archivos ni nada que instalar. Salen en una pieza negra al lado de Ajustes, a la altura de la opción; si no cabe, en su rincón. Con Ajustes quieto, sus fotos se preparan solas: sin eso había
  tirones de hasta 87 ms. Para verlos: `arnes/pantallas/videos_hoja.py` y `real_videos.py`. Una opción nueva necesita el suyo (prueba 464).
- Soporte ya no lleva la tarjeta «Atajos» («elimina eso»). Los atajos siguen valiendo todos.
- Con Ajustes abierto en una ventana alta, la barra de abajo asomaba por el borde.

## 5.49 (1-ene-2027): «Actualizaciones» por los siete programas y repaso visual de toda la interfaz (solo Windows)

- **«Actualizaciones» pregunta por los siete programas** (`gestor/actualizar.py`), cada uno donde lo publica su fabricante: DxO, el índice de sus notas de versión; Luminar, la ficha que lee él; JPEGmini,
  su página de descargas; CineSlide, GitHub; Bridge, el catálogo que deja Creative Cloud en el equipo (si tiene más de 7 días, lo dice con su fecha). Todos a la vez: nadie espera a Arams. JPEGmini,
  Imagen y Arams se ponen desde ahí; los demás llevan «Abrir». El servicio de DxO (`CheckForUpdates`) contesta «no hay» hasta con un nombre inventado: no usarlo.
- «Verificar actualizaciones» (menú ⋯) solo repetía lo sabido; con un evento en marcha decía «Revisa la conexión»; con otro trabajo, el botón no hacía nada; y «Chequeo» se pisaba con la búsqueda. Arreglado.
- Que RawFlow actualice un programa ya no sale al día siguiente como un «problema».
- **Repaso visual**, pantalla por pantalla y en los dos monitores: aire entre el icono y el texto de cada botón (`widgets.con_aire`), un engranaje de verdad en la barra (parecía un sol), — ▢ ✕ a la altura del
  logo, las fotos de detrás (`isla._asoman`) sin rayas sueltas, Programas centrado, Pasos al ras, interruptores en blanco, flechas del calendario que se ven, Historial, Registro y Problemas con la barra
  negra y el logo de ahora (`widgets.barra_negra`), y los avisos de sitio en disco dichos con palabras.
- Pruebas 462 y 463. Banco `arnes/azar/azar_programas.py`. Todas las pantallas a su tamaño: `arnes/pantallas/real_todo.py`.

## 5.48 (1-ene-2027): Ajustes se queda abierto, sin la raya de las esquinas, y «Actualizaciones» sigue con los demás (solo Windows)

- **«Actualizaciones» y «Chequeo» ya no te sacan de Programas.** Ajustes era una ventana emergente y se cerraba en cuanto otro programa pasaba delante: Retouch4me Arams o Imagen, al
  preguntarles. Ahora es una ventana normal pegada a la de RawFlow (`piezas.VentanaAjustes`): la cierran la ✕, Esc o un clic fuera; si mueves o cambias de tamaño la ventana, la sigue, y al cerrarse
  el teclado vuelve a RawFlow.
- **Sin la raya de las esquinas:** era la sombra de rectángulo que Windows pone a las ventanas emergentes. Fuera también del menú ⋯ de cada programa.
- **Al actualizar un programa sigue con los demás:** pregunta otra vez por ellos, y lo que ya se sabía de cada uno no se borra de su fila (tampoco si la actualización no sale).
- Prueba 461. Con el Windows de verdad: `arnes/pantallas/real_otro_delante.py`.

## 5.47 (26-dic-2026): Windows y Mac. Sin tu ratón ni teclado, nada delante de RawFlow y las fotos de verdad en cada paso

Publicada el 1-ene-2027 para Windows (`v5.47-win`). Será la primera para el Mac desde la 5.06 y lleva todo lo de en medio, también la interfaz nueva.
- **Todo en una carpeta, sin excepciones, y donde se elija** (28-dic-2026: «verifica si el instalador se instala en una carpeta con todo adentro sin excepciones y donde
  escoja; hazlo como Tráiler XV automático»). Se comprobó y se salían cuatro cosas: los eventos y los informes para soporte (al Escritorio), los catálogos de Luminar (a
  Imágenes) y la propia carpeta, que se proponía escondida en `AppData\Local\Programs`. Ahora se propone `C:\RawFlow` (o `D:\RawFlow`…) con el reparto de Tráiler:
  `Programa`, `Datos`, `EVENTOS`, `Informes` y la marca `RawFlow.casa`. Fuera quedan el acceso directo y la ficha de Windows.
  - Una carpeta escondida o de Windows ya no se deja elegir: JPEGmini rechaza las fotos que estén en AppData, ProgramData, Archivos de programa o Windows (leído en su programa).
  - Al cambiar de carpeta o de disco, los eventos van con ella (copiados, comprobados y solo entonces quitados), y los que quedaron a medias, la cola y el historial dicen
    dónde están ahora (`carpeta.rutas_al_dia`; también si la carpeta se mueve a mano). Lo que no se pueda traer se apunta y se reintenta.
  - Una instalada antes se actualiza donde está, con el `.exe` donde estaba. Si está en AppData, sus eventos siguen en el Escritorio hasta que se abra el instalador a mano,
    que propone sacarla de ahí. Los eventos que ya estuvieran en el Escritorio no se tocan, y uno a medias allí se sigue encontrando.
  - **El instalador baja la IA** («pule el instalador para que lo descargue»). Desde la 5.33 no había forma de ponerla en un Windows nuevo. Con el programa ya puesto, la
    ventana llama a `RawFlow.exe --poner-ia` (`ia_mac.poner`), que la baja de Astral, PyTorch, PyPI y Hugging Face a la carpeta elegida: 26,3 GB; sin Gemma (11,4) si la tarjeta
    tiene menos de 11 GB; nada si no es NVIDIA. Dice antes de empezar cuánto es, y luego los GB y los minutos que quedan. Se puede dejar para después (o cerrar la ventana) y al
    volver a abrir el instalador sigue donde iba; si se corta internet, insiste seis veces. En silencio (actualizaciones), nunca. Su registro, `Datos\ia_instalacion.log`.
    Los modelos los baja RawFlow por trozos de 32 MB, con seis conexiones y comprobando su SHA-256 (`ia_mac._baja_archivo`): huggingface_hub empieza de cero un archivo
    cortado, y Gemma es uno solo de 14,9 GB. Pruebas 412 y 413.
  - **CineSlide, donde esté**: desde la 11 se instala en la carpeta que se elija (`C:\CineSlide`), y RawFlow solo lo buscaba en Archivos de programa: decía «Falta: CineSlide»
    y se habría saltado la presentación. Ahora lo pregunta a Windows (`programas._donde_dice_windows`). Prueba 414.
  - **«Actualizaciones» busca de verdad y las instala** («al buscar actualización no hace nada, y Arams tiene actualización y no la descarga ni la instala»). Solo miraba si el
    programa ya había bajado algo, y si no, decía «está al día»: ese día, Arams 1.10.6 con la 1.11.1 publicada. Ahora pregunta (`gestor/actualizar.py`): Imagen, a su página;
    Arams, a él mismo (se abre detrás unos segundos, porque su página pide la cuenta). Con «Actualizar» la baja, comprueba la firma, la instala encima y mira que quedó puesta.
    De los demás dice que no se sabe, nunca «al día». Prueba 415.
  - **Arams 1.11** guarda los preajustes con otro formato (su base, versión 29) y su motor ya no admite `moles`: el paso 5 se habría parado. `retouch_engine.como_antes` entiende los
    dos, con la tabla de equivalencias del propio Arams. Probado con la 1.11.1 y fotos reales: los mismos cinco retoques. Prueba 416.
  - **Imagen, tres reintentos y parada** (evento de prueba del 28-dic, dentro de la carpeta nueva): al traer Imagen delante, RawFlow no se lo decía a su propio vigilante (el que
    devuelve el teclado si una app se pone delante sola) y se la quitaba a sí mismo (`winscreen._la_traigo_yo`). Y si Imagen pide «Origen de las fotos» en vez de descargar,
    RawFlow la reinicia en el momento, sin gastar un intento (`imagen_win._reinicia`).
  - **El instalador comprueba al acabar que quedó todo y que funciona** («pulir el instalador para verificar que tenga todo eso instalado»): `RawFlow --comprobar`
    (`nucleo/comprobar.py`) mira las piezas del programa contra la lista hecha al compilar (`tools/piezas.py`; en el Mac, la firma), que se pueda escribir en su carpeta y no quede
    nada fuera, que el Python de la IA arranque y vea la tarjeta, que cada modelo mida lo que dice su cabecera, y pasa una foto por la IA. Sale en «Listo.», renglón a renglón; si algo
    está mal pone «Casi.» y qué es. Abrir otra vez el instalador repone solo lo dañado. Queda en `Datos\comprobacion.log`. Prueba 417.
  - **En el Mac, igual**: «Instalar RawFlow.app» pregunta el disco y lo deja todo en una carpeta (`~/RawFlow` o `/Volumes/<disco>/RawFlow`: `RawFlow.app`, `Datos`, `EVENTOS`), baja
    la IA y comprueba. Antes: Aplicaciones, la Biblioteca y el Escritorio, sin preguntar. Trae lo de antes y quita la de Aplicaciones. Discos en APFS o HFS+ (en exFAT no
    funcionaría); en Aplicaciones no se puede, que JPEGmini no acepta fotos de ahí. El disco donde está RawFlow no cuenta como memoria de la cámara (tampoco en Windows).
    `mac/instalador.py`, `mac/instalador_ventana.py`; pruebas 418 y 419, y `tests/mac_instalador.py` en un Mac de verdad.
  - Al desinstalar, «EVENTOS» no se borra nunca. Prueba 411, y el instalador completo en C: y en D: (instalar, mudar, actualizar, abrir, desinstalar) vigilando qué se escribe fuera.
- **Cada cosa termina a su manera** (31-dic-2026, «más motion graphics, más procesos terminados de animaciones»; `ui/isla_cierres.py`). Los ocho pasos acababan con el mismo ✓.
  Ahora: las fotos caen en una (Mover), el diafragma se cierra (DxO), el visor atrapa la foto (Selección), saltan estrellas (Imagen), pasa el brillo (Retouch4me), sale el sol
  (Luminar), la cuenta de las películas (CineSlide) y los marcos se aprietan (JPEGmini); de ahí nace el ✓ y vuela a su tramo de la barra. Mientras revisa, las fotos se van
  ordenando sobre la mesa; al terminar, los ocho tramos se estiran a lo que tardó cada paso; si se para, un aro dice hasta dónde llegó. En el inicio: vacío, entra una memoria y
  salen sus fotos; un evento a la cola vuela a su botón; un programa instalado enseña su ✓; las finales se cambian de sitio; el icono de los avisos se dibuja solo. Con «Reducir
  movimiento», nada de eso. Pruebas 429 a 431; para verlas, `arnes/pantallas/isla_cierres.py` e `isla_finales.py`.
- **Luminar, sin quitarle el teclado** (31-dic). En el evento de prueba se lo tuvo 41 s para 2 fotos. `pasos/luminar_directo.py` abre Preajustes, copia, elige todas, pega y exporta
  por el nombre de cada control, y Ctrl+A solo para Luminar (`uia.tecla_a`). Comprobado con el 1.29.3 a la vista, sin mandar ni una tecla ni un clic: el ajuste llega a todas. Solo el
  preajuste quiere un clic de verdad; después se mira que quedó aplicado, cosa que antes no se miraba. El menú Exportar dice cuántas hay elegidas, así que ya no depende de leer
  «1111» en la pantalla. Si algo no obedece, como siempre. Prueba 434. Falta un evento real con ello.
- **Un fallo al dibujar ya no para un evento** (`ui/a_salvo.py`, prueba 435): si una ventana fallaba a mitad de pintarse se caía RawFlow entero. Ahora se escribe en `fallos.log` y sigue.
  Lo enseñó `arnes/azar/azar_proceso.py`, que pasa la pantalla de proceso por miles de órdenes al azar.
- Al instalar un programa, el aro se llena con lo que lleva bajado de verdad (antes solo daba vueltas).
- **La fecha de la presentación, de las fotos** (evento de prueba del 31-dic): si el nombre del evento no la llevaba, CineSlide ponía la de hoy. `fecha.de_carpeta`, prueba 432.
- **El Mac, desde macOS 14.4 de verdad** (31-dic, «de verdad verifica que en Mac todo corra bien»). La app decía valer desde el 14.0 y no era así: el ayudante que lee la pantalla y
  pulsa (`rfui`) salía compilado solo para el macOS 26 del Mac de GitHub, y en uno con el 14 o el 15 no arrancaba: ningún evento habría pasado de Imagen. OpenCV 5.1 pedía el 15 (en
  el Mac va la 5.0) y Qt 6.12.1, el 14.4. Ahora hay un solo sitio que dice el mínimo (`MINIMO` en `build_mac.sh`), `tools/mac_minimo.py` mira cada binario al compilar, y la app ya
  compilada se abre además en un Mac con macOS 15 (`probar-mac.yml`, 4g). La IA local del Mac, con las versiones de Windows: Python 3.15, PyTorch 2.16 y transformers 5.27.1; una de
  antes se pone al día con «Actualizar» sin volver a bajar los modelos. Prueba 433.
- El cursor del nombre se queda donde estés escribiendo: 0,4 s después de abrir, RawFlow se lo llevaba al final (salía como un fallo intermitente de la prueba 424 en el Mac).
- **Fuera 560 líneas que ya nadie usaba** (de cuando la máquina virtual se creaba a mano, dos piezas de la interfaz antigua, el portapapeles).
- **Sin su ratón ni su teclado** («ya no quiero que use mi mouse y teclado, me afecta en el monitor derecho lo que estoy haciendo»; Windows). Imagen y Luminar se manejan por
  su accesibilidad, pulsando cada control por su nombre (`sistema/uia.py`, `imagen_win.Screen._directo`, `luminar_win._menu_directo`). Si uno no obedece, esa vez con el ratón,
  tras esperar una pausa de la persona (`winscreen.courtesy`). Una app que se pone delante sola devuelve el teclado en el acto. Falta Bridge, y el preajuste y la exportación
  de Luminar. `RAWFLOW_SIN_MANOS=0`: como antes.
- **Nada delante de RawFlow** («hay veces que salen las apps enfrente de RawFlow y no debe pasar»). Los menús de Luminar y Bridge también son «siempre encima»: 27 s por delante en
  un evento de 2 fotos. `winscreen.cover_again` la devuelve arriba sin activar nada; en el Mac, el nivel 1001 (`overlays.LEVEL_COVER`). Un muro impide arrastrar ventanas al
  monitor izquierdo, y el puntero no se dibuja mientras RawFlow lo tiene allí.
- **Las fotos de verdad en cada paso**: las del evento, leídas de su carpeta, también al retomarlo sin la memoria. En Retouch4me y Luminar, el antes y el después; cada apartada
  dice por qué se va; JPEGmini, lo que pesaba y lo que pesa.
- **Mac**: OpenCV y numpy también allí (caras, etiquetas, nivelado, vista de las fotos); los modelos, en `~/Library/Application Support/RawFlow` y no en una ruta de Windows; el botón
  de la IA local, de vuelta en Ajustes; `scan_drive` ordena los archivos (macOS los da en cualquier orden); «Parar» y «Ver carpeta» ya no desaparecen cuando otra app pasa
  delante (macOS esconde esas ventanitas: `WA_MacAlwaysShowToolWindow`).
- **Mac, actualizar**: buscaba su instalador solo entre las 15 últimas versiones, y las 15 fueron de Windows: no veía ninguna. Ahora, entre 100. Y «Permisos» cabe en una
  pantalla pequeña: «Pedir todos» quedaba debajo del Dock. Los botones normales salían cuadrados: su letra los deja en 28 puntos y el redondeo pedía 30.
- **Con un solo monitor**, «Fotos malas» se abría debajo de la pantalla de proceso y el evento esperaba 2 minutos.
- **Auditoría** (30-dic-2026: «auditoría completa en busca de fallos o inconsistencias, pruebas de todo tipo tanto en Mac y Windows»). 1,235 eventos al azar, cada paso
  fallando de cuatro maneras (32 de 32), los 166 botones de las dos interfaces y los tipos contra Windows y macOS: limpios. Los fallos estaban en lo nuevo de la 5.47, y salieron
  con 4,444 mudanzas y 1,521 descargas al azar (`arnes\azar`):
  - **Un corte de luz al cambiar RawFlow de disco**: no se perdía nada, pero lo que quedaba en la carpeta vieja (eventos incluidos) no se volvía a buscar nunca, porque Windows
    ya solo sabía de la nueva. Se apunta antes de mover nada (`carpeta._apunta_pendientes`); también si la anterior aún esperaba algo de otra, o si su disco no está puesto.
    Comprobado con el programa compilado: 30 fotos (1.5 GB) de E: a C:, cortado a mitad y recuperado, idénticas. Prueba 420.
  - Con la RawFlow vieja en `%LOCALAPPDATA%\RawFlow`, su programa (600 MB) acababa dentro de `Datos`.
  - **Un modelo de la IA dañado sin cambiar de tamaño** (un apagón deja ceros) no se reponía nunca, aunque la ventana dijera «Abre otra vez este instalador y lo repara». Prueba 421.
  - **Un evento podía empezar con ⚙ › Programas instalando Imagen o Arams** (solo, con «Empezar sola»): se los cambiaba a mitad. Ahora espera y sigue él solo. Prueba 422.
  - **Mac**: en un disco llamado «BODAS & XV» no funcionaba el aviso que abre RawFlow al conectar una memoria; la ventana del Finder con el evento nunca se centraba (para
    AppleScript, `w` y `W` son la misma variable); «Permisos» y su LEEME mandaban a Aplicaciones, donde ya no está. Prueba 423.
  - El desinstalador dejaba vacía la carpeta `Programa` si RawFlow se había actualizado alguna vez, y a veces quedaba un `rawflow-clip-….txt` en lo temporal.
- **La fecha del nombre, de las fotos** (31-dic-2026: «sigue puliendo y mejorando»). Salía siempre la de hoy, y de sus 16 últimos eventos con fecha 15 llevaban otra, puesta a mano; con
  «Empezar sola» no daba tiempo. Ahora es el día con más fotos (`nucleo/fecha.py`). Medido en 74 eventos ya entregados: 45 bien y ninguna equivocada; en los otros 29 el reloj
  de la cámara marca un día imposible (2018, 2019, 2022) y se queda la de hoy. Ese desfase es fijo —una Sony A7 III, 2,903 días en 20 eventos—, así que se aprende la primera
  vez que se elige el día en el calendario (ajuste `relojes_camaras`): con eso, 71 de 74 y ninguna equivocada. La elegida a mano y los nombres escritos no se tocan. El
  calendario se abre en el día que dice el nombre. Prueba 424.
  - De paso: con un evento en marcha, al pasar la medianoche cambiaba la fecha del nombre, y al acabar «Boda» y los novios se quedaban puestos para la memoria siguiente.
- **El calendario** de la interfaz nueva salía sin fondo (Qt no le pinta a una ventana transparente el de su hoja de estilo): los atajos y el mes, sueltos sobre la foto. Y los
  **avisos cortos** se apilaban contando solo su propia altura: uno de una línea detrás de otro de cuatro salía encima de él. Prueba 425.
- **Las pruebas, también con la interfaz nueva** (31-dic-2026): al compilar se pasaban solo con la antigua. Las nueve que miran cómo está hecha la antigua salen «saltadas»
  (`de_la_antigua`).
- **Ver una foto ya no impide borrarla** (31-dic-2026, lo encontraron las pruebas al compilar, con la interfaz nueva: 2 de 12 veces). En Windows, una foto abierta con el open()
  de siempre no se deja borrar ni sustituir, y la pantalla enseña las del evento: un RAW ya revelado se podía quedar sin borrar al acabar. Ahora se lee de una vez y permitiendo
  borrarla (`core.sin_estorbar`): con la pantalla leyendo sin parar, de no poder nunca (40 de 40) a poder siempre, y se ve igual de rápido.
- **Luminar, tras llevar sus catálogos a la carpeta de RawFlow** (31-dic-2026, evento de prueba con la instalada: DxO, Selección, Imagen y Retouch4me bien, y parado en Luminar).
  Se abre con «No se ha encontrado el catálogo», y RawFlow no lo veía: en un monitor al 150 % su pantalla de carga mide 1092 px, pasaba por la ventana principal (más de 900) y ahí ya
  no se miraba. Tres intentos de 96 s y parado; le habría pasado a cualquiera en su primer evento con la 5.47. Ahora la carga se reconoce por su clase de ventana, y el aviso se busca
  también mientras se espera. Con el Luminar de verdad en un escritorio oculto: visto y resuelto a los 10 s, sin ratón ni teclado.
- **Mac de verdad** (31-dic-2026): el Dock guarda «&» tal cual, no «%26»; con RawFlow en «BODAS & XV», el instalador creía que el icono era de otra y reiniciaba el Dock cada vez.
  Y al cambiar RawFlow de disco, la carpeta vieja se quedaba, vacía, si alguna vez se había abierto en el Finder (deja un `.DS_Store`; en Windows, `desktop.ini`). Prueba 420.
- **La comprobación final no confunde una IA lenta con una rota** (31-dic-2026, visto en el Mac de GitHub, sin tarjeta gráfica: 118 s una vez y más de 180 la siguiente). Decía
  «no quedó bien, abre otra vez el instalador y lo repara», y no había nada que reparar. Ahora espera hasta 7 min y, si sigue en ello, es un aviso. Prueba 426.
- **Imagen cambió el 31-dic-2026, desde su servidor y sin versión nueva** (27.10.23: por la mañana iba, por la tarde el evento de prueba se paró en el paso 4 tras 18 min y 4 intentos).
  Tres cosas a la vez: al crear un proyecto a veces ENTRA en él y no queda en la lista (se sale por su miga, «Proyectos /»: 9 s, antes 90 s y reiniciarla); el botón «Revisa
  ediciones» ya no abre la descarga, despliega «Revisa en Adobe» (la de siempre) y «Revisa en Imagen» (su editor); y su registro llama de otra manera a empezar y acabar
  (`unified_download_started`, `unified_xmp_download_finished`): sin entenderlo se esperaba el tope con las ediciones ya puestas, 5 min con 2 fotos y 27 con 800. Se conocen los nombres nuevos y los
  viejos. Visto y descargado con la Imagen de verdad en un escritorio oculto, sin ratón. Pruebas 436 y 437.
- **Buscar versiones nuevas insiste** (31-dic-2026, visto a la vez en un Mac de GitHub y en el PC): GitHub falla a ratos un segundo y RawFlow se quedaba sin saberlo hasta otro día. Tres intentos (ninguno
  más si dice que no existe o que son demasiadas preguntas), y la lista para el Mac, de 30 en 30 en vez de 440 KB de golpe. Y en el Mac ya no queda el archivo vacío de sus preferencias de antes. Prueba 442.
- **Cuándo ha terminado Imagen** (31-dic-2026, el mismo cambio). El botón «Revisa ediciones», que solo salía al terminar, está ahora desde «Subiendo fotos · 0%»; si RawFlow llegaba a leerlo (blanco
  sobre rojo: casi nunca), se iba a descargar sin nada editado. Ya solo vale el estado, y se toma de la tabla que da la propia Imagen por accesibilidad (`pasos/imagen_directo.py`: 0,06 s, exacto; la
  pantalla no leía «Edición · Casi listo» y se esperaron 3 min a ciegas). De ahí sale también cuánto dice Imagen que falta. Sin esa tabla, la pantalla, como siempre. En el Mac, lo mismo por pantalla. Prueba 441.
- **Bridge, sin su diálogo ni el ratón** (31-dic-2026, `pasos/bridge_directo.py`). RawFlow deja en Bridge un preajuste de exportación suyo, «RawFlow» (JPEG, calidad 12, en una subcarpeta junto al
  DNG), y lo pide por el menú; cada JPEG acabado, y con sus metadatos, pasa a «Imagen AI». Píxel por píxel lo mismo que por el diálogo (comparado con el Bridge de verdad). Bridge solo lee los preajustes al
  abrirse: por eso el preajuste es fijo y se escribe antes. Si un intento se corta, Bridge sigue solo y el siguiente aprovecha lo hecho. Y que Bridge está en la carpeta lo dice el título de su
  ventana: con una o dos fotos que faltaran, sus nombres mal leídos («DSQ5», «I elemento») paraban el paso. Prueba 439.
- **Los dos instaladores, más a fondo** (31-dic-2026: «que todo funcione sin detalles y que todo debe estar en la carpeta que seleccione»). Instalado de verdad, entero, con
  `arnes/instalador/entera.py` (por su ventana, abrir, reinstalar, mudar de disco con un corte a la mitad, nombres raros, lo que no debe dejar y quitar), mirando cada vez qué queda fuera:
  - Salían dos restos a la temporal: la copia del desinstalador (5 MB cada vez: sin ser administrador, Inno no puede borrarla) y un «Setup Log». Ya no.
  - Los eventos van en esa misma carpeta: antes de instalar se dice si, tras RawFlow y su IA, ahí no cabe una boda (unos 100 GB, lo que pide RawFlow para empezarla), y al acabar también.
  - Ni en Dropbox, iCloud o Google Drive (antes solo OneDrive), ni, en el Mac, en un Escritorio o unos Documentos que iCloud sube: la ruta es la de siempre y no se notaba.
  - Al mudar dice qué hace y cuánto falta («Trayendo lo tuyo · 7.8 GB de 25.1 GB · quedan unos 4 min»).
  - En el Mac, `Datos/instalacion.log` también con la ventana, y «Copiar detalles» si algo falla. Su LÉEME explica el aviso de macOS 15 (el truco del clic derecho ya no existe).
  - Un evento con la RawFlow instalada no deja nada en Windows fuera de su carpeta (397,295 archivos mirados antes y después): solo su acceso, su ficha y, en cada programa, su preajuste. Prueba 440.
- **Un rótulo a 2 px** (31-dic-2026): «Proyectos» de Imagen se pulsa por su sitio calculado y, por caer justo fuera del texto, acababa usando el ratón. `uia.en_punto` acepta lo que tenga nombre a 14 px. Prueba 438.
- **Las etiquetas, con el equipo ocupado** (31-dic-2026, evento real de las 23:42 con el Tráiler trabajando a la vez): su IA iba con prioridad baja y lo que tarda 6 s tardó 173, a 7 del límite; se habría
  quedado sin ellas. Es lo último del evento: prioridad normal y más margen (también al cargar CLIP y Gemma, que se habrían dejado fuera de la Selección).
- **Pruebas con el equipo a tirones** (31-dic-2026): con otra sesión a tope el PC da pausas de hasta 1,5 s y las que miden animaciones fallaban al azar (13 distintas en dos compilaciones). La que
  falla se repite y solo vale si pasa dos veces seguidas; el resultado dice cuáles fueron (`td.a_la_otra`).
- **Bancos al azar para Imagen y Bridge** (31-dic-2026, `arnes/azar/azar_imagen.py` y `azar_bridge.py`: miles de pasos contra una Imagen y un Bridge de mentira caprichosos). Salieron cinco cosas: sin leer el
  botón rojo «Descargar ediciones» se pulsaba «Solo ediciones» y el sitio calculado ya no era (Imagen alargó ese diálogo: ahora, por su nombre); Imagen se metía en el proyecto justo entre mirar y pulsar
  (18 atascos de 203; ahora 0 de 641); Bridge recién abierto tarda en elegir las fotos y a la cuarta se usaba el ratón; una lectura fija y equivocada («720» → «20»), también; y lo que Bridge seguía
  haciendo tras un «Parar» quedaba entre los DNG. Prueba 443.
- **Luminar, contra uno de mentira caprichoso** (1-ene-2027, `azar_luminar.py`: 25,000 pasos al azar): si Luminar perdía la orden de «Pegar ajustes», se exportaba la boda entera sin CINEMA y solo
  se notaba al final; ahora se ve (ni «Pegando…» ni el menú Exportar en gris) y se pega otra vez antes. Si pierde la de «Exportar», se pide otra vez. Un menú que se cierra solo, una foto que aún
  carga o un control que tarda ya no acaban en el ratón: de 67 de cada 100 pasos con plan B a 7. Y el preajuste se busca por el rótulo que lleva dentro, no por «los de al lado». Prueba 444.
- **JPEGmini, contra uno de mentira caprichoso** (1-ene-2027, `azar_jpegmini.py`; es el único paso que reescribe las fotos finales en su sitio): con otra tanda tuya en JPEGmini a la vez, su
  «terminado» se tomaba por el del evento, se cerraba a medias y quedaban fotos sin aligerar marcadas como hechas. Ahora cada tanda va por su identificador, sus fotos y lo que de verdad cambió en
  el disco. Una foto que añades mientras trabaja ya no se da por hecha. Ninguna foto perdida ni rota en ninguna tanda. Prueba 445.
- **Retouch4me, contra motores de mentira caprichosos** (1-ene-2027, `azar_retouch.py`: mueren, se cuelgan, se frenan, no cargan): si el primero acababa una foto mientras los otros cargaban, salía
  «0 s por foto · quedan 0 s». Un motor que se queda callado se cambia por otro sin gastar un intento del paso. Ninguna foto a medias, repetida ni perdida. Prueba 446.
- **Interfaz, 1-ene-2027** («mejora la interfaz y sus animaciones»; `rawflow/ui/isla_criba.py`). Las tres pantallas que desentonaban:
  - *Modo selección*: dentro de la pieza iba la animación de la interfaz antigua, pequeña y con mucho negro. Ahora, la foto que la IA mira en grande (1100 px, una cada 1,2 s), cada apartada con su
    motivo volando a su contador, y el evento entero en una hoja (las buenas cogen color, las malas se apagan). En el Mac, que no manda miniaturas, con las fotos de la carpeta.
  - *La cola*: la foto de cada evento en la lista; y con solo la cola, sus fotos en el inicio en vez de un hueco.
  - *«Se detuvo»*: la foto se queda, apagada, y la pieza dice debajo qué pasó (antes, una pieza sola en medio de la pantalla).
  - En el inicio, las fotos se corren un pelo con el ratón, cada una según lo lejos que esté.
  - Fallo de siempre, en las dos interfaces: «Revisar descartadas» se escondía en cuanto salía. Y la carpeta de las descartadas se abría encima de lo que se estaba enseñando: ahora, al acabar.
  - Cerrar RawFlow mientras se leen fotos para la pantalla podía acabar en caída (se vio con la Selección suelta; el riesgo ya estaba en las demás): ahora se espera a esos hilos.
  - Visto con 48 RAW de una boda real. Medido: 2 a 7 ms por cuadro en 1920 × 1080 y hasta 11 en 4K; quieta, nada. Pruebas 447 y 448.
- **«Elegir todas» en Luminar** (1-ene-2027, evento real de 2 fotos con la instalada: 8 pasos en 9:58, pero 18 s de ratón y teclado). Entre enfocar la cuadrícula y mandarle Ctrl+A, RawFlow
  le devuelve el primer plano a la persona; Luminar cree entonces que no tiene el teclado y la orden se pierde. Reproducido con el Luminar 1.29.3 de verdad en un escritorio oculto (falla siempre en
  ese orden y nunca en otro). Ahora va pegado a cada tecla el aviso de Windows «tienes el teclado» (`WM_SETFOCUS`), que no trae nada al frente: 8 de 8, seis de ellas quitándole el primer plano 50
  veces por segundo. Y un menú abierto se cierra apagando su botón: con Esc, el de Exportar se quedaba encima de las fotos. Prueba 449.
- **«Guardar como» de Luminar** (1-ene-2027, recorrido real de las 04:25): Windows no atendió el primer «Guardar»; RawFlow no insistía, miraba 30 s la ventana grande en vez del diálogo y
  perdía un intento del paso (46 s). Ahora se pide hasta cinco veces y a la tercera cierra el diálogo y abre otro: con el Luminar de verdad ignorando cuatro seguidos, 4,5 s. Prueba 450.
- **«CINEMA», a la primera** (1-ene-2027, recorrido real de las 05:25: 23 s y más de un clic, frente a 6 s y uno). RawFlow pulsaba en cuanto veía el preajuste, con la foto aún cargando.
  Ahora mira la foto (solo la pantalla, sin tocar nada) hasta que se ve y deja de cambiar, como mucho 6 s. Además: una orden perdida dentro de un menú se repite ahí mismo, la cuadrícula se
  pide otra vez y «Pegar ajustes» insiste cinco veces; en el Luminar de mentira caprichoso, acabar en el ratón baja del 7,2 % al 1,1 % de las veces. Y dos ventanitas que Windows 11 pone dentro de
  cada programa («UAC input indicator») se tomaban por menús abiertos: se iban hasta 2 s en querer cerrarlas cada vez. Prueba 451.
- **Pasos, Programas y Ajustes** (1-ene-2027, «sigue puliendo»). En Pasos las cinco últimas tiras eran la misma foto: ahora cada una acaba su motion con su seña (`isla_motion.sena`): DxO a medio
  limpiar, la Selección enfocada y con su ✓, Imagen a medio dar color, Retouch4me con la cara de cerca, Luminar con su luz, CineSlide en fotogramas y JPEGmini encogida. Programas dice la versión
  de cada uno (y cuál es la nueva) y cada círculo enseña en tu foto lo que hace, uno tras otro al abrirse y con el ratón encima. Ajustes se abría con un cuarto de segundo en negro: el engranaje
  de la barra sube rodando hasta su título, y al cerrar vuelve. Prueba 452.
- **CineSlide y DxO, al azar** (1-ene-2027): `arnes/azar/azar_cineslide.py` y `azar_dxo.py`. DxO, sin fallos. En CineSlide, una sola respuesta lenta tiraba el video entero, y «Parar» podía
  tardar un minuto en notarse si no contestaba. Prueba 453.
- **Los dos instaladores** (1-ene-2027, «mejora el instalador tanto en Mac como Windows»). La descarga de la IA (26 GB, unos 20 min) era un solo número: ahora se ve pieza por pieza (motor, CLIP,
  SigLIP2, DINOv2, Gemma 4), cada una con su aro y su ✓, y a cuántos MB/s. Lo que no queda bien se arregla ahí mismo: «Reparar», o «Seguir con la IA» si se dejó a medias (antes, cerrar y volver a
  abrir). Un disco que se conecta con el instalador abierto sale solo. En el Mac, además: **tras elegir un disco y volver atrás, «¿Dónde?» se quedaba en blanco y sin salida** (lo sacó
  `arnes/azar/azar_instalador.py`); si la IA no cabía no dejaba instalar nada (ahora va sin ella, como en Windows); con un evento en marcha lo dice antes de empezar; el avance sale en el icono del
  Dock; y un RawFlow que había acabado pero tardaba en cerrarse ya no es «No se pudo». Las guías de Windows aún hablaban de «Siguiente». Pruebas 374, 412, 413 y 454.
- **Luminar en el Mac, como en Windows** (1-ene-2027, «sigue mejorando»; `arnes/azar/azar_luminar_mac.py`, miles de pasos contra uno de mentira caprichoso). Se escribió sin un Mac y le
  faltaba lo aprendido aquí: si no encontraba su último catálogo (pasa siempre tras cambiar los catálogos de carpeta) el evento se paraba; si se perdía la orden de ir a la carpeta,
  el selector se quedaba en la de Retouch4me y Luminar exportaba encima de ellas; una foto cortada podía llegar a las finales; y si se cerraba exportando una boda, RawFlow lo esperaba
  40 minutos (esto último, también en Windows: `luminar_win.paciencia` y mirar si sigue abierto). Las órdenes que se pierden se repiten. Una app colgada que no contesta a «ciérrate» ya no
  tira el evento (`pipeline._reset_app`, `imagen_ui._orden`). Arams con ventana, el repuesto de Retouch4me: tampoco da por buena una cortada. Prueba 455.
- **Las ventanas que solo hay en el Mac** (1-ene-2027, vistas en las fotos del Mac de GitHub; `mac/pieza.py`): «IA local», «Permisos» y «Máquina virtual» eran las últimas con la barra del
  sistema, el título en mayúsculas y un párrafo antes de poder hacer nada. Ahora son la misma pieza negra: la IA baja por partes, con sus aros; Permisos cuenta los que hay, solo ofrece lo que
  falta y se entera sola al volver de Ajustes; Máquina virtual, también, de que ya descargaste Windows. En Ajustes › Pasos, un Mac sin Luminar decía «8 de 8». Prueba 456; para verlas sin Mac,
  `arnes/pantallas/mac_ventanas.py`.
- **En el Mac, la carpeta que se pide** (1-ene-2027; `imagen_ui.Screen.goto_folder`): antes de aceptar se mira que la ruta esté escrita. Si ⌘⇧G se perdía, el selector se quedaba en la
  última carpeta, la del evento anterior, y Imagen habría subido (y cobrado) aquellos DNG. Prueba 455.
- **Imagen no sube las fotos de otro evento** (1-ene-2027; `imagen_ui.otra_carpeta` y `ruta_ajena`): el registro de Imagen apunta la carpeta exacta que recibe («files.isDirectory»); si no es
  la de este evento, el paso se para antes de subir nada, en Windows y en el Mac. Y el candado del diálogo de descarga, lo último antes de pagar, en Windows no servía: le bastaba leer «DNGs».
  En el Mac era al revés, podía pararse con el evento bien porque la ruta sale a trozos. Prueba 457.
- **El último ✓ de la IA** (visto allí también): el instalador no llegaba a enseñar completa la última pieza, porque RawFlow terminaba antes de que la leyera.
- **«IA local» en el Mac no se cerraba** (1-ene-2027): ni con «Cerrar», ni con Esc, ni con el botón rojo, también en la 5.46. `reject` llamaba a `close` y Qt, al cerrar, llama a `reject`.
  Por eso tampoco aparecía «Análisis profundo» tras instalar Gemma. Prueba 456.
- **Ajustes › Pasos, en la pantalla de un Mac pequeño**, se salía por la derecha (visto en las fotos del Mac de GitHub): las barras de tiempo se encogen (`dibujos.Tiempo`). Prueba 173.
- **«Se detuvo en el paso…»** lleva «Reintentar» (1-ene-2027): el aviso lo nombraba, y el botón estaba detrás, tapado.
- **Imagen en el Mac, con la lógica de Windows** (1-ene-2027; `pasos/imagen_mac.py`). Llevaba su propia copia de noviembre, con los botones buscados en los puntos de una pantalla de 1280 × 832: en
  otro Mac, o con un monitor, no estaban ahí, y el número de fotos dejó de leerse el 31-dic. Ahora todo se decide en `imagen_win` y el Mac solo pone las manos: gana el perfil y las herramientas
  de siempre, los anuncios, salir del proyecto si Imagen se mete en él, la prueba agotada… Lo mismo con Bridge (`bridge_explorar`, `bridge_exportar`) y Arams con ventana. Con dos pantallas, la
  ventana ocupa la principal (`imagen_ui.pantalla`): se estiraba por las dos y media quedaba donde RawFlow no mira. Prueba 458.
- **Lo que sacaron los bancos nuevos** (`arnes/azar/azar_imagen_mac.py`, `azar_bridge_mac.py`, `azar_arams_mac.py`). En los dos sistemas: un clic perdido en «Crear proyecto» dejaba apuntado uno que
  no existía y el evento, sin salida; leer una vez «80» por «800» creaba otro proyecto, que se paga; en un monitor de 1440 puntos de alto no se veía la primera fila de la lista; y la 27.10.23 ya no
  apunta con qué cuenta se creó un proyecto como antes, así que tras cambiar de cuenta «No encuentro el proyecto» no tenía arreglo. En el Mac: Bridge daba por buena la carpeta «DNGs» de cualquier
  evento, podía exportar en calidad 10 y tras un atasco repetía toda la boda; Arams fallaba con el evento en otro disco; y un rótulo sin leer una vez paraba el evento sin reintentar. Pruebas 459 y 460.
- Pruebas 402-460. En un Mac de GitHub (`probar-mac.yml`): las dos tandas, la compilación, la app abierta, `tests/mac_delante.py`, `tests/mac_luminar.py` (el paso de Luminar entero
  contra uno de mentira) y `tests/mac_fotos.py` (cada pantalla fotografiada y sus cuadros por segundo).

## 5.46 (26-dic-2026): interfaz nueva en blanco y negro, instalador nuevo, todo en la carpeta que elijas y las IA más ligeras (solo Windows)

(La 5.45 es este mismo programa: se instaló en el PC, pero no llegó a publicarse. En GitHub falló la prueba 374, que comparaba la carpeta temporal con su nombre
corto, `RUNNER~1`, y su etiqueta ya estaba usada.)

**La interfaz nueva** («me gusta la 1 y la 8, combínalas» → «Constrúyela» → «pero deja en ajustes para escoger la antigua»; 25-dic por la noche,
instalada en el PC a las 22:52)
- Fondo claro y liso, una foto tuya en grande y una pieza negra con el nombre, boda o XV y «Empezar», que cambia de forma en cada pantalla. En Pasos
  la foto se abre en sus ocho estados, con lo que tarda cada uno y su interruptor; en Programas esas ocho tiras son ocho botones redondos; al
  empezar, la pieza abraza la foto y el botón se estira hasta ser el avance. Entra en gris y acaba en color, con seis fotos finales a los lados.
- Las fotos son las del evento: las de la memoria (su vista previa, enderezada con lo que dice el RAW) y, en cuanto las hay, las terminadas. La línea
  que cruza la foto es el avance real del paso. Las malas caen en una gota que dice cuántas se apartaron.
- `ui/isla.py` es una capa opaca encima del inicio de siempre: lee de él qué hay (`Isla.lee`, 9 veces por segundo, 0,03 ms) y pulsa sus mismos botones.
  Todo lo que RawFlow sabía hacer (cola, dos eventos, Modo selección, cuenta atrás, reintentar, fotos malas…) pasa por donde pasaba.
  `ui/isla_proceso.py` hereda de `RunScreen` y solo cambia el dibujo. `ui/isla_piezas.py`: formas, iconos, curvas y fotos.
- La nueva sale por defecto; la antigua se elige en ⚙ › General › Interfaz (guarda `interfaz` y vuelve a abrir RawFlow, porque los colores entran al
  arrancar: `theme.NUEVA`). Con la nueva, Ajustes y los avisos van también en blanco y negro. Con la antigua, el inicio sale idéntico al de antes
  (0,00 % de píxeles distintos). `RAWFLOW_INTERFAZ=nueva|antigua` manda sobre lo guardado.
- Medido (sin pantalla, 1920 × 1080): 62 cuadros por segundo al cambiar de pantalla, el peor en 16,5 ms; con el Windows de verdad al 150 %, el hueco
  más largo 24 ms. Quieta no se repinta (la antigua movía el muro): 0,8 % de un núcleo durante el proceso.
- **Un motion para cada paso** («mejora sus animaciones y agrega más motions graphics», 26-dic-2026 por la tarde), en `ui/isla_motion.py`: lo que ese
  programa hace de verdad, dibujado sobre las caras de la foto (YuNet). Mover la arma por piezas; DxO la mira con una lupa que quita el ruido; en la Selección un
  visor enfoca cada cara; Imagen la endereza y la encuadra; Retouch4me repasa la piel; Luminar le pasa la luz; CineSlide las amontona, como su tema; JPEGmini la
  aprieta. Una luz da la vuelta al marco al empezar cada paso; al llegar la memoria, una onda; al terminar, destello, onda y confeti en blanco y negro. De 2 a 8 ms
  por cuadro; salen al empezar y luego cada 5 s, 12 s o 28 s según lo que lleve el paso (de media, del 2 al 8 % de un núcleo).
  Y fuera del proceso: en Pasos, cada tira hace en pequeño lo de su programa (en ola al abrir, y al encenderlo); el 3, 2, 1 de «Empezar sola», en grande sobre la foto;
  al arrastrar, las fotos caen en la carpeta; un ✓ cierra cada paso y la barra late con cada foto; las tarjetas de Ajustes entran una tras otra. Prueba 401.
- **Prueba real con 2 fotos y los 8 pasos** (26-dic-2026, `arnes\corre_real8.ps1 … -Ya`): 8:51, sin reintentos. Lo que se vio en vivo y se arregló: la pantalla tiraba
  fotos a la gota aunque la IA no apartara ninguna (ahora caen las de «Fotos malas», y solo si las hay); la barra de DxO clavada en 0 los 34 s que tardó (avanza
  también entre foto y foto, sin dar por hecha la que falta); el texto de abajo cortado; unos 20 s con el título en blanco tras el último paso («Terminando»); al
  cerrarse asomaba el inicio de antes; y con 2 finales, una sola foto a un lado. «2 eventos», fuera de la nueva (lo pidió; en la antigua sigue).
- **Un DNG ya hecho por DxO, como foto de un evento nuevo** (su «Boda - 12 dic 2026 -5.dng», arrastrado: «No hay DNG en …/DNGs» cuatro veces): se quedaba suelto en
  «Original», donde por su nombre parecía ya entregado. Pasa a «DNGs» con el nombre de su RAW (`core.adopt_dxo_dngs`): DxO no lo repite y, si ya lleva las
  ediciones de Imagen, tampoco se sube ni se cobra otra vez. Uno que se paró así sigue al retomarlo. Pruebas 398-400.
- El medidor de CPU y GPU: nunca dos a la vez, y parado a media lectura ya no la apunta en el evento siguiente (pruebas 347 y 386).
- **Todo en la misma pieza** («sigue puliendo», 26-dic-2026; instalada a las 11:24). Ajustes ya no es otra ventana encima: la pieza negra crece hasta su
  sitio, al píxel, y al cerrarlo vuelve a ser la barra con su foto (`Isla.abre_panel`, `cierra_panel`; `MainWindow._menu_en_la_pieza`). Una letra para
  todo, sin negritas ni rótulos en mayúsculas (`T.fino`, `T.rotulo`), sin rayas alrededor. Los avisos, el recorrido, las cuentas, Imagen, Historial,
  Registro, Fotos malas, los desplegables, el panel flotante y el calendario (`isla_piezas.Mes`), de la misma familia; detrás de una pregunta la ventana
  se aclara (`Isla.vela`) y los avisos cortos salen arriba. Arreglado: los botones blancos se ponían verde lima al pasar el ratón; «Guardar» y
  «Siguiente» eran más altos que su vecino; al cambiar de pestaña el fondo era gris y tapaba la esquina redonda; la página Pasos entraba con las barras
  llenas y se vaciaban (también en la antigua); y al acabar un evento la raya de la foto y los tiempos se quitaban de golpe. Ajustes responde en
  4-10 ms y su primer cuadro sale antes de 30 ms. Pruebas 395-397.
- **Pulida** («sigue puliendo la interfaz nueva y sus animaciones», 25-dic-2026; instalada a las 23:25). Se grabó cuadro a cuadro con un reloj propio
  (`arnes\pantallas\isla_video.py`) y se buscó cada salto. Salieron dos fallos: entre un paso y el siguiente la foto se ponía gris un instante, y al ir
  y volver deprisa de Pasos podía cortarse. Ahora la foto de cada paso sale fundida de la anterior; el proceso empieza con la misma imagen del inicio.
  Nuevo: las fotos entran una a una al copiar; las cifras ruedan; una luz recorre el tramo en marcha (que se vea vivo en un paso de horas); cada tramo
  acabado se hincha; el recorte deja las caras dentro (YuNet, 10 ms por foto) y el pincel de Retouch4me pasa por ellas; la foto del inicio cambia sola cada
  8 s, o al pulsarla, y descansa si nadie mira en 2 min; los iconos de Programas se dibujan solos; en Pasos, una barra dice en qué se va la noche;
  «Empieza en 3» se va vaciando; al arrastrar algo, la pieza se abre. La cola, el evento a medias y la parada, rehechos.
  Con la nueva nada suelta información al pasar el ratón: en Ajustes, el rincón lo cuenta al pulsar la fila.
- Pruebas 387 a 394; las demás corren con la antigua. Con la nueva puesta pasan todas menos cinco, que buscan el lima o el sitio de antes.

**El instalador, como el de Comprobantes** («hazlo así el instalador», con su captura)
- Cinco pantallas animadas y casi sin texto: «¿Dónde?» (los discos), la carpeta, el número que cruza la ventana, «Listo.» (las fotos salen de la
  carpeta en RAW y se revelan; al lado, tus eventos y tus fotos) y «No se pudo.», que dice por qué y deja elegir otro disco.
- Es la ventana de Comprobantes (C# + WPF: el .NET que ya trae Windows, un .exe de 700 KB sin nada que instalar) con las piezas de RawFlow:
  `windows/ventana/Ventana.cs` dibuja, `Equipo.cs` mira los discos y lanza la instalación, `compila.ps1` la compila.
- Quien instala sigue siendo Inno Setup. Abierto a mano, `RawFlow.iss` saca la ventana y espera (`InitializeSetup`); ella vuelve a lanzar el
  mismo instalador en silencio con la carpeta elegida, igual que las actualizaciones, y va leyendo por dónde va. En silencio nada cambia: las
  RawFlow ya instaladas se actualizan como siempre. Si la ventana no se puede enseñar, o con `/CLASICO=1`, sale el asistente de Inno.
- Con un evento en marcha no deja empezar, y sigue sola cuando termina. Tampoco acepta una carpeta de OneDrive (subiría la IA a internet) ni una
  dentro de la que ya tiene RawFlow.
- La letra grande es Montserrat (libre): la de Comprobantes, Clash Display, no se puede publicar, y este código es público.
- Los registros que Inno deja en `%TEMP%` («Setup Log…»): RawFlow guarda el de su última instalación en `Datos\instalacion.log` y borra los demás suyos.
- Probado con el instalador completo, en su versión de prueba y en un escritorio oculto: con doble clic la ventana sale en 2,5 s, instala con su
  porcentaje de verdad y no abre RawFlow por su cuenta; en silencio, 12 s trayendo la IA, los ajustes y el historial de antes; y al desinstalar
  respeta un archivo ajeno que había en la carpeta. Falta verlo en un equipo limpio.
- Para verla sin instalar nada: `compila.ps1 -Salida x.exe -Pruebas` y `x.exe --cuadros <carpeta> --demo mudar|nuevo|actualizar|lleno|evento|error|queda`.
  Pruebas 373 y 374.

**Una sola carpeta** («que el instalador seleccione dónde se va a instalar todo, sin excepción, que no salga nada»)
- Estaba en seis sitios: `%LOCALAPPDATA%\Programs`, `%APPDATA%\RawFlow`, `%LOCALAPPDATA%\RawFlow` (25 GB), `Library` del usuario, el registro de
  Windows y el almacén de credenciales; más `%TEMP%`. Ahora, `carpeta.datos()` (`rawflow/carpeta.py`), al lado de RawFlow.exe.
- El instalador lista los discos con su espacio libre y no acepta USB, discos que no sean NTFS, sin sitio o sin permiso, ni rutas de más de
  80 letras (dentro de la IA las hay de 157 y Windows admite 260). Si la carpeta ya tiene otras cosas, RawFlow va en la suya, dentro.
- Lo de antes lo trae `RawFlow.exe --mudar`, con barra. En el mismo disco es instantáneo; a otro copia, vuelve a leer cada archivo, lo compara y
  solo entonces borra el original. Si se corta o falla, no se pierde nada: la IA se usa desde donde estaba y la vez siguiente sigue.
- El Python de la IA lleva su ruta escrita por dentro (el lanzador de uv): al mudarse se cambia por el del propio Python, que la lee de
  `pyvenv.cfg` (`carpeta.arregla_ia`). Con la IA de verdad copiada de C: a E: (3,6 GB en 10 s): carga PyTorch, ve la tarjeta y no abre ni un
  archivo del sitio viejo.
- **Desinstalar borraba la carpeta entera** (`filesandordirs {app}`): con carpeta libre se habría llevado lo que tuvieras dentro. Ahora solo lo
  suyo, por su nombre, y pregunta si borrar también los datos (por defecto, no).
- QtAwesome copiaba 24 archivos de letra a la carpeta de fuentes de Windows: ahora los lee del programa (`rawflow/ui/iconos.py`). Los que ya hay
  se quedan: los comparten CineCaptions y Tráiler automático.
- Cómo se comprobó que no se sale nada: la tanda entera de pruebas con `AppData` y la carpeta del usuario apuntando a carpetas trampa
  (`RAWFLOW_DATOS=<carpeta>`), y lo vigila la prueba 372. Pruebas 371-373.

**Menos texto, más movimiento** (25-dic-2026, «sigue puliendo más y mejora todas secciones y pestañas, menos texto y más motions»; instalada en el PC ese día)
- En diez pantallas (el inicio, las cuatro pestañas de Ajustes y cuatro ventanas) se leían 2,033 palabras; ahora, 422. Lo cuenta
  `.claude\arnes\pantallas\palabras.py`.
- `rawflow/ui/dibujos.py`, nuevo: 37 dibujos (solo QPainter), uno por opción. Todos empiezan y acaban en la misma postura, así que se tocan una vez, se
  repiten mientras se miran y paran sin saltar; apagada la opción, en gris. Qué hace cada fila se lee solo al mirarla (ratón o tabulador), en el rincón
  de la barra de pestañas, con la escena en grande (`Explica`). Si la ventana es tan baja que no cabe, en su globo de ayuda.
- Pasos: una línea une los ocho; un paso apagado se rodea y la luz que baja al abrir despierta solo a los encendidos (`Camino`). Los tiempos bajan en
  escalera: cada barra empieza donde acabó la anterior (`Tiempo`). General: las 18 opciones en dos columnas, sin bajar. Programas: los siete a la vista;
  cómo está cada uno lo dice la insignia de su icono, y «Desinstalar» es solo su papelera hasta que te acercas. Soporte: ocho losetas en vez de ocho filas
  con párrafo; los 45 datos del equipo, plegados (el buscador los abre si lo que buscas está dentro).
- Al cambiar de pestaña la página llega pieza a pieza desde donde fue la marca (`Entrada`: una foto de la página, no recoloca nada) y el engranaje gira.
  De 9 a 11 ms por clic. Con el Windows de verdad (escritorio oculto), la vuelta más larga fue de 21 ms en el monitor al 100 % y de 32 en el
  del 150 %. En el simulado, el 95 % de las vueltas baja de 11 ms, igual que antes.
- El inicio: el disco de destino es una barra (lo ocupado, lo que ocupará el evento y lo libre) y las cuentas van en su ayuda. Fuera lo que se repetía.
- La pantalla de proceso: CPU, GPU y memoria con la curva de sus últimas 48 mediciones (`live.history`). Avanza con cada medición: ni un fotograma de más.
- El recorrido, en tres escenas. «Antes y después» barre la foto al abrirse. Los avisos traen su icono dibujado, y «Fotos malas», sus teclas.
- De paso: «Restablecer» pintaba encendida «Adelantar Retouch4me», que viene apagada (en los ajustes quedaba bien).
- Pruebas 382-386. Se ha comprobado con `mutar_interfaz.py` que cada una se entera si se rompe lo suyo.

**La interfaz, más pulida** («sigue puliendo más la interfaz del programa y sus animaciones»)
- «Empezar» se abre como una mancha lima desde donde lo pulsas y deja detrás la pantalla de proceso, ya montada (`RunScreen._pinta_ola`; con
  «Reducir movimiento» y en el Mac, el fundido de siempre). Al acabar, tres fotos finales salen como copias en papel (`_fin_prints`). Cada cuadro de la
  mancha son 3,6 ms de procesador a 1080p y 7,5 a 3440×1440 (el primer intento, 11-17 y 20). Vista con el Windows de verdad en un escritorio oculto:
  no enseña nada hasta tener su primer cuadro (a los 0,13 s del clic), y solo entonces se esconde la ventana de RawFlow: sin fogonazo negro ni un
  instante de escritorio. Ahí salió también que, en un monitor al 150 %, la última columna de píxeles se quedaba en lima todo el evento (`_px`).
- El inicio (`rawflow/ui/piezas.py`): sin memoria, una tarjeta asoma en el botón; mientras se lee, una luz lo recorre (la rayita de antes salía
  suelta, por fuera del panel); el número sube contando sin bailar; las teclas Boda / XV se hunden de verdad (con hoja de estilo salía una media
  luna negra); y una barra dice en qué paso se va el tiempo. Sin texto de espera, como pediste el 9-dic.
- El resultado: la tira de fotos sin hueco y tres cifras que suben contando. El historial, de tabla con todo cortado a una lista que se lee.
- Ajustes: el buscador redondo de verdad (con el radio mayor que medio alto, Qt lo pintaba cuadrado), la marca de la pestaña se desliza, y en
  «Programas» el ⋯ y la flecha ya no quedan fuera de la vista cuando un programa tiene dos avisos (la fila pedía 880 px y caben 763).
- La tarjeta de la memoria montaba el tiempo encima de «ARW». Pruebas 376 y 377.
- La Selección en su sitio (`cullview.py`): iba pegada a la izquierda y el panel se salía de la ventana; el contador y la fila de fotos daban saltos
  de más de 100 px al pasar de una horizontal a una vertical, y las viejas se pintaban encima de la nueva. Ahora nada salta, va a 60 cuadros por
  segundo (pintar uno son 2 ms) y usa siempre la letra de RawFlow. En una ventana baja ya no se sube a la cabecera.
- Los desplegables son una pieza propia (`piezas.Combo`): a la derecha, Qt les tapaba las esquinas con la casilla de Windows, y la rueda del ratón
  los cambiaba sin querer al bajar por Ajustes. «Configurar Imagen», alineada, y con «RawFlow» elegido quita lo que no se usa. Prueba 379.

**Fallos raros que salieron al probar**
- RawFlow se cerraba de golpe al salir si aún se leía una memoria que habías quitado (Qt no perdona destruir un hilo trabajando): 13 de 30 veces en
  la prueba, ahora 0 (`MainWindow._hilos`, `_cerrada`). Era también lo que cortaba la tanda de pruebas tras la 357.
- La Selección IA podía fallar al empezar («Unsupported operator type PRELU»): OpenCV apunta sin candado lo que sabe leer (`_lee_tflite`).
- Los programas que abre RawFlow heredaban su carpeta de DLL: por eso Bridge bloqueaba el instalador (`carpeta._suelta_dll`).
- «✓ Listo» se quedaba en blanco si el aviso de «quitaron la memoria» llegaba a mitad, y «Pon la memoria…» duraba un instante. Prueba 375.
- Si habías abierto «Configurar Imagen», RawFlow podía caerse al cerrarse: PySide 6.12.1 cae cuando una señal va tal cual a un método que tapa a uno
  de Qt («Cancelar» → `reject`). Reproducido en 20 líneas sin RawFlow; con una lambda por medio, no. Prueba 378, que lo vigila en todo el programa.
- Las pruebas no recogían sus carpetas temporales: 4.851 en diez días, casi 5 GB. Ahora se las llevan al acabar (`recoge`). Prueba 381.

**Las IA de la Selección, con las mismas respuestas** (CLIP, etiquetas, DINO y Gemma, idénticas en 160 fotos con el código definitivo, 25-dic)
- CLIP y los dos SigLIP2 cargan solo la mitad que mira la foto: las huellas de sus frases, que son siempre las mismas, se guardan. La tarjeta pasa
  de 4,0 a 1,8 GB, y Gemma cabe a su lado más veces.
- Gemma lee sus pesos directos a la tarjeta (antes, 15 GB por la RAM) y prepara cada lote con la tarjeta ocupada en el anterior. Los lee en
  SOLO LECTURA (`abre_pesos`): Windows le aparta 14,5 GB como mucho, y antes 20 (abiertos con safetensors, «por si se escribe», eran 31,5 durante
  toda la Selección, con DxO al lado). Prueba 380. Con 160 fotos pasó de 67 a 36 s, medido antes de ese último cambio; con él, solo hay una medida, con
  el PC al 100 % (84 s): falta medirlo en reposo.
- Al terminar la copia, CLIP y Gemma acaban y **sueltan la tarjeta**: antes seguían cargadas todo el paso de DxO. Si Gemma no cupo, lo intenta
  otra vez en el paso 3.
- Arreglado: con DxO apagado, a las fotos que aún se medían al empezar el paso 3 se les quitaba la imagen para Gemma, que no las miraba nunca.
- Medir una foto vertical buscaba las caras tres veces; ahora dos (11 % menos de procesador, medidas idénticas en 27 fotos).
- Las etiquetas del final abren las fotos de 8 en 8. Los ayudantes ya no dependen de los «kernels» que transformers busca en internet.
- Librerías: todas al día. `tokenizers` 1.0.1 (24-dic) no se puede poner: transformers 5.27.1 pide menos de 0.24. Pruebas 368-370.

## 5.44 (24-dic-2026): Bridge exporta aunque estés usando el PC (Windows)

- «No se abrió Exportación personalizada» (23-dic, «Boda - 12 dic 2026»: 3 intentos perdidos). El video del fallo lo enseña: con el menú «Archivo»
  abierto, un clic de la persona en su ventana hace que Windows lo cierre, y el clic de RawFlow caía en la miniatura de debajo: de 150 elegidas
  quedaba 1. Ahora «Seleccionar todos» y «Exportación personalizada» se le piden a Bridge por el número de su menú (`ws.menu_command`): sin ratón, sin
  teclado y sin tenerlo delante. Con Bridge de verdad: 6 de 6, y la ventana sale en 0,9 s.
- Si eso no se pudiera, sigue el ratón, pero cada clic mira justo antes que el menú siga abierto (`Screen.in_menu`); si no, no pulsa.
- En cada repetición se vuelven a elegir todas y se comprueba (antes podía exportar una sola). Si la ventana se abre tarde, se usa. Prueba 367.
- Para probar Bridge sin molestar (escritorio de Windows oculto): `PROGRAMA\.claude\arnes\bridge`.

## 5.43 (24-dic-2026): lo entregado no se edita otra vez (Windows)

- **Lo ya entregado no se edita otra vez.** Si Luminar fallaba, lo apagabas y en «Fotos finales» había algo tuyo (un PDF, una carpeta, el
  «desktop.ini» de Windows) o una foto estaba abierta, la entrega se quedaba en «Original/Retouch4me»; al recuperar luego una mala con Luminar
  encendido, todas las entregadas volvían a pasar por él y no quedaba ninguna como se entregó. Ahora lo tuyo no estorba (`core.bring_finals`),
  una carpeta tuya de ahí dentro se aparta en vez de borrarse (`core.only_new`), y si una sigue abierta el pase no empieza: dice cuál es y pide
  cerrarla y pulsar Reintentar (`core.delivered_left`).
- Dos DNG de la misma foto, uno cortado: cuenta el entero (`core._dng_index`). Un .xmp abierto o un `motivos.txt` ilegible ya no cortan el
  cierre del evento. Un historial de tiempos o una cola estropeados por un corte de luz: se usa lo que se lea.
- Medido con eventos inventados al azar (cortes, reintentos, fotos abiertas, cambios a mano): antes, 23 con fallo de 808; después, 0 de 1,926.
  Prueba 366. El guion: `PROGRAMA\.claude\arnes\azar`.

## 5.42 (21-dic-2026): «Este equipo» en Soporte y las novedades en su tarjeta (Windows)

- ⚙ › Soporte › **Este equipo** (`rawflow/sistema/huella.py`): la huella del PC («RF-XXXX-XXXX-XXXX-XXXX», del UUID y
  el número de serie de la placa, el procesador y el disco del sistema: no cambia al reinstalar RawFlow ni Windows),
  nombre, IP local y MAC, ID de Windows (MachineGuid), placa, disco, procesador, gráfica, memoria y sistema, con
  «Copiar» y «Copiar todo». Se lee del propio equipo; la IP pública solo con «Ver IP pública» (api.ipify.org). El
  informe de soporte lleva solo el nombre del equipo y su huella (sin IP ni números de serie).
- «Este equipo», con lo que un programa lee para reconocer un PC: 39 filas en 6 grupos (`huella.SECCIONES`).
  Nuevo: usuario y dominio, ProductId y fecha de instalación de Windows, SID del equipo y del usuario, perfil de
  hardware, ComputerHardwareId, id de telemetría, de Windows Update y de publicidad; modelo, BIOS, serie del chasis,
  id del procesador (CPUID) y módulos de RAM con su serie; todos los discos internos y la serie de cada volumen; MAC de
  fábrica de Ethernet, Wi-Fi y Bluetooth; id PCI y UUID de la gráfica (NVIDIA); pantallas (EDID con serie); TPM, huella
  de su clave EK y arranque seguro. Solo se lee; lo que no responde sale «—» y el panel sigue. La huella RF no cambia.
  Medido en este PC (7 tandas alternando): 0,85 s leerlo todo, frente a 2,79 s de la consulta anterior con la tercera
  parte de datos (el disco del sistema ya no pasa por `Get-Partition`, 1,3 s; del procesador solo se pide su id).
- (22-dic, sin subir versión) «Este equipo», 45 filas: tipo (SSD NVMe/SATA) y firmware de cada disco y su ID mundial
  (EUI-64/WWN), GUID de cada volumen, DUID de DHCPv6, propietario registrado, idioma y zona horaria, resolución de las
  pantallas. Cada nombre lleva un punto de color (forma la huella · grabado en el hardware · lo pone Windows · igual en
  otros PC) y, al pasar el ratón, qué es y cuándo cambia (`huella.NOTAS`). Un «—» dice por qué si se sabe («el
  fabricante dejó «Default string»»); abajo, «43 de 45 datos · leídos en 0,5 s» y «Volver a leer». Si PowerShell no
  contesta se avisa y la placa, la BIOS y el sistema salen del registro. Las unidades y las pantallas se leen con
  kernel32/user32 (0,5 ms, sin otro proceso). Medido: 0,45 s de mediana en 6 lecturas (antes 0,85 s).
- (22-dic, sin subir versión) «Desinstalar de raíz», más hondo (`programas_admin.deep_scan`). Ahora también quita lo
  que Windows apunta de cada programa en sitios donde su ruta no aparece tal cual: UserAssist (nombres en ROT13),
  rutas como `{GUID de carpeta}\resto` y `\Device\HarddiskVolumeN\resto` (se traducen con `_norm`), el icono junto al
  reloj (`NotifyIconSettings`), mosaicos del menú Inicio, avisos (`Notifications\Settings`, `PushNotifications`),
  volumen por programa (`Audio\PolicyConfig\PropertyStore`), listas de saltos (`JumplistData` y los
  `.customDestinations-ms` que solo hablan de él), accesos recordados (`UFH\SHC`), «Abrir con» de cada extensión
  (arreglando `MRUList`), últimas carpetas de Abrir/Guardar (`ComDlg32`, arreglando `MRUListEx`), los avisos de
  «programa nuevo para este tipo», el `.msi` guardado en `Windows\Installer` y las carpetas del menú Inicio que quedan
  vacías. Cada programa lleva sus identificadores exactos (`Prog.ids`); nunca se borra por parecido de nombre ni por un
  .exe genérico (`bridge.exe`, `pureraw.exe`). Si el desinstalador oficial ya no existe (carpeta borrada a mano), se
  quita su ficha de «Aplicaciones instaladas» y todos sus restos, en vez de quedarse sin poder hacer nada. Antes de
  desinstalar se cierra todo proceso que corra desde las carpetas del programa (ayudantes, actualizadores). Ensayo de
  solo lectura en este PC: 1625 rastros entre los 7 programas (antes 1543: 82 más, ninguno de menos, revisados uno a
  uno); la búsqueda a fondo tarda 11 s (antes 17 s). Fuera a propósito: cachés que Windows guarda en un solo bloque
  para todos los programas (`AppCompatCache`, `CloudStore`, `AppListBackup`), BAM (solo SYSTEM) y las carpetas del
  usuario (catálogos de Luminar, fotos).
- (22-dic, sin subir versión) Prueba de 5 fotos «sin que me toque el mouse o el teclado para el monitor derecho»: el
  evento corrido sin la ventana de RawFlow, con un candado (todo `SendInput`, `SetCursorPos` y `SetForegroundWindow`
  de `winscreen` bloqueado y contado) y un vigía que mira 20 veces por segundo qué ventana está delante. Copiar, DxO,
  Selección IA, nivelado, Retouch4me, CineSlide y JPEGmini: 0 clics y 0 teclas.
  - JPEGmini se ponía delante al abrirse y se quedaba con el teclado todo su trabajo (2,1-2,3 s con 3-5 fotos; en un
    evento, el paso entero). Ahora el teclado vuelve a la ventana que tenías delante (`winscreen.keep_away`): 0,06-0,10
    s. Minimizarlo además se probó y se descartó: minimizado tarda un 30 % más (4,1-4,4 s frente a 3,1-3,2 s,
    alternando 3 y 3 veces).
  - DxO enseña dos ventanas (al empezar y al acabar) en la pantalla principal; en un evento el gancho de siempre
    (`winscreen._hook_loop`) las manda al monitor izquierdo: asoman 0,02-0,10 s en el derecho, medido cada 10 ms. Se
    probó lanzarlo minimizado (DxO no hace caso) y colocar la ventana al crearse (tampoco, y frena a DxO): descartado.
  Tiempos con 5 fotos (2 pasadas): copiar 0,3 s · DxO 30-34 s (18-20 s hasta el primer DNG, luego 3 s por foto) ·
  Selección IA 33-36 s (casi todo es cargar CLIP y Gemma) · nivelado 5-6 s · Retouch4me 104 s con 3 fotos (26 s por
  foto con un solo motor: DaVinci tenía la gráfica) · CineSlide 12 s · JPEGmini 5 s. Bridge, Imagen y Luminar siguen
  necesitando clics y teclas: no entraron en esta prueba (los JPEG de Retouch4me fueron las vistas previas de los DNG).
- (22-dic, sin subir versión) Prueba real con 5 fotos por los 8 pasos (la app instalada, monitor izquierdo). Encontró tres
  fallos que habrían parado el próximo evento; arreglados y repetida hasta el final (8 de 8, «revisión final: 5 de 5»):
  - Luminar sacó la 1.29.3 y abre con «Hay disponible una nueva versión»: una ventana APARTE, sin título, que bloquea la
    principal y se queda detrás al traer Luminar delante. Se veía normal y ningún clic hacía nada («No encuentro
    Archivo», 3 intentos, ratón y teclado ocupados 6:32). `winscreen.modal_over` la encuentra y `_close_modal` la cierra
    con el mensaje de cerrar de Windows, sin ratón ni teclado y sin instalar nada. También «Novedades»;
  - «No encuentro el preajuste CINEMA» con «Mis Preajustes» a la vista: con una foto clara llenando la ventana, el OCR de
    la ventana entera se dejaba el panel (0 de 3 en las capturas del fallo). `_read_panel` lee solo el panel (9 de 9);
  - Imagen tuvo el teclado 188 de los 193 s del paso 4: se pone delante sola al abrirse y RawFlow no sabía a quién
    devolvérselo. `winscreen._note_user` apunta siempre la ventana de la persona; a los 3 s vuelve.
  Con los arreglos: Luminar 1:35 sin reintentos, ratón y teclado ocupados 28 s. Falta ver el del teclado en Imagen.
- (22-dic, sin subir versión) Pantalla de proceso, «mejora las animaciones de cada paso y sus barras de progreso»:
  - cada paso tiene su escena en el anillo grande (`stepicons.scene`, en dos tonos: el lima y el color del paso). Mover:
    las fotos caen en la bandeja; DxO: el diafragma abre y el grano se apaga; Selección IA: mira cada foto y le pone ✓ o
    ✗; Imagen: la varita suelta chispas; Bridge: salen los JPEG de la carpeta; Retouch4me: la pasada limpia la piel;
    Luminar: amanece; CineSlide: pasan las fotos; JPEGmini: la aprietan y baja su peso. Antes los ocho latían casi igual.
    Los iconos pequeños (`stepicons.paint`) siguen como estaban. Con «Reducir movimiento», una pose fija;
  - la barra del paso en marcha mide casi el doble (`_seg_k`, crece en 0,6 s y al acabar se encoge), va de tenue a
    brillante, con la punta encendida y su % encima; con cada foto la punta late y el anillo suelta una onda. Al acabar,
    el verde sigue desde donde iba (antes, desde 0) y se dibuja una ✓. Sin %, un tramo corto que acelera y frena;
  - arreglado: el icono pequeño del paso en marcha solo salía con foto «EN VIVO» (se había quedado dentro de ese «if»);
  - el final también tiene emblema (`_fin_emblem`): el anillo verde se cierra, se dibuja la ✓ y saltan chispas; si se
    detuvo, en rojo con el icono del paso que falló (un título largo se achica para dejarle sitio). El % de la barra no se
    repite si el número gigante ya es ese %.
  Un fotograma cuesta 1,6-1,9 ms a 1920×1080 (antes 1,0; el tope para ir a 60 fps es 3).
- (22-dic, sin subir versión) Lo del aviso escondido de Luminar, en todas las apps (`imagen_win.close_modal` y
  `Screen._unblock`): antes de cada clic o tecla se mira si la ventana está deshabilitada por otra suya sin título. Si es
  un aviso de los que se dejan para luego, se cierra sin ratón; si es otra cosa no se toca y el registro dice cuál, con su
  texto («Adobe Bridge está bloqueado por una ventana suya»), en vez de «No encuentro…». El diagnóstico también lo guarda.
  Con 0 fotos malas, el registro dice «las 5 son buenas» y no manda a mirar una carpeta que no existe.
- (22-dic, sin subir versión) Revisión independiente de todo lo del día; lo que salió, arreglado y con prueba:
  - desinstalar: con dos versiones y la primera ficha rota se borraban a mano también las carpetas de la sana; ahora manda
    la sana, con su desinstalador (`_entries_of`, `_broken`), y un proceso abierto como administrador ya no corta la
    desinstalación (`_wait_gone`);
  - Retouch4me: si `nvidia-smi` no contesta se pregunta una vez por minuto (antes, en cada señal del motor: 5 s cada vez);
    parar un motor espera a que suelte su foto (`_drop_tmp`); y uno que nace lento se nota aunque el ritmo sano se midiera
    con otro número de motores;
  - teclado: se recuerdan las 5 últimas ventanas de la persona (`_remember`), sin contar el menú Inicio ni Alt+Tab, y no
    se le quita mientras usa el monitor del evento;
  - Luminar: sus rótulos fijos «Actualización disponible» y «Novedades en el Mercado» ya no cuentan como aviso
    (`_sin_rotulo`): con cualquier «Cerrar» a la vista, se habría pulsado.
- (22-dic, sin subir versión) Cuenta nueva de Imagen («desinstalé Imagen, creé una cuenta y el programa no hizo el perfil
  Clean y Crisp»). «Boda - 12 dic 2026» (1.044 fotos) se paró en el paso 4 tras 4 intentos. Eran dos fallos a la vez:
  - la bienvenida de una cuenta sin proyectos ni perfiles dice «Acelera tu flujo de trabajo y concéntrate»: se tomaba por
    el paso «Tu flujo de trabajo» del asistente y se intentaba cerrar 90 s (`_in_wizard`). Con las capturas de ese evento,
    `_clear` da ya la pantalla por buena en 0,2-0,5 s y sin un clic. Al verla (`_welcome`), RawFlow añade «CLEAN & CRISP» de
    la Biblioteca de perfiles antes de crear el proyecto (`_first_profile`); una vez por cuenta. También pulsa «Continuar» si
    sale «Echa un vistazo antes de editar» (la primera vez que una cuenta usa un perfil): sin eso no se añade;
  - con «Apagar monitores», Imagen no redibuja (es Chromium, como Luminar): su registro abrió «Proyectos» a las 19:30:00 y la
    captura de las 19:30:44 era, píxel a píxel, la de las 19:22. Ahora `imagen_win._lit` enciende las pantallas mientras
    RawFlow maneja Imagen (al prepararla y en su paso; no en Bridge) y al acabar se apagan otra vez.
- (22-dic, sin subir versión) ⚙ › Programas › **«Chequeo»**, junto a «Verificar actualizaciones»: revisa que cada programa
  tenga su perfil y pone el que falte. DxO, Retouch4me Arams y Luminar («CINEMA»), al momento (`preajustes.review`). El de
  Imagen vive en su cuenta: si no consta que esta lo tenga (`imagen_win.profile_seen`, por cuenta), pregunta, abre Imagen en
  el monitor izquierdo, lo busca en la Biblioteca y lo añade si falta (`ensure_profile`; nunca entra en la Tienda ni crea
  proyectos). El botón pasa a «Parar»; con un evento en marcha no empieza, y si empieza uno, el chequeo se para.
- (22-dic, sin subir versión) **Herramientas de Imagen** («no pusiste las herramientas que usa Clean & Crisp»). No viven en
  el perfil: Imagen las guarda en el PC por tipo de foto y solo al crear un proyecto, así que tras reinstalarla salen todas
  apagadas hasta el primer evento. RawFlow las marca al crear cada proyecto; ahora, además:
  - si no quedan a la primera se repite desde «Recomendadas» (`_put_tools`), y se quitan los avisos de primera vez que tapan
    la lista (`_tools_overlay`: el globo «Muéstramelo», «¿No te convence?», las presentaciones con «Entendido»);
  - si el plan no incluye una y sale la ventana de pago, Esc, se avisa y no se vuelve a pulsar (`_TOOLS_PAID`);
  - tras «Crear proyecto» se lee en el registro de Imagen con cuáles se creó de verdad (`_confirm_tools`) y se avisa si falta
    alguna. «Chequeo» dice cómo salió el último evento y las nombra al pasar el ratón.
- (22-dic, sin subir versión) Al empezar un evento ya no se cierran las tareas de otras sesiones de Claude que perdieron a
  su padre (`_claude_env`: llevan CLAUDECODE). En la prueba real se cerraron `bash`, `gh` y `python` ajenos.
- (22-dic, sin subir versión) Retouch4me, los motores que caben. En «XV años - 19 dic 2026» había 4 fijados en ⚙ General
  y DaVinci abierto (3,8 GB libres): 10 min sin una foto, los 3 reinicios gastados y 30 fotos en 26 min (52 s por
  foto; con 1 motor y DaVinci abierto, 26 s). Ahora:
  - el número fijado es un MÁXIMO: nunca más motores de los que caben en la memoria libre (`processes`, `_fit`), y el
    registro lo dice («en Ajustes tienes 4: no caben más»). Con la gráfica libre, 4 no gana a 3: 13,8 s por foto frente
    a 13,3-14,0 (446, 499, 322 y 367 fotos);
  - si la gráfica se libera a mitad del paso (se cierra DaVinci), sigue con más motores sin gastar reinicios
    (`_can_grow`). Decide con lo MENOS que hubo libre en 90 s: con motores de verdad, entre foto y foto sueltan memoria
    y una sola lectura engañaba. Medido: 1 → 2 motores, de 29-32 a 22-25 s por foto, fotos idénticas byte a byte;
  - el ritmo sano del evento solo se compara con el mismo número de motores (antes, pasar de 3 a 1 podía parecer «se
    frenó»).
- (22-dic, sin subir versión) Lo que enseñó la boda real de esa tarde («Boda - 12 dic 2026», 1,044 fotos, 362 apartadas):
  - **tiempos**: los pasos de después de la Selección se calculan con las fotos que quedan. Antes de empezar, con la mediana
    de tus tres últimos eventos (`timing.keep_ratio`: 79, 69 y 65 %); al acabar la Selección, con las que quedaron de
    verdad (`MainWindow._reestimate`). Retouch4me seguía en «≈ 3 h 55 min», lo de las 1,044. Contra los 7 eventos medidos,
    el error de lo que falta baja de un 18 % a un 11 %;
  - un reintento empieza de cero (`TimePanel.retry`): tras 7 min sin poder entrar en Imagen decía «faltan 46 min», los 53
    estimados menos los perdidos. Y esos minutos ya no cuentan como «este equipo va más lento»;
  - CineSlide aprende su ritmo con las fotos finales que usa, no con todos los RAW;
  - **estado del paso 4** (`Pipeline._IMG_PHASES`): abrir, entrar con tu cuenta, crear el proyecto, subir, editar en la nube
    y descargar. Decía «Imagen AI editando 682 fotos…» sin haber podido ni entrar;
  - **resumen** del registro: cuenta los reintentos (decía «sin reintentos» siempre: los buscaba en un sitio ya vacío) y, si
    el evento se paró, dice en qué paso en vez de unos «fotos/min» que no valen;
  - **PROBLEMAS**: los avisos largos van en dos renglones y, con la miniatura puesta, se ven enteros los dos más nuevos en
    vez de tres cortados (`RunScreen._prob_fit`). «362 apartadas · revísalas en «Fotos malas»» también cabe;
  - **números** iguales en toda la aplicación, como los escribe Windows en Guatemala: 1,044 y 3.3 (salían «3.1» y «3,3»
    juntos). El .csv del historial usa el decimal del equipo: con el de aquí, Excel leería «68,1» minutos como 681;
  - «la prueba no alcanza» de Imagen cuenta las fotos que de verdad subirán, no todos los RAW;
  - el barrido del principio no cierra las herramientas de Git (`_git_tool`): desde fuera no se les ve la marca CLAUDECODE y
    se cerraron cuatro de otra sesión de Claude;
  - «Actualizar» en ⚙ › Programas ya no deja otro hilo midiendo carpetas cada vez.
- (22-dic) **La caída 0xC0000005 de las pruebas** (Qt6Widgets +0x3ec170, en cualquiera de la 273 en adelante) era un aviso
  (`ux.Toast`): guardaba a su ventana y, si nadie más la usaba, al borrarse él Python borraba la ventana, y ella lo borraba
  a él otra vez a mitad. La prueba de los avisos deja uno de 60 s; por eso caía un minuto después, en la que tocara. En la
  app no pasaba (van sobre la ventana principal o algo suyo). Ahora el aviso le pregunta a Qt cuál es su ventana, y una
  prueba vigila que ninguna pieza que se borre sola guarde a la suya.
- (22-dic) **640 MB menos de memoria reservada**: con la ventana abierta, 281 MB y no 924 (medido dos veces). Eran de numpy,
  que al cargarse reserva 32 MB por cada hilo que piensa usar (24 en un i7-14700F) para cuentas grandes que RawFlow no
  hace. `RawFlow.py` le dice que use 4 (`OPENBLAS_NUM_THREADS`) antes de cualquier import: comparar 1,044 fotos entre sí
  tarda 3.5 ms (antes 2.9). Lo heredan los ayudantes de la IA local; los programas de fotos no llevan esa librería.
- (22-dic) **La memoria se recoge solo en el hilo de la interfaz** (`ux.Recolector`). Salió buscando lo anterior y no era la
  causa, pero el riesgo es real: con PySide solo, si el recolector de Python borra desde otro hilo un temporizador o una
  animación en marcha, el programa se cae (15 de 15; en el hilo de la interfaz, 0 de 15), y con RawFlow abierto 10 de 10
  recogidas corrían en otro hilo. No le ha pasado (0 caídas suyas en 60 días). Va cada segundo como mucho, entre dos eventos
  y con los umbrales de Python (14 ms la completa). Las dos tandas de pruebas, igual: recolector parado y `limpiar_ventanas`
  entre prueba y prueba, que además cumple los `deleteLater()` que Qt deja pendientes fuera del bucle de eventos.
- (23-dic, sin subir versión) **«Chequeo» a fondo** («que los perfiles estén instalados correctamente»). Miraba solo que el perfil
  existiera; ahora abre cada uno y comprueba lo de dentro (`preajustes.examine`), y lo enseña renglón a renglón en una
  tarjeta encima de la lista (`CheckCard`): DxO (perfil y motor), Arams (cada retoque con su valor y su módulo), Luminar
  (sus herramientas), Bridge (Camera Raw), CineSlide, JPEGmini («Reemplazar originales») e Imagen. De Imagen dice, sin
  abrirla, si las 5 herramientas de CLEAN & CRISP están marcadas ahora mismo: las guarda en su Local Storage, una base
  LevelDB que se lee sin tocarla (`pasos/imagen_datos.py`).
- (23-dic, sin subir versión) **Imagen, el primer proyecto de una cuenta nueva** sale en tarjetas y no en lista: RawFlow no
  veía que ya estaba «listo» y en «Boda - 12 dic 2026» esperó de las 00:33 a la 01:46. `_wait_ready` lee las dos vistas.
- (23-dic, sin subir versión) **«Reintentar», paso por paso** («reintenta los pasos para ver que nada esté fallando»). Se hizo caer
  a mitad cada uno de los 8 programas, falsos, de cuatro maneras (una vez, siempre, cancelando y con RawFlow muerto) y se
  siguió con el botón y cerrando y abriendo: 48 casos, todos con todas sus fotos y sin repetir lo hecho. Lo que fallaba:
  - paso 1: si RawFlow se cerraba copiando la memoria, «Reintentar» seguía SOLO con las fotos ya copiadas (medio evento, y
    lo decía al terminar). Ahora lo que hay que copiar se apunta en la carpeta del evento mientras dura el paso
    (`core.move_job_save`, `.rawflow_por_copiar.json`): copia las que faltan; si la memoria no está puesta lo pregunta
    («Faltan 5 fotos por copiar»: `MainWindow._go_without`) y, si volvió con otra letra, la encuentra;
  - paso 3: la Selección IA decía «se reintenta» y no lo hacía: un tropiezo paraba el evento. Ahora tiene dos intentos, y
    el segundo ni pierde los motivos ni decide otra vez lo que el primero ya apartó. Una foto abierta en otro programa
    espera 3 s (`core.replace_retry`) y, si sigue abierta, el aviso dice cuál es;
  - paso 8: si el hilo que aligera a la vez que CineSlide moría sin decir nada, se daba por hecho;
  - «✓ Listo: …» o «Se detuvo en …» se borraba de la línea de estado al momento si no había ninguna memoria puesta;
  - un evento parado en el paso 3 decía, al abrir RawFlow otra vez, «desde el paso 2».
  - un error sin texto (sin memoria, tiempo agotado) rompía el propio reintento (`core.error_text`).
  Y con los programas de verdad («Prueba 5 fotos D», 5 fotos, 17 min): DxO cortado con 2 de 5 DNG, la Selección IA,
  Bridge con 4 de 5 JPEG, Retouch4me con 1 de 5, Luminar y CineSlide cayeron una vez y siguieron solos con lo que
  faltaba, sin subir otra vez a Imagen; JPEGmini se hizo fallar hasta parar el evento y «Reintentar» lo terminó. Los 5
  DNG llevan las 5 herramientas de Imagen. De verlo salieron: un reintento de DxO contaba dos veces en «Problemas» (y el
  «Resumen… sin reintentos», como uno); al parar se quedaba «Reparando…» debajo del error; «Subiendo a Imagen: 100% ·
  0.0 MB/s»; y «el evento ocupará ~10.6 GB» para 5 fotos (contaba los 10 GB de margen como si fueran fotos).
- (23-dic, sin subir versión) Otra revisión independiente, la de los cambios de la noche: tras un reintento, lo que falta del evento ya no
  encoge («3 h 02» por 3 h 48) ni cae a «menos de 1 min» con 22 por delante; al seguir con las fotos ya separadas no se
  descuentan otra vez las malas; y con dos programas en marcha y dos avisos largos, la miniatura no desaparece.
- (23-dic, sin subir versión) **Paso 1: nunca medio evento, ni la memoria que no es.** Tres revisiones independientes
  hallaron fallos en el arreglo de «Reintentar» de arriba, y al mirarlos salieron otros del mismo tipo. Ahora:
  - una foto es la misma si coinciden su tamaño y su fecha, que la copia conserva (`core.same_photo`, `core.EventPhotos`):
    bastaban nombre y tamaño, y las cámaras repiten nombres. Si la cambiaste después de que RawFlow la leyera (estrellas,
    la hora), la reconoce por las demás de su memoria o por la hora de la toma (`core._same_shot`, `core._same_batch`);
  - cada memoria se reconoce por cuál es, no por su letra (`core.volume_id`: número de serie y cuándo se creó su DCIM; el
    número solo no basta, las tarjetas de fábrica lo comparten). Solo de esa se quitan fotos: otra tarjeta en el mismo
    lector, ni se toca. Si falta la primera ranura de la cámara y está la segunda, se copian de ella y ese respaldo queda
    entero (antes se vaciaba y se expulsaba). Lo de una carpeta o un disco externo se copia siempre;
  - «ya puedes sacarla» solo si no le queda ninguna foto sin copiar (`Pipeline._eject_now`): seguiste disparando con ella
    después de ponerla en la cola, o en ese lector hay ya la de otra boda;
  - una carpeta de la memoria que no se deja leer (dañada, o el lector falla) se dice en su tarjeta, «Autoejecutar» no
    empieza y «Empezar» pregunta. Se saltaba en silencio: de 40 fotos salía un evento de 20 y la memoria se expulsaba;
  - si la memoria se suelta a mitad de copia, espera hasta 90 s a que vuelva (`pipeline.CARD_WAIT`), sigue, y lo repite
    mientras avance. Si no vuelve, o el lector no deja leer muchas, se para, dice cuántas faltan y no la expulsa;
  - si lo que se desconecta es el disco del evento, lo dice, no borra de la memoria nada cuya copia no se vea, y al
    conectarlo otra vez «Reintentar» sigue. Una copia entera que se quedó en «.part» se recupera (`core._rescue_parts`):
    se borraba al acabar el evento y podía ser la única. Si moviste la carpeta del evento, pide que la arrastres;
  - una foto ilegible o borrada no para el evento: sigue con un aviso. Si ya no están más de una de cada diez, pregunta
    antes de seguir sin ellas (`core.too_many_gone`);
  - la cola mira, justo antes de cada evento, si están todas sus fotos (`cola.preparar`). Si falta su memoria lo apunta
    («faltan 18 de sus 30 fotos: pon su memoria y reinténtalo») y sigue con el siguiente. El resumen de la mañana dice las
    que no se pudieron copiar, y con alguna fuera no apaga el equipo;
  - con un solo lector caben varias memorias en la cola: la segunda, en la misma letra, no salía. Y una cambiada durante un
    evento se vuelve a leer al acabar (seguía en pantalla la lista de la anterior);
  - los eventos que esperan se guardan (`cola.json`), también el 2.º y el 3.º de una memoria que traía varios y los de la
    cola que no acabaron: si RawFlow se cerraba antes, nadie volvía a nombrarlos;
  - al poner la memoria de un evento que se cortó copiando, el botón grande es «Seguir el evento · 522 fotos», también con
    «Autoejecutar» (`MainWindow._pending_n`): antes empezaba OTRO evento con ellas. Para hacer otro, «Proyecto nuevo».
    Vale aunque cambies el nombre de la carpeta del evento (`core.event_renamed`);
  - si se paró con la memoria puesta (disco lleno, «Cancelar»), su tarjeta se mira otra vez (`_rescan_used`): seguía con
    las de antes («Empezar · 30 fotos» cuando quedaban 18) y el botón grande también empezaba otro evento;
  - al acabar la cola, el evento que no terminó queda a mano en «Reintentar»: con «Cerrar» en el resumen, hasta cerrar y
    abrir RawFlow no había cómo seguirlo;
  - una carpeta arrastrada de un disco clonado (el SSD viejo, por USB) se copia: Windows les da el mismo número a los dos, y
    se movía, con lo que ese respaldo se quedaba sin sus RAW.
  Mirarlo tarda 0.1 s con 2,000 fotos. Pruebas 350, 352, 353, 356 y 357; rompiendo piezas a propósito, las cazan (falta repetirlo con las de la 357).
- (23-dic, sin subir versión) **Retouch4me, sin esperas entre foto y foto.** Su motor preguntaba 340 veces por foto por el
  proceso que lo abrió (`process.ppid`), y en Windows cada pregunta recorre todos los procesos: 7.5 ms. Con 3 motores
  tapaban ese hueco unos a otros (18.8 → 18.5 s por foto, medido alternando); con uno solo son 3-4 s menos por foto. Las
  fotos salen idénticas.
- (23-dic, sin subir versión) **Bridge, más rápido al empezar.** Mientras exportaba, su ventana hacía además las vistas
  previas de los JPEG que iban saliendo: las primeras 10-74 fotos tardaban 3-5 s. Ahora mira a otra carpeta
  (`imagen_win._bridge_look_away`): 200 de 200 a 1.9 s por foto, también las primeras.
- (23-dic, sin subir versión) **Adelantar Retouch4me mientras Bridge exporta** (⚙ › General, apagado de fábrica). Un motor
  retoca las fotos que ya salieron (`retouch_engine.Ahead`), en tandas de 20 y dejando libres 2.5 GB de la tarjeta gráfica;
  si Bridge falla, el intento siguiente va sin él, y el paso 5 aprovecha lo hecho. Por los tiempos de la última boda daría
  8-14 min, pero NO está medido con Bridge a la vez: por eso viene apagado.
- (23-dic, sin subir versión) Retouch4me sin cuenta, sin licencia o con un plugin que no carga se sabe al EMPEZAR el paso de
  Imagen, con el motor que se prepara mientras tanto (`retouch_engine._warm_watch`): el aviso se queda puesto. Hasta ahora
  se sabía al llegar a su paso, y el evento se paraba ahí.
- (23-dic, sin subir versión) Los avisos ya no dicen «1 foto(s)»: singular o plural, según cuántas (`core.segun`). La prueba
  355 mira que no quede ninguno. Y un lector vacío ya no abre de noche el aviso de Windows «no hay disco en la unidad».
- (23-dic, sin subir versión) Tres iconos no existían en su letra y salían en blanco (los «info» del «Chequeo», «Antes y
  después» y la memoria del recorrido). La prueba 351 mira todos los que nombra el código.
- Las novedades tras actualizar, en su tarjeta hasta «Entendido» (`ux.news_since`): una por línea, agrupadas por
  versión y con TODAS las que te saltaste (10 líneas como mucho y «Y N cosas más»). Antes, un aviso de 12 s con
  400-700 letras seguidas y solo de la última versión.
- Entrar con la cuenta guardada (dos pantallas, como Luminar) espera hasta 12 s a la de la contraseña (antes 3 s fijos).

**Tarde del 23-dic-2026: los DNG no se borran, varios eventos y la Selección IA**

- **Qué pasó**: al acabar «Boda - 12 dic 2026» se borró «Fotos malas» con los DNG de 362 de sus 1,044 fotos (así desde la 4.78),
  y entre ellas había familias enteras que la Selección IA había tomado por repetidas. Se rehicieron con DxO desde sus RAW.
- `core.finish_event` borra cada RAW con su DNG entero y apunta en `Original/.rawflow_entregadas.json` (oculto) qué fotos y hasta
  qué número entregó el evento; `core.clean_original` quita los JPEG de paso y nunca «Fotos malas» ni una carpeta con un DNG o un
  RAW dentro. Si se va la luz a mitad, al reabrirlo se acaba de limpiar sin repetir nada.
- **Segundo pase**: con el evento terminado, una mala recuperada o una foto nueva se numeran detrás de las entregadas
  (`pipeline.new_finals`). Luminar sustituía la carpeta `Fotos finales` entera por lo que acababa de exportar: una sola foto
  recuperada se habría llevado las 682 (`core.swap_finals`). Prueba 360, con cinco combinaciones de pasos apagados.
- **Varios eventos en una memoria y la cola**: un evento cortado a mitad de la copia se reconoce al volver su memoria, aunque otro
  pasara entre medias; el tercero de una memoria ya no se queda sin procesar; el PC no se apaga con trabajo pendiente; el aviso de
  una foto sin copiar no se pierde al reintentar. Prueba 358.
- **Selección IA**, medida con 2,233 fotos de dos bodas etiquetadas a ciegas (antes → ahora):
  - 12 dic: aparta 362 → 417 de 1,044; repetidas que sobran 190 → 134; grupos de los que no quedaba ninguna 7 → 3; buenas
    apartadas por un defecto que no tenían 38 → 23.
  - 14 nov: aparta 294 → 350 de 1,189; repetidas que sobran 201 → 131; sin ninguna 11 → 5; buenas apartadas 64 → 45.
  - La misma pose con otra gente no es repetida: compara la huella de cada cara, también de las pequeñas (`_other_people`).
  - «La misma toma» se decide con DINOv2, CLIP y los segundos a la vez (`same_shot`); en un beso o un abrazo solo sobra la que
    es casi idéntica (`clip_beso`).
  - No es «movida» si lo borroso son unos pies tomados por cara o un invitado en el borde (`_not_blurred`); negra porque no saltó
    el flash, fuera solo si la de al lado sí tiene luz (`_no_flash`). Pruebas 359, `banco_descarte` y `borrosas_revisadas_a_mano`.

**Noche del 23-dic-2026: un evento terminado se puede seguir sin tocar lo entregado**

- Una revisión independiente (cuatro revisores y otros tantos que intentaban desmentirlos) buscó fallos en lo de la tarde. Los más
  serios estaban en el segundo pase, y se arreglaron (pruebas 362 y 363):
  - JPEGmini volvía a comprimir, con pérdida, todas las ya entregadas (se les quitaba su nota de «ya optimizada»).
  - Si los DNG entregados seguían en «DNGs» (un RAW que DxO no reveló, un JPEG abierto en un visor, la luz), con una sola
    recuperada pasaba otra vez por Imagen la boda entera y cada foto salía dos veces (`core.only_new`).
  - Una segunda cámara que numera igual: su RAW se podía borrar emparejado con el DNG de la otra. Ahora se comprueba la hora de la
    toma y entra como `DSC1000_1` (`core.separate_twins`).
  - Lo que pusiste tú en `Fotos finales` (una portada, las finales con el nombre del cliente, carpetas) ni se borra ni se
    renombra; si te las llevaste a otro disco, los videos se quedan como están.
  - Una retocada que no llegó a la carpeta de entrega para el evento en vez de borrarse; un DNG dañado sin su RAW no se borra: va a
    «Fotos malas», con su motivo.
  - Un DNG abierto en otro programa al acabar: ese espera, los demás siguen. Un evento de cuando los DNG se quedaban en «DNGs»
    (7 al 14-dic) se reconoce como terminado. Los videos se rehacen si solo quitaste alguna final; si te llevaste la mitad, no.
  - Una foto de otra cámara que se llama como una apartada entra con otro número; y de los RAF de Fujifilm se lee la hora de la toma
    (va en su JPEG de dentro): sin ella no se distinguían dos cámaras.
  - Si copias otra vez los mismos RAW: en un evento entregado se van al acabar (su DNG ya está, `<evento> -N.dng`); en uno sin
    terminar no salen dos veces.
- **Usado de verdad esa noche**: 150 de las 362 apartadas de «Boda - 12 dic 2026», con los 8 pasos, en 1 h 08. Salieron de la 683 a
  la 832; las 682 de antes, idénticas byte a byte; los videos, rehechos con las 832 (de 34:12 a 41:42). Enseñó dos cosas, ya
  arregladas: el tiempo de CineSlide se calculaba con 150 fotos (decía 53 s y tardó 3:43) y el historial lo apuntaba como una boda
  de 832 fotos hecha en 1 hora (`parcial`: no se compara con los eventos enteros).
- **De qué RAW es cada DNG lo dice él mismo** (OriginalRawFileName, `core.raw_name_in`): reconoce un evento terminado con una
  versión de antes si le devuelves sus RAW, y «Fotos malas» enseña al lado la foto que de verdad se quedó.
- El número de cada final se apunta al ponerlo (`core.note_numbers`): el DNG «-7» es el de `7.jpg` también con dos cámaras.
- Selección IA: con 1, 2 o 3 personas posando, otra persona tampoco es repetida; la negra sin flash solo se va si queda la de luz y
  es de seguido; si de un grupo no queda ninguna buena, se salva la mejor de ellas y no la peor (`_first_saved`).
- **Varias memorias y la cola**, 23 fallos menos (prueba 364). Los que se notaban:
  - la memoria siguiente en el mismo lector salía sin elegir, o con el nombre y el tipo («Boda», «XV») de la anterior, o partida en
    dos porque «2 eventos» seguía pulsado;
  - «Autoejecutar» empezaba con una cámara mientras aún se leía la otra: la misma boda, en dos eventos;
  - «Parar» con otra memoria puesta no paraba: el evento volvía a empezar solo; y «Reintentar» gastaba la cuenta atrás de otra;
  - los demás eventos de una memoria que se paró en el primero se olvidaban al empezar la cola: ahora entran en ella;
  - la memoria que quitas de la cola con ✕ vuelve sin elegir; la carpeta arrastrada que dejaste para después no desaparece;
  - una foto que se quedó sin copiar en la memoria de la boda A ya no entra en el evento de la boda B;
  - «Proyecto nuevo» sobre una carpeta arrastrada soltaba otro evento, y el nuevo podía meterse en el que dejaste;
  - el aviso de una foto sin copiar lo borraba el del evento siguiente, si el PC se apagaba; y no se instala una versión nueva
    mientras se apaga.
- **Las fotos finales, por partes** (pedido: «renombra las fotos finales por 3 categorías: maquillaje, iglesia, recepción», «Sí, siempre» y
  «Sí, también en XV»): al acabar una boda o unos XV se llaman `Maquillaje 001.jpg`, `Iglesia 001.jpg`, `Recepción 001.jpg`… (`pasos/partes.py`).
  - Los cortes salen de lo que la IA local ve en cada foto y de los huecos sin fotos (el viaje). Aprendido con 84 eventos del archivo (75
    bodas y 9 XV) y examinado cada uno sin haberlo visto: en la parte equivocada, el 2.3 % de las fotos de boda y el 0.8 % de las de XV.
  - Lo de antes de la iglesia o la fiesta es «Maquillaje» (también los retratos con el vestido); si solo hubo una sesión de fotos en otro
    sitio, «Sesión». Si la ceremonia no fue en una iglesia, esa parte es «Ceremonia». Si no está claro (una civil en el mismo salón, menos de 40
    fotos, sin la IA local), se quedan numeradas y el registro dice por qué.
  - Es lo último del evento: hasta ahí todo va por número. Los DNG siguen siendo `<evento> -N.dng`; qué número era cada foto está en
    `Original/nombres de las finales.csv` (Excel). Una foto que añades después sigue la cuenta de su parte.
  - El video sale en orden de hora aunque las fotos lleven nombre. ⚙ › General: Bodas y XV, Solo bodas, o No. Prueba 365.
  - Si se corta la luz, le das a «Parar» o la IA falla ese día antes de nombrarlas, «Seguir» (al arrastrar la carpeta del evento) les pone el
    nombre. Una foto abierta en un visor espera a la próxima. Lo que ya entregaste con números sigue con números.
  - La memoria de una segunda cámara, metida después y con el reloj mal puesto, se parte por su cuenta; si no se puede, se queda numerada.
  - Lo revisaron aparte dos veces antes de instalarlo: con Luminar apagado (entrega en «Original/Retouch4me»), copiar unas pocas a «Fotos
    finales» y arrastrar el evento borraba las demás; si el evento no se podía cerrar, cada foto salía dos veces; una iglesia que la IA ve a
    medias, o unos XV con una sesión larga antes de la fiesta, iban enteros a «Recepción». Arreglado y con prueba.
- **Las finales, siempre en «Fotos finales»**: si apagabas Luminar a mitad de un evento (o no estaba instalado) se quedaban dentro de
  «Original/Retouch4me» (`core.bring_finals`). Y una de paso solo se borra si la entregada es igual de grande: con una copia pequeña para
  redes, del mismo nombre, en «Fotos finales», al arrastrar el evento se borraba la buena (`core._smaller`, `core.kept_retouched`). Prueba 363.
- **Código y librerías al día** (24-dic-2026, pedido): notación de tipos moderna (`list[str]`, `str | None`, `collections.abc`) en 60
  archivos, sin cambiar lo que hacen (comprobado comparando el árbol de cada uno); ninguna función de Python ni de Qt anticuada. RawFlow ya
  usaba las últimas; en la IA local, `regex`, `httpx2`, `httpcore2` y `cuda-pathfinder`.
- La barra del paso en marcha, sin la rayita de lo estimado (pedido con captura).
- El instalador en silencio admite `/ABRIR=0` (no abre RawFlow al acabar).

## 5.41 (21-dic-2026): cuenta para iniciar sesión en los 7 programas (Windows)

- «Cuenta para iniciar sesión…» (clic derecho en ⚙ › Programas) en los 7 programas, cifrada en la bóveda de Windows
  (`rawflow/gestor/cuentas.py`: `NAMES`, `AUTO`, `NOTA`).
- RawFlow entra solo (`rawflow/pasos/sesion.py`) en **Luminar** (correo, «Continuar con Email», contraseña), **DxO**
  (su pantalla de iniciar sesión o activar, desde el vigilante de avisos; una vez cada 10 min) y **JPEGmini** (si a
  los 30 s no ha empezado y su ventana lo pide; «contraseña o clave de licencia»), como ya hacía en Imagen. Solo si ve
  el campo del correo; mira que el correo quedó escrito; si la contraseña se leería en claro, la borra y no sigue; si
  pide un código, se para y lo dice. Sin capturas tras escribirla y el correo tapado en los diagnósticos de los 7.
- Bridge (Adobe pide la cuenta en el navegador, con código), Retouch4me (motor sin ventana) y CineSlide (por dentro):
  la cuenta se guarda y la ficha dice por qué RawFlow no la escribe.

## 5.40 (21-dic-2026): cola nocturna, más firme ante fallos y el código ordenado en carpetas (Windows)

- **Cola nocturna** (`rawflow/nucleo/cola.py`, `rawflow/ui/colapanel.py`): «Añadir a la cola», junto a Empezar, guarda
  el evento (memorias o carpetas, con su nombre; el mismo nombre va a «… 2») y deja todo listo para el siguiente; bajo
  los botones, la lista con fotos, origen, tiempo estimado y la hora a la que acabará (cada uno se quita con su ✕, sin
  borrar nada). «Empezar cola» mira una vez programas, espacio para TODOS y la prueba de Imagen, y los hace uno detrás
  de otro sin nada que espere un clic: un evento que se detiene no para la cola; «Cancelar» la deja en pausa («Seguir
  con la cola») y el disco lleno la para. Al final, el resumen de cada uno (registro, `ultima_cola.txt`, aviso de
  Windows y una tarjeta con «Reintentar los que no acabaron», cada uno desde donde se quedó). «Apagar la PC al
  terminar» apaga tras el último y solo si todos acabaron bien. Al salir con eventos en cola, RawFlow pregunta.
  Para que nada la corte de noche: con eventos en cola la actualización automática espera (antes RawFlow parecía
  «libre» y se instalaba, perdiendo la cola); mientras va, el equipo no se suspende ni entre un evento y otro; y se
  guarda en `cola.json`: si RawFlow se cierra o se cae, al abrir vuelve en pausa, con el que iba siguiendo desde el
  paso que le falta (o copiando lo que quede en su memoria).
- La franja «Retomado: sigue desde el paso N» se borraba en el mismo instante en que se ponía: ya se ve.
- **Disco lleno a mitad de la copia** de la memoria: las fotos que faltan no se intentan, ninguna se borra de la
  memoria, la memoria no se expulsa y el paso 1 se para diciendo que el disco se llenó (antes: «no se pudieron leer de
  la memoria», el evento seguía sin ellas y DxO fallaba después). «Reintentar» sigue donde se quedó.
- **La IA local dice por qué no se usó**: etiquetas, nivelado con DINOv2 y Selección IA (CLIP) guardan el error del
  proceso de la IA en vez de tirarlo («CLIP no contestó (RuntimeError: CUDA out of memory)»); sin ⚠ si simplemente no
  está instalada. Una comprobación de paso que falla también queda en el registro.
- **Ajustes**: buscador (Ctrl+F), Ctrl+1…4 para las pestañas, avisos en cada pestaña; «Buscar versión nueva» busca
  aunque la búsqueda automática esté apagada y dice cómo acabó; los atajos de Soporte, completos (⌘ en el Mac).
- **Cuentas**: un fallo de la bóveda de Windows ya no rompe la pestaña Programas ni el paso de Imagen; el correo se
  enseña sin descifrar la contraseña.
- «No cerrar estos programas» funciona en el Mac (iba con «.exe»); «Limpiar registro» borra también los videos de
  diagnóstico y las capturas de cada paso; la comparación con el evento anterior mide igual los dos.
- El código, ordenado en carpetas (ver «Estructura del código»); 4 fallos que dejó la reorganización, arreglados.
- Programas: «qué se borraría» 4× más rápido (583 → 134 ms los 7).

## Estructura del código (21-dic-2026)

```
rawflow/              el motor (plano a propósito: la IA local del Mac lleva una copia de estos .py, ver build_mac.sh)
  core.py               unidades, RAW, copia y DxO
  seleccion*.py, clip_win.py, gemma_win.py, ia_mac.py      la Selección IA
  *_run.py, winlock.py, cineslide_run.py, r4m_worker.js     lo que corre como proceso aparte (se lanza por su ruta)
  fondo/ fonts/ modelos/ preajustes_base/ RawFlow.ico       recursos (rawflow.RAIZ)
  nucleo/     pipeline (la secuencia del evento), timing, live, problemas, informe, update, opciones…
  pasos/      Imagen AI y Bridge, Retouch4me, Luminar, JPEGmini, CineSlide, etiquetas
  edicion/    «Editar con RawFlow»: nivelar, balance y sus modelos
  gestor/     ⚙ › Programas: programas, instalar/desinstalar desde la raíz, preajustes, cuentas, actualizaciones
  ui/         app (ventana principal), runscreen, theme, ux, widgets, ventanas y animaciones
  sistema/    Windows: winscreen (OCR, ventanas, monitores), winopt, inputlock
  mac/        solo Mac: permisos, abrir sola, máquina virtual, diálogo de la IA local
```

Los nombres de siempre siguen valiendo (`from rawflow import pipeline`, `rawflow.app`): la tabla `NOMBRES` de
`rawflow/__init__.py` los lleva al mismo módulo de su carpeta. Las compilaciones incluyen los subpaquetes con
`--collect-submodules rawflow`; `RAWFLOW_AUTOPRUEBA=<archivo>` comprueba en la app compilada que carguen todos.

## 5.39 (21-dic-2026, instalada en el PC sin publicar; va en la 5.40): Ajustes con pestañas y gestor de programas (Windows)

- ⚙ Ajustes es un panel centrado con pestañas: **Pasos** (resumen, qué hace cada paso, «Encender todos»),
  **General** (11 opciones nuevas en filas, `rawflow/opciones.py`), **Programas** y **Soporte** (registros, carpetas,
  atajos, «Acerca de»).
- **Programas** (`programas_admin.py`, `programas_ui.py`): los 7 programas con icono, versión, carpeta y tamaño; ficha
  desplegable; «Desinstalar desde la raíz» con búsqueda a fondo en todo el registro y el disco, por pasos y con
  informe; «Instalar» (instalador guardado o descarga oficial, firma comprobada, limpia restos antes); preajustes
  «CINEMA» guardados antes de desinstalar y repuestos al reinstalar (`preajustes.py`).
- Cuenta de Imagen AI guardada en la bóveda de Windows (`cuentas.py`): si Imagen pide iniciar sesión, RawFlow entra.

## 5.38 (20-dic-2026, instalada en el PC sin publicar): MEJORAS-400 (Windows)

- **Pedido**: «aplicar todo» de `PROPUESTAS/MEJORAS-400.md` (400 propuestas). El estado de cada una va en ese mismo archivo;
  cada mejora hecha tiene su prueba `m400_*` en `tests/pruebas_rawflow.py`.
- **Pantalla de proceso** (`runscreen.py`): el renglón de estado se funde al cambiar (nº 1) y el nombre grande se
  desliza de «Imagen AI» a «Adobe Bridge» (nº 2), con icono propio de Bridge (`stepicons.BRIDGE`, nº 3). La pastilla
  de ritmo da los s/foto de los últimos 30 s y la media del paso (nº 126). Últimos 10 min: «faltan 8 min 42 s» (nº 21).
- **«Empezar»** (`widgets.RippleButton`): al quedar listo, el color entra de izquierda a derecha en 380 ms (nº 41).
- **Tiempos** (`timing.py`): Mover distingue tarjeta y disco (`core.source_is_disk`, se aprende aparte como
  «move_disco»): «Boda - 19 dic» (697 RAW de D:, NVMe) se estimó en 14:34 y tardó 31 s (nº 101). «Quedan» solo con 3
  fotos medidas (nº 193).
- **Registro**: cada reintento, «↻ REINTENTO | paso | intento | s | causa» (nº 151); al final, «Resumen: fotos, tiempo,
  fotos/min, reintentos y tiempo perdido» (nº 146, 149, 152); al empezar, versión, compilación y zona horaria (154, 196).
- **Imagen y Bridge** (sin probar en vivo): botón rojo sin releer la ventana (nº 201); «Revisar Ediciones» por su
  sitio a la primera si la fila dice «Lista» (nº 202); calidad 12 con una lectura ×3 si el evento anterior la dejó
  así (`bridge-calidad-12`, nº 203).
- **Luminar** (sin probar en vivo, nº 221): de los 4 reintentos de la prueba de 2 fotos, la búsqueda abierta tapando
  el menú (el OCR leía «Buscar en sus fato!») y «Mis Preajustes» repulsado antes de abrirse. Acciones y Exportar: sin
  causa visible en el diagnóstico.
- **Selección IA**: quemado por canales (`quemado3` sin detalle, `quemado1` recuperable, nº 302); nitidez en los ojos
  `nitojos` (medida, sin decidir aún, nº 341); informe por regla (`rule_report`, nº 387). Con los datos guardados:
  movida 315 apartadas / 9 recuperadas (2,9 %), repetida 301 / 20 (6,6 %), ojos cerrados 25 / 4 (16 %). El motivo
  de «movida» lleva la cifra (nº 355) y cada RAW apartado, un `.xmp` con el motivo y marcado como rechazado (se ve en
  Bridge y Lightroom; nunca pisa uno propio y no viaja al recuperarla, nº 399).
- **Avisos y datos**: «⚠ … lleva el doble de lo que suele tardar» una vez por paso (nº 172); si la hora del equipo
  salta durante el evento, se avisa (`ClockWatch`, nº 164); cuándo se apagaron y encendieron los monitores, al
  registro (nº 166); antes de empezar, para cuántas fotos más alcanza el disco después (nº 136); «de dónde sale» la
  estimación de Mover incluye las copias desde disco.
- **Prueba pa61** ya no falla con Luminar abierto (un evento real en marcha cambiaba su respuesta).
- **Segunda tanda**: la pastilla de ritmo late si cambia >10 % y pasa a ámbar bajo la mitad de lo normal (nº 9 y 10);
  «EN VIVO» con punto rojo a 1 Hz (nº 14); el paso que falla late 3 veces (nº 31); «ya estaba hecho» en gris (nº 37);
  franja «Luminar Neo: intento 2 de 3 · N reintentos en este evento» (nº 39 y 145); cada paso dice a qué hora acaba
  (nº 128); al retomar, los pasos hechos dicen lo que tardaron, leído del registro (`past_step_times`, nº 129);
  «Exportar CSV…» en el historial (`ux.history_csv`, nº 171).
- **Tercera tanda**: marca de lo estimado en la barra del paso (nº 7); «termina ≈» resalta si cambia 2 min o más
  (nº 20); en ahorro el fondo se mueve cada 4 s (nº 24); al acabar, cascada de las barras o vibración del título de
  error (nº 27, 30); «Apagar monitores» con cuenta 3-2-1 y fundido al encenderse (nº 33-35); franja «Retomado…» (nº 40);
  horquilla «14-17 min» con pocas mediciones (`timing.approx_range`, nº 115); lo que falta se corrige con la desviación
  del evento, a medias y con tope 0,8-1,25 (`TimePanel.drift`, nº 121); «151 de 479 retocadas (112 de antes + 39
  ahora)» (nº 130); fecha de la toma y perfil de color de las finales (`core.finals_issues`; las 479 de «Boda - 19 dic»:
  todas bien, 0,12 s, nº 158-159); aviso de RAM antes de DxO (nº 276); en el resumen, tiempo entre pasos, clics «por su
  sitio» y comparación con el evento anterior del mismo tipo («Boda - 19 dic»: 2,9 fotos/min frente a 2,6, +12 %; nº
  176, 183, 199); «EN VIVO» cada 5 s sin ventana del evento o en pasos largos (nº 255-256); RtkUWP: 12 s por evento
  esperando una app que nunca se cierra; tras 2 eventos ya no se espera (`skip_stuck`, nº 249).
- **Cuarta tanda**: captura de la pantalla de proceso al acabar cada paso en «diagnostico» (las 24 últimas, nº 168);
  `timing.backtest` predice cada evento guardado solo con lo de antes (6 últimos: DxO 5,6 %, CineSlide 6,4 %, Bridge
  10,8 %, JPEGmini 14,3 %, Retouch4me 17,2 %, Imagen 18,6 %, Luminar 21,2 %; la Selección no vale porque se anotan
  análisis sacados de la caché, nº 180); `tiempos.csv` guarda la versión y `timing.regressions` avisa si una versión
  hace un paso >15 % más lento (nº 300); fotos de la prueba de Imagen gastadas (nº 150); etiquetas en 4 hilos, de 10,8
  a 7,1 ms por foto (nº 244).
- **Quinta tanda**: ratón y teclado en manos de RawFlow, sumados en el resumen (`winscreen.busy_take`, nº 147);
  engranaje que gira 60° al abrir el menú (`anim.spin_icon`, nº 52); contador de problemas que salta al sumar uno
  (nº 66); palomita que se dibuja en «Todo listo» (`anim.draw_check`, nº 50).
- **Las 400 revisadas** contra el código (cuatro revisiones de solo lectura, los «ya estaba» con su archivo:línea):
  el estado de cada una va en `PROPUESTAS/MEJORAS-400.md`.

## 5.37 (20-dic-2026): Imagen con otra cuenta, actualizaciones de los programas y avisos emergentes (Windows)

- **Pedido**: «prueba Imagen AI si tiene el perfil creado», «cada que arranque que verifique que no hay
  actualizaciones en los programas», «soluciona errores de anuncios o pop ups… que impidan el paso a paso».
- **Otra cuenta de Imagen** (`imagen_win.account`, `project_account`, `plan`): cada línea del registro de Imagen
  lleva su `user_id`. El plan solo vale si es de la cuenta abierta, y un proyecto creado con otra cuenta se crea de
  nuevo en esta (con la misma cuenta, nunca: se cobraría dos veces).
- **Actualizaciones al arrancar** (`actualizaciones.py`): versión de cada .exe contra la del arranque anterior, lo
  ya bajado en `<programa>-updater\pending` y lo que dice el actualizador de Imagen. Solo mira archivos.
- **Avisos emergentes** (`imagen_win._close_popup`): actualización, novedades, recorrido o encuesta se cierran con
  su botón de dejarlo para luego en Imagen, Bridge, DxO y Luminar. Actualización obligatoria de Imagen: el paso
  para con el motivo («Imagen pide actualizarse»).
- **Preajustes que faltan** (`preajustes.py`, carpeta `preajustes_base`): «verifica que los perfiles siempre estén y
  si no están los creas». RawFlow lleva dentro una copia de «CINEMA» de DxO, Arams y Luminar y la crea si falta (al
  arrancar y antes de su paso); uno que ya existe no se toca. El perfil de Imagen se elige en «Elegir perfil» y, si
  no está en la cuenta, se añade desde Perfiles de IA › Biblioteca de perfiles (nunca la Tienda, que cobra).
- **Cuenta nueva de Imagen, en vivo** (pruebas de 5 y de 2 fotos): «+ Nuevo proyecto» en el centro con la lista
  vacía; proyectos en tarjetas → se pasa a lista; sin herramientas marcadas → se marcan las 5; asistente a medias,
  «Volver a editar» y «¿Dónde quieres revisar?» abiertos → se cierran; «Siguiente» se pulsa por el color del botón
  (`red_button`: el OCR lo daba 16 px más abajo y el clic caía fuera) y se repite si la página no cambia.
- **«Apagar monitores»** («toqué el teclado, el mouse y nunca se encendieron»): solo valía Enter, mirado cada 30 ms;
  con Bridge al 100 % la pulsación se perdía y, como «algo los despertó», se apagaban otra vez. Ahora cualquier tecla,
  cualquier botón del ratón (también una pulsación corta entre dos miradas) o moverlo 40 px los enciende y termina
  el modo (`_touched`); lo que manda RawFlow no cuenta. Se encienden con la orden de encender + 1 px de ratón.
- **Paso 4, datos reales**: mientras Bridge exporta, el nombre grande es «Adobe Bridge» y el estado «Bridge
  exportando 479 JPEG…» (`Pipeline._imagen_detail`); antes seguía «Imagen AI editando 479 fotos…» 11 minutos.
  «Revisar Ediciones» se pulsa por su sitio tras 2 lecturas (no 6) y la calidad JPEG se desempata con una lectura ×3.
- **Pantalla de proceso** (vista renderizada fuera de pantalla, con el evento real en marcha): bajo la barra del paso
  en marcha, lo que LE FALTA al paso va en un segundo renglón («11:27» / «faltan 5 min»; antes no cabía y no salía);
  al cambiar el mensaje de detalle, el anterior se va antes de que entre el nuevo (se leían uno encima del otro); el
  anillo va tras el nombre que se ve. Medido: 2,3 ms por fotograma a 1920×1080 y 3,0 ms a 3440×1440 (60 fps de sobra).

## 5.36 (20-dic-2026): tiempos estimados con el ritmo reciente y auditoría (Windows)

- **Pedido**: «actualiza todas las librerías y haz auditoría», «sigue puliendo para que dé datos más precisos y compila
  e instala».
- **Tiempos estimados** (`timing.rate`): en un evento de verdad (> 30 fotos) el ritmo por foto de cada paso es la
  mediana ponderada de los 8 últimos eventos de verdad (cada uno pesa un 30 % menos que el siguiente); antes, la recta
  de las 30 últimas mediciones, que tardaba semanas en notar los cambios de ritmo (la nube de Imagen pasó de 0,2-0,5 a
  1,1-1,3 s/foto con sus herramientas de IA; DxO, de 3,4-4,0 a ≈3,0). Medido prediciendo cada evento real de
  `tiempos.csv` solo con lo medido antes: error medio por paso de 1,96 a 1,56 min (DxO 14 % → 6 %, nube 54 % → 33 %,
  JPEGmini 16 % → 6 %, Bridge 12 % → 10 %; Luminar 13 % → 15 %), y lo que suman fuera de Retouch4me, de ±3,0 a
  ±1,5 min. Retouch4me (≈70 % del evento) sigue con la mediana de sus 3 últimos. Al retomar un evento se usa el mismo
  ritmo (antes, la recta). Prueba pa57.
- **Librerías**: todas en la última (PySide6 6.12.1, numpy 2.5.5, OpenCV 5.1.0.95, PyInstaller 6.22.3, winrt 3231;
  IA local: Python 3.15.3, PyTorch 2.16 cu132, transformers 5.27.1). uv de la IA local, 0.13.17 → 0.14.0 (probado
  aparte: Python, PyTorch y transformers en 131 s y la GPU vista). Sin subir: tokenizers 1.0 (versión previa) y
  cu134/cu135 (el mismo PyTorch con un controlador más nuevo).
- **Auditoría** (ruff, basedpyright como Windows y como Mac, los registros de fallos y el historial):
  - Las pruebas escribían en la caché real de la Selección y, con otra versión, la vaciaban: ahora usan su carpeta
    temporal (pa52). Igual los diagnósticos de Imagen y Luminar del Mac (pa56).
  - Luminar en el Mac: la exportación fallaba siempre con TypeError desde la 4.62 (una variable pisada) (pa53).
  - Etiquetas: si Windows bloqueaba la foto un momento, quedaba un `.N.jpg.rawflow-tmp` en «Fotos finales»; ahora se
    reintenta y nunca queda. Vertical u horizontal, con la orientación del EXIF; y el registro distingue «sin IA
    local» de «la IA local falló» (pa54).
  - El aviso de modelos que faltan mandaba a reinstalar CineCaptions o el Tráiler; el instalador (imagen lateral,
    descripción y bienvenida) y este README decían la Selección IA antes que DxO (pa55).
  - Limpieza: importaciones y variables sin uso, comentarios que aún hablaban de CineCaptions.

## 5.35 (18-dic-2026): prueba de Imagen agotada, sin atascos (Windows)

- **En el paso 4.** `imagen_win.trial_block(mark)`: tras abrir el diálogo de descarga (hasta 4 s, lo que tarda Imagen
  en calcular el precio) y mientras espera la descarga, lee en el registro de Imagen `unified_download_blocked_by_trial`,
  `bypass_download_blocked_by_trial` o `export_price_estimate` con `"exceeds_trial":true` y para con «Imagen no deja
  descargar las ediciones: quedan 0 de 2.000 fotos de prueba y este proyecto tiene 1.044…». Ese mensaje es «fatal» en
  `_with_retries` (no se reintenta): antes se volvía a pulsar, se reabría el diálogo y se reintentaba 4 veces.
- **Antes de empezar.** `_imagen_trial_ok`: con Imagen (su app) y, según `imagen_win.plan()`, en prueba con menos fotos
  que las del evento, aviso con «Editar con RawFlow» / «Seguir con Imagen» / «No empezar» (solo avisa: el dato puede
  ser viejo). Con `RAWFLOW_SIN_APPS=1`, `plan()` no lee el registro real (un «Empezar» de las pruebas se colgaba en el
  aviso). Prueba pa51.

## 5.34 (18-dic-2026): el plan de Imagen AI en su botón (Windows)

- **Plan de Imagen.** La app de Imagen no guarda el plan en ningún archivo (ni `user.iai-db` ni Local Storage), pero
  lo anota en `%APPDATA%\imagenai\logs\renderer.*.log` al preparar cada descarga: `export_price_estimate` y
  `unified_download_blocked_by_trial` con `"trial":{"photos_for_trial":2000,"photos_left_before_export":N}` (prueba)
  o `"trial":null` (pago); `bypass_download_requested` con `"trialPhotosLeft"`. `imagen_win.plan()` lee la última
  (del registro más nuevo al más viejo, también .gz; guardado mientras no cambian) y el botón dice «plan de pago» o
  «prueba: 0 de 2.000 fotos» (en rojo con 0: Imagen no deja descargar las ediciones). El 18-dic la cuenta pasó de
  pago (hasta el 17-dic) a prueba agotada y Imagen bloqueó un proyecto de 1.044 fotos. Prueba pa50.

## 5.33 (18-dic-2026): exposición igualada entre fotos y menú más corto (Windows)

- **Igualado de exposición** (`nivelar.igualar`, dentro de `edit_files`, por tandas de 300). Imagen nivela cada foto
  sola: en fotos casi iguales (DINOv2 ≥ 0,92, ≤ 15 s) deja 0,18 pasos de diferencia de luz de media y hasta 2 (en
  «6 diciembre», 709/710 y 697-698/699). Cada foto se acerca a sus vecinas (mediana de las diferencias de luz tras
  nivelar): ½ con las casi iguales y 15 % con las de su escena (≥ 0,80, ≤ 2 min). Se compara la piel si las dos fotos
  la tienen (≥ 3 %) y su diferencia no se aleja más de 1 paso de la de toda la foto: la máscara de piel confunde madera
  naranja y luces de colores; si no, la luz de toda la foto. Tope de 0,5 pasos por foto. Sin DINOv2: las de ≤ 15 s
  con luz parecida. 5 eventos, 2.449 fotos: casi iguales 0,180/0,193 → 0,142/0,104 pasos (foto/piel), misma escena
  0,324/0,324 → 0,275/0,280; frente a Imagen 0,103 → 0,113. `RAWFLOW_IGUALAR=0` lo apaga. Prueba pa49.
- **Menú ⚙.** Sin el chip «IA local» y sin «Mover mis ventanas» (fijo encendido; no vale un «apagado» guardado).

## 5.32 (17-dic-2026): momentos en orden de hora (Windows)

- **Momentos por bloques.** `etiquetas.en_orden`: por cámara (`seleccion_win.shot_info`: hora de la toma, modelo y
  serie), en orden de hora, adelante-atrás (modelo oculto de Markov): lo que dice CLIP de cada foto (^0,5) y una
  probabilidad de cambiar de momento que crece con el tiempo entre fotos (0,05 + 0,05 por cada 3 min). Los
  «Detalles» seguros se quedan. Medido a mano, foto por foto: Boda 12-dic (423) bien 57 % → 86 %; XV 13-dic (322, no
  usado para ajustar) 47 % → 69 %. Promediar con las vecinas daba 72 % y 59 %. Prueba pa48.
- **Pruebas sin discos reales.** `core.list_drives()` devuelve [] con `RAWFLOW_SIN_APPS=1`: una ventana de
  `test_duplicados` tomó un disco USB conectado («BODA», 499 ARW) por memoria, empezó un evento en el Escritorio y
  movió 2 fotos (devueltas).

## 5.31 (17-dic-2026): etiquetas en las fotos finales y motor nuevo de la IA local (Windows)

- **Etiquetas en las fotos.** Al terminar el evento (`_tag_finals`, tras `_final_check`), `etiquetas.py` escribe en el
  XMP de cada final `dc:subject` y `lr:hierarchicalSubject` («RawFlow|Momento|Baile»): Evento (del nombre de la
  carpeta), Momento (CLIP L/14 en el Python de la IA local, `etiquetas_run.py`, 10 momentos; solo con p ≥ 0,5) y
  Orientación. En su sitio, con el mismo tamaño (ajusta el relleno del XMP) y la misma fecha; si crece, corrige la
  marca de JPEGmini. Respeta las palabras clave de otros y no duplica al repetir. Boda 12-dic (423 finales): 32 s,
  76 % con momento, 0 archivos con tamaño o fecha distintos, píxeles iguales. `RAWFLOW_ETIQUETAS=0` lo apaga. Prueba pa48.
  Descartado: contar personas (con YuNet, 63 fotos «sin personas» casi todas con gente).
- **Aviso de tipo de evento.** Parte de fotos «de novios» frente a «de quinceañera» (CLIP): XV 13-dic 24 %, bodas
  57 % y 72 %. Avisa si una «Boda» baja del 30 % o un «XV años» pasa del 45 %; no cambia nada.
- **IA local, motor 2.** Python 3.15, PyTorch 2.16 cu132, transformers 5.27.1, uv 0.13.17. «Actualizar» lo monta en
  `python-nuevo` y lo cambia al final; si algo falla, queda el de antes. Mismos resultados (160 fotos: CLIP coseno
  ≥ 0,99999; Gemma, misma letra en el 100 %). Prueba pa47.

## 5.30 (17-dic-2026): nivelado con DINOv2 y tres fallos menos (Windows)

- **Nivelado con DINOv2.** `nivelar.py` suma a las 45 medidas de siempre 52 de los píxeles (`pix_features`) y la
  huella de DINOv2 small (384, por `nivelar_dino_run.py` en el Python de la IA local, lotes de 300). Modelo ridge en
  `nivelar_modelo_dino.py`, entrenado con 7 eventos (3.194 fotos). Dejando un evento fuera: exposición 0,167 → 0,143
  pasos, Highlights 3,0 → 2,4, Whites 1,95 → 1,68; en «XV años» (nunca visto) 0,192 → 0,151. Si la IA local no
  está o no contesta, sigue con el nivelado de siempre (`RAWFLOW_NIVELAR_DINO=0` lo apaga). Prueba pa45.
- **Imagen «Origen de las fotos».** Tras «Revisa en Adobe», Imagen a veces abre ese diálogo en vez de la descarga
  (17-dic 00:45: 3 reaperturas y 2 descargas fallidas, 3 min). Ahora se cierra y el paso se reintenta con Imagen
  reiniciada. Prueba pa46.
- **Avisos flotantes.** Si el ratón entraba durante `show()`, `enterEvent` llegaba antes que `timer`/`_paused`
  (`fallos.log` 16-dic). Se crean antes de mostrarse; pa4 lo comprueba.
- **Consola.** `nvidia-smi` y el escucha de Esc leen con `errors="replace"`.

## 5.29 (16-dic-2026): Imagen y Bridge siempre maximizadas (Windows; la 5.28 no salió: una prueba simulaba `_move_into` sin `fill`)

Con la 5.27, «XV años - 13 dic 2026» se paró en el paso 4 con «No encuentro «Siguiente» en el asistente de Imagen»:
Imagen se abrió maximizada en el monitor derecho y el modo tranquilo la trajo al izquierdo RESTAURADA (1280 × 750,
centrada: `_target` da justo (-1600, 626, 1280, 750), lo de la captura). Su asistente no cabía y la fila de «Atrás» y
«Siguiente» quedaba cortada.

- **Al llevar una app del evento al monitor de trabajo**, si venía maximizada ocupa el monitor entero (su zona sin
  barra de tareas), sin activarla: no quita el teclado (`winscreen._move_into(..., fill=True)`, `work_area`).
- **Antes de actuar** (el usuario: «maximiza las pestañas para que tengas más control»): si la ventana principal de
  Imagen o Bridge está delante pero sin maximizar, se maximiza (`Screen._maximized`; con un diálogo suyo delante no).
- **«Siguiente» sin leer y sin «Atrás»**: si la ventana no está maximizada se maximiza y se busca otra vez.

## 5.27 (16-dic-2026): Imagen con eventos «XV años» (Windows; la 5.26 no salió: le faltaban sus novedades)

«XV años - 13 dic 2026» se paró en el paso 4 con «No pude escribir el nombre del proyecto en Imagen» (4 intentos):
el nombre SÍ estaba bien escrito, pero el OCR de Windows lee «XV» como «W» («w años -13 dic 202d») y RawFlow creía
que no. El 9-dic, «XV años - 28 nov 2026» se paró igual con «No encuentro el proyecto».

- **«XV» = «W»** al comparar lo que lee el OCR (casilla del nombre, lista de proyectos y rutas de Bridge).
- **El nombre vale** aunque el cursor tape su última cifra o falte un espacio; con letras de más sigue sin valer.

## 5.25 (16-dic-2026): «evento en marcha» para que el Tráiler no cierre DxO (Windows)

En «Boda - 12 dic 2026» DxO se cerró a las 02:37:22 con 272 de 423 hechos: el Tráiler automático 1.9.117 se abrió a
las 02:37:18 y, como hace siempre al abrirse (`nucleo/liberar.py`), cerró «DxO, DxO PureRAW (2 procesos)». RawFlow lo
reabrió con las 151 que faltaban; el evento terminó bien, 4 min más tarde.

- **Marca «evento en marcha»**: mientras corre un evento existe `%APPDATA%\RawFlow\evento_en_marcha.json` (pid de
  RawFlow, evento, desde, `no_cerrar`: DxO, Imagen, Bridge, Luminar, CineSlide, JPEGmini, Retouch4me). Se borra al
  terminar; con el pid muerto no cuenta (`core.event_running`). El Tráiler debe leerla y no cerrar esas apps.
- **Quién cerró DxO**: si DxO se cierra y el Tráiler se abrió hace menos de 90 s, el registro lo dice.
- **Revisión de discos**: PowerShell escribe en la página OEM; leída como UTF-8, una Ñ o un acento la rompía
  (`UnicodeDecodeError` en `fallos.log` al empezar) y no se revisaba nada.
- **Aviso previo de DaVinci**: si está abierto sin ventana (el que el Tráiler deja escondido), ya no pide cerrarlo:
  dice que RawFlow lo cierra solo en Retouch4me.
- **Problemas**: fuera los botones «Abrir capturas» y «Abrir registro completo».

## 5.24 (16-dic-2026): «EN VIVO» · video al fallar · perfil, nombre y Bridge comprobados (Windows)

Salió de grabar en vídeo el paso 4 de la 5.23 (5 fotos de XV, sin cobrar): el nombre del proyecto se creó como
«PRUEBA RawFlow 5 fotos n14CON LA M» (alguien tecleaba en otra ventana) y Bridge exportó 1 JPEG de 5.

- **EN VIVO** (`envivo.py`): cada 2 s se captura el monitor de trabajo (sin la pantalla de RawFlow y sin encender
  los monitores apagados); mientras Imagen, Bridge, Luminar, CineSlide, JPEGmini o DxO tienen su ventana ahí, la
  pantalla de proceso enseña «EN VIVO · Imagen AI» en vez de «ÚLTIMA FOTO».
- **Video de antes del fallo**: con cada captura de fallo de `diagnostico` queda un .mp4 de los últimos 5 minutos
  del monitor de trabajo (con la hora; como mucho uno por minuto, los 6 más nuevos).
- **Nombre exacto del proyecto**: 3 o más letras de más detrás del nombre ya no valen: se borra y se escribe otra vez.
- **Perfil**: en «Flujo de trabajo» se lee el perfil del diálogo (no el de la lista de detrás); si no es
  CLEAN & CRISP (ajuste `imagen_perfil`), ⚠ y captura; el evento sigue.
- **Bridge, todas seleccionadas**: si no se lee la barra «N elementos, M seleccionados», ya no se exporta igual:
  se vuelve a «Seleccionar todo» (y se lee también por trozos ×3).
- **Bridge con una exportación de otro trabajo** («1 trabajo, 437 archivos» de otra carpeta, que no se cerró al
  pedírselo y dejó la del evento detrás): si avanza, se espera (hasta 20 min); si no baja en 3 min, se cierra
  Bridge a la fuerza y se avisa.
- **Avisos**: las líneas «captura del fallo» no suman en el número (15 de 44 tras XV) y el mismo ⚠ con otros números
  (DaVinci usando la tarjeta: 8 veces en una boda) se apunta una vez por hora en cada paso.
- Pruebas pa36–pa39. En el Mac, nada cambia.

## 5.23 (15-dic-2026): Imagen AI con sus herramientas de IA

- **Herramientas de IA en cada proyecto de Imagen (Windows)**: hasta la 5.22 RawFlow pulsaba «crear proyecto» con lo
  que Imagen tuviera marcado, y en los registros de Imagen TODOS los proyectos de RawFlow (XV, las bodas) salieron
  sin ninguna herramienta (perfil CLEAN & CRISP). Ahora, en el paso «Herramientas de IA», deja marcadas Recortar,
  Enderezar, Máscara de sujeto, Blanquear los dientes y Máscara de fondo, y quita «Suavizar la piel» (después va
  Retouch4me con Heal, Dodge Burn y Mattifier). Quita con la «×» de su etiqueta, pone con el círculo de su fila, y lo
  comprueba leyendo otra vez las etiquetas y el contador «(5/10)». Si no lee todas las etiquetas no pulsa nada; si no
  lo logra, guarda una captura en `diagnostico`, avisa con ⚠ y crea el proyecto igual (prueba pa35, con lo que leyó
  el OCR de Windows en una captura real de Imagen 27.10). En el Mac, todavía no.

## 5.22 (15-dic-2026): CR3 de Canon derechos · la pista con la cara nítida se queda · «Fotos malas» en grande

- **CR3 de Canon (Selección IA)**: un CR3 no es un TIFF y no se leía nada de su cabecera. Las fotos VERTICALES se
  analizaban tumbadas (el detector no ve una cara de lado: en «XV años - 5 dic 2026», 87 de las 184 apartadas) y
  ninguna traía la hora de la toma ni la exposición. Ahora se leen de sus cajas «CMT1» (giro) y «CMT2» (EXIF), también
  para ordenar y separar eventos (core.shot_time) y en «Fotos malas» (prueba pa33).
- **Giro equivocado de la cámara**: en la pista, apuntando hacia abajo, una Canon marcó como verticales 19 fotos
  apaisadas. Si la cámara dice «vertical», se cuentan las caras seguras (≥ 0,8) girada y sin girar, y se analiza como
  salgan más: sin girar en 16 de esas 19 y en 0 de las 68 verticales de verdad; empate, la cámara (prueba pa34).
  En XV vuelven 7 apartadas por «nada nítido» o «ninguna cara nítida» (la quinceañera sonriendo, la hora loca).
- **La pista con la cara nítida**: Gemma veía «borrosa» la foto con flash y obturación lenta (estelas de luz, la cara
  congelada) y apartó 102 de 883 en XV. Si la cara principal es de verdad (con malla), algo nítida (≥ 0,16) y SigLIP2
  la ve nítida a tamaño real (≤ 0,25), se queda: vuelven 17 (la quinceañera riendo, los niños), ninguna de las 24
  movidas de verdad; en las 184 dudosas revisadas a mano lo cumplen 24 nítidas y 0 borrosas (prueba pa31).
- **«Fotos malas» en grande** (doble clic o Intro): ← → pasa a la de al lado sin cerrar («3 de 184»), R o Intro la
  recupera y sigue con la siguiente, un clic o Z pone las dos (la apartada y la que se quedó) al 100 % en el mismo
  sitio, Z en la cara; otro clic, entera. Sin franjas vacías encima y debajo de las apaisadas (prueba pa32).

## 5.21 (15-dic-2026): Bridge con fotos «_MG_» · repetidas con DINOv2 · «Fotos malas» con clics

- **Imagen AI / Bridge (Windows)**: «XV años - 5 dic 2026» (544 tomas «_MG_» de Canon) se paró 4 veces con «Bridge no
  muestra los DNG» con los 699 DNG en pantalla. Las miniaturas se reconocían por los 7 primeros caracteres, que en
  «_MG_0755-DxO» llegan a la «D» de «DxO», y el OCR la leía «0». Ahora vale el nombre de la toma entero (prueba pa30).
- **Selección IA, repetidas con DINOv2** (facebook/dinov2-small, Apache 2.0, 88 MB, se instala en ⚙ › IA local): mira
  la foto entera y separa mejor «la misma toma» de «otra pose». Si las dos tomas tienen su huella decide ella
  (≤ 0,035 con la anterior y ≤ 0,050 entre todas), si no, CLIP como antes. Medido: «14 NOV REU» apartadas 244 → 192
  (de las que entregó el fotógrafo, 216 → 166; de sus repetidas marcadas, 25 de 42); BODA 27 67 → 36 (entregadas
  apartadas 47 → 18); ZONA 11 131 → 100. Probadas y descartadas: TOPIQ y MUSIQ (licencia no comercial y no mejoran
  las reglas) y «quedarse con la primera de la ráfaga» (mejora REU, empeora el banco).
- **No perder momentos**: una «cara» cortada por el borde, sin malla y desenfocada en una foto con algo nítido (la
  cabeza de alguien en primer plano) ya no aparta la foto como «movida»: en REU vuelven el cambio de anillos, la
  entrada de la novia y la iglesia desde atrás. Banco de 8 eventos, BODA 27 y ZONA 11: sin cambio (prueba pa28).
- **«Fotos malas»**: un clic elige o quita cada foto sin soltar las demás, Mayús+clic elige el tramo, botones «Todas»
  y «Ninguna», Esc suelta lo elegido; «Repetidas (n)» suma ese grupo a lo elegido. Al pasar el ratón sale el círculo
  de marcar. Ya caben todas las columnas (con 1174 px salían 3 y un hueco de 290 px) y el texto de las repetidas no
  pisa el borde (prueba pa29).

## 5.20 (15-dic-2026): Selección IA, de cada ráfaga una sola foto

- El usuario: «de cada ráfaga debe quedar una sola, la mejor… de 1000 fotos debes descartar 400, no 5 o 10, pero que
  de verdad sean malas o repetidas». Antes, de 3 o más casi iguales se quedaban 2 («una de respaldo»): ya no.
- Una repetida solo se queda junto a la mejor si una persona **principal** sale claramente mejor en ella (ojos
  abiertos, se le ve la cara, o en la otra sale movida). Una cara pequeña del fondo o un foco que salta de una
  persona a otra ya no la salvan.
- La que se queda nunca es la claramente movida (en «14 NOV REU» se quedaban tomas 9 y 39 veces más blandas que su
  gemela porque en la nítida alguien parpadeaba).
- Windows: dos tomas a ≤ 2 s cuentan como la misma hasta un parecido de 0,30 (antes 0,20), solo si la cámara guarda
  la hora en centésimas y no entra nadie más en la foto.
- Medido (con CLIP): «14 NOV REU» 480 → apartadas 178 → 244, y de las ráfagas con repetidas que el fotógrafo marcó a
  mano se cuelan 2 (antes 9); BODA 27 60 → 66; ZONA 11 112 → 133. Revisadas a ojo 48 parejas de ráfaga y 48 de las
  nuevas: la misma toma (salvo el beso → la sonrisa, 0245/0246: se queda la sonrisa). Banco de 8 eventos (5.227
  fotos, sin CLIP): 651 → 726 apartadas; de las marcadas «buena», una más (la de respaldo, casi idéntica).
- Pruebas: pa26 (nueva), p62, p154 y `banco_descarte` al día.

## 5.19 (15-dic-2026): DaVinci sin ventana no frena Retouch4me · la ruta del selector, comprobada

- Boda de 282 fotos: un script (el Tráiler automático) abrió DaVinci Resolve **sin ventana** («-nogui») a las 17:21,
  18:04 y 18:33 mientras Retouch4me retocaba: 14 de 16 GB de la tarjeta, 1 motor en vez de 3, de 16 s a 65-500 s por
  foto y 4 cortes del motor. Retouch4me tardó unos 50 min más de lo debido. Ahora, durante el paso 5, un DaVinci sin
  ventana se cierra solo (al empezar, antes de contar cuántos motores caben, y luego cada 20 s) y se anota en el
  registro. El que abres tú, con ventana, no se toca: solo se avisa, como antes. Solo Windows.
- Medido ese día: con la tarjeta libre, 3 motores a ≈15 s por foto y la tarjeta al 99 %; Stray Hairs se lleva ≈33 de
  los ≈45 s de cada foto por motor. La velocidad por foto ya está en el tope (4 motores no ganan, 25-nov): el tiempo
  se gana no perdiéndolo.
- 18:48, Luminar: al escribir la carpeta de exportación se perdieron teclas y quedó «C:\Usersc 2026\Fotos
  finales.exportando»; se pulsó «Seleccionar carpeta» tres veces con la ruta mal. Ahora (Luminar, Imagen y Bridge) se
  lee el campo antes de pulsar: si no está entera, se escribe otra vez despacio y, si aún falla, se pone por mensaje
  de Windows. Con la ruta mal no se pulsa (una ruta mal que existiera exportaría a otro sitio).
- El diagnóstico «no queda delante» dice ahora qué programa tenía la pantalla (antes, «delante: () None»).
- Pruebas: p85d (DaVinci con y sin ventana, al empezar y a mitad) y p148b (ruta incompleta).

## 5.18 (15-dic-2026): barra, cuenta y minutos de la pantalla de proceso, sincronizados

- Boda de 282 fotos: a las 17:19 los motores de Retouch4me se cortaron (164 hechas) y se arrancaron con las 118 que
  faltaban. La barra iba con las fotos de ese TRAMO (18 de 118 = 15 %) y la cuenta con las del evento (182 de 282 =
  65 %). Ahora barra, cuenta de «EN MARCHA» y lo que falta salen de las fotos de todo el evento: tras un corte la
  barra no vuelve a 0.
- El aviso «DaVinci Resolve se abrió…» TAPABA la cuenta y la pantalla la sacaba de esa barra («20 / 282» con 176
  hechas). El aviso va ahora detrás de la cuenta (y se quita al cerrar el programa); una cuenta real del paso gana
  siempre a la deducida del %; y las líneas «Diagnóstico: … 2.0 de 15.9 GB» no cuentan como avance.
- Lo que falta del paso ya no caduca a los 90 s si una foto tarda (los minutos saltaban a otra estimación): baja
  con el reloj y nunca por debajo de lo que piden las fotos que aún no empezaron.
- Pruebas: p85d (motores cortados: la barra no baja y «EN MARCHA» sigue «5 de 14») y p85e (el caso de la boda).

## 5.17 (15-dic-2026): Imagen AI no se para con todo ya descargado

- Boda de 282 fotos, con la 5.16: Imagen bajó las ediciones a los 282 DNG («SUCCESS», 282 de 282) y, al mirar si
  preguntaba dónde revisar, Windows no la dejó delante: el paso 4 acabó en error con todo descargado. Ahora, si la
  descarga ya salió bien, RawFlow sigue (el candado de después comprueba las ediciones foto a foto); sin descarga,
  el error sale como antes.
- Imagen cambió el botón de la fila: «Revisa en Adobe» en vez de «Revisar Ediciones» (abre lo mismo, el diálogo de
  descarga). Se lee por su texto; antes se pulsaba por su sitio.

## 5.16 (15-dic-2026): Imagen AI con su barra lateral nueva

- Boda de 282 fotos parada en el paso 4 («Imagen no muestra su pantalla principal», 4 intentos): Imagen cambió su
  barra lateral (Inicio · Perfiles de IA · Proyectos · Tienda de perfiles; ya no hay «Social Spotlight») y el OCR de
  Windows no lee «Proyectos» ni ampliado ×3. Ahora el botón se calcula por su sitio: tan por debajo de «Perfiles de
  IA» como este de «Inicio» (los botones van a distancias iguales), o entre «Perfiles de IA» y «Tienda de perfiles».
  Comprobado con lo que el OCR lee de verdad en las 3 capturas del fallo: el clic cae dentro del botón en las 3.

## 5.15 (15-dic-2026): la 5.14 publicada (GitHub no pasaba las pruebas de animaciones)

- La 5.14 no salió en GitHub: 13 pruebas de animaciones fallaban porque su Windows tiene apagados los «Efectos de
  animación» y RawFlow lo respeta (no anima). En la 5.11 esas mismas pruebas se quedaban colgadas 6 h. Ahora las
  pruebas comprueban las animaciones como en un PC normal; simulado aquí: todas bien.
- La app es la misma que la 5.14 (instalada en el PC el 15-dic); las novedades que se enseñan al actualizar resumen
  todo lo nuevo desde la 5.10, la última publicada.

## 5.14 (15-dic-2026): dos tandas de las «1000 mejoras»

- **Pedido**: «Aplica todo» (sobre `PROPUESTAS/1000 MEJORAS RawFlow.md`). Primera tanda, con su prueba cada una:
- **562** «Fotos malas» con el teclado: flechas, Espacio elige o quita, R recupera las elegidas, Intro la ve grande.
  Intro ya no pulsa «Seguir con el evento» por sorpresa.
- **478** Las novedades que salen al actualizar vuelven a estar al día (se dejaron de llenar en la 4.86); una prueba
  obliga a que cada versión traiga las suyas.
- **13** «Editar con RawFlow» dice en el registro qué cámaras del evento aún no tiene aprendidas (van con el modelo
  general).
- **911** La prueba de los avisos apilados ya no falla cuando el equipo va cargado (una muestra que llega tarde no
  cuenta como salto de la animación).
- Ya estaban hechas: **811** (registro.log se guarda aparte al pasar de 3 MB) y lo básico de **261-262** (la
  Selección lee en varios hilos y mide con OpenCV). Medido en 160 fotos: lo que más tarda es cargar Gemma, que en un
  evento real se carga mientras se copia la tarjeta.
- Pruebas pa19-pa21.
- **Tanda 2** («Si»):
  - **86** Modo «sombra»: con Imagen editando, RawFlow calcula lo que habría puesto en cada DNG (sin tocarlo) y lo
    guarda junto a lo de Imagen en `%APPDATA%\RawFlow\sombra\<evento>.jsonl`, para seguir aprendiendo. En «14 NOV
    REU» (480 fotos, 6 s): RawFlow a 0,14 pasos de Imagen y 122 K de color.
  - **611** Un vigía por evento mira cada 8 s si el programa del paso (DxO, Imagen, Bridge, Retouch4me, Luminar,
    JPEGmini) se cayó con su ventana de error («dejó de funcionar» de Windows o su «informe de errores»): cierra el
    aviso y el programa y el reintento lo abre limpio, sin esperar al tiempo sin avance.
  - **612** Luminar colgado se cierra a la fuerza al reintentar (como Bridge).
  - **561** «Fotos malas»: con el ratón quieto sobre una repetida, al lado sale la foto que se quedó.
  - **691** sin hacer: la copia de seguridad ya existe (la de lo que se entrega) y su sección de ⚙ se quitó a pedido
    el 9-dic; hacer otra para los RAW necesita volver a elegir el disco.
  - Pruebas pa22-pa24.
- **La 5.11 no llegó a publicarse**: en GitHub se colgó 6 h en la prueba 158 (animaciones) hasta que GitHub la paró.
  Ahora las pruebas esperan a la interfaz con tope (50 ms por vuelta), una prueba que pase de 10 min falla diciendo
  dónde estaba cada hilo, y la compilación de Windows en GitHub tiene un límite de 60 min (lo normal son ~5). Prueba pa25.
- Esta versión publica también lo de la 5.12 y la 5.13, que no se habían subido.

## 5.13 (14-dic-2026): Selección IA que ve las repetidas, «Fotos malas» nueva y «Editar con RawFlow» afinado

- **Selección IA (Windows)**: «de 1000 fotos solo me descartas 5 o 10… tienes que ver fotos repetidas». Las fotos se
  ordenan por la hora de la toma (no por la del archivo, que podía venir revuelta), los umbrales de CLIP dependen de
  los segundos entre tomas (ráfaga ≤2 s, cerca ≤10 s), una repetida ya no se rescata como «la única de su momento»,
  «se le ve la cara» no salva una repetida si las mismas personas están en la otra, y una «cara» desenfocada de
  fondo en una foto nítida ya no la aparta. BODA 27: 47 → 76 apartadas (13 → 42 repetidas); ZONA 11: 70 → 111.
- **Ventana «Fotos malas»**: tarjetas con la miniatura que aparece con un fundido, el motivo en color y, en las
  repetidas, cuál se queda; recuperar ya no vacía la lista ni la sube arriba; columnas a todo el ancho; «Recuperar N»
  entero; cuenta atrás sin bailar.
- **Editar con RawFlow (sin Imagen AI)**: medido contra Imagen en 1.776 DNG de 5 bodas y en 80 fotos exportadas por
  Bridge de las dos formas: exposición a 0,12 pasos de media de Imagen. La exposición +0,07 (Imagen deja ahora las
  fotos algo más claras), la Sony FX30 aprendida (temperatura 208 → 140 K), y nivelar ≈8 veces más rápido (79 → 10 ms
  por foto: numpy y 4 hilos, ajustes idénticos). Un Bridge colgado («se ha producido un error») se cierra a la fuerza
  y se abre otra vez al momento.
- Registro: NVIDIA Overlay ya no se cierra (12 s de espera), «Imagen: Subiendo fotos» sin repetirse, «1 app».
- Pruebas pa13-pa18.

## 5.12 (14-dic-2026): ninguna foto ni video cortado pasa de un paso a otro

- **Pedido**: «previene errores o reintentos, verifica cada paso». La comprobación de cada paso (panel COMPROBADO)
  contaba fotos, pero no miraba si cada JPEG estaba entero: Bridge y JPEGmini sí lo hacían; Imagen en el Mac,
  Retouch4me y Luminar no.
- **Al acabar Imagen/Bridge, Retouch4me y Luminar** se abre cada JPEG que dejó por el final (`core.jpeg_cut`: vacío, o
  empieza como JPEG y le falta su marca de fin). Una cortada a medias (el programa se cerró o se paró escribiéndola)
  se borra y el paso se repite UNA vez al momento, que rehace solo esa (Retouch4me, con su mismo número). Si vuelve a
  salir cortada, el evento se para en ese paso y la borra (ninguna rota llega a las fotos finales ni a la
  presentación). Antes seguía y tropezaba más tarde: JPEGmini, CineSlide o una foto rota entregada. El panel lo dice:
  «… · enteras (ninguna cortada)». Los JPEG que no son de un programa del evento (de la cámara) ni se juzgan ni se borran.
- **Luminar espera a que estén enteras**: con todas en la carpeta, bastaba con que las 4 más nuevas no crecieran en
  3 s; una que Luminar aún escribía (100 % de calidad, a un disco lento) pasaba cortada. Ahora espera a que cada una
  tenga su final (hasta 60 s, y lo deja dicho en el registro). Y la comparación «¿se aplicó CINEMA?» ya no deja pasar
  una que no se puede abrir como «casi no cambia: se deja así».
- **La presentación, igual** (`core.mp4_cut`): un video que CineSlide dejó cortado a medias o vacío (le falta moov o
  mdat, o una caja acaba más allá del final del archivo) no se entrega: el paso se repite. Tampoco cuenta como «ya
  estaba hecha» al reintentar (antes bastaba con que existieran los dos archivos y fueran más nuevos que las fotos),
  y el panel dice «video cortado» en vez de «videos al día». Comprobado con los 7 videos reales de 360-508 MB que hay
  en este PC: enteros los 7.
- Mover y DxO ya lo verificaban: Mover copia a «.part», lo sincroniza al disco y compara el tamaño antes de borrar
  de la memoria; DxO mira que cada DNG llegue hasta su último byte de imagen.
- Pruebas 164-167.

## 5.11 (14-dic-2026): la interfaz sin saltos ni parpadeos

- **Pedido**: «sigue puliendo errores y trabones de la interfaz, bugs con las animaciones y mejóralas más». Medido fuera
  de pantalla (offscreen, 1920×1040) con un vigilante del bucle de la interfaz y la posición de cada widget en cada
  fotograma.
- **Al soltar una carpeta el lobby ya no salta**: «2 eventos» y la línea del destino aparecían enteros en un fotograma
  (el nombre subía 20 px y Empezar bajaba 10 de golpe). Ahora crecen desde 0 alto mientras aparecen (`anim.reveal` en
  una columna) y se encogen al irse (`anim.conceal`, nuevo). Dos fallos por el camino: el chip, centrado en su fila, se
  quedaba en 17 px y saltaba a 30 al final (ahora alto exacto en cada fotograma), y enseñar un widget hace que Qt
  recoloque la columna en ese momento con su alto entero (un temblor de 7 px): ahora el alto va a 0 antes de enseñarlo.
- **El cristal del lobby sigue al contenido** (`muro.py`): cambia de tamaño suave (≈0,2 s) en vez de golpe, y con el
  muro quieto (RawFlow detrás, «Reducir movimiento») ya no se queda con el tamaño de antes.
- **Cambios de escena con fundido** (`anim.crossfade`): Modo selección encendido/apagado, empezar a analizar una
  carpeta y Empezar ↔ Reintentar/Abrir carpeta se funden en ≈0,26 s (antes todo cambiaba de sitio en un fotograma).
  Solo el panel: el muro de fuera sigue moviéndose.
- **La línea de estado ya no parpadea**: con avisos seguidos («Selección IA: 3 de 120…», «4 de 120…») el fundido volvía
  a empezar en cada uno (41 fundidos en 40 avisos). Ahora un número que avanza no es un mensaje nuevo, y en una racha
  solo entra con fundido el primero. Lo mismo en los tiempos del panel de pasos.
- **Avisos apilados**: al irse el de abajo, los demás bajan deslizándose (antes, de golpe).
- **Menú ⚙, secciones que se pliegan**: el contenido se iba de golpe y el menú cambiaba ~300 px en un fotograma. Ahora
  la sección se encoge o crece (0,3 s) y el menú la sigue fotograma a fotograma: el mayor paso es de 22-34 px. Por el camino, las
  curvas del alto: al encoger (`conceal`) el alto ya no usa la curva del fundido, que acelera hasta el final y daba
  un tirón de 53 px en el último fotograma; ahora arranca y frena suave. Al crecer (`reveal`) arranca sin el tirón del
  primer fotograma (61 px).
- **La tira de fotos finales** (168 px, al terminar un evento): entra creciendo y, con «Nuevo evento», se va
  encogiéndose con sus fotos puestas. Antes aparecía y se iba de golpe y todo el lobby saltaba.
- **Ventanas que entran con fundido** (la principal, el menú ⚙, el calendario, los diálogos): el fundido empieza al
  pintarse el primer fotograma; antes empezaba al enseñarla y se veía por primera vez ya al 30-40 %.
- Medido y bien, sin cambios: la pantalla de proceso (60 fps, ningún fotograma de más de 39 ms), la vista del Modo
  selección (≈1 ms por fotograma), lo que se mira cada 15 s (programas instalados, ≈1 ms).
- Pruebas 158-163.

## 5.10 (11-dic-2026): la Selección IA con su propia IA, más repetidas y tomas al techo (solo Windows)

- **IA propia de RawFlow** («no puedes usar Cinema Tráiler, las IAs de ellos»): la Selección ya no usa el Python ni los
  modelos de Tráiler automático ni de CineCaptions. RawFlow instala los suyos desde ⚙ › **IA local** (ahora también en
  Windows): un Python con PyTorch para la NVIDIA en `%LOCALAPPDATA%\RawFlow\IA local` (≈4,5 GB) y CLIP, SigLIP2,
  SigLIP2 large y Gemma 4 en `%LOCALAPPDATA%\RawFlow\modelos` (≈21 GB). Si falta algo, el registro lo dice al empezar
  la selección (antes seguía sin ello, callada: el 11-dic se vació la cache de Hugging Face y se perdieron SigLIP2 y Gemma).
- **Repetidas con la huella de CLIP**: la misma toma se reconoce aunque el parecido de antes no la viera (besos, pastel,
  bengalas, anillos…), hasta 30 s de separación y en series de hasta 13 fotos; una vertical y una horizontal nunca se
  juntan. Se siguen quedando las 2 mejores de cada grupo de 3 o más. Calibrado con las 822 fotos finales de «6 PEPI» y
  «Boda - 6 dic»: aparta 62 y 11 repetidas más, ninguna buena, y ninguna de las que recuperaste a mano.
- **Tomas al techo o a la pared**: sin nadie y CLIP ve pared/techo, o la gente solo asoma por el borde de abajo.
- **CLIP no puede faltar**: si al llegar a la selección hay fotos que CLIP no contestó, se le mandan otra vez.

## 5.09 (11-dic-2026): proyecto nuevo, horas AM/PM, tiempos reales y prioridad alta (solo Windows)

- **«Proyecto nuevo»**, al lado de «Reintentar el paso»: empieza un evento limpio, con el nombre y el disco que tú
  elijas. Una carpeta arrastrada que ya tenía «1 Original» (copiada de otro equipo) se tomaba como un evento a medias
  y se seguía en su sitio (así acabó «6 PEPI» en D:); con este botón sus fotos pasan a un evento nuevo.
- **Horas en 12 h**: «Termina ≈ 5:48 PM», «mañana ≈ 12:30 AM», y el registro en pantalla con «3:05:12 PM».
- **Tiempos con el ritmo real**: «s por foto» y «quedan» salen de las últimas 30-40 fotos, sin el arranque del
  programa (la primera foto de DxO tarda 31 s y salía «quedan 340:07» en un paso de 30 min). Lo que falta, como
  «6:42» o «1 h 05 min». Retouch4me se estima con los últimos eventos grandes: 266 fotos salían en 1 h 37 y fueron
  1 h 09 (ahora 1 h 17).
- **Prioridad alta** para DxO, Imagen, Bridge, Retouch4me, Luminar, CineSlide y JPEGmini mientras dura el evento
  (antes «por encima de lo normal»); al acabar vuelven a normal.
- **Al empezar se cierra lo que solo quita rendimiento** (NVIDIA Overlay, Armoury Crate, Blip…). Se quedan Chrome,
  Claude, Tráiler automático, DaVinci Resolve y CineSlide. Un programa que pregunta «¿guardar?» no se fuerza.
- **Bridge espera a ver todas las fotos** antes de seleccionarlas («262 elementos» con 266 DNG repetía Ctrl+A en
  vano y daba un aviso falso).

## 5.07 (11-dic-2026): tu ratón libre, sin reintentos (solo Windows)

- **El ratón, tuyo** («que pueda usar mi monitor derecho sin problemas»): cada clic de RawFlow es ahora UNA sola
  orden a Windows: mover, pulsar, soltar y devolver el cursor a donde lo tenías. Tu ratón no se puede colar en medio
  y el salto dura microsegundos. Antes esperaba 0,4 s a que estuvieras quieto y tardaba 60 ms en pulsar; ahora le
  basta 0,12 s. Medido con Luminar real en el monitor izquierdo: 6 de 6 clics bien y el cursor de vuelta exacto.
- **Sin ratón en el selector de carpetas de Imagen**: la ruta y «Elegir carpeta» se le dan directamente a Windows
  (ni ratón, ni teclado, ni OCR). En la prueba el OCR no leía «Elegir carpeta» y Imagen se reintentaba 3 veces.
  Ahora se elige en 0,1 s. (En el «Guardar como» de Luminar eso no vale, probado: sigue como siempre.)
- **Luminar sin su último catálogo** (borrado): al abrirse salía «No se ha encontrado el catálogo» y se quedaba ahí
  hasta «Luminar no llegó a abrirse» (2:30 × 3 intentos). Ahora pulsa «Crear nuevo catálogo» y sigue.
- **Luminar**: si sale una oferta o anuncio (Ultimate, rebajas…), se cierra con su botón de rechazar; nunca compra.
- **JPEGmini**: si deja alguna foto sin hacer por un fallo pasajero («no pudo leer sus metadatos»), la repite al
  momento, solo esa. El resumen ya no sale «−0 %» al reintentar.
- **Prueba completa con 5 fotos, los 8 pasos**: DxO 29 s · Selección 1 s · Imagen (con el arreglo, ~2:20) ·
  Retouch4me 1:21 · Luminar 1:23 · CineSlide 11 s · JPEGmini 4 s → FIN OK.
- Versión solo para Windows (etiqueta «-win»): el Mac no se compila.

## 5.06 (11-dic-2026): Luminar exporta aunque el OCR no lea el número de fotos

- **Causa** («Boda - 5 dic», 1.111 fotos, 54 min reintentando): el OCR de Windows no lee «1111». La cabecera gris
  del menú Exportar, «1111 fotos seleccionadas», desaparecía entera de la lectura, a cualquier escala y con
  cualquier contraste. Sin el número lee «fotos seleccionadas» al momento. El menú sí estaba abierto y con las
  1.111 seleccionadas.
- **Ahora**, si el menú está abierto y su cabecera no sale, RawFlow la lee sola, quitándole el número por la
  izquierda. «seleccionadas» (plural) tras el Ctrl+A cuenta como todas, y al exportar se sigue comprobando que
  salgan las n. «1 foto seleccionada» no cuenta. Medido en el monitor de trabajo con Luminar real: las 1.111 → sí;
  1 → no.
- Si el menú no llega a abrirse, el registro lo dice («el menú no se abrió»).

## 5.05 (11-dic-2026): Luminar ya no sale en blanco con las pantallas apagadas

- **Causa encontrada** (gracias al registro de la 5.04): con las pantallas apagadas, la interfaz de Luminar (Chromium)
  no se dibuja: ventana en blanco, Luminar al 0 % de CPU y la tarjeta libre. «Boda - 5 dic» falló así 6 veces
  (22:39-23:46). Pasaba con «Apagar monitores» y también cuando Windows las apaga solo: el evento empezó a las 23:32
  tras 16 min sin tocar el PC (Windows las apaga a los 15). RawFlow ya impedía que se apagaran DURANTE el evento,
  pero no encendía las que ya lo estaban. Medido: pantallas apagadas → en blanco siempre; encendidas → interfaz en
  6-11 s (mismo Luminar, mismo catálogo).
- **Ahora**, mientras trabaja Luminar (y al prepararlo antes), RawFlow enciende las pantallas (un movimiento de ratón
  de 1 px y de vuelta) y no las deja apagar. Con «Apagar monitores» puesto se encienden solo durante Luminar y se
  apagan otra vez al acabar su paso.

## 5.04 (10-dic-2026): Luminar en blanco deja dicho cómo estaba el equipo

- **Luminar en Windows:** «Boda - 5 dic» paró en el paso 6 con 3 intentos en blanco seguidos (22:39-22:51), justo
  tras 6 h 45 min de Retouch4me; a las 23:10, abierto a mano, salió en 12 s. Se descartó el catálogo de inicio (uno
  con su carpeta borrada abre igual de bien). Ahora, cuando Luminar se queda en blanco, al rendirse y si no sale de su
  pantalla de carga, el registro apunta el estado de ese momento: tarjeta (uso, memoria, °C, W, MHz), quién calcula
  en ella, CPU y memoria de Luminar, motores de Retouch4me vivos, otras apps pesadas abiertas y la última línea del
  registro de Luminar. Tarda ≈1 s y no abre ventanas.

## 5.03 (10-dic-2026): el reporte del Mac (DxO «se cerró», JPEGmini, ajustes de macOS)

- **DxO en el Mac:** el evento de 760 NEF paró con «DxO se cerró (0 de 760)» en tres intentos de ~26 s. RawFlow daba
  PureRAW por cerrado si no lo veía abierto a los 25 s; tras una actualización (de macOS o de DxO) la primera apertura
  tarda más, porque macOS revisa la app. Ahora, si nunca se le vio abierto, espera hasta 150 s («DxO tarda en abrirse…»);
  si no aparece, lo dice claro. También lo reconoce por su ruta si cambia el nombre de su programa, y si macOS guardó un
  informe de cierre de PureRAW, el motivo va al registro.
- **JPEGmini** con «Copies» elegido ya no para el evento: con JPEGmini cerrado, RawFlow elige su «Reemplazar originales»
  (guarda una copia del archivo en `presets.json.rawflow`).
- **Copiar reporte:** «Lo que falla ahora» incluye JPEGmini mal ajustado y los programas que macOS vio cerrarse;
  secciones nuevas con los cierres inesperados (7 días) y las líneas importantes del registro de DxO PureRAW; los
  ajustes son solo los de RawFlow (no los de macOS); las versiones de PySide6, psutil, numpy y OpenCV salen también en
  la app compilada; el Acceso total al disco figura como opcional.
- **Prueba en un Mac de GitHub** (`probar-mac.yml`, rama `probar-mac`): pruebas y compilación; la app compilada en
  autoprueba (`RAWFLOW_AUTOPRUEBA=<archivo>`: módulos, rfui y «Copiar reporte», sin ventana); un PureRAW falso que se
  cae de verdad (RawFlow lee el informe de macOS) y otro con otro nombre de programa; y Actualizar desde la 5.00.
  Pasó entero el 11-dic-2026.

## 5.02 (10-dic-2026): la 5.01 no compilaba en Windows

La 5.01 no salió: el número de versión del .exe se escribía (5, 01, 0, 0) y PyInstaller no acepta el 0 delante.
`windows/build_windows.ps1` lo pasa ahora a números: 5.01 → (5, 1, 0, 0). Lleva todo lo de la 5.01.

## 5.01 (10-dic-2026, no publicada): CLIP, SigLIP2 y Gemma también en el Mac

Pedido: «que tenga lo mismo que en Windows, que no le falte ninguna función» y «sí, llévalos».
- **⚙ › IA local** (solo Mac): instala las IAs que usa la Selección en Windows: CLIP L/14, SigLIP2 base y large
  (≈7,5 GB con el motor) y, si se marca, Gemma 4 E4B para el «Análisis profundo» (+15 GB). RawFlow pone su propio
  Python con PyTorch (con uv, en `~/Library/Application Support/RawFlow/IA local`) y los modelos en la cache de
  Hugging Face; corren en la GPU del Mac («mps»), sin internet una vez descargados. Pide un Mac con chip Apple,
  macOS 14 y 16 GB (Gemma: 24 GB); si no, lo dice y no instala. «Quitar» lo borra todo.
- En la Selección del Mac, cada foto que mide Vision pasa a la vez por `rawflow/ia_mac_run.py`, que la lee, mide y
  recorta con el MISMO código que Windows (vista previa, «nitz», la «nitn» de cada cara que vio Vision, recortes para
  CLIP/SigLIP2/Gemma). Así valen las reglas de `seleccion.py` calibradas en Windows: medido con 6 fotos y 23 caras de
  «Boda - 5 dic 2026», la nitidez sale IGUAL (diferencia 0,0). Con eso el Mac también aparta como Windows las caras
  borrosas («nitn») y las fotos sin nada nítido («nitz»), aunque no haya CLIP.
- Si la IA local falla o se traba (10 min sin contestar), la selección sigue con lo que tenga, como en Windows.
- **Aviso si CLIP o Gemma desaparecen** (pedido: «sigue puliendo errores»): el 10-dic-2026 en este PC ya no estaban
  sus modelos (la cache de Hugging Face) y la Selección del evento siguió sin ellos sin decir nada. Ahora, si estaban
  (se anota en `ia_seleccion.json`; la primera vez lo dice el registro) y ya no, cada selección avisa con ⚠ (también
  en problemas.log y en el reporte). La Gemma de Tráiler automático que queda («gemma_chica») es la E2B, no la E4B con
  la que se calibró: no se usa sola.
- **Librerías al día** (revisado el 10-dic-2026 contra PyPI): PySide6 6.12.1, psutil 7.2.2, numpy 2.5.5, OpenCV
  5.1.0.95, qtawesome 1.4.2, winrt 4.2.1, PyInstaller 6.22.3 y Python 3.15.3: todo en su última versión, en Windows
  y en el Mac. El Mac ahora instala con `--upgrade` (como Windows). Las acciones de GitHub, en su última versión
  (checkout/setup-python/upload-artifact v7, download-artifact v8). La IA local del Mac: Python 3.14, PyTorch 2.15;
  transformers se queda en 5.24.1 a propósito (con esa se comprobó, número a número, la entrada de Gemma de
  gemma_run.entradas; la 5.27 sin probar).
- **macOS 14 como mínimo, dicho claro**: PySide6 6.12 (y PyTorch 2.15) solo existen para macOS 14 o más nuevo, pero la
  app declaraba macOS 12: en un macOS 12-13 se abría y se cerraba sin decir nada. Ahora la app y el instalador piden
  macOS 14 (macOS lo dice), y el instalador avisa antes de reemplazar la versión que funciona.
- Probado en un Mac de GitHub (workflow «Probar IA local del Mac»): instalación entera y CLIP + SigLIP2 en el
  procesador (allí no hay GPU ni memoria para Gemma). Sin probar: la GPU de un Mac de verdad y Gemma en el Mac
  (velocidad sin medir: en Windows 0,3 s por foto; en un Mac será más lento).

## 5.00 (10-dic-2026): el Mac vuelve a recibir actualizaciones
- **Pedido**: «en Mac no recibe actualizaciones y tiene fallos». El Mac solo preguntaba por la ÚLTIMA versión y, si
  no traía su .zip, no ofrecía nada. De la 4.91 a la 4.94 su compilación falló (una prueba que solo era de Windows,
  arreglada en la 4.95) y la 4.97 y la 4.98 salieron sin Mac (GitHub no tenía un Mac libre: 15 min en cola y
  cancelado). La 4.95 y la 4.96 sí traían el Mac, pero estuvieron poco rato como «última» (la 4.97 salió 20 min
  después de la 4.96). Así que el Mac apenas veía actualizaciones.
- Ahora, si la última versión no trae el instalador de este sistema, se ofrece la más nueva de las últimas 15 que sí
  lo trae (`update.check`).
- Nuevo workflow **«Mac pendiente»** (`.github/workflows/mac-pendiente.yml`): si la última versión salió sin Mac,
  compila el Mac de ESA versión y lo añade a ella. Se lanza al acabar «Compilar y publicar» y cada 3 h hasta que
  GitHub tenga un Mac libre; a mano, empujando a la rama `reintentar-mac`. Si ya tiene su .zip, no hace nada.
- La 4.99 ya salió con Windows y Mac, así que un Mac con cualquier versión anterior la ve como última y se actualiza.
- **Luminar en el Mac** («ya está instalado Luminar y dice que no existe»): solo se buscaba «Luminar Neo*.app»
  directamente en Aplicaciones (o Spotlight), y el «no está» se guardaba hasta cerrar RawFlow. Ahora se mira también
  dentro de una carpeta (`/Applications/Luminar Neo/Luminar Neo.app`) y en el registro de apps de macOS (sin depender
  de Spotlight); si no está, se vuelve a mirar a los 20 s (instalado con RawFlow abierto, aparece sin reiniciar); los
  Luminar viejos (4, AI…) no cuentan; y el nombre del proceso sale de su Info.plist.
- **«Copiar reporte»** (pedido: «mejora los logs para solo copiarlos y mandarte el reporte»): un botón (en ⚙, en la
  ventana de problemas y en el aviso cuando un evento se detiene) copia un reporte en TEXTO para pegarlo en el chat:
  lo que falla ahora (programas, permisos del Mac, Luminar, JPEGmini), equipo y programas, los errores y avisos de los
  últimos días, los diagnósticos guardados, fallos.log, problemas.log y el final del registro con las líneas de avance
  repetidas resumidas (1.115 de Retouch4me → 3). Sin fotos ni claves; ≤ 60.000 caracteres (medido aquí: 24.000 en
  1,9 s). También queda en `Reporte RawFlow.txt` junto al registro.
- **Mac igual que Windows** en Retouch4me: avisa si DaVinci Resolve, Premiere, Final Cut, Photoshop, Lightroom, OBS,
  Topaz o CineSlide están abiertos al empezar o se abren a mitad (allí la tarjeta es compartida con todo el sistema).
  Sigue faltando en el Mac: Gemma y CLIP en la Selección IA (necesitan numpy y su motor de IA, que la app del Mac no
  lleva; allí la Selección usa la IA de Apple).

## 4.99 (10-dic-2026): Retouch4me no se queda lento tras un corte y avisa si se abre Resolve
- **Pedido**: «pule más el rendimiento y previene errores» (paso 5). Medido en vivo con «Boda - 5 dic 2026» (1111
  fotos de 6960×4640): la tarjeta va al 99 % todo el rato y Stray Hairs se lleva 46 de los 61 s que tarda cada foto
  por motor (3 motores → 20,5 s por foto). La tarjeta ya está al tope: más motores no la aceleran. Así que el tiempo
  se gana no perdiéndolo: en «Boda - 9 dic 2026» el paso tardó 6 h 26 min con 3 h 14 min estimadas.
- Allí, tras el reinicio del driver de las 02:15:02, los motores nuevos arrancaron 3 s después a 191 s por foto (antes
  61 s) y siguieron así 2 h 55 min: el vigilante comparaba con el principio de ESE arranque, que ya nació lento.
  Ahora se recuerda el ritmo sano del evento y cada arranque nuevo se compara con él desde la 4.ª foto (2,5 veces
  más lento y 45 s más → otro motor). Un evento que va lento desde el principio sigue sin reiniciarse.
- Tras un reinicio del driver de la tarjeta se esperan 30 s antes de arrancar los motores nuevos.
- Si DaVinci Resolve (u otra app pesada) se abre A MITAD del paso, se avisa en cuanto aparece (se mira cada 3 min).
  Antes solo se miraba al arrancar: el 10-dic a las 05:10 ocupaba 10 GB y no se supo hasta el siguiente arranque.
- **Registros para cuando falla** (pedido: «mejora los logs en caso de problemas»). De los cortes del 10-dic (01:54 y
  02:15) solo quedó «códigos 0, 0, 0» y «START 52»: el registro interno del motor lo compartían los 3 y se pisaba en
  cada arranque. Ahora:
  - Cada motor tiene su propio registro interno (`retouch4me-registro/motor-N`).
  - El motor avisa cómo sale: «EXIT código» si sale por su guion y «CRASH» si falla el guion. Si se va sin «EXIT»,
    lo cerró su parte nativa o Windows, y así se dice. Tras cada foto apunta su memoria («MEM»).
  - Cada reinicio o fallo deja en `diagnostico` un `AAAAMMDD-HHMMSS-retouch4me.txt` legible y un `.zip`. El .txt dice
    el motivo y, por motor: si salió solo y con qué código, en qué foto estaba y cuánto llevaba, en qué plugin iba
    («en Stray Hairs desde 02:14:31»), su memoria y sus últimas señales. También el estado de la tarjeta (uso, memoria,
    temperatura, vatios, reloj, P-state), los reinicios del driver de la última hora, las apps pesadas abiertas y la
    memoria y el disco libres. El .zip añade los avisos, la salida y el registro interno de cada motor. Se guardan
    los 30 más nuevos, y el informe de RawFlow lleva también el registro interno de cada motor.
  - En el registro, una línea con lo esencial: «Diagnóstico: motor 1 a mitad de 113A2406.jpg (0:30), en Stray Hairs
    desde 02:14:31, salió solo con código 0, sin despedirse · tarjeta uso 99 % · … · todo en «diagnostico/….zip»».
  - Al acabar el paso, un resumen: «Retouch4me: resumen · 1111 fotos · 6 h 20 min · 1 reinicio (driver de la
    tarjeta) · la más lenta: 113A2419.jpg (74 s; lo normal, 61 s)».
  - Si una foto falla, se dice en qué motor («· motor 2»).

## 4.98 (10-dic-2026): menú de Luminar con la persona usando el PC y Retouch4me atascado
- Con la 4.97, la persona en Chrome (otro monitor) cerró el menú de Luminar justo al pulsar «Nuevo…»: no salió
  «Guardar como», 30 s de espera y un intento gastado. Ahora, si no sale en 12 s y la persona usaba el PC, se espera
  a que pare y se repite el menú sin gastar intentos (sin nadie usándolo, 2 veces y falla).
- Retouch4me pasó 2 h 9 min (02:50 → 04:59) sin acabar ninguna foto: los motores mandaban avances (PROG) y el
  vigilante, que miraba cualquier señal, no saltaba. Ahora solo cuentan las fotos acabadas: 10 min (o 10× lo normal)
  sin acabar ninguna, o una foto que lleva eso, y se corta y sigue con las que faltan (gratis si iba bien).

## 4.97 (10-dic-2026): «Guardar como» de Luminar y cortes de Retouch4me
- Paso 6 parado con la ruta del catálogo BIEN escrita: medio campo salía resaltado y el OCR solo leía «umlnarneo».
  Ahora lo escrito en «Nombre de archivo» se le pregunta a Windows (WM_GETTEXT); la pantalla, solo si no se puede.
- Retouch4me: los 3 motores se cortaban a la vez a mitad de foto, sin error (reinicio del driver NVIDIA, nvlddmkm
  153, 8 veces en 3 días) y cada corte gastaba un intento del paso. Si iban bien (≥ 5 fotos), se arranca otro motor
  al momento sin gastar reinicio ni intento (tope de 12), y el registro dice si fue el driver de la tarjeta.

## 4.96 (10-dic-2026): Luminar ya no se cuelga ni deja uno colgado
- Evento real «Boda - 9 dic 2026» (684 fotos), paso 6 parado: las 2 veces que Luminar se colgó con la ventana en
  blanco («XV años» 18:18 y esta boda 07:40) fue el abierto ANTES de su paso, con Retouch4me aún usando la tarjeta
  gráfica; abierto en su paso, sin Retouch4me, abrió en 13 s. Ya no se abre antes.
- Al reabrirlo solo se le pedía cerrarse, y uno colgado («No responde») no atiende: el de las 07:54 seguía vivo una
  hora después y ningún Luminar nuevo llegaba a abrirse. Ahora, si no se cierra al pedírselo, se cierra a la fuerza;
  si sale «No responde» no se esperan los 4 min; y un intento fallido no deja uno colgado para el siguiente.

## 4.95 (10-dic-2026): vuelve el instalador del Mac
- Desde la 4.91 el Mac no se publicaba: una prueba nueva (la estimación de Imagen retomada) solo vale en Windows,
  donde está la app de Imagen, y fallaba en el Mac. Ahora solo corre en Windows. Mismo programa que la 4.94.

## 4.94 (10-dic-2026): cada ventana a su monitor al aparecer, selector de Imagen y Luminar en blanco
- Evento real «Boda - 9 dic 2026» (740 fotos): Imagen se abrió en el monitor derecho y RawFlow minimizó el Chrome de
  la persona. Ahora, en modo tranquilo, Windows avisa (SetWinEventHook) en cuanto una ventana aparece o se pone
  delante: las de las apps del evento (DxO, Imagen, Bridge, Retouch4me, Luminar, CineSlide, JPEGmini y avisos de
  Adobe) van al monitor de trabajo en ese instante, sin activarlas (medido: <5 ms, antes de que se dibuje); las de
  la persona que caen ahí, a su monitor («Mover mis ventanas» viene ahora encendido). Nada del otro monitor se
  minimiza ni se toca. Repaso de red cada 0,5 s y cada 4 s.
- El selector de carpetas de Imagen no aceptó el clic en «Elegir carpeta» con la ruta bien escrita, y los intentos
  2-4 no veían «Carpeta:» porque el OCR lo leía pegado a la ruta («Carpeta: C:\…»): «No se abrió el selector».
  Ahora vale pegado, y si el clic no lo cierra se prueba con Intro.
- Luminar con la ventana en blanco: antes, a los 90 s se cerraba y se abría (3 veces en 5 min, evento parado).
  Ahora, si sigue vivo, se le deja cargar hasta 4 min; el error lo dice tal cual y nombra la unidad con avería.

## 4.93 (9-dic-2026): aviso de memoria USB que falla, y registro de Retouch4me si se para
- Evento real «XV años»: la memoria USB G: «MI BODA» (Windows la marca con avería) dio errores de lectura cuando
  Retouch4me se paró (17:40) y cada vez que se abrió Luminar (18:18, 18:21, 18:23, 18:24): las 4 veces se quedó con
  la ventana en blanco y el paso falló. A las 22:11, sin errores en G:, Luminar abrió en 13 s.
- Antes de empezar, RawFlow avisa si una unidad está marcada con avería (Get-Volume) y pide desconectarla.
- Si los motores de Retouch4me se paran, su salida y sus códigos van a «diagnostico» (el reintento los pisaba).

## 4.92 (9-dic-2026): un JPEG de Bridge sin Imagen se rehace al momento, sin reintentar el paso
- Evento real «XV años» (233 fotos): Bridge sacó IMG_1408.jpg sin las ediciones de Imagen aunque su DNG ya las
  tenía (Imagen las escribió a las 17:05:33; Bridge lo exportó a las 17:06:25, mientras aún hacía vistas previas
  de la carpeta). El candado lo vio, pero lo BORRÓ y repitió el paso entero: 1,5 min y un «REINTENTO» en pantalla
  por una foto. Primera vez en todos los eventos registrados.
- Ahora, con Bridge aún abierto, se mira cada JPEG al acabar de exportar y Bridge rehace SOLO los malos (hasta 2
  vueltas); los buenos no se tocan. Si aun así queda alguno, lo para el candado como antes.
- El JPEG malo ya no se borra: va a «diagnostico» (los 10 últimos) con un .txt de su XMP y el de su DNG, para
  encontrar la causa si vuelve a pasar.

## 4.91 (9-dic-2026): Imagen no pierde tiempo si la descarga no arranca, y cuenta fotos de verdad
- Evento real «XV años» (233 fotos): el clic en «Descargar ediciones» no entró y el diálogo se cerró sin descargar.
  Como el botón ya no estaba, RawFlow no lo volvía a pulsar y esperaba el límite (~8 min) para nada. Ahora mira el
  registro de Imagen (`bypass_download_requested` / `download_clicked`, que sale en <1 s en las descargas buenas):
  a los 8 s sin él vuelve a pulsar si el botón sigue ahí, y a los 25 s sin diálogo reabre la descarga.
- Lo que falla ANTES de bajar nada (el diálogo no sale, el botón no se lee, el clic no entra) se reabre al momento
  hasta 3 veces sin gastar intentos ni esperar; antes «No encuentro el botón» paraba el paso.
- Pantalla de proceso: en Imagen salía «145 / 233» con 0 fotos editadas (era el % del paso pasado a fotos). Ahora:
  subiendo, su % real; descargando, las fotos que YA llevan la edición, contadas DNG a DNG; si no, el reloj del paso.
  El «145» salía de 0,78 (avance de Imagen) × 0,8 (su parte del paso) × 233.
- Tiempos medidos, no supuestos (registro de Imagen, 11 proyectos del 26-nov al 9-dic): la nube tarda ~1,5 min +
  0,18 s/foto (211 → 2:07 · 838 → 4:12) y bajar las ediciones ~2 s + 0,1 s/foto (838 → 1:52). La nube se suponía a
  6 s/foto (233 fotos → 23 min; fueron ~2): la barra casi no se movía. Nuevas fases «nube» y «descarga» en
  `tiempos.csv`, que se aprenden de cada evento.
- Descargando: «quedan» sale del ritmo real al que los DNG reciben la edición.
- Evento retomado con el proyecto ya subido: el paso 4 se estima como lo que quede de nube + bajar + Bridge (XV años:
  9:07 en vez de 15:34).

## 4.90 (9-dic-2026): Imagen ya no pierde «XV años» en la lista
- Evento real («XV años - 28 nov 2026», 233 fotos), paso 4 parado dos veces con «No encuentro el proyecto… en la
  lista de Imagen» aunque Imagen lo tenía «Lista para revisión». A tamaño normal el OCR de Windows lee «XV años»
  como «W años»; ampliada ×2, bien. La espera de la edición (`imagen_win._wait_ready`) solo leía a ×1: ahora, si no
  ve el proyecto, lo lee en el otro tamaño y sigue con el que lo encuentra. Si aun así se rinde, deja captura en
  «diagnostico». Relanzar desde el paso 4 retoma el mismo proyecto (no se crea ni se cobra otro).

## 4.89 (9-dic-2026): Windows se publica aunque GitHub no tenga un Mac
- La app es la misma que la 4.87/4.88. La 4.88 tampoco se publicó: GitHub tuvo el Mac 15 min en cola y lo canceló
  («capacity constraints», como en la 4.85).
- `publicar.yml` (pedido: «sí, cámbialo»): si el Mac no sale, la versión se publica igual con el instalador de
  Windows (y lo dice en sus notas). El Mac no la ve (`update.py` busca su .zip) y se actualiza con la siguiente que
  lo traiga. Sin Windows no se publica nada.

## 4.88 (9-dic-2026): la 4.87, publicada
- Lo mismo que la 4.87. Su Mac falló en GitHub: pip no encontró PySide6 en PyPI («from versions: none»), un fallo
  pasajero (la rueda macOS 14 universal2 de 6.12.1 seguía allí, y la 4.86 la bajó 2 horas antes en la misma imagen).
  Esta cuenta no puede relanzar un trabajo («Must have admin rights»), así que va con número nuevo.

## 4.87 (9-dic-2026): icono dentro de RawFlow, sin cuadro al arrancar e instalador pulido
- **Pedidos** («el icono aún sigue sin aparecer en Windows y en Mac sale el icono viejo», «elimina esto», «pule y
  mejora el instalador»):
  - Al arrancar ya no salen dos cuadritos sueltos 0,17 s antes de la ventana (eran «Mover mis ventanas» y «Análisis
    profundo» de ⚙, que se enseñaban sin padre). Prueba nueva: `arranque_sin_cuadros_sueltos`.
  - El icono de RawFlow delante de «RAWFLOW», en lugar del punto lima.
  - Sin la sección «Carpeta del evento» en ⚙: la carpeta y la copia de seguridad siguen como estaban guardadas.
  - Los instaladores renuevan la caché de iconos: Windows (`ie4uinit -show`, `ChangesAssociations`) y Mac (`touch`,
    `lsregister` y el Dock recargado), para que no quede el icono viejo.
- **Instalador de Windows:** 105,7 → 79,3 MB (fuera Qt OpenGL/QML/PDF, el teclado virtual, las traducciones de Qt a
  otros idiomas y el FFmpeg de OpenCV). Todo el asistente con el negro de RawFlow, imágenes nítidas en cada escala
  (100–250 %), «Actualizar de la X a la Y» sin volver a preguntar los accesos directos, aviso antes de cerrar una
  RawFlow abierta (la actualización automática sigue cerrándola sola), textos de tú y `RedirectionGuard=no`.
  `windows\build_windows.ps1 -Prueba` compila sin pruebas y sin tocar INSTALADORES.

## 4.86 (9-dic-2026): Windows sin barra de título («mételo adentro del programa»)
- — ▢ ✕ dentro de RawFlow, a la altura del ⚙ y pegados al borde derecho (rawflow/titlebar.py). La fila de arriba
  arrastra la ventana; siguen los bordes para estirarla, el doble clic para maximizar, Snap y, en Windows 11, el
  menú de Snap al pasar por ▢. Maximizada ocupa el monitor justo. En el Mac no cambia nada.
- Publicada completa en «Releases» (Windows y Mac). La 4.85 no llegó a publicarse: GitHub no tuvo un Mac libre.

## 4.85 (9-dic-2026): icono nuevo, teclas Boda / XV años, calendario rápido y ⚙ más simple
- **Pedidos** («elimina eso», «deja todo por default», y elegir entre 10 propuestas de icono, botones y calendario):
  - Icono «Pasos sobre lima» (ventana, barra de tareas, instaladores).
  - Boda / XV años como «teclas físicas»: la elegida hundida y en lima. Sin «Otro»: otro clic en la elegida la quita
    y el evento queda sin tipo delante del nombre.
  - Calendario con botones Ayer · Sábado · Domingo arriba.
  - Sin el texto de espera «Conecta una memoria o arrastra una carpeta…» (el recuadro del centro ya lo dice).
  - ⚙ sin «Animaciones», «Tamaño del texto» ni «Sonido al terminar»: siempre completas, 100 % y con sonido.
  - ⚙ sin la sección «Más» (ni Exportar / Importar ajustes). Historial, Registro y Recorrido: Ctrl+H, Ctrl+L y F1.

## 4.84 (9-dic-2026): Retouch4me se reinicia solo si se frena o se cae
- **Pedido**: «corrige eso» (la boda de 299 fotos tardó 3 h 38 min en Retouch4me, estimado 1 h 25 min). Con DaVinci
  Resolve abierto, el motor fue de 35 s a 108 s y 177 s por foto (32 fotos en 1 h 37 min) y luego se cayó («cannot
  create a Filter Instance»): las 267 que faltaban fallaron una tras otra. Al reintentar, con un motor NUEVO y
  Resolve aún abierto, 21-26 s por foto.
- Ahora RawFlow reinicia el motor en cuanto lo nota (sin gastar intentos del paso, hasta 3 veces): si las 3 últimas
  fotos tardan más de 2,5 veces lo de las primeras (y 45 s más), o si 5 fotos seguidas fallan. Un ritmo lento desde
  el principio o una foto rota suelta no lo reinician.

## 4.83 (9-dic-2026): Bridge al rehacer una foto y monitores apagados de verdad
- **Bridge** (boda de 299 fotos): Bridge exportó IMG_1133 sin las ediciones de Imagen (lo abrió mientras Imagen
  editaba) y, al rehacer SOLO esa desde «RawFlow faltan en Bridge», el OCR del monitor de 1080p leía «RawFIow» (I por
  l): RawFlow no reconocía la carpeta y fallaba 4 veces con «Bridge no muestra los DNG». El nombre de la carpeta se
  compara ahora sin las letras que confunde el OCR (l/I/1, o/0); y si vuelve a fallar, guarda una captura.
- **Apagar monitores**: «se vuelven a prender… deben estar apagados hasta que yo toque Enter». Se encendían antes de
  cada captura, con cada clic o tecla de RawFlow y al acabar el evento. Ahora se captura con ellos apagados, lo que
  los despierta se apaga otra vez a los 0,3 s, y al acabar (también con error) siguen apagados: solo Enter los
  enciende (excepción: una captura vacía los enciende un instante para repetirla).

## 4.82 (8-dic-2026): arreglos de pantalla («bugs visuales y adaptabilidad en las pantallas»)
- **Pedido**: «tiene algunos bugs y problemas visuales y adaptabilidad en las pantallas y no me gusta que el fondo
  se mueva con el mouse». Revisado sin abrir RawFlow, con capturas en los dos monitores del equipo (1920×1080 al
  100 % y 3440×1440 al 125 %) y en 1366×768, 1280×720, 1536×864 y 3440×1440.
- **Fondo**: el muro de fotos ya no se mueve con el ratón (sin paralaje).
- **Menú ⚙**: siempre debajo de ⚙ (a 1080 se abría arriba del todo tapando ⚙ y «Todo listo»); si no cabe, se
  desplaza por dentro.
- **Calendario**: oscuro como el resto (antes, cabecera blanca y fines de semana en rojo), más grande, días después
  de hoy apagados y siempre dentro de la pantalla. Las sugerencias del nombre, sin barra de desplazamiento sobrante.
- **Boda / XV años / Otro**: con la pieza lima quieta, solo el elegido va en oscuro (a 1280×720, al entrar una
  memoria, «Boda» se quedaba en oscuro sobre la barra oscura).
- **Pantallas bajas** (menos de 900 px): «Tiempo estimado» enseña solo el total (los pasos, al pasar el ratón);
  la tarjeta de la memoria ya no sale cortada.
- **Pantalla de proceso**: «Apagar la PC al terminar» y «Apagar monitores» en una fila (a 720 y 768 tapaban
  «JPEGmini»); en la ultrapanorámica los botones de abajo van dentro del bloque centrado; «8:20 · faltan 6 min» se
  ve entero (se alarga a la columna de al lado si está libre; si no, queda el reloj); al terminar o parar, el paso
  que iba ya no dice «faltan…».
- Prueba nueva: `pantallas_sin_cortes` (tests/test_duplicados.py).

## 4.81 (8-dic-2026): interfaz y animaciones («Dame 100 mejoras» → «Aplica todo»)
- **Pedido**: «DAME 100 MEJORAS MEJORAR INTERFAZ-MEJORAR ANIMACIONES» → «APLICA TODO». Todo se probó sin abrir
  RawFlow (sin pantalla), con capturas.
- **Base nueva**: `theme.py` (escala de tamaños `FS`, radios `R_CARD/R_BTN/R_CHIP/R_INPUT`, chips de 32 px,
  `SURFACE_HOVER/PRESSED`, niveles de animación `motion_level()`: completas / suaves / ninguna, y respeta «efectos de
  animación» de Windows); `anim.py` (una sola tabla: entrar 220 ms, salir 160 ms, mover 360 ms; `bounce_icon`,
  `sheen`); `ux.py` (cursor de mano y foco con Tab en toda la app, aclarado de 120 ms al pasar el ratón, avisos que
  entran deslizando, barra de tareas/Dock, icono de la bandeja con el avance, sonido al terminar, historial,
  exportar/importar ajustes, «ya copiadas», miniaturas); `ux_dialogos.py` (tarjetas en vez de ventanas del sistema,
  recorrido de la primera vez, registro con filtros, historial, antes y después, tira de fotos finales).
- **Inicio**: el cursor ya está en el nombre; sugerencias con lo que se escribió otras veces tras la fecha;
  calendario para la fecha (📅); el icono de Boda/XV/Otro rebota; al arrastrar se cuentan los RAW antes de soltar;
  el muro se calma (35 % y más oscuro) mientras escribes; «Empezar» se enciende con un barrido de luz; el disco de
  destino en verde/ámbar/rojo con lo que falta; atajos Enter, Ctrl+N, Ctrl+O, Ctrl+, F1, Ctrl+L, Ctrl+H.
- **Tarjetas de memoria**: 4 miniaturas (en otro hilo), días («sáb 6»), cámaras, «N ya copiadas», tiempo estimado;
  suben 2 px con sombra al pasar el ratón; la nueva entra arriba; brillo que recorre la tarjeta al leerla.
- **Menú ⚙**: secciones plegables (se recuerdan), icono de cada paso, «+6 min» de cada paso, interruptores
  atenuados (el lima queda para «Empezar») con rebote, ruta «Escritorio › 8 dic 2026», las 3 carpetas como chips;
  Animaciones, Tamaño del texto (100/115/130 %), Sonido al terminar; Historial, Registro, Recorrido, Exportar e
  Importar ajustes (sin claves, y sin rutas que no existan en el otro equipo).
- **Pantalla de proceso** (`runscreen.py`): nombres cortos si no caben; el número gigante cuenta fotos (no tandas);
  última foto terminada; «2,3 fotos/s»; tono de fondo de cada paso; destello y ✓ con escala al acabar un paso; la
  hora de fin rueda; el paso que va tarde (+25 % y 2 min) se pone ámbar en vivo; «Ver carpeta»; «Parar» se mantiene
  pulsado 1 s (anillo); entra con fundido; al final el número cuenta hasta las fotos finales; anillo con estela sin
  porcentaje; ancho máximo en pantallas anchas; franja de avisos (los «⚠», 25 s); batería que late; FPS con
  `RAWFLOW_FPS=1`; avance en la barra de tareas (Windows) / Dock (Mac) y en el icono de la bandeja.
- **Antes de cerrar tus programas**: 6 s de aviso en la pantalla de proceso, contando, con «No cerrar» (ese evento
  no cierra nada). El paso 1 ya va copiando mientras (`pipeline.apps_to_close_names`, `CLOSE_GRACE`).
- **Final**: tira con 12 fotos finales (la grande pasa sola 10 s), «Fotos finales», Presentación, Antes y después
  (deslizador; la pareja sale de los metadatos de la final numerada), Copiar ruta, Nuevo evento; «7 min antes de lo
  previsto»; notificación con una foto; sonido suave (se apaga en ⚙); historial; errores y avisos en tarjetas.
- **Muro** (`muro.py`): carga las fotos en otro hilo (antes paraba la ventana ~220 ms), sale quieto y se anima a
  los 1,2 s, paralaje leve con el ratón, se para en segundo plano y minimizado.
- **Accesibilidad**: FAINT sube a 4,6:1 sobre el menú (AA); nombres accesibles en ⚙ y ⚠; foco lima con Tab.
- **Pruebas** (`tests/test_duplicados.py`): `contraste_de_los_textos`, `interfaz_481_piezas`, `ventana_481` (nada se
  corta a 1280×720 ni a 1536×864 = Windows al 150 % y al 125 % en 1080p; guarda capturas en
  `%LOCALAPPDATA%/RawFlow/capturas-pruebas` y dice cuánto cambiaron).
- **No se hizo**: modo claro (78) y textos en un archivo para traducir (88): son un cambio de toda la app que no
  mejora nada hoy (RawFlow se usa en español y a oscuras sobre el muro).

## 4.80 (8-dic-2026): editar SIN Imagen AI («Edita RawFlow»)
- **Pedido**: «Puedes hacer lo que hace imagen ai. De nivelar las exposiciones de las tomas» → «Para sustituirlo».
- **Se elige** en ⚙ › Ajustes › «Editar con RawFlow en vez de Imagen AI» (interruptor; pedido: «Deja en ajustes la
  opción de reemplazar Imagen AI por la mía así no se rompe el flujo de los pasos»), o en el botón «Imagen AI» ›
  «Editar con» (el mismo ajuste). Solo cambia quién hace el paso 4: los 8 pasos, su orden, sus interruptores y sus
  carpetas siguen igual. Con RawFlow la pastilla del paso dice «RawFlow» (sigue «→ Imagen AI», su carpeta), en el menú «Imagen AI · lo hace
  RawFlow», el botón «Edita RawFlow» y en la pantalla de proceso «Nivelar · RawFlow». Con un evento en marcha no se
  cambia. Prueba `editar_con_rawflow_en_ajustes`.
- **Pulido y pruebas** («Pule más y haz más pruebas para prevenir errores», 8-dic-2026):
  - Prueba real: la ventana de RawFlow (sin pantalla) con los ajustes de verdad, clic en el interruptor y un evento
    de 24 RAW (12 Canon + 12 Sony): DxO 24/24, Selección 21 buenas + 3 malas, paso 4 en 1:01 (21 DNG con los
    ajustes, 21 JPEG con la marca de RawFlow, Imagen sin abrir, perfil v2 en la Canon). Luego se paró en Retouch4me
    (la tarjeta gráfica estaba al 100 % con Resolve) y los ajustes volvieron a como estaban.
  - Textos: con RawFlow, las comprobaciones y los avisos dicen «con RawFlow» (antes «21 de 21 con Imagen»).
  - Estimación del paso 4 con RawFlow: ~0,1 s por foto + Bridge (antes contaba la nube de Imagen: 3:44 → fue 1:01).
  - Pastilla del paso 4: «RawFlow» (corto; «Edita RawFlow» no cabía).
  - Más resistente: una vista previa que no se puede medir o un color que no se puede leer ya no paran el paso
    (esa foto va con exposición 0 / balance de la cámara); un DNG ocupado se reintenta; uno dañado o de solo
    lectura da un error claro con la foto y qué hacer.
  - Pruebas 129 (evento entero con «Editar con RawFlow», programas simulados) y 130 (casos raros: DNG dañado, de
    solo lectura, vista previa rota, big-endian, parar a mitad, cámara desconocida).
- **Qué hace Imagen** (medido en 4.178 fotos de 8 eventos: Canon EOS Rebel T7 y T7i, Sony A7 III, Nikon Z 6II y D7500): su perfil es fijo (contraste −8, sombras
  +39, negros −6, claridad +15, mezclador, curva…). Foto a foto solo cambia la exposición (−1 a +2 pasos), las altas
  luces, los blancos y el balance de blancos; el recorte siempre es la foto entera.
- **Qué hace RawFlow** (`rawflow/nivelar.py`): mide la vista previa de cada DNG (histograma, centro, luces quemadas;
  color; Python puro, igual en Windows y Mac, ≈70 ms por foto) y calcula exposición, altas luces, blancos y balance
  de blancos con un modelo aprendido de esas ediciones de Imagen (`nivelar_modelo.py`). Escribe en el DNG el perfil
  de Imagen + esos ajustes, y Bridge exporta los JPEG a «1 Original/Imagen AI» como siempre.
  Un DNG que ya trae ediciones (de Imagen o de RawFlow) no se toca.
- **Más preciso** («Sigue mejorando», 8-dic-2026): reentrenado con 4 eventos (antes 2). Las máscaras locales que
  Imagen puso en 874 fotos de noviembre quedan fuera del perfil (solo lo que llevan todas las fotos). El modelo viejo
  en los 2 eventos nuevos: Nikon ≈0,34 pasos de error (siempre ~0,3 más oscura que Imagen), Canon T7i 0,21; el nuevo,
  dejando fuera cada vez el evento que se mide: 0,22–0,25 en los 4. Probados árboles de decisión: solo ~5 % mejor,
  no compensan (el modelo lineal es Python puro, igual en el Mac).
  - Cámara que no conoce: antes «Como se tomó»; ahora un balance general aprendido de las 4 cámaras (dejando fuera
    cada cámara al aprender, mejora el «Como se tomó» en las 4). Prueba con Bridge, la Nikon tratada como nueva, 8
    fotos, diferencia con Imagen: brillo 3,4 → 3,1, verde/magenta 2,0 → 0,9, amarillo/azul 1,9 → 0,9 (ya aprendida:
    2,7 / 0,8 / 0,7).
- **Pulido con 8 eventos y 20 casos** («Sigue puliendo… haz 20 pruebas diferentes… la exposición y el balance de
  blancos», 8-dic-2026):
  - 4 eventos más editados por Imagen, en Lightroom (`Pictures\MAQUINA VIRTUAL`: los ajustes de Imagen vienen en el
    XMP de los JPEG exportados, o dentro del DNG): dos Sony A7 III y dos de una cámara nueva, Nikon D7500. En total
    4.178 fotos, 8 eventos, 5 cámaras. Por fin se puede medir «cámara conocida, evento nuevo» (Sony ×3, D7500 ×2).
  - Medidas de la piel (`nivelar.features`, 38 → 45): Imagen expone para las personas. Exposición en eventos que no
    vio 0,21 → 0,17 pasos (fotos a menos de 0,3 pasos de Imagen 75 → 86 %); altas luces 3,25 → 2,86; blancos 2,08 →
    1,81. Máscara elegida entre 30 (Cr 145-165, Cb 90-125). Probado y descartado: desvío por cámara, la etiqueta
    BaselineExposure, estirar las predicciones, zonas blancas y árboles de decisión (≤4 %).
  - Balance (`balance.predict`): el general para cámaras nuevas fallaba con la D7500 (≈1.100 K, peor que «Como se
    tomó»): cada cámara mide distinto la temperatura. Ahora se mezclan tres modelos (el de su cámara, el general y
    uno relativo al «Como se tomó» de todas las cámaras). En los 4 eventos nuevos (ninguna versión los vio): 517 →
    210 K; matiz 3,3 → 1,3. Cámara nueva: 10,4 mired de error medio (solo general 19,7; «Como se tomó» 17,2).
  - Perfil con cámara nueva: Imagen usa «Adobe Standard v2» si Camera Raw lo tiene para esa cámara (la T7 = EOS 1500D
    sí; T7i, Z 6II, D7500, A7 III no); RawFlow lo mira en los perfiles de Adobe (Windows y Mac). Sin eso, la T7
    tratada como nueva salía verde (−8 a −13).
  - 20 casos con Bridge (`E:\RECURSOS PREMIUN\RAWFLOW\Prueba 20 casos RawFlow`): 5 cámaras × foto oscura, clara, luz
    cálida y luz fría (el 3 % más extremo de cada cámara), cada una editada con un modelo que NO vio su evento,
    frente a los números de Imagen con el mismo perfil. Diferencia media: brillo 3,8 → 3,5, verde/magenta 2,8 →
    0,7, azul/amarillo 2,3 → 1,5; 9 iguales, 8 cerca, 3 distintas (antes 6/6/8). Las 3: exposición en extremos
    (vestido blanco o primer plano con flash: Imagen baja 0,5-0,8 pasos más; una Nikon muy oscura: Imagen sube 0,5 más).
  - Un fallo de la prueba, no del programa: con DNG llamados «01.dng» Bridge los mostraba pero el OCR de RawFlow no
    leía esos nombres tan cortos; con sus nombres de siempre, bien.
- **Cuánto se parece a Imagen**: en un evento que no vio al aprender, la exposición difiere ≈0,2 pasos de media.
  Exportadas con Bridge 20 fotos de los dos eventos: brillo a 2,8 puntos de Imagen (escala 0–100) sin tendencia a más
  claro u oscuro; color algo más cálido (+1,8 en amarillo). El balance automático de Camera Raw dejaba las fotos
  verdes (con DNG de DxO): por eso no se usa.
- **Candados**: los JPEG llevan la marca `rawflow:Nivelado`; los candados de «solo con ediciones» (Retouch4me, revisión
  final) la aceptan igual que la de Imagen.
- **Balance de blancos** (`rawflow/balance.py`, 8-dic-2026): Imagen parte del de la cámara y lo corrige según la
  escena (enfría la luz cálida). RawFlow aprende esa corrección por modelo de cámara (Canon EOS Rebel T7 y T7i, Sony A7 III, Nikon Z 6II)
  a partir del color de la vista previa, y la convierte a temperatura/matiz con la misma cuenta que Camera Raw (matrices
  del DNG; comprobado con Bridge: el «Como se tomó» calculado da la misma foto). Error frente a Imagen: Sony 458→191 K,
  Canon 1013→253 K (y matiz 114→1). En 5 fotos exportadas con Bridge, el color quedó a 1,3 de Imagen en
  amarillo/azul (antes 3,5) y 0,7 en verde/magenta (antes 1,4). Con una cámara que no aprendió: el general (arriba).
  Va con el perfil de cámara que usó Imagen para esa cámara (Canon: «Adobe Standard v2»; Sony: «Adobe Standard»): la
  temperatura y el matiz se leen según el perfil, y con otro la Canon T7 salía verde (prueba de 20 fotos). La T7i, la
  Sony y la Nikon: «Adobe Standard».
- **No hace** (Imagen sí): recortar, enderezar ni máscara de sujeto.
- Prueba 128 y prueba real: 5 DNG sin ediciones → nivelados en <1 s → Bridge → 5 JPEG con la marca (38 s).

## 4.79 (7-dic-2026): interfaz más ligera y animaciones más suaves
- **Pedido**: «Solo mejora el rendimiento de la interfaz y mejora las animaciones».
- **Pantalla de proceso** (`runscreen.py`), medido fuera de pantalla con un Retouch4me simulado:
  - fuera un suavizado muerto (`shown`, nunca se dibujaba) que obligaba a rehacer la pantalla entera;
  - el número gigante, mientras ruedan las cifras, se pinta encima y solo en su recuadro (antes, ~24 capas enteras
    por cada foto);
  - el fondo de brillos se prepara en otro hilo (OpenCV escala soltando el intérprete; sin OpenCV, el Mac, como
    antes) y entra en su momento;
  - la barra del paso y su anillo avanzan suaves (≈0,3 s) en vez de a saltos de 1 %.
  - Resultado: a 1920×1080, pintado medio 1,69 → 0,92 ms, capa rehecha 165 → 42 veces en 12 s, CPU 9,5 → 5,3 %; a
    3440×1440, peor fotograma 29,8 → 10,1 ms.
- **Muro del lobby** (`muro.py`): bajo el cristal el muro solo se ve desenfocado, así que allí se dibuja en una copia
  a 1/8 de la que sale el cristal, y las fotos que el cristal tapa enteras no se dibujan grandes. Imagen igual
  (diferencia media 0,3 de 255, solo dentro del cristal). Por fotograma: 7,7 → 3,5 ms a 1920×1080, 12,8 → 5,2 a
  2560×1400 y 17,9 → 7,6 a 3440×1440 (2,2–2,4× más rápido).
- `requirements.txt`: mínimos al día (PySide6 6.12.1, psutil 7.2.2, numpy 2.5.5, OpenCV 5.1, winrt 4…).

## 4.78 (7-dic-2026): en «1 Original» quedan solo los DNG comprimidos
- **Pedido** (con captura de «1 Original»: Fotos malas, Imagen AI, Retouch4me, `.rawflow_jpegmini_…json`): «ESOS LOS
  ELIMINAS Y EN ORIGINAL DEJAS LOS DNGS COMPRIMIDOS».
- **Al acabar bien** (después de borrar los RAW, `core.clean_original`): se borran para siempre «Imagen AI», «JPEG sin
  Imagen», «Retouch4me», «Fotos malas» y las marcas de RawFlow. Nunca la carpeta que se entrega (`deliver_dir`: con
  Luminar apagado es «1 Original/Retouch4me»), ni nada si no hay fotos finales, ni «Fotos malas» si guarda un RAW sin
  DNG (única copia). Las fotos malas ya no se pueden recuperar después de acabar el evento.
- **Evento terminado y vuelto a lanzar** (`pipeline.event_cleaned`): sin RAW, con DNG y con fotos entregadas solo
  puede ser uno ya terminado (mientras trabaja, sus RAW siguen ahí): no se rehace nada (antes, sin «Imagen AI», se
  habría vuelto a pasar por Bridge y Retouch4me).
- Probado con el evento real de 5 fotos: «1 Original» quedó solo con «DNGs» (5 DNG), 12 archivos de paso borrados
  (135 MB), las 5 finales intactas.

## 4.77 (7-dic-2026): DxO antes de la Selección, DNG comprimido, se borran los RAW; cada paso con su animación
- **Pedido**: «primero moves… después… que sea primero el DXO. Después que venga el paso de selección. Y elimina las
  originales y deja solo la de DXO. Siempre comprimida». Respuestas: borrar para siempre (solo con el DNG comprobado) y
  también de la memoria.
- **Orden nuevo**: Mover → **DxO → Selección IA** → Imagen → Retouch4me → Luminar → CineSlide → JPEGmini
  (`core.STEP_*`; los pasos apagados se guardan por nombre, así que siguen igual). DxO revela todas; la Selección mira
  los mismos RAW que antes (mismas decisiones) y el DNG de cada mala pasa a «1 Original/Fotos malas/DxO» (`core.park_bad_dngs`; dentro de «DNGs» la app de Imagen lo
  veía y no creaba el proyecto):
  Imagen y los demás nunca la ven. Si la recuperas, su DNG vuelve con los demás. En el Mac ya no sube a Imagen por
  tandas mientras DxO trabaja (aún no se sabe cuáles son las buenas).
- **DNG siempre comprimido** (`core.DNG_COMPRESSION = 1`, JPEG XL, en el preajuste de PureRAW): medido, un CR2 de
  31 MB da un DNG de 10,2 MB (sin comprimir, 86 MB). El espacio que se pide antes de empezar baja de 3,3× a 2,6× los RAW.
- **Se borran los RAW** (`core.delete_originals`), al final, cuando el evento salió bien y pasó la revisión final: cada
  RAW cuyo DNG de DxO está completo (comprobado entero). El de una mala queda como DNG en «Fotos malas», con su motivo,
  y se puede seguir recuperando. Lo que DxO no revela se queda. De la memoria ya los quitaba Mover (mueve, no copia).
- **Prueba completa real (7-dic)**: Mover 1 s · DxO 47 s (6 DNG comprimidos) · Selección 1:30 (5 buenas, 1 mala) ·
  Imagen 6:15 · Retouch4me 22:55 (DaVinci Resolve tenía la tarjeta gráfica al 99 %). Arreglado por el camino:
  - Bridge: la barra de estado «7 elementos» sin «seleccionados» = ninguna seleccionada (antes no se sabía y
    «Exportación personalizada» no se abría); ahora se pulsa Seleccionar todo.
  - Adobe: su aviso de licencia («No podemos verificar el estado de tu suscripción») bloquea los menús de Bridge:
    se dice claro y se para, sin gastar intentos.
  - Luminar: si pide iniciar sesión o dice «en modo de prueba» (licencia en el máximo de equipos), se dice claro y
    se para (`luminar_win._blocked`); antes salía «No encuentro "Archivo"» varias veces.
- **DxO en Windows con un objetivo nuevo**: PureRAW se paraba en la ventana «Módulos ópticos DxO», escondida por ir
  minimizado, y el paso fallaba («DxO no empezó»). Ahora RawFlow la ve (`imagen_win.dxo_modules_dialog`), la acepta y
  sigue; solo la busca si PureRAW aún no empezó a revelar (su registro).
- **Imagen (Windows) con nombres que el OCR confunde**: leía «PRUEBA RawF10w 5 fotos nil» por «… RawFlow … n11» y el
  evento se paraba («No encuentro el proyecto») con el proyecto ya «Lista para revisión». Ahora l/i/1 y o/0 cuentan
  igual al buscarlo y al elegir un nombre libre (`imagen_win._ocr_key`); «n1» sigue sin valer por «n11».
- **Animación de cada paso**: «pule la interfaz y las animaciones… cada proceso una animación a la hora de cada paso».
- **Pantalla de proceso** (`runscreen._emblem`): al lado del nombre del paso, en grande, su icono moviéndose (los de
  `stepicons`: la flecha que baja, los destellos, el diafragma que gira, la varita, el visor, el sol, la película, la
  foto que se aprieta) dentro de un anillo que se llena con el avance del paso (si el paso no da %, un cometa gira). Al
  cambiar de paso entra con un pequeño rebote. Debajo de cada barra, el icono de su paso (verde lo hecho; el que trabaja
  se mueve). Antes la mitad derecha quedaba vacía y los iconos solo salían en la ventana pequeña.
- **Rendimiento**: va fuera de la capa guardada (solo se repinta su recuadro): 0,5 ms por fotograma contra 0,25 sin él
  (a 60 fps, ~3 % de un núcleo). En el Mac en ahorro y con «Reducir movimiento», quieto. La prueba 101 (pintado
  parcial, píxel a píxel) sigue pasando.

## 4.76 (7-dic-2026): revisar con lo que vio Gemma, primero las dudosas
- **Pedido**: «MEJORA» → «Por todo» (las 4 mejoras propuestas tras la 4.75).
- **Revisar descartadas / Fotos malas** (`seleccion.ai_view`, `malas_dialog.py`): bajo cada apartada por un defecto,
  lo que vio Gemma («Gemma: 97 % movida»; «Gemma no lo confirma»). Van **primero, en ámbar, las dudosas**: apartadas
  por un defecto que Gemma ve «buenas para entregar» (≥ 0,5, `GEMMA_DOUBT`). En 873 fotos ENTREGADAS salen 15 de las
  25 apartadas por defecto; en las 596 de «28 NOV BODA/FOTOS FINALES», 10 de 45. Las medidas salen de
  `%APPDATA%\RawFlow\seleccion_apartadas.jsonl` (lo apartado antes de esta versión no las tiene: sin texto, en su
  orden). En las repetidas no se dice nada (ya se sabe que son buenas). Comprobado con captura real (fuentes de
  Windows, pantalla de 1920×1080, sin abrir RawFlow); además se arregló que el color de cada miniatura no se podía
  cambiar y que salía «oscur» en vez de «oscura».
- **Ojos cerrados de Gemma en las ráfagas** (`seleccion.GEMMA_EYES = 0,65`): entre tomas casi iguales, la que Gemma ve
  con ojos cerrados (letra C) cuando otra la ve sin ellos va detrás, después de los ojos medidos y de la movida. Solo
  desempata: en las 1.863 fotos guardadas actúa en 1 grupo y elige la misma que antes (sola no sirve: 29 de 873 fotos
  entregadas tienen la C ≥ 0,65). Las decisiones de las 1.863 fotos quedan idénticas a la 4.75.
- **Afinar con tus correcciones**: aún no hay ninguna anotada (0 apartadas, 0 recuperadas: la 4.75 no se ha usado en un
  evento). Cuando uses «Recuperar» en un par de eventos, `python tools/correcciones.py` dice qué reglas fallan.

## 4.75 (7-dic-2026): la mejor de cada ráfaga, recordar lo analizado, revisar y aprender de tus correcciones
- **Pedido**: «aplica todo» (las 6 mejoras propuestas tras la 4.74).
- **Probado con RAW**: «14 NOV ZONA 11 BODA» (394 CR2): Gemma no aparta ninguna más (las 2 que ve borrosas no tienen
  caras: detalles); en 87 s junto a CLIP.
- **La mejor de cada ráfaga con Gemma** (`seleccion.GEMMA_BURST/BEST_W/BEST_CLEAR`): entre tomas casi iguales, la que
  Gemma ve movida va detrás de la que ve nítida (justo después de los ojos), y su «buena para entregar» suma a la
  nota, solo si difiere 0,25 o más (0,97 contra 0,94 es ruido: cambiaba la elegida sin motivo). De un momento todo
  malo, la «menos mala» es la que Gemma no ve borrosa. En las 1.863 fotos medidas no cambia ninguna decisión: es
  un seguro para las ráfagas donde una sale movida.
- **Recordar lo analizado** (`seleccion_win.Cache`, `%LOCALAPPDATA%\RawFlow\seleccion_cache.sqlite`): la misma foto
  (nombre, tamaño y fecha) no se vuelve a medir, aunque la muevas de carpeta. 40 fotos: 45 s la primera vez, 0,4 s
  la segunda, con las mismas medidas y las mismas decisiones. Si todas están ya, ni CLIP ni Gemma se cargan.
  Cada versión empieza de cero; lo de más de 90 días se borra. Nada se escribe en las carpetas de fotos.
- **Revisar las descartadas**: tras el Modo selección sale «Revisar descartadas (N)». Doble clic en una foto (aquí
  y en «Fotos malas»): grande, al lado de la buena de su momento (la que el motivo dice que se quedó, o la más
  cercana en el tiempo), con su motivo y «Recuperar esta». En «Descartadas» vuelve a su carpeta. Lee JPG también.
- **Aprender de tus correcciones**: cada foto apartada se anota con sus medidas (`seleccion_apartadas.jsonl`, junto a
  registro.log) y cada una que recuperas, con «Recuperar» o moviéndola a mano (`seleccion_correcciones.jsonl`).
  `tools\correcciones.py` resume dónde se equivoca la IA, para afinar los umbrales con tu criterio.
- **Más velocidad**: probado Gemma con la mitad de detalle: 123 s en vez de 184 con las 596 de «28 NOV BODA», pero
  dejaba de ver 5 de las 9 movidas. No compensa: lo que gana tiempo es recordar lo ya analizado.
- Pruebas 121 (ráfagas), 122 (caché) y 123 (revisar y corregir).

## 4.74 (7-dic-2026): análisis profundo con Gemma 4: otra IA mira cada foto entera
- **Pedido**: «pule más el análisis, agrega otra IA local para que analice más las tomas y mejore el descarte».
  Gemma 4 E4B (la de CineCaptions, ya en el equipo: no se descarga nada) mira cada foto ENTERA como un fotógrafo que
  revisa antes de entregar y dice si está movida o desenfocada. Corre en la GPU (≈0,3 s por foto) a la par que CLIP
  si caben los dos; si no (DaVinci abierto), entra cuando CLIP termina: las 596 de «28 NOV BODA» en ≈3 min en vez de
  ≈2. `gemma_run.py` (el ayudante) y `gemma_win.py`.
- **Regla** (`seleccion.GEMMA_*`): Gemma da ≥ 0,65 a «borrosa», hay gente (1-12 caras) y ninguna cara principal
  medida nítida (nitn ≥ 0,60) → «desenfocada o movida» (no se rescata, como las demás borrosas). En «28 NOV BODA/FOTOS
  FINALES» aparta 9 más (63 → 72), todas mal mirándolas a tamaño real: la novia movida (101), el foco en la
  planta y no en la cara (16, 19), el que firma (196), el novio aplaudiendo (172), 21, 48, 57, 344. En 873 fotos ENTREGADAS de dos
  eventos aparta 1 más (la 445), desenfocada de verdad. No cuenta sin caras (anillos y vestido con el fondo suave le
  parecen borrosos), con más de 12 caras (la pista de baile con barrido a propósito) ni con una cara nítida (el velo).
- Lo demás que dice Gemma (ojos cerrados, toma al piso, encuadre, mal momento) se guarda pero NO decide: confundía el
  vestido colgado con «pared» y los ojos cerrados del maquillaje. Unas instrucciones más largas separaban peor.
- **Sin Pillow**: el Python de CineCaptions no lo trae; la foto va ya del tamaño de Gemma y la entrada se arma a mano
  (comprobado igual, número a número, que el procesador de transformers).
- **Memoria de video**: Gemma 9,0 GB cargada, 9,6 de pico (solo se calcula la palabra siguiente: antes +1,7 GB);
  CLIP + los dos SigLIP ≈3,5 (devuelve lo que no usa: antes llegaba a 7,2). Gemma necesita una tarjeta de 15 GB y 10
  libres: si no los hay al lado de CLIP, espera su turno; si tampoco sola, la selección sigue como antes. Nunca se
  deja llenar la memoria (Windows la pasa a la RAM y 596 fotos tardaban más de 15 minutos).
- **Las fotos esperan en PNG**, sin pérdida: en JPEG, aun al 95 %, Gemma ve los bloques de la compresión como
  detalle y deja de ver movidas (la 101: 0,98 «borrosa» tal cual, 0,07 en JPEG). Pasadas 300 en espera, al disco
  (carpeta temporal que se borra al acabar). Lo que diga, en `%TEMP%\rawflow_gemma.log`.
- ⚙ › Ajustes › **Análisis profundo** (encendido; solo Windows y si Gemma está en el equipo): apagado, sin Gemma.
- Pruebas 119 (la regla) y 120 (tamaño y entrada de Gemma).

## 4.73 (7-dic-2026): el Modo selección se ve trabajar; fuera las tomas al piso y las oscuras
- **Animación** (pedido: «que vaya viéndose las fotos que analiza y la decisión, no un cuadro solo con porcentaje»).
  Mientras analiza: la última foto mirada en grande, con una línea que la recorre y un recuadro en cada cara que
  encontró; las anteriores se corren a la izquierda; a la derecha, «123 / 596 fotos analizadas» y la barra. Al
  terminar, las descartadas pasan una a una por el centro con su motivo y caen en la pila «Descartadas»; las buenas
  se cuentan en la suya. Las miniaturas salen de la imagen que el análisis ya abre (no se lee nada dos veces); se
  enseña una cada 0,45 s y luego se queda quieta. En el Mac (sin miniaturas): el contador y las pilas. `cullview.py`.
- **Tomas al piso** («aún deja tomas en el piso»: 1 (357), (358), (359) de «28 NOV BODA»). Se escapaban porque había
  «alguien»: gente al fondo o una baldosa tomada por cara. Ahora: si TODAS las caras están en el 10 % de arriba de la
  foto y CLIP ve algo de suelo (≥ 0,10), es toma al piso. Esas 3 dan 0,13-1,00; en los 4 eventos con CLIP las buenas
  con las caras tan arriba dan ≤ 0,04, y la pista de baile (0,6-0,9) tiene las caras a 0,2-0,45.
- **Oscuras** («dejaste pasar fotos oscuras»: 1 (133).jpg). Solo en JPG ya terminados: caras con luz mediana < 22 y
  > 25 % de negro. La 133 da 18 y 35 %; las del salón con luz cálida, 26-37 y ≤ 21 %. En un RAW no se aplica (en las
  fiestas de noche hay decenas así y se arreglan al revelar). No se rescata aunque sea la única de su momento.
- Las borrosas claras se siguen apartando aunque sean las dos de un momento (pedido: «las obviamente borrosas,
  descártalas»); la «menos mala» se queda para defectos menores (ojos a medio cerrar…).
- La 4.72 no se publicó (la prueba 116 usaba OpenCV, que el Mac no tiene): ahora es «solo Windows».
- Comprobado: con las 596 de «28 NOV BODA» se añaden justo esas 4; en los otros 8 eventos guardados (5427 fotos), ninguna
  más. Pruebas 117 y 118.

## 4.72 (7-dic-2026): el Modo selección también mira JPG
- **Arreglo** («no funciona: arrastré la carpeta y no analiza»). La carpeta era «FOTOS FINALES»: 596 JPG/JPEG y ningún
  RAW, y el Modo selección solo buscaba RAW («No hay fotos RAW en lo arrastrado»). Ahora mira también JPG/JPEG: se leen
  enteros, con la hora de la toma y la orientación de su EXIF (sin la hora no se ven las repetidas). El evento normal
  sigue siendo solo de RAW.
- Medido con 80 de esas fotos (copiadas): 21 s, 78 buenas y 2 desenfocadas a «Descartadas» (revisadas a tamaño real:
  la cara, fuera de foco). Prueba 116.

## 4.71 (7-dic-2026): ajuste «Modo selección»: arrastras la carpeta y listo
- **Qué cambia** (pedido: «agrega el ajuste modo de selección… solo saldría arrastra tu carpeta, analiza las fotos por
  buenas y malas en esa misma carpeta»). En ⚙ › Ajustes, «Modo selección». Encendido, el centro dice «Arrastra tu
  carpeta»: sin nombre del evento, sin Boda/XV/Otro y sin Empezar. Al soltar una carpeta (o fotos sueltas) se analiza
  YA, sin tarjeta: las malas a «Descartadas» dentro de esa misma carpeta, como en la 4.70. Las memorias no arrancan nada
  aunque Autoejecutar esté encendido. Apagado, vuelve el lobby normal. Se recuerda al cerrar RawFlow.
- Medido en la ventana (sin pantalla) con 15 RAW reales de la boda del 14 nov: 0,3 min, 12 buenas y 3 repetidas en
  «Descartadas». Al cerrar RawFlow a medias, el análisis se para sin mover ninguna foto. Prueba 115.
- La 4.70 no llegó a publicarse (GitHub no tuvo un Mac libre en 15 min y la canceló): la 4.71 lleva también lo suyo.

## 4.70 (7-dic-2026): DxO se puede apagar y «solo Selección IA» trabaja en la carpeta arrastrada
- **Qué cambia** (pedido: «si solo dejo activa la selección y arrastro una carpeta, que la analice y cree otra que diga
  Descartadas»; «y que DxO se pueda desactivar»). DxO ya tiene interruptor. Sin DxO no hay DNG, así que Imagen,
  Retouch4me, Luminar, CineSlide y JPEGmini tampoco se hacen (se ven apagados; sus interruptores se guardan como estaban).
- Con la Selección encendida y DxO apagado, lo ARRASTRADO (carpetas o fotos sueltas) no va a una carpeta de evento: el
  botón dice «Seleccionar en su carpeta» y las malas pasan a «Descartadas» dentro de su misma carpeta (cada subcarpeta
  con RAW, la suya), con su motivo en «motivos.txt». Las buenas no se mueven; nada se borra. Una foto que devuelvas no
  se vuelve a apartar. Al acabar se abre la «Descartadas». Con todo encendido, o con una memoria, el evento normal.
- Medido con 55 RAW reales (boda del 14 nov, copiados): 53 s, 4 repetidas a «Descartadas» (1 arriba, 3 en la subcarpeta),
  ninguna foto perdida. Prueba 114; la 48 ahora comprueba que DxO se apaga y arrastra a los de después.

## 4.69 (7-dic-2026): la intro de CineSlide lleva los nombres del evento (cuando son claros)
- **Qué cambia** (pedido: «sí, con nombres»). Si el evento sigue el formato de RawFlow —tipo, fecha y los nombres
  («Boda - 14 nov 2026 Ana y Luis», «XV años - 8 nov 2026 Valeria Sofía»)— la intro dice «Ana & Luis» / «Valeria Sofía» y
  debajo la fecha. Si no hay nombres o no está claro que lo sean («14 NOV ZONA 11 BODA», «Boda - 14 nov 2026 Hotel Real»,
  una boda con un solo nombre), sale «Nuestra Boda» / «Mis XV Años», como en la 4.68: mejor ninguno que uno equivocado.
- Boda: dos personas unidas por «y», «&» o «e» (cada una de 1 o 2 palabras); XV: 1 o 2 palabras. Se ignoran «- Evento 2» y
  el número de carpeta repetida. Los lee `tipo_evento.datos_evento` (clave «nombres»).
- Con CineSlide 10.3: solo mira la carpeta del evento (no daba «Ev» por una carpeta «ev_xv» de arriba) y en el video
  vertical «Mis XV Años» ya no se parte ni se corta la «V». Probado con el CineSlide real (horizontal y vertical).

## 4.68 (7-dic-2026): Selección IA: SigLIP2 large mira los ojos y atrapa las borrosas de noche
- **Qué cambia.** Para la cara más nítida de cada foto, a tamaño real, se pregunta si los **ojos** están nítidos o
  borrosos. Lo responde SigLIP2 large 384 (`google/siglip2-large-patch16-384`, Apache 2.0, 3,5 GB, descargado aparte
  con permiso del usuario). Regla nueva `CLIP_EYES_*`: con la mejor cara por debajo de 0,25, si la nota de ojos menos
  10 × su nitidez da 3,70 o más, la foto se aparta: «desenfocada o movida: los ojos se ven borrosos a tamaño real».
  Hay una excepción: si otra cara de al menos la mitad de tamaño está nítida (0,35 o más), la foto se queda, porque lo
  enfocado es el tema y lo borroso es alguien de paso. Sin el modelo large en el equipo (o en el Mac), todo sigue
  como en la 4.67.
- **Por qué este modelo (medido).** Banco: 184 fotos dudosas de 3 eventos revisadas a mano a tamaño real
  (`tests/datos/seleccion/borrosas_revisadas.tsv`): 48 borrosas y 136 nítidas. En la 4.67 se apartaban 22 de las
  48. Las que se colaban eran casi todas de «26 nov» (quince años de noche, ISO alto): se colaban 21 de 22.

  | Prueba (dejando cada foto fuera, junto con las reglas de antes) | Borrosas apartadas |
  |---|---|
  | 4.67 (sin «ojos») | 22 de 48 |
  | SigLIP2 base, frases de ojos | 26 de 48 |
  | SigLIP2 large, frases de cara (las de la 4.67) | 22 de 48 |
  | **SigLIP2 large, frases de ojos + nitidez de la cara** | **34 de 48** |

  Lo que más pesa son las **frases**: «ojos nítidos/borrosos» separa mucho mejor que «cara nítida/borrosa»
  (AUC 0,94 frente a 0,81 con los 3 eventos juntos). Para comprobar que sirve fuera de lo calibrado, se ajustó solo
  con «30 nov» y zona 11: en «26 nov» aparta 12 de 22 borrosas (antes 1) sin tocar ninguna nítida.
- **En el programa** (umbral calibrado con las notas de `analyze()`): en «26 nov» aparta 8 borrosas más (1 → 9). En
  «30 nov» y zona 11 no cambia nada. Ninguna nítida del banco se aparta.
- **Probado en 6 eventos que no se usaron para calibrar** (≈2.900 fotos, DNG de DxO incluidos): aparta 8 fotos más.
  6 están mal de verdad (movidas, cortadas o de espaldas) y 2 son dudosas, algo blandas (EDN_4433 y DSC03092). La
  excepción de «otra cara nítida» salió de ahí: OSZ_0309 (los novios saliendo de la iglesia, nítidos, con una señora
  movida en primer plano) y DSC01325/01333 se quedan. Lo que cuesta: IMG_9851 vuelve a colarse.
- **Lo que cuesta.** El análisis tarda lo mismo: 89 s con y sin el modelo large para las 917 fotos del 30 nov,
  porque la tarjeta gráfica no es el cuello de botella. Usa ≈1,8 GB más de memoria de video mientras dura. Solo
  Windows.
- **Probado y descartado:** frases de «grano de noche» (AUC 0,60) y el modelo large con las frases de cara de la 4.67
  (no gana nada).
- **También en la 4.68: CineSlide sabe lo que ya sabe RawFlow (boda o XV años y la fecha del evento).**
  El nombre del evento ya dice el tipo y la fecha («Boda - 14 nov 2026 Ana y Luis»: el tipo lo pone la
  detección al conectar la memoria o un clic en Boda / XV años, y la fecha la escribes una vez). RawFlow los lee
  (`tipo_evento.datos_evento`) y se los pasa a CineSlide al pedir la presentación: la ocasión ya no se vuelve a
  adivinar por los colores de las fotos (textos y música de la ocasión correctos) y, con CineSlide 10.2+, el video
  empieza con la intro: arriba «Nuestra Boda» / «Mis XV Años» y abajo la fecha («26 de noviembre de 2026»).
  Con «Otro» (sin tipo delante) CineSlide sigue detectando solo. Con un CineSlide anterior a la 10.2 no se pide la
  intro: tomaba como nombres las carpetas de RawFlow («Presentacion», «Original»).
  Probado con el CineSlide instalado (12 fotos del XV del 26 nov, los dos videos en ≈18 s): si no se le manda
  `nombres_intro` vacío, CineSlide pone como nombres el de una carpeta («Ev», «Cs»); ahora se manda vacío. Los nombres
  NO se sacan del nombre del evento, porque ahí se escribe cualquier cosa («14 NOV ZONA 11 BODA»).
  Prueba nueva en `tests/pruebas_rawflow.py` (p102b).

## 4.67 (7-dic-2026): Selección IA más fina: SigLIP2 mira la cara a tamaño real, menos malas coladas, repetidas mejor
- **El modelo, elegido midiendo** (pedido: «define exactamente el modelo que me conviene»). Banco: las 129 fotos
  dudosas de «30 nov 2026» (la mejor cara con nitidez 0,05-0,16), revisadas una a una a tamaño real: 24 borrosas, 78
  nítidas, 27 sin juzgar. AUC = qué tan bien separa (1 = perfecto); «sin error» = borrosas atrapadas sin tocar ninguna
  nítida:

  | Modelo (todos ya instalados en este PC) | AUC | sin error |
  |---|---|---|
  | nitidez medida de la cara (`nitn`) | 0,835 | 0/24 |
  | CLIP ViT-L/14 en la foto (el de la 4.60) | 0,911 | 6/24 |
  | SigLIP2 base en la cara a tamaño real | 0,888 | 4/24 |
  | CLIP L/14 en la cara | 0,610 | 0/24 |
  | SigLIP2 en la foto | 0,520 | 2/24 |
  | Gemma 4 E4B (IA grande, foto entera) | 0,769 | 3/24 |
  | Gemma 4 E2B (la «chica» de Tráiler) | 0,798 | 3/24 |
  | **CLIP L/14 en la foto + SigLIP2 en la cara** | **0,931** | **15/24** |

  Gana la mezcla: CLIP sigue mirando la foto entera y **SigLIP2 base** (google, Apache 2.0; ya está en el PC con
  CineCaptions, no se descarga nada) mira la cara más nítida recortada a tamaño real. Si en la zona dudosa la suma da ≥
  1,20, la foto es borrosa (la nítida más alta da 1,19). Validando con cada foto fuera: 16 de 24 con 2 errores. Gemma,
  15 GB, 9 GB de tarjeta y 7 min por evento, separa peor que CLIP y no se usa. La 12B no está bajada.
- **Comprobado fuera del banco**: «26 nov 2026» (343 CR2, Canon) y «14 NOV ZONA 11 BODA» (394 CR2) se analizaron de
  nuevo. La regla salta en 1 foto de 737 (IMG_9427, la quinceañera y una invitada, las dos caras borrosas) y acierta.
- **En «30 nov 2026», 195 → 201**: DSC04575, 04587, 04908 (el foco se fue al fondo), DSC05165 (entrada de la novia,
  caras borradas), DSC04717 (tapada por la cámara de un invitado) y DSC04692 (el novio movido; queda la 04691).
  Coste: el análisis de 917 fotos pasa de 62 a 75 s, y la tarjeta usa ≈0,8 GB más mientras dura. Solo Windows (en
  el Mac no hay CLIP); `RAWFLOW_SIGLIP=0` lo apaga.

### Comprobado con más eventos (7-dic-2026)
Banco ampliado a 184 fotos dudosas revisadas a mano con la cara a tamaño real: 26 nov (quince años de noche) y la
boda del 14 nov en zona 11, además del 30 nov. **Ninguna foto nítida se aparta por borrosa** en ninguno de los tres;
de las 48 borrosas se apartan 22. Las que se cuelan son casi todas del 26 nov: fotos de noche con ISO alto, donde CLIP
no ve el desenfoque y SigLIP2 las puntúa igual que nítidas del 30 nov. Se probó medir la nitidez de la cara a 96, 128,
192 y 256 px en vez de 64: separa peor (el ruido cuenta como detalle). Una regla que mezcla CLIP, SigLIP2 y la nitidez
solo mejora en el evento con el que se calibra (30 nov) y no en los otros dos: no se usa. Queda como prueba
(`borrosas_revisadas_a_mano`) para que ningún ajuste futuro aparte nítidas sin que se note.

### Selección IA: menos malas coladas y repetidas mejor detectadas (6/7-dic-2026)
Pedido: «se cuelan malas, repetidas mal, motivos confusos». Medido con las 917 fotos de «30 nov 2026» analizadas de
nuevo con el motor de Windows de hoy y mirando las fotos dudosas a tamaño real (no solo en miniatura):
- **Borrosas que se colaban** (idea de Tráiler automático: lo que dice la IA de imagen se confirma con una medida de
  nitidez): CLIP «borrosa» ≥ 0,35 + nada nítido en la foto (nitz < 0,07) + ninguna cara nítida (nitn < 0,15). Atrapa
  10 que se quedaban (novios cortando el pastel, photobooth, brindis…), las 10 borrosas de verdad; las buenas con
  cara nítida y poca luz dan CLIP ≤ 0,16 y se quedan.
- **Repetidas** (motor de Windows): el parecido máximo pasa de 0,16 a 0,20 (`DUP_DIST_WIN`). Se quedaban 29 pares
  seguidos a 0,163-0,20 que eran la MISMA foto disparada otra vez; de 0,21 a 0,25 ya son momentos distintos (se
  quedan). +19 repetidas en ese evento, mirada cada pareja: se queda la de los ojos abiertos (DSC04769 con la novia
  con los ojos cerrados → se queda DSC04768), la de mejor cara o la más nítida. El Mac sigue con 0,16.
- **Motivos más claros**: la repetida dice por qué se queda la otra («la mejor de las dos: ojos abiertos / más
  nítida / mejor gesto / caras algo mejores / casi idénticas»); «ojos cerrados: no hay otra toma igual con los ojos
  abiertos» (se leía al revés) ahora es «ojos cerrados del todo: queda otra toma casi igual de ese momento».
- Total en «30 nov 2026»: 165 → 194 apartadas (117 movidas, 41 repetidas…). Los otros 5 eventos del banco no cambian.
  El evento queda en `tests/datos/seleccion/30nov_917_win.jsonl` y la prueba `banco_descarte` vigila las fotos
  revisadas (las borrosas, las repetidas y las que deben quedarse).
- Ojo: las reglas «a solas» tienen un tope (12 % del evento): aquí van 90 de 110. En un evento con mucho baile
  borroso podría pasarse y entonces no se apartaría ninguna por defecto a solas. No se ha tocado.
- **Parpadeo del modelo de expresiones (idea de Tráiler, 7-dic-2026): medido, NO se usa.** El motor de Windows guarda
  ahora `parpI`/`parpD` (eyeBlink, 0-1) y `entorna` (eyeSquint) de cada cara. En las 944 caras medibles de «30 nov»
  coincide con la altura del ojo: las 21 que hoy cuentan como «ojos cerrados» dan parpadeo 0,51-0,73. Pero marca
  ≥ 0,8 caras con los ojos abiertos mirando abajo, de perfil o en falsos positivos (una copa, unas manos), así que
  usarlo solo apartaría buenas. El único caso dudoso (DSC05196, un invitado riendo con los ojos achinados) tiene otra
  toma con los ojos abiertos (DSC05195), así que está bien apartada.
- **IA grande, Gemma 4 E4B (la de CineCaptions/Tráiler; la 12B no está bajada), 7-dic-2026: probada, NO se usa.**
  Miró las 917 fotos de «30 nov» en 7 min (≈9 GB de la tarjeta). Marcó 62 borrosas, y RawFlow ya apartaba 59. Pero da
  por «nítidas, nota 9» borrosas confirmadas a tamaño real (DSC04724, 04887, 04909, 05167) y casi todas las que
  RawFlow aparta por cara movida. Como segunda mirada solo con las caras a tamaño real, dice «borrosa» a casi todo,
  incluidas las nítidas con poca luz (DSC05038, 04445, 04863). Tampoco sirve para las fotos dudosas, el método de
  Tráiler. Lo útil fue el aviso: **DSC04686** (los novios movidos con el fondo nítido) se colaba. Regla nueva
  `CLIP_SOFT_ALLFACE`: CLIP ≥ 0,35 y todas las caras (≥ 60 px) por debajo de 0,07, aunque el fondo esté nítido.
  Las buenas parecidas tienen la mejor cara a ≥ 0,089. Ahora son 194 → 195. DSC04661 se queda a propósito: es la
  única de un momento en que todas salieron movidas.
- DSC04575 y DSC04908 ya las atrapa SigLIP2 (arriba). **Sigue pasando** DSC05164 (entrada de la novia, foco en la
  puerta del fondo): da 1,192, pegada a la nítida más alta (1,190). No hay margen para bajar el límite.

## 4.66 (5-dic-2026): comprobado con carga y fotos reales
- **Aviso de CPU a 65 W, corregido**: la 4.65 comparaba la punta del principio con la sostenida, pero aquí no hay
  punta. Medido con los 28 hilos ocupados: 145 % de la nominal (3,06 GHz) desde el primer segundo; con poca carga,
  200-240 % (4,2-5,1 GHz). Ahora compara con la frecuencia a poca carga: en 3 tandas de 35 s da «4,7 GHz con poca
  carga, 2,5 GHz con todos los núcleos». Solo en PCs de mesa.
- **CLIP también se carga mientras se copia la memoria**: con todo medido, el paso 2 aún tardaba 16 s, de ellos 15,6
  en cargar CLIP (mirar una foto son 3,7 ms). Con 60 ARW reales: paso 2 de **17,8 s a 1,5 s**, filas idénticas a sin
  adelanto (CLIP incluido, 60 de 60).
- **JPEGmini que deja fotos sin tocar ya no pasa por bueno**: su registro dice «leftAsIs» (p. ej. FILE_HARD_LINK) y
  RawFlow daba el paso por hecho con 0 optimizadas. Ahora se para y dice cuántas y por qué (en eventos reales: nunca).
- Pruebas nuevas de la copia adelantada (paso 1 ya hecho) y de JPEGmini a la vez que CineSlide (copia real, error
  recogido en el paso 8).

## 4.65 (5-dic-2026): 14 mejoras de rapidez e interfaz (Windows y Mac)
- **JPEGmini a la vez que CineSlide** (≥ 40 fotos y espacio libre): CineSlide trabaja con una copia de las fotos y
  JPEGmini optimiza las de verdad al mismo tiempo; el paso 8 ya no espera al 7. Copia real, no enlaces: medido que
  JPEGmini **se niega** a tocar fotos con enlace duro (`FILE_HARD_LINK`, 0 de 20 optimizadas, y antes RawFlow lo daba
  por bueno). El tiempo estimado ya cuenta el solape. `RAWFLOW_MINI_A_LA_VEZ=0` lo apaga.
- **Varios eventos en una memoria**: mientras se procesa uno, ya se copian las fotos del siguiente; al empezar, el
  paso 1 no tiene nada que copiar.
- **Selección IA mientras se copia** (Windows, ≥ 30 fotos): cada foto que llega se mide ya (2 hilos); al llegar el
  paso 2 solo se miden las que falten.
- **Retouch4me en caliente**: en la fase de nube de Imagen se arranca un motor con una foto de prueba. Medido: el motor
  carga en 1,2 s, pero la PRIMERA foto con el PC frío tarda 99 s (las siguientes 47-50 s); esa espera ya no la pagas.
- **Mac: 1 o 2 motores de Retouch4me según lo medido** (prueba 2 una vez, se queda con el más rápido por foto y vuelve
  a probar cada 6 eventos; con menos de 24 GB, 1).
- **Esperas por «pantalla quieta»** en vez de fijas (Imagen 4 s, Luminar 6 s y 2 s): sigue en cuanto la ventana deja
  de cambiar. **OCR de una zona**: Imagen lee solo donde espera el botón (2 de cada 3 veces), no la ventana entera.
- **Mac: rfui residente**: un solo proceso que recibe las órdenes (clic, OCR, captura…) en vez de arrancar uno por
  orden; si falla, vuelve al modo de antes. `RAWFLOW_RFUI_SERVIDOR=0` lo apaga.
- **Muro del lobby y pantalla de proceso adaptativos**: miden lo que cuesta pintar cada fotograma y bajan de 30 a 20
  o 15 fps si el equipo no llega (Retina); con batería, como mucho 20.
- **La ventana se acuerda** de su tamaño y sitio (y de si estaba maximizada); si la pantalla ya no está, maximizada.
- **Resumen final real contra estimado**: cada paso lleva una barra (verde: en tiempo; ámbar: tardó más de un 25 %
  de lo estimado; la raya blanca marca lo estimado) y el pie dice cuánto antes o después acabó.
- **Lector de tarjetas** (es hardware): si la memoria se leyó a menos de 60 MB/s, RawFlow lo dice con los minutos que
  ahorraría un lector USB 3 / UHS-II. En este PC se midieron 37-41 MB/s.
- **CPU a 65 W** (es la BIOS): RawFlow mide durante el evento la frecuencia de punta y la sostenida; si la sostenida
  se queda por debajo del 75 %, lo dice en el registro. Aquí: 4,4 → 2,68 GHz a los 8 s. Subir el límite (PL1) es
  decisión tuya en la BIOS.
- Sin probar en un Mac (rfui residente, motores, muro): todo vuelve solo al modo de antes si falla.

## 4.64 (5-dic-2026): el muro de fotos, fluido; el tipo de evento, con una pieza que se desliza
- **El fondo ya no tambalea** («del fondo tambalea mucho y no se ve fluido»): cada foto iba a píxeles enteros, así
  que bajaba a saltos desiguales (1, 1, 2 px…) y cada pocos fotogramas saltaba 1 px de lado, cada columna en un
  momento distinto. Qt redondea al píxel una imagen que solo se desplaza; ahora se dibuja con una escala de 1,00001 y
  la interpola en su posición exacta, con decimales. Además, 30 fotogramas por segundo (antes 20) y la posición sale
  del reloj, no de contar fotogramas: si uno llega tarde, el muro no se frena. Medido: el cambio entre fotogramas
  seguidos es parejo (media 1,06, desviación 0,02: ninguno salta más que otro).
- **Coste**: unos 5-6 ms por fotograma; **28 % de un núcleo** con el muro moviéndose (antes 11 %, a saltos) y
  0,5 % quieto. Solo se mueve con RawFlow delante y en el lobby; durante el evento, quieto.
- **Boda / XV años / Otro**: el fondo lima del elegido es ahora una pieza que **se desliza** de uno a otro (0,3 s,
  con frenada suave) en vez de saltar; el texto y el icono pasan a oscuro cuando la pieza los tapa (a medio camino
  no queda texto oscuro sobre la barra oscura). Los no elegidos van en gris y se encienden al pasar el ratón; más
  aire entre el icono y el nombre. Durante el evento, la pieza va en lima apagado.

## 4.63 (5-dic-2026): el lobby, con un muro de fotos animado
- **Muro de fotos detrás del lobby** (pedido con una captura de referencia; de 5 propuestas en video, la 1, «Muro
  inclinado»): columnas de fotos inclinadas que suben y bajan despacio, oscurecidas, y el contenido del lobby encima,
  en un panel de cristal (el muro desenfocado detrás) para que se lea bien. Al abrir, el muro aparece con un fundido.
- **Las fotos son de internet**, no de tus clientes: 51 de boda y XV años de Wikimedia Commons con licencia libre,
  reducidas a 480 px (2,3 MB en total), dentro de RawFlow en `rawflow/fondo`. Autor, licencia y página de cada una
  en `rawflow/fondo/CREDITOS.txt`.
- **Ligero**: cada foto se inclina y oscurece una sola vez (al abrir o al cambiar el tamaño); en cada fotograma solo
  se desplaza. 20 fotogramas por segundo a 1 px por fotograma (lento y parejo). Medido en este PC a 1600×900: unos
  5 ms por fotograma con la ventana entera, **11 % de un núcleo moviéndose y 0,8 % quieto**.
- **Se queda quieto** (sin gastar) con RawFlow al fondo o minimizada, **durante un evento** y con «Reducir
  movimiento».
- Pruebas: 71 en la primera tanda (nueva: las fotos y sus créditos, que el muro llena la ventana, que se mueve, lo
  que cuesta un fotograma y que se para durante el evento).

## 4.62 (5-dic-2026): Luminar Neo también en el Mac, aparecer con fundido
- **Luminar Neo también en el Mac** («en Mac está instalado Luminar Neo y no lo detecta»): no era un fallo de
  detección; el paso de Luminar solo existía en Windows. Ahora, si el Mac tiene Luminar Neo (Aplicaciones, la carpeta
  del usuario, Setapp o donde lo encuentre Spotlight), el evento hace lo mismo que en Windows: catálogo nuevo del
  evento, las fotos de Retouch4me, el preajuste «CINEMA AJUSTE»/«CINEMA» a todas y la exportación JPEG al 100 % en
  «2 Fotos finales». Los menús se pulsan por la barra de menús de macOS (en español o en inglés), sin leer la
  pantalla; lo de dentro de la ventana (preajustes, Exportar), con el OCR del Mac. Que el preajuste se aplicó se
  comprueba foto a foto con Qt (en el Mac no hay OpenCV). El interruptor de Luminar sale en ⚙ y la estimación de
  tiempo lo cuenta.
- **Si algo de Luminar falla en el Mac, el evento no se pierde**: las fotos de Retouch4me ya están completas y se
  entregan esas (como en Windows); se guardan una captura y **el menú entero de Luminar** en
  `Application Support/RawFlow/diagnostico`, y el informe para soporte dice dónde está Luminar y qué preajustes tiene.
  Es la primera versión en el Mac: el primer evento con Luminar, mira el registro.
- **Sin Luminar en el Mac, igual que antes**: Retouch4me entrega directo en «2 Fotos finales».
- **Animaciones**: «Reintentar», «Abrir carpeta», «Fotos malas» y «Varios eventos» entran con un fundido en vez de
  saltar, y la línea de estado funde cada mensaje nuevo; una cuenta atrás que avanza no parpadea. El brillo de
  «Empezar» no se toca. Al acabar el fundido el efecto se quita: no cuesta nada mientras se ve. Con «Reducir
  movimiento», todo aparece al momento.
- Pruebas: 70 (antes 67) en la primera tanda: menús de Luminar en español e inglés, la orden de AppleScript, los
  preajustes de su carpeta, dónde deja Retouch4me con y sin Luminar en el Mac, la comprobación sin OpenCV y los
  fundidos.

## 4.61 (4-dic-2026): Imagen AI también en el Mac, CineSlide vigilado al cerrarse, informe más completo
- **Imagen AI también en el Mac**: el botón «Imagen AI» (en ⚙) sale ahora en el Mac. Dice si está su app con Bridge,
  si hay clave API o si falta algo, y deja poner la clave (se guarda en el llavero del Mac), el perfil y el tipo de
  foto. Antes en el Mac no salía: no se podía poner la clave ni elegir el tipo, y la app de Imagen del Mac recibía
  siempre «Bodas» aunque se eligiera otro; ahora recibe el elegido en todas sus llamadas, como en Windows.
- **Más ligero en el Mac**: la clave de Imagen se mira al abrir y al guardar, no cada 15 s (en el Mac cada consulta
  abría un proceso del llavero, `security`, en el hilo de la ventana).
- **CineSlide vigilado al cerrarse**: hoy, en 2 eventos (12:19 y 13:22), CineSlide se cayó al cerrarse (Windows lo
  anotó: su `python.exe`, en `Qt6Gui.dll`, 0xC0000005), con los videos ya hechos y sin que RawFlow lo dijera. Ahora
  el registro lo dice («⚠ CineSlide se cerró con un fallo al terminar (0xC0000005, acceso a memoria no válido)…») y
  la presentación se entrega igual (ya estaba hecha y comprobada); si no se cierra solo en 5 s, RawFlow lo cierra y
  lo dice así. El arreglo de fondo va en CineSlide.
- **Informe para soporte, más completo en el Mac**: además de los cierres de RawFlow lleva los de **rfui** (su
  ayudante nativo, el que lee la pantalla y pulsa: si se cae, Imagen o Retouch4me «fallan» sin más pista) del último
  mes, y los de la última semana de los programas que maneja, con el nombre que les pone macOS: DxO (`PureRAWv6` y su
  `xpcbridge`), Imagen (y su motor `imagent`), Bridge, Retouch4me, JPEGmini y CineSlide (en el Mac es su propio
  Python: se reconoce por su ruta dentro del informe). También los de `Retired`.
- **Revisión independiente antes de publicar** (7 revisores, cada hallazgo comprobado por otro contra el código):
  3 fallos reales, los tres en esos nombres del Mac (con `DxO*`, `CineSlide*` e `Imagen*` no se cogía ninguno: en el
  Mac la búsqueda distingue mayúsculas y los procesos se llaman distinto); arreglados y la prueba usa ya los nombres
  reales. Otros 4 descartados al comprobarlos.
- **Ajustes**: el pipeline lee los mismos ajustes que la ventana (`core.user_settings`); en las pruebas, su `.ini`
  temporal (antes leía los de verdad de este equipo).
- **La 4.60 quedó publicada para Windows y Mac**: en GitHub el Mac pasó 65 de 65 y 86 de 103 (las otras 17 son de
  Windows) y Windows 65 de 65 y 94 de 103.
- Revisado: la actualización automática nunca se instala con un evento en marcha (espera a que RawFlow esté libre);
  todo el código compila sin avisos de Python; las pruebas, sin avisos de Qt ni errores en hilos.
- Pruebas nuevas: `imagen_ai_tambien_en_el_mac`, `informe_cierres_del_mac` y la 104 (CineSlide se cae al cerrarse).
  Aquí: **67 de 67** y **95 de 104** (9 son del Mac o de programas que no están; 0 fallos).

## 4.60 (4-dic-2026): Mac a la par, informe para soporte, más rápido
- **Informe para soporte**: botón «Crear informe para soporte» en ⚙ (Ajustes), en la ventana **Problemas** y en el
  aviso de error cuando un evento se detiene. Deja en el Escritorio `Informe RawFlow X fecha.zip` (≈1 s) y lo enseña;
  mandándolo se puede ver qué pasó sin estar delante del equipo, también en el Mac. Lleva `LEEME.txt` (versión;
  macOS o Windows, procesador, memoria, discos libres, pantallas; Python y librerías; programas encontrados y si
  están listos; en el Mac los permisos; los ajustes de RawFlow con las claves ocultas; las carpetas del último evento
  con cuántos archivos y cuánto pesan), el final de `registro.log` y `problemas`, `fallos`, `acciones`, las capturas
  de los fallos (7 días), en el Mac los informes de cierre de macOS (`DiagnosticReports`), y los registros de
  JPEGmini y Retouch4me. **Ni fotos ni claves**; nada sale del equipo solo (`rawflow/informe.py`).
- **`fallos.log` limpio**: Windows anotaba como «Windows fatal exception: code 0x8001010d» avisos de COM que no son
  fallos (RawFlow sigue bien): 84 en una semana tapaban los de verdad. Se quitan al abrir RawFlow y en el informe
  (los 174 errores de Python reales se quedan) y el archivo no pasa de 1 MB.
- **Mac a la par de Windows**:
  - Luminar Neo solo existe en Windows (RawFlow lo maneja por la pantalla): en el Mac su paso sale «no disponible
    aquí» y Retouch4me deja las fotos **directamente en `2 Fotos finales`**. Antes, en el Mac, las fotos finales se
    quedaban escondidas en `1 Original/Retouch4me` y el evento no tenía `2 Fotos finales`; el tiempo estimado
    contaba un Luminar que nunca corría.
  - **JPEGmini Pro 5 en el Mac** (`/Applications/JPEGmini Pro 5.app`): se abre en segundo plano con la carpeta, se
    cierra al terminar y su registro va al informe. (Hecho a la par del de Windows; falta probarlo en un Mac.)
  - **«Apagar el Mac al terminar»** funciona (antes el interruptor salía en el Mac y no hacía nada): 60 s de aviso
    con «Cancelar el apagado» y luego se apaga como desde el menú Apple. **«Apagar monitores»** ya no sale en el Mac
    (tampoco hacía nada): ahí RawFlow lee la pantalla y con los monitores dormidos Imagen y Retouch4me fallarían.
  - **La letra Inter también en el Mac**: desde la 4.59 la app de Mac la lleva dentro, pero solo se cargaba en
    Windows y el Mac salía con la del sistema (SF). Ahora se ve igual en los dos.
  - **Se publica para Mac con cada versión**: GitHub compila Windows y Mac, pasa las pruebas en los dos y publica los
    dos instaladores; la RawFlow del Mac se actualiza sola, como la de Windows.
  - **Lo que encontró el Mac de GitHub** (el primer intento de publicar la 4.60 se paró ahí y no se publicó nada):
    23 pruebas buscaban las fotos finales del Mac en la carpeta de Windows (`1 Original/Retouch4me`); ahora miran
    donde quedan de verdad (`2 Fotos finales`). Y dos cosas reales del Mac: la revisión final decía «4 de 4 con
    Luminar en `2 Fotos finales`» sin Luminar (ahora: «no existe en el Mac · las de Retouch4me ya son las finales»),
    y el vigilante de memorias, parado mientras macOS contestaba, todavía avisaba una última vez.
- **Más rápido al abrir**: OpenCV (Selección IA) ya no se carga en la ventana, va en segundo plano; si al cargar no
  funcionara, el paso pasa solo a «No disponible». Ventana 0,38 → 0,32 s, arranque entero 0,72 s (medido sin
  ventana). Medido también: lo periódico de la ventana tarda 2-4 ms cada 15 s. Lo largo de un evento son los
  programas (838 fotos: Retouch4me 51 min, Luminar 33 min, JPEGmini 6:30, CineSlide 5:26).
- **Interfaz**: en Problemas el botón nuevo salía cortado («r informe para sop») con la ventana a 900 px: ahora va
  del alto de los demás, ningún botón se recorta y la ventana no se estrecha por debajo de lo que caben; tras crear el
  informe dice «✓ Informe en el Escritorio» (el nombre largo empujaba los botones).
- **Al día**: Python 3.15.2 también en GitHub (compilaba con 3.14), PySide6 6.12.1, PyInstaller 6.22.3, numpy 2.5.5,
  OpenCV 5.1.0.95, psutil 7.2.2, QtAwesome 1.4.2 y las acciones de GitHub (checkout v7, setup-python v7, artifacts
  v7/v8): todo en su última versión (`pip list --outdated` vacío).
- Pruebas nuevas: `mac_sin_luminar_entrega_en_fotos_finales`, `informe_para_soporte`,
  `fallos_log_sin_ruido_de_windows`, `seleccion_ia_comprobada_en_segundo_plano`,
  `apagar_al_terminar_tambien_en_el_mac`. Aquí: **65 de 65** y **94 de 103** (9 son del Mac o de programas que no
  están; 0 fallos). El ejecutable compilado lleva todos los módulos (comprobado) y en GitHub las pruebas pasan
  también en un Mac.

## Solo 3 carpetas en el evento (4.59, 4-dic-2026, pedido)
`1 Original` (RAW + Fotos buenas · Fotos malas · DNGs · Imagen AI · Retouch4me) · `2 Fotos finales` · `3 Presentación
de fotos`. Sin álbum. La marca de JPEGmini (qué fotos ya pasó) también va dentro de `1 Original`: suelta, en Windows
se veía como un archivo más. Los eventos de antes se reordenan solos (y su marca pasa con el nombre nuevo de la
carpeta: nada se vuelve a aligerar). Cuatro sitios suponían que la carpeta de los DNG cuelga del evento
(`dngs.parent`): tandas de Imagen (Mac), apartadas y la comprobación de la carpeta de descarga de Imagen; ahora usan
`core.event_of_dngs`. Prueba real de cero con 10 RAW: **FIN OK**, los 8 pasos, el evento con solo esas 3 carpetas.
Eventos reales reordenados y pasados por JPEGmini (desde el paso 8): **30 nov 2026** (838 fotos) 12,92 → 3,44 GB
(−73 %, 15,8 → 4,2 MB por foto, 6,5 min, mismas fechas); **26 nov 2026** (343) ya estaba aligerado: JPEGmini contestó
«already 343», sin cambios. La revisión decía «sin presentación» con los videos ahí (de antes de las fotos finales):
ahora dice eso, «la presentación es de antes de las fotos finales».

**JPEGmini Pro 5, medido foto a foto** (las mismas 9, tal como las entrega Luminar → después de JPEGmini, en su sitio):

| Foto | Luminar | JPEGmini | Ahorro |
|---|---|---|---|
| 1.jpg | 14,52 MB | 5,38 MB | −63 % |
| 2.jpg | 10,80 MB | 3,08 MB | −72 % |
| 3.jpg | 16,55 MB | 3,67 MB | −78 % |
| 4.jpg | 20,53 MB | 4,16 MB | −80 % |
| 5.jpg | 16,14 MB | 4,07 MB | −75 % |
| 6.jpg | 15,62 MB | 2,67 MB | −83 % |
| 7.jpg | 13,03 MB | 1,99 MB | −85 % |
| 8.jpg | 12,98 MB | 2,94 MB | −77 % |
| 9.jpg | 17,05 MB | 4,20 MB | −75 % |
| **Total** | **137,2 MB** | **32,2 MB** | **−77 %** (media 15,3 → 3,6 MB por foto, 7 s las 9) |

## Prueba real de 10 fotos y arreglos (4.59, 4-dic-2026)
Evento «Boda - 4 dic 2026 Prueba real» (10 RAW), los 8 pasos con los programas de verdad: **FIN OK**.
Selección IA 9 buenas · 1 mala (2:11) · DxO 9 DNG (40 s) · Imagen 9 de 9 + Bridge · Retouch4me 9 (3:03, con
DaVinci abierto) · Luminar 9 (1:36) · CineSlide 2 videos, 41 MB (22 s) · JPEGmini 0,14 → 0,03 GB (−77 %, 8 s).
Lo que la prueba encontró y quedó arreglado:
- **Imagen 27.10** llama ahora al último paso «Herramientas de IA» (título partido en dos líneas): el paso 4 se
  paraba siempre ahí. Se espera «Recomendadas» (solo sale en ese paso) y el botón vale aunque se lea partido.
- Cada intento de Imagen que fallaba **gastaba un nombre** de proyecto: el bueno salía «… n5». Ahora se devuelve.
- **Luminar «Guardar como»**: el nombre estaba bien escrito, pero el OCR leía «Boda- 4 dic» (sin un espacio) y el
  paso 6 se reintentaba hasta fallar. Los espacios ya no cuentan, y vale también el final del nombre.
- Revisión de código: JPEGmini quita su nota aunque vaya detrás de un perfil de color grande, sin dejar temporales
  y sin cambiar la fecha de las fotos (también si se cancela); la estimación con Luminar apagado cuenta bien
  Retouch4me, CineSlide y JPEGmini; Luminar espera 20 s antes de dar por hecha una actualización que no se ve;
  el resumen ya no dice «omitido en este equipo» cuando lo que pasa es que no había fotos finales.

## Pantalla de inicio (4.59, 4-dic-2026)
Al abrir RawFlow solo se ve **«¿Cómo se llama el evento?»** con una barra que lleva el nombre y, a la par, el
tipo de evento (Boda · XV años · Otro), y debajo **Empezar**. La fila de abajo resume la memoria: fotos, tamaño y
tiempo estimado.
- **⚙ arriba a la derecha** abre un menú con los **pasos de este evento** (interruptores; los fijos dicen «siempre»),
  los ajustes (Autoejecutar, Mover mis ventanas, Imagen AI, permisos, VM) y la carpeta del evento y su copia.
  Si apagas un paso, junto al ⚙ queda dicho («7 pasos · sin Luminar») y el tiempo estimado ya no lo cuenta.
- Con varias memorias a la vez vuelve el panel lateral para elegirlas.
- Si arrastras un evento de RawFlow (terminado o a medias), el título pasa a ser su nombre y «Revisar» / «Seguir
  desde el paso N» ocupa el sitio de Empezar; al conectar fotos nuevas vuelve el lobby normal.
- Al terminar un evento: su nombre de título, «✓ Terminado» y **Abrir carpeta** como botón grande; si se detuvo,
  **Reintentar desde el paso N**. Los detalles de abajo van en gris (antes, lima sobre verde).
- El borde del nombre no «salta» al enfocarlo, y Boda / XV años / Otro se marcan al recorrerlos con Tab.
- La barra de progreso vacía (o ya llena al terminar) ya no se ve bajo Empezar. En el menú ⚙ cada paso lleva su número y nada se corta abajo.
- Prueba `lobby_nombre_tipo_y_engranaje` (56 en `test_duplicados.py`).
- Revisión a fondo (otro par de ojos), arreglado:
  - un segundo clic en Boda / XV años / Otro apagaba los tres: ahora siempre queda uno encendido;
  - arrastrar un segundo evento con «Revisar» ya a la vista dejaba el título del primero;
  - con 2 memorias, si quitabas la marcada y sacabas la otra, la que quedaba no se podía volver a elegir
    (ahora la columna de memorias sigue a la vista mientras haya una sin marcar);
  - un nombre de evento muy largo ensanchaba la ventana (ahora se parte en dos líneas);
  - el menú ⚙ podía salirse de la pantalla en monitores bajos (ahora se queda dentro);
  - sin motor de Selección IA, el menú lo dice («no disponible aquí») en vez de mostrarlo encendido;
  - la hora estimada del menú se quedaba de antes con 2 eventos; el aviso «7 pasos · sin…» ya no ensancha la barra;
  - leyendo una memoria, la pantalla ya no salta entre «evento» y «nombre».

## Instalador de Mac (4.59, 4-dic-2026; desde la 5.47 pregunta el disco: ver arriba)
**`INSTALADORES/Instalar RawFlow X (Mac).zip`**: se descomprime y doble clic en «Instalar RawFlow»: copia RawFlow a
Aplicaciones (reemplaza la anterior; ajustes y eventos se conservan), lo pone en el Dock, lo abre y el instalador se
cierra solo (`mac/instalar.sh`). Se compila en GitHub con cada versión (desde la 4.60 se publica junto al de
Windows; «Run workflow» a mano compila los dos sin publicar) o en un Mac con `build_mac.sh`. Ahora la app de Mac lleva dentro las fuentes
Inter (antes faltaban). Compilada en GitHub va sin firma de Apple: la primera vez, clic derecho → Abrir.

## Instalador de Windows (4.59, 4-dic-2026)
Más profesional y sin incoherencias:
- **Oscuro como la app** (`WizardStyle=modern dark`, Inno Setup 6.6+), con página de **bienvenida** que explica qué
  hace RawFlow, que no pide administrador ni internet y que al actualizar se conservan eventos, fotos y ajustes.
- **Imagen lateral** dibujada por `tools/hacer_icono.py` con el icono, «RAWFLOW», la versión y los 8 pasos (a 2× para
  pantallas HiDPI); el icono de la esquina va sobre el gris del asistente.
- Textos de tú a tú (antes mezclaba «Haga clic» con «tus fotos»), página «Accesos directos» clara, aviso al cancelar
  y al desinstalar (lo tuyo no se borra), y al final la lista de los 7 programas que se instalan aparte.
- Datos completos en el .exe (Cinema Productions, ©, versión de producto) y registro de instalación (`SetupLogging`).
- Al instalar o quitar solo se cierra la RawFlow **instalada**, nunca una que se esté probando desde el código.
- Pide Windows 10 1809 o más nuevo (lo mínimo de Qt 6).
- LEEME al día: faltaban Luminar Neo y JPEGmini Pro, decía Python 3.14 y que el instalador salía en `dist\windows`.

**Al día (4-dic-2026):** Python 3.15.2 (el último), las librerías en su última versión (`pip list --outdated` vacío;
la compilación las actualiza siempre) y `winget upgrade` sin nada pendiente. Inno Setup 6.7.3 (hay 6.7.4 y 7.1.1).
- Al pulsar Empezar sale la pantalla de proceso de siempre (número gigante); la animación de «Saca la memoria USB»
  no cambia.

## Paso 8 · JPEGmini (4.58, 4-dic-2026)
Después de CineSlide, las fotos finales que se entregan (las de Luminar; con Luminar desactivado, las de Retouch4me)
pasan por **JPEGmini Pro 5** y se **reemplazan en su misma carpeta** pesando menos: ninguna carpeta nueva. RawFlow lo
hace como arrastrarlas: abre JPEGmini con la carpeta (`"JPEGmini Pro 5.exe" <carpeta>`) y sigue su registro
(`%APPDATA%\JPEGmini Pro 5\logs\*.jsonl`: empieza, cada foto, termina). Al acabar comprueba que siguen todas y son
JPEG enteros, les devuelve su fecha (la presentación y el álbum siguen «al día») y cierra JPEGmini.
- En JPEGmini tiene que estar elegido **«Reemplazar originales»** sin preguntar (si no, RawFlow lo dice y para).
- Doble clic en el paso: desactivado (se entregan a tamaño completo). Al reanudar, solo las que faltan.
- Medido con fotos reales del 30-nov: 10 fotos 239 MB → 63 MB (−74 %) en 9-16 s; 343 fotos 7,36 → 2,38 GB en 2:57.
  Calidad: misma resolución, PSNR 46 dB, SSIM 0,99 (no se ve). Conserva los metadatos (marca de Imagen y nombre
  del RAW: el candado de Imagen sigue valiendo).
- **Prioridad alta, medida:** JPEGmini con prioridad «alta» frente a «normal», con otro programa usando 7 núcleos:
  11,6 s frente a 11,4 s (mediana de 3). No acelera: los pasos esperan a la tarjeta gráfica, a la nube de Imagen
  o al disco, no a quién va primero en el procesador; y «alta» puede dejar sin respuesta al ratón y a las capturas
  con las que RawFlow maneja Luminar/Imagen. Se queda la de siempre: «por encima de lo normal» mientras dura el
  evento (ahora también JPEGmini) y cada programa se cierra al terminar su paso.
- Ventana: con 8 pasos a 1280 px, el círculo del número se quita si no cabe y los nombres se leen enteros.
- Arreglado: al empezar, una herramienta CON VENTANA abierta por Claude (p. ej. de otra sesión) se cerraba a la fuerza.
- **Prueba real, 10 fotos (9 buenas), 4-dic:** Selección 2:14 (con la pausa de «Fotos malas»; CLIP 13 s) · DxO 45 s
  (estimado 45 s) · Imagen + Bridge 2:49 (est. 3:05) · Retouch4me 3:26 (est. 7:19: la semilla supone un arranque
  largo; con eventos pequeños aprende sola) · CineSlide 23 s · **JPEGmini 6 s, 0,09 → 0,02 GB (−73 %)** · revisión
  final: 9 de 9 vienen de Imagen tras comprimir · `FIN OK`.
- **Arreglado (de esa prueba):** un aviso «Seguridad de Windows» (el firewall preguntando por otro programa) se queda
  encima de todo y cerraba el menú de Luminar al instante: 3 intentos, «No encuentro "Archivo"» y evento parado; y
  RawFlow decía «Windows está bloqueado (¿Win+L?)». Ahora lo reconoce, avisa con su nombre y **espera** a que lo
  respondas (RawFlow no lo contesta: es de seguridad); luego sigue solo.
- **Luminar, prueba real repetida (8:28):** 9 fotos en **1:53** (estimado 2:47) → CineSlide 24 s → JPEGmini →
  `FIN OK`. Por el camino salieron y se arreglaron tres cosas más:
  - **El menú de Luminar se cierra si usas el PC** (modo tranquilo): es suyo, no de Windows, y se cierra en cuanto
    otra ventana coge el foco (medido: un clic tuyo → `explorer.exe` delante a los 0,1 s → menú cerrado). Eran
    3 fallos y evento parado; ahora, si tocaste ratón o teclado en los últimos 10 s, espera a que pares 2,5 s y lo
    repite sin gastar intentos (lo dice en el registro). Sin la persona, un fallo sigue siendo un fallo.
  - **Luminar actualizándose solo:** abrió con «Descargando actualización…» → «Listo para instalar» (ventana que tapa
    todo, Esc no la cierra) y se instaló solo (1.29.2). Ahora RawFlow lo ve, espera a `Luminar_Installer.exe` y lo
    vuelve a abrir.
  - **JPEGmini −0 % tras Luminar:** Luminar COPIA la nota «Optimized by JPEGmini» (comentario JPEG) de la foto de
    origen, y JPEGmini daba sus fotos nuevas por «ya optimizadas». Ahora se quita esa nota de lo que exporta Luminar
    (misma imagen píxel a píxel, misma fecha): 3 fotos 32,3 → 10,3 MB (−68 %).
  - Estimados: con Luminar por hacer, CineSlide y JPEGmini salían «0 s» (miraban las fotos viejas); ahora cuentan
    las nuevas.

## Pantalla de proceso «número gigante» (4.55, 4-dic-2026)

De 5 propuestas en video (carpeta `PROPUESTAS INTERFAZ VIDEO`) se eligió la 2, pensada para leerse desde el otro lado
del salón. Arriba a la izquierda va el paso («PASO 5 DE 7» y «Retouch4me» en grande). Debajo, el número de fotos
ENORME («601 / 838»), sacado de lo que ya cuenta cada paso en «EN MARCHA», el detalle o el estado («601 de 838
retocadas», «12,3 GB de 45,1 GB» al mover). Nunca usa «intento 1 de 3», «Paso 1 de 7» ni un texto del paso anterior; si
el paso no cuenta fotos, enseña su % y, si tampoco hay %, el % del evento. Abajo van 7 barras (verde hecho, lima el de
ahora con un brillo que la recorre, gris lo que falta, a rayas lo desactivado, roja la que falló) con su tiempo. A la
derecha, «EN MARCHA» y «PROBLEMAS»; arriba, el evento y «faltan… · termina ≈…». Al acabar, «LISTO» y el número de fotos
finales en verde, con confeti; si se detuvo, el motivo en grande. Sigue pintando solo lo que se mueve (prueba 101).

Pulido en la 4.56: un paso que solo da su % pero dice cuántas fotos son («Selección IA: separando 917 fotos») enseña
cuántas lleva («412 / 917»); también vale «120 de 980 MB». Las cifras que cambian ruedan hacia arriba en 0,35 s, como
un cuentakilómetros (solo las que cambian; con «Reducir movimiento», sin animar). «EN MARCHA» y «PROBLEMAS» se dibujan
más grandes en pantallas de 1080 p o más (hasta ×1,4) y el detalle de un paso anterior ya no se queda debajo del
número. Medido a 1920×1080 (Retouch4me, una foto cada 3 s): 1,35 ms por fotograma de media (el anillo: 1,29 ms).

4.57, probada con el evento REAL del 30-nov (registro.log repetido con sus horas): el número ya no cuenta la línea
«✓ comprobado 838 de 838», entiende «661 ya estaban hechas; sigo con las 177» (enseña 661 / 838), y no se queda en
blanco mientras Retouch4me dice «intento 1 de 3» (se queda con la última cuenta del paso). Cuando un paso aún no
cuenta fotos (Luminar abriendo y creando el catálogo, 2,4 min) enseña el reloj del paso y «faltan …», no «71 % del
evento». Al terminar un paso se borra su línea de «EN MARCHA» y su texto de estado. Resultado: Retouch4me enseña la
cuenta el 100 % del tiempo (51 min) y Luminar el 93 % (el resto, su reloj). En 4K la cabecera, el aviso de Esc y el
del cargador se dibujan a escala (×2) y los paneles hasta ×2,4. Medido: 1080 p 1,49 ms de media (0,09 ms cuando solo
se mueve el brillo); 4K 3,62 ms de media (0,15 ms parcial).

## Aviso «Saca la memoria USB» (4.54, 4-dic-2026)

De 5 propuestas en video (carpeta `PROPUESTAS ANIMACION USB`) se eligió la 2: el equipo de lado con su LED latiendo y
la memoria USB saliendo del puerto hacia la derecha, con líneas de movimiento y una flecha que invita a tirar. El borde
late en lima. Al sacarla, la USB sale volando, el borde pasa a verde, se dibuja la palomita y dice «Memoria retirada ·
Sigo con la Selección IA». Sigue igual que antes: no recibe clics, se queda hasta que retiras la memoria y respeta
«Reducir movimiento» (todo quieto). Está en `overlays.EjectToast.paintEvent`, dibujado en 920×420 y escalado.

## Selección IA con el CLIP de Tráiler automático (4.53, 3-dic-2026)
En Windows, si el equipo tiene el **CLIP ViT-L/14** de Tráiler automático / CineCaptions (el Python `motor_qwen` de
CineCaptions con PyTorch y el modelo en la cache de Hugging Face), la Selección IA le pregunta a cada foto, en la GPU y
a la par del análisis (`rawflow/clip_win.py` + `rawflow/clip_run.py`), si está **borrosa** y si es una foto **al
suelo**. Nada va dentro del instalador ni se descarga; sin CLIP (o con `RAWFLOW_CLIP=0`) todo queda como antes.
Reglas nuevas (`seleccion.py`, `CLIP_*`): borrosa ≥ 0,85 **y** zona más nítida < 0,07 → «desenfocada o movida» aunque
YuNet vea una cara; suelo ≥ 0,95 sin nadie → «toma al piso». Medido con las 917 ARW de «30 nov 2026»: aparta 3 más
(2 novios desenfocados y una foto a los ladrillos) y no cambia ninguna otra decisión; de las 14 que CLIP+nitidez
marcan, 12 ya se apartaban por movidas. Tiempo: 58 s frente a 55 s (CLIP a 3,7 ms por foto en la RTX 5070 Ti).
Probado y **descartado**: la nota de belleza de LAION (no separa las movidas de las buenas; entre repetidas coincide
con la elección 9 de 22 veces) y las frases «alguien tapa la cámara» (marcaba 236 buenas).

## «5 Álbum de fotos» (1-dic-2026; QUITADO el 4-dic-2026: el evento va con solo 3 carpetas)
El álbum ya no va dentro de la presentación: es la carpeta **`5 Álbum de fotos`** del evento, a la par de
`4 Presentación de fotos` y siguiendo el orden de los pasos. **RawFlow decide qué se hace y dónde queda**: en la misma
sesión MCP (CineSlide arranca una vez, sin ventana) pide el video con `cineslide_crear_video` (sin álbum) y, aparte, las
**20** mejores fotos de los protagonistas con `cineslide_album` y `carpeta_album` = esa carpeta exacta (CineSlide 9.90;
con la 9.89 se le pide junto y RawFlow la pone en su sitio). Cada cosa se comprueba aparte (`album_current`): con la
presentación al día solo se pide el álbum. El álbum se arma en una carpeta oculta y se pone en su sitio ya terminado; si
falla solo el álbum, los videos se entregan igual con un aviso. El álbum que dejaba la 4.51 en
`4 Presentación de fotos/Álbum` se mueve solo a `5 Álbum de fotos`. Pruebas 102 y 103 (CineSlide falso que anota cada
encargo): 94 de 103 bien, 9 saltadas (solo Mac), 0 fallos; `test_duplicados` 48 de 48. Con fotos reales (unos XV, 120
fotos): 20 elegidas en 6,5 s.

## CineSlide por MCP y carpeta «Álbum» (1-dic-2026)
Con **CineSlide 9.89 o más nuevo** RawFlow ya no entra en las funciones internas de CineSlide (`cineslide_run.py` se
rompía si CineSlide cambiaba por dentro): abre su servidor MCP (`CineSlide.py --mcp`, sin ventana) y le **pide** la
presentación con la herramienta `cineslide_crear_video` (tema 4, 3 s por foto, los dos formatos, ocasión automática),
mirando el avance con `cineslide_trabajo` (`rawflow/cineslide_mcp.py`). CineSlide hace lo mismo que su botón CREAR VIDEO
(boda o XV con sus textos y su música, nombres y fecha de la intro) y además deja **`4 Presentación de fotos/Álbum`** con
las mejores fotos de la pareja o de la quinceañera para imprimir (un álbum de antes se reemplaza). Con un CineSlide
anterior (hoy está instalada la 9.86) se sigue usando `cineslide_run.py` como siempre: la versión se lee de su línea
`VERSION_MOTOR` antes de nada (pedirle `--mcp` a uno viejo abriría su ventana). Pruebas 102 y 103 (con un CineSlide
falso que habla MCP): 94 de 103 bien, 9 saltadas (solo Mac), 0 fallos; `test_duplicados` 48 de 48.

## Candado de Imagen (4.15): nada sin Imagen
En el evento «14nov 2026 JUTIAPA» (597 fotos) la descarga de ediciones de la tanda 1 falló **dentro
de Imagen** (`DOWNLOAD_XMP_ERROR`, 0 de 120, mientras la tanda 5 subía) y RawFlow 4.14 siguió:
120 fotos llegaron a Bridge, a Retouch4me y a las finales sin Imagen. Desde 4.15:
- Imagen anota en su registro cómo terminó cada descarga: RawFlow lo lee **al momento**, espera a que
  acaben las subidas y vuelve a pedir las ediciones **del mismo proyecto** (hasta 3 veces). Sin ellas
  en **todos** los DNG, el paso no sigue.
- Cada foto se comprueba **una a una** (los ajustes de Imagen dentro del DNG y del JPEG): Bridge nunca
  exporta un DNG sin Imagen, un JPEG sin Imagen se borra y se rehace, y **Retouch4me jamás recibe una
  foto sin Imagen** (vuelve al paso 3 por ella).
- Al terminar, revisión final: si una sola foto final no viene de Imagen, el evento no se da por
  entregado. «Reintentar desde el paso 3» rehace **solo** esas: conservan su número y el video se
  vuelve a hacer.

## Ver el proceso: COMPROBADO (4.15)
Al acabar cada paso, RawFlow revisa **su carpeta** (no lo que dice el programa) y lo enseña:
- En la pantalla de proceso, panel **COMPROBADO** (a la izquierda; EN MARCHA sigue a la derecha): «597 fotos en
  «1 Original» · copiadas y verificadas», «597 de 597 DNG completos», «597 de 597 con Imagen · comprobadas una a
  una», «597 retocadas · numeradas del 1 al 597», «Presentación.mp4 · … · con las 597 finales» y la **revisión
  final** («597 de 597 fotos finales vienen de Imagen»). El que va en marcha gira; lo que falla sale en rojo con «!».
- En la ventana, cada pastilla dice su carpeta («→ 3 Imagen AI») y, al terminar, lo comprobado («✓ 597 con
  Imagen»); al terminar: «¡Listo! 597 fotos finales, todas con Imagen…».
- Al arrastrar algo encima de la ventana: «Suelta para añadir». Las transiciones duran ≤ 0,5 s y con «Reducir
  movimiento» de macOS no hay animaciones.

## Pasos activados / desactivados (4.15; en la 4.59, en ⚙)
En **⚙ › Pasos de este evento** se apaga o enciende **Selección IA**, **Imagen AI**, **Retouch4me**, **Luminar**,
**CineSlide** o **JPEGmini** (el doble clic en su paso sigue valiendo). Se recuerda para los próximos eventos.
- Imagen desactivado: no se sube nada; Bridge exporta los DNG tal cual a `3 JPEG sin Imagen`
  (nunca a «3 Imagen AI»).
- Retouch4me desactivado: las fotos finales son los JPEG del paso 3, numerados.
- CineSlide desactivado: sin presentación.
- Mover y DxO siempre se hacen (sin ellos no hay fotos ni DNG).

## CPU y GPU (medido)
Retouch4me es el 80 % del tiempo y su IA (Stray Hairs y los demás) solo funciona por OpenCL, que en
este Mac solo ofrece la **GPU** (comprobado: «Apple M5 · GPU», sin dispositivo CPU). Con la GPU al
99 % la CPU queda libre, pero usarla a la vez lo **frena**: el MacBook Air no tiene ventilador y CPU y
GPU comparten calor y energía (un solo núcleo ocupado: Stray Hairs de 57 a 72 s). Lo que sí acelera:
el cargador puesto y una base de refrigeración.

## Al abrir RawFlow, todo cerrado (4.15)
Al abrir RawFlow se cierran, en segundo plano, **UTM** (Windows se apaga bien antes) y los programas del proceso que
hubieran quedado abiertos (DxO, Imagen, Bridge, Retouch4me, CineSlide) con sus ayudantes. UTM solo se abre (y sigue
abierto) mientras «Instalar máquina virtual» trabaja. Tus demás apps se cierran al pulsar **Empezar**.

## Rápido y sin ventanas: un programa a la vez
- Al empezar con una memoria **y al reintentar desde cualquier paso** (4.14), RawFlow cierra **todas** las demás apps
  (sin excepción) y las ventanas del Finder: solo queda RawFlow. Lo que pide guardar no se fuerza (se oculta).
- Las máquinas virtuales encendidas (UTM) se apagan **bien**, como con el botón de encendido, mientras el paso 1 ya
  copia la memoria; la que a los 20 s siga encendida se apaga del todo. Si RawFlow está instalando una máquina
  virtual, UTM no se toca.
- También se cierran los procesos de ayuda que quedan huérfanos de Imagen y Retouch4me (al empezar y al terminar).
- Sin App Nap (macOS no frena RawFlow aunque su ventana quede tapada) y, si el **modo de bajo consumo** está
  activado, aviso en la pantalla del proceso (RawFlow no puede quitarlo solo).
- Cada paso cierra su programa al terminar: DxO al acabar los DNG; Imagen y Bridge al exportar los JPEG (antes
  archiva los proyectos en Imagen); Retouch4me trabaja por su motor, sin ventana. Al final no queda nada abierto.
- **Nunca dos trabajos de GPU a la vez.** Medido: DxO y Retouch4me juntos hacían que Retouch4me fuera 5 veces más
  lento (≈320 s por foto en vez de ≈60) y DxO 1,7 veces. Por eso Retouch4me empieza cuando DxO y Bridge ya cerraron.

## Durante el proceso (4.10)
- **El ratón, el trackpad y el teclado ya NO se bloquean** (desde el 23-nov-2026; antes quedaban bloqueados todo el evento), ni en
  Mac ni en Windows. Mientras RawFlow maneja Imagen y Bridge con la pantalla conviene no tocar esas ventanas: un clic
  tuyo en mal momento puede hacer fallar ese paso (se reintenta solo). **Esc tres veces** (pulsaciones, no la tecla
  mantenida) sigue cancelando al instante desde cualquier programa; luego «Reintentar desde el paso N» sigue donde se
  quedó. RawFlow solo escucha esa tecla (`rfui escuchar` en Mac, `rawflow/winlock.py` en Windows): no retiene ninguna.
- **«Ya puedes retirar la memoria»** se queda en pantalla, animado, hasta que la sacas de verdad: RawFlow la desmonta
  sin expulsarla y ve cuándo desaparece del lector; entonces dice «Memoria retirada» y se va.
- **Sin cargador**: aviso rojo arriba con la batería y para cuánto da, sonido, notificación y, con poca batería, voz.
  (Con batería macOS duerme el Mac al 1 % y el evento se para.)
- **EN MARCHA**: qué programa trabaja y a qué ritmo (DxO «214 de 480 · 11 s/foto», subida a Imagen en MB/s y MB
  subidos, Bridge «JPEG · s/foto», Retouch4me «última foto · media», CineSlide) y cuánto se usa del Mac
  (CPU, GPU, memoria, red ↑↓, qué programas).
- **Lo que falta** lo calcula cada paso con su ritmo real (DxO, subida, Bridge, Retouch4me con sus últimas fotos,
  CineSlide); el modelo de tiempos solo se usa para los pasos que aún no empezaron.

## Windows (4.13)
- **PC con Windows**: el instalador de `Instaladores/WINDOWS` (ver «Abrir»). RawFlow busca solo DxO PureRAW, Imagen AI, Adobe Bridge, Retouch4me y CineSlide en las
  carpetas donde los dejan sus instaladores (`rawflow/programas.py`) y lo vuelve a mirar cada 15 s: si instalas uno
  con RawFlow abierto, lo detecta sin reiniciar.
- En Windows ya funcionan: Mover, DxO, CineSlide (su Python de `C:\Program Files (x86)\CineSlide`), cancelar
  con Esc ×3 (`rawflow/winlock.py`, sin bloquear ratón ni teclado), el aviso de batería y las mediciones. Imagen/Bridge y
  Retouch4me siguen automatizados solo en Mac (en Windows se omiten) hasta portarlos con las apps instaladas.
- **Máquina virtual (Mac)**: «Instalar máquina virtual» lo hace todo en el Mac con los instaladores locales (ver
  «Instalar máquina virtual» más abajo): Windows, limpieza, programas, barra, inicio de sesión guiado y base.
  Compilar RawFlow.exe: `.venv/bin/python -m rawflow.vm_programas compilar`. Retouch4me Arams para Windows se baja
  sin cuenta de `retouch4.me/download_arams` (su web se mudó de retouch4me.com). Bridge no corre en Windows ARM
  (Adobe) y la VM no tiene GPU.

## Nada para el evento (4.11)
- Cada paso se reintenta solo. Si después de todos sus intentos quedan **fotos sueltas** que no salen (hasta 5 o el
  10 % del evento), se apartan y el evento **termina igual** con las demás, diciendo cuáles y por qué:
  RAW dañado que DxO no revela (se queda en «1 Original»), DNG que Bridge no exporta, foto que Retouch4me no retoca
  (se entrega como salió de Imagen), CineSlide que falla (las fotos se entregan; la presentación se rehace con
  «Reintentar desde el paso 5»). Una foto ilegible en la memoria se queda en la memoria y el resto sigue.
- Si falta algo de un paso anterior (p. ej. un JPEG), RawFlow vuelve **solo** a ese paso por esas fotos y sigue.
- Si falla casi todo (problema general: licencia, permiso, sin internet), se para en ese paso y
  «Reintentar desde el paso N» sigue desde ahí, sin rehacer nada de lo anterior.
- Si RawFlow se cierra de golpe o se va la luz, al abrirlo ofrece seguir desde el paso en que iba.
- Al terminar con avisos: «¡Listo, con avisos!» y la lista de lo que no salió perfecto.
- Pruebas: `tests/test_duplicados.py` (35) y `tests/pruebas_rawflow.py` (65 casos numerados: del 26 al 32 la
  máquina virtual simulada; del 33 al 37, cerrar todo, el modo de bajo consumo y Windows que se apaga; del 38
  al 44, el candado de Imagen (la 38 repite lo de JUTIAPA); del 45 al 48, el doble clic; del 49 al 52,
  arrastrar carpetas; la 53, una final borrada a mano; la 54, las carpetas 1-5 y los eventos de antes; la 55,
  el panel COMPROBADO; la 56, salir sin hilos vivos;
  del 57 al 60, la Selección IA; la 61, todo cerrado al abrir; la 62, las repetidas; la 63, cada persona con
  ella misma en las fotos de grupo y dos cámaras; la 64, no tirar tomas buenas; la 65, volver a buscar caras); la compilación no sigue si alguna falla.

## Eventos grandes: Imagen sube mientras DxO trabaja (automático)
Con 60 fotos o más, cada tanda de fotos que DxO ya terminó (1/5 del evento, mínimo 30) sube a **Imagen** en su
proyecto («Tanda N <evento>») mientras DxO sigue: la subida usa la red, no la GPU. Al terminar DxO solo queda
descargar las ediciones, devolverlo todo a `2 DNGs` y exportar con Bridge de una vez. Con 480 fotos ahorra la
subida casi entera (≈40 min a 12 MB/s). Las carpetas finales quedan igual que sin tandas.
- Si algo falla, el reintento solo procesa lo que falta: nada que Imagen ya editó se vuelve a mandar (no se cobra dos
  veces) y nunca se crea un proyecto repetido. Si DxO quedó a medias, el reintento empieza por DxO.
- `RAWFLOW_TANDAS=0` las desactiva.

## Retouch4me: paso 4 (motor directo, sin ventana)
RawFlow lee el preajuste **CINEMA** de Arams (hoy: Heal 58 · Stray Hairs 100 · Mattifier 10 ·
Dodge Burn 20 · Portrait Volumes 30) y retoca con el **mismo motor** que usa Arams por dentro
(`rawflow/retouch_engine.py` + `rawflow/r4m_worker.js`, que corre con el propio ejecutable de Arams
en modo Node). El resultado es idéntico píxel a píxel a exportar desde Arams (JPEG 100 %), pero sin
abrir su ventana, sin crear ni borrar proyectos, sin vistas previas y sin OCR ni clics: no usa la pantalla.
Cada foto aparece entera en «Fotos finales» al terminarla; si algo se corta, al reintentar solo se hacen
las que faltan. Si cambias CINEMA en Arams, RawFlow usa lo nuevo en el siguiente evento.

El tiempo lo marca la tarjeta gráfica (al 100 %): con CINEMA, en un MacBook Air M5 en frío ≈48 s por foto
(Stray Hairs ≈37 s); tras horas de trabajo el Air, sin ventilador, se calienta y baja a ≈60-75 s (Stray Hairs
50-60 s). Los otros cuatro dependen de las caras: un primer plano ≈3 s, una persona ≈7 s, un grupo grande ≈20 s.
Enchufado y con el Mac fresco (base con ventilador, superficie dura, tapa abierta) va mucho más rápido.

Si el preajuste usa algo que el motor directo no reproduce igual (máscaras, búsqueda de caras, ajustes por
género, LUT, plugins demo o no instalados), RawFlow usa la ventana de Arams como antes (`arams_ui.py`).

## Imagen abre en «Inicio» (Windows, 4.25)

La app de Imagen ahora abre en su pantalla «Inicio» y el OCR de Windows a veces no lee «Proyectos» en la barra
lateral: el paso 4 se paraba con «Imagen no muestra su pantalla principal («Proyectos»)». Ahora, si no lo lee, lo
encuentra por su sitio (entre «Perfiles de IA» y «Social Spotlight»).

- La letra pequeña («Bodas», 12 px) y la blanca sobre rojo («Explorar», «Siguiente») a veces no se leían: cada espera
  alterna ahora la lectura normal con una ampliada ×2.
- El asistente nuevo, al cerrarlo, pregunta «Proyecto aún no creado · Cancelar / Salir ahora». RawFlow pulsaba
  «Cancelar», el asistente se quedaba abierto y cada reintento fallaba («No apareció «Explorar»»): ahora pulsa
  «Salir ahora».
- Cerrar las apps de fondo: un proceso que no deja mirarse (ASUS DriverHub) ya no corta el barrido entero.
- Claude se queda abierto (y lo que usa por dentro) al empezar un evento, para poder vigilarlo y arreglar fallos.
- El nombre del proyecto se escribe clicando dentro de su casilla y se comprueba (una vez se creó como «2 DNGs»).
- Cada vez que algo no aparece en pantalla se guarda una captura en «diagnostico» y el registro dice cuál es.

## Rendimiento, fallos y datos reales (30-nov-2026)

Revisión a partir de `fallos.log`, `tiempos.csv` y medidas del pintado (sin ventanas, con el evento de 838 fotos en marcha).

- **Fallos que estaban pasando.** La consola de Windows escribe en su página de códigos (850 en español) y Python 3.15
  la leía como UTF-8: «GUID de plan de energía» o «INFORMACIÓN: no hay tareas» hacían fallar la lectura **cada 30 s**
  (105 veces en un día) y el aviso del plan «Ahorro de energía» no podía salir nunca → `core.TEXT` en todas esas
  lecturas (powercfg, tasklist, schtasks, PowerShell, nvidia-smi). El doble clic en **Luminar** fallaba (`KeyError: 5`):
  quedaba apagado en la memoria, encendido en pantalla y sin guardarse; además, apagado seguía sumando su tiempo al
  total. Un fallo **después del último paso** (revisión final, cerrar apps) señalaba un «paso 8» que no existe y la
  pantalla de proceso se quedaba puesta para siempre: ahora es del último paso y la pantalla se cierra pase lo que pase.
- **Pantalla de proceso.** Cada fotograma repinta solo lo que se mueve (≈9 % de la pantalla) y los paneles «EN MARCHA»
  y «PROBLEMAS» van en la capa guardada (antes se escribían enteros 30 veces por segundo). Medido a 1920×1080:
  de ≈4,3 a ≈1,2 ms por fotograma; por eso en Windows va a **60 fps gastando menos que antes a 30** (vuelve sola a 30
  si el equipo va muy cargado). La prueba 101 comprueba, píxel a píxel, que pintar así deja la pantalla idéntica a
  pintarla entera. `RAWFLOW_PINTAR_TODO=1` vuelve al pintado entero.
- **Animaciones.** Las dibujadas a mano avanzan con el reloj (no contando vueltas del temporizador) y sus
  temporizadores son de precisión en Windows (`anim.frame_timer`): el brillo de Empezar, el pulso de «Conecta una
  memoria», las pastillas y los iconos de los pasos ya no dan tironcitos. La barra pasa de «trabajando» a «con avance»
  con un fundido; las rayas de «Suelta para añadir» ya no saltan cada 0,4 s; y nada se anima oculto durante el evento.
- **Datos reales.** Estimaciones comparadas con lo que tardó cada paso en este PC (22 pasos de eventos de 30+ fotos):
  error medio del 58 % al 13 %. La subida a Imagen ya no se cuenta dos veces en Windows; mover dentro del mismo disco
  no «tarda» ni infla la velocidad de la tarjeta (37-41 MB/s reales, no 47); la Selección IA usa lo medido más la
  pausa de «Fotos malas»; un evento raro (Retouch4me con DaVinci abierto) no arrastra la estimación; el punto de
  partida de Windows son eventos enteros de este PC. Al pasar el ratón por un tiempo se ve de dónde sale («medido 4
  veces en este equipo; la última: 838 fotos en 38:11»). «Fecha» es el día de las **tomas** (EXIF), no el del archivo.
  Luminar sale con su nombre en «EN MARCHA». Las pruebas ya no pueden escribir en el `tiempos.csv` de verdad.
- Pruebas nuevas: 97 (consola en español), 98 (Luminar), 99 (fallo tras el último paso), 100 (estimaciones) y 101.

## Botones y textos sin saltos (4.27)

Revisado con fotogramas a escala 150 %: la línea de estado parpadeaba con cada cambio seguido («Analizando… 3
fotos», «… 4 fotos»: cada uno volvía a empezar el fundido) → solo el primero de una racha entra con fundido. Los
números de «Para procesar» bailaban de lado al contar, «102.2 MB» salía cortado y todo saltaba hacia abajo al
quitar la etiqueta de formato → cada número tiene su ancho reservado y la fila de etiquetas guarda su alto. La onda
de Empezar era un círculo de borde duro que barría el botón y tapaba el texto → onda suave que se apaga. El brillo de
Empezar se apagaba de golpe al cambiar de ventana → se desvanece.

## Memorias más rápidas y aviso de retirarla (4.26, Windows)

- **Detectar la memoria**: Windows avisa al ponerla (WM_DEVICECHANGE) y RawFlow mira al instante y cada 0,25 s
  unos segundos (antes, la siguiente vuelta de 0,8 s). Las horas de cada toma se leen con 8 hilos: la tarjeta de
  681 fotos, 7,4 s → 2,5 s.
- **Aviso «Ya puedes retirar la memoria»**: en Windows se iba a los 4 s. Ahora vigila el dispositivo USB expulsado
  (`core.win_device_id` antes de expulsar + `core.win_devnode`: sigue «en espera», problema 47, hasta
  desenchufarlo) y se queda hasta que la quitas. Un lector que solo suelta la tarjeta no avisa al sacarla: ahí
  el aviso dura 9 s.
- **Mover**: la tarjeta manda (≈75 MB/s medidos); mientras se lee una foto otro hilo cierra la anterior (fsync y
  comprobación) y las originales se borran al final de cada memoria, solo si su copia quedó completa.
- **Animaciones**: al quitar la última memoria, su tarjeta se iba de golpe (la lista se ocultaba antes de que se
  encogiera); ahora sale encogiéndose y «Conecta una memoria» entra con un fundido. Una memoria quitada mientras
  aún entraba sale desde donde estaba (`anim.slide_out` para la entrada). «Memoria retirada»: el borde pasa a verde
  y la palomita se dibuja. Comprobado con fotogramas de una memoria simulada.
- **Estimaciones**: Imagen y Bridge en Windows no guardaban su tiempo real (Imagen salía 1 h 13 y tardó 14 min);
  ahora sí, y la Selección IA usa lo medido (435 fotos en 19 s). Luminar compara sus fotos con varios hilos
  (411: 68 s → 15 s).

## Luminar con cientos de fotos (4.25)

Con 411 fotos, el paso 6 fallaba tres veces («Luminar no seleccionó las 411 fotos para exportar»): tras pegar el
ajuste, el menú Exportar sale vacío o gris unos segundos, y el OCR leía «41 seleccionadas». Ahora espera al menú
(hasta 0,15 s por foto, mín. 20 s, leyendo también ×2), cuenta como n un número con una cifra comida o partido
(solo con 3+ cifras; la exportación comprueba luego que salen las n) y el registro dice lo que leyó.

## Selección IA más estricta (4.25)

Pedido del usuario: «dejó tomas quemadas, con ojos cerrados o borrosas». Ahora se apartan también A SOLAS (sin otra
toma igual con la que comparar):

- **ojos cerrados del todo** (los dos ojos; a medio cerrar o sonriendo, no; dos caras pegadas —beso, baile—, no);
- **movida o desenfocada**: ninguna cara nítida (por debajo del 2,8 % de la nitidez mediana de las caras del evento);
- **quemada**: sin ninguna cara y casi toda blanca (con la cara bien expuesta, el blanco es el cielo y se queda).

Calibrado mirando cada cara ampliada en 6 eventos reales. Lo apartado sigue en «Fotos malas» y se recupera con un clic.

## Interfaz más pulida y tiempos reales en Windows (4.24)

- Las pastillas de los pasos ya no cortan el texto con la ventana estrecha, y cada paso tiene su icono (Luminar lo
  tenía mal y CineSlide no tenía).
- Los tiempos cambian con un fundido corto; la pantalla de proceso va a 30 fps (y en ahorro, el cambio de paso
  igual se ve fluido) y ya no crea una imagen de pantalla completa en cada fotograma.
- **Estimación en Windows con lo medido en el PC**, no en el Mac: 612 fotos marcaban ≈14 h 30 y son ≈6 h 15
  (Retouch4me ≈16,5 s/foto con 3 motores; DxO ≈4 s/foto). Si lo medido va más rápido que el punto de partida, manda
  lo medido.
- Luminar: al acabar de exportar espera solo hasta que los archivos dejan de crecer (antes, 3 s fijos).
- Medido: 4 motores de Retouch4me no van más rápido que 3 (la tarjeta ya va al tope), y hacer Retouch4me a la vez
  que Bridge exporta no ahorra tiempo (Bridge exporta a ~0,8 s/foto). Se queda como estaba. (23-dic: sí tardó
  más en la última boda, 22 min con 682 fotos; ver «Adelantar Retouch4me» en la 5.42, apagado hasta medirlo.)

## Luminar: paso 6 (Windows, 4.23)

Después de Retouch4me, Luminar Neo da el toque final con tu preajuste **«CINEMA AJUSTE»** (Mis preajustes), como en
el video «PASO 5 LUMINAR»:

1. catálogo **nuevo** para el evento en `Imágenes\Catálogos Luminar RawFlow\<evento>` (nunca se mezclan eventos);
2. añade la carpeta **«4 Fotos finales»**;
3. aplica «CINEMA AJUSTE» a una foto, **Copiar ajustes** y **Pegar ajustes** a todas;
4. exporta en **JPEG al 100 %** a **«5 Fotos finales Luminar»** (mismos nombres: 1.jpg, 2.jpg…);
5. comprueba que **cada foto cambió** respecto a la de Retouch4me (si el ajuste no se pegó, reintenta) y cierra Luminar.

CineSlide hace la presentación con esas fotos (carpeta **«6 Presentación de fotos»**; los eventos de antes con
«5 Presentación de fotos» se renombran solos). Si Luminar falla del todo, el evento termina igual, con aviso, y se
entregan las de Retouch4me. Se desactiva con doble clic en su paso, como los demás. Luminar se maneja leyendo la
pantalla (no tiene línea de comandos): mientras trabaja, mejor no tocar el ratón (RawFlow ya cierra las demás apps).
Medido: 5 fotos en ≈80 s (abrir Luminar y el catálogo ≈60 s; exportar ≈3 s por foto).

## DxO: procesado automático con CINEMA
Con la casilla **«Procesar con CINEMA»** marcada, al terminar de mover RawFlow
manda todas las fotos a **DxO PureRAW** y las procesa **solas** con tu preajuste
**CINEMA**, sin abrir ventanas ni hacer clics. Los DNG quedan en:

    Escritorio/Quinceaños/Original/   ← RAW originales
    Escritorio/Quinceaños/DNGs/       ← DSC01592-DxO_DeepPRIME XD3.dng …

RawFlow muestra el avance («DxO procesando con CINEMA: 120 / 480 · quedan ~25 min»).
Si vuelves a pulsar **Procesar en DxO**, solo manda las fotos que aún no tienen DNG.

Cómo lo logra: usa el modo de procesado del plugin de Lightroom de PureRAW, que
siempre aplica el **primer** preajuste de la lista. Antes de cada envío RawFlow deja
CINEMA de primero y con salida a la carpeta `DNGs` del evento. La primera vez guarda una copia
de tus preajustes en `ProcessingPresets.backup-antes-de-RawFlow.json`, en la misma
carpeta de PureRAW (`~/Library/DxO_Labs/DxO PureRAW 6/`).
Si cambias ajustes dentro de CINEMA en PureRAW (ruido, ópticas…), RawFlow los respeta.
Con una cámara u objetivo nuevo, PureRAW pide descargar su **módulo óptico** («Módulos ópticos DxO»):
RawFlow lo ve y pulsa «Guardar» solo (lo que propone PureRAW), así no se queda parado en 0 fotos.
PureRAW puede mostrar un aviso «¡Listo!» la primera vez; marca «No mostrar de nuevo».

Detecta automáticamente **DxO PureRAW** (preferido) o **DxO PhotoLab**. Si no lo
encuentra, usa **Elegir DxO** arriba a la derecha (en Windows elige el `.exe`,
normalmente en `C:\Program Files\DxO\...`).

## Permisos (Mac)
La primera vez que abres RawFlow.app aparece **Permisos** (también en el botón de arriba).
Pulsa **Pedir todos** y acepta cada aviso de macOS: carpetas Documentos, Descargas,
Escritorio e Imágenes, memorias externas y **controlar UTM**. Opcional: **Acceso total al
disco** (botón «Abrir Ajustes», añade RawFlow). macOS los recuerda; solo vuelve a
preguntar si se recompila la app.

## Instalar máquina virtual (solo Mac, sin clics)
El botón **Instalar máquina virtual** instala Windows completo en UTM de una vez:
1. Busca la ISO de Windows en Documentos, Descargas o Escritorio (prefiere Windows 11 ARM,
   que va nativo). Si no hay, el botón **Descargar Windows 11 ARM** abre la página de Microsoft.
2. Prepara un CD de respuestas con los drivers de UTM y un `Autounattend.xml`: idioma de la ISO,
   teclado igual al del Mac, Windows 11 Pro, disco entero, cuenta local (por defecto «Alejandro»,
   sin contraseña), sin pedir internet, privacidad al mínimo e instala los drivers al entrar.
3. Crea la VM (8 GB, 4 núcleos, 64 GB), la arranca y pulsa sola «Press any key».
4. Espera a que Windows arranque con drivers e internet (≈10–20 min en ARM).
5. **Windows limpio** (`vm_programas.debloat`): quita las apps de reclamo (Xbox, Outlook, Teams, noticias, el
   tiempo y los widgets, juegos, Clipchamp, Copilot, OneDrive…) para todos los usuarios y para los que se creen
   después, e impide que Windows las vuelva a meter. Se quedan Edge, la Tienda, Fotos, el Reproductor multimedia,
   Paint, Recortes, Bloc de notas, Calculadora, Terminal, Seguridad y los códecs de imagen y vídeo. Edge sin
   bienvenida, traductor, Copilot ni barra lateral, y sin reabrir pestañas viejas.
6. Instala en silencio lo que haya en `Instaladores/WINDOWS/Programas para Windows` y RawFlow (todo local, por la red interna
   de la VM; el tipo de instalador se reconoce solo: NSIS, Inno, WiX, MSI…).
7. **Escritorio y barra**: solo RawFlow, Imagen AI, DxO PureRAW, Retouch4me Arams y CineSlide (sin buscador, vista
   de tareas, widgets ni Copilot). El menú Inicio, igual.
8. **Inicio de sesión guiado, una cosa cada vez**: un aviso grande abajo en la ventana de Windows dice qué hacer.
   Si el instalador de DxO no está aún en «Instaladores», se abre UNA sola página (la tienda de DxO): inicias sesión
   y pulsas «Download»; RawFlow lo instala solo y lo guarda en el Mac (la próxima vez ya no se pide). Después se abre
   cada programa que pide cuenta (DxO PureRAW, Retouch4me Arams, Imagen AI), de uno en uno: al cerrar su ventana se
   abre el siguiente.
9. Reinicia Windows (la barra queda fija) y guarda la máquina como **«RawFlow Windows (base)»**.
La próxima vez, el botón **copia la base en segundos** (con las sesiones ya iniciadas), pone al día RawFlow, deja
Windows limpio y ordenado, e instala y pide solo lo que se haya añadido a «Instaladores» después.
Puedes ocultar la ventana: la instalación sigue sola. Windows queda sin activar.
Por línea de órdenes: `.venv/bin/python -m rawflow.vm_programas instalar|limpiar|ordenar|detectar|compilar`.

## Crear máquina virtual a mano (solo Mac)
El botón **Crear VM** (arriba a la derecha) busca ISOs en Documentos,
Descargas y Escritorio, detecta el sistema (Windows/Linux, x64/ARM), propone memoria,
núcleos y disco para tu Mac, crea la VM en **UTM** y la arranca hasta el instalador.
- Las ISO x64 van **emuladas** en Mac con Apple Silicon (lentas); las ARM64, nativas.
- Hay que tener UTM instalado y las demás VMs apagadas (UTM se reinicia un momento).
- La primera vez macOS pide permiso para que RawFlow controle UTM: acéptalo.
- Si sale «Press any key to boot from CD», haz clic en la VM y pulsa una tecla.

## Prueba con memoria falsa (4.18)
Para probar un evento de punta a punta sin una memoria de verdad: una imagen de disco FAT32 que RawFlow trata como
memoria, y la RawFlow instalada abierta con estas variables (solo valen para ese arranque; **no cambian tus ajustes**):

    hdiutil create -size 128m -fs "MS-DOS FAT32" -volname PRUEBA_SD tarjeta.dmg   # y copiar RAW a DCIM/100XXXXX/
    open --env RAWFLOW_SIMULAR_USB=PRUEBA_SD --env "RAWFLOW_EVENTO=PRUEBA RawFlow 2 fotos" \
         --env RAWFLOW_AUTOEJECUTAR=1 --env RAWFLOW_PASOS=todos -a /Applications/RawFlow.app
    hdiutil attach tarjeta.dmg        # = meter la memoria: RawFlow la ve y empieza sola

- `RAWFLOW_SIMULAR_USB`: la imagen de disco con ese nombre cuenta como memoria (las demás .dmg/.iso, no).
- `RAWFLOW_EVENTO`: nombre del evento. `RAWFLOW_AUTOEJECUTAR=1`: empieza sola al meter la memoria.
- `RAWFLOW_PASOS=todos`: los 6 pasos encendidos (sin tocar los que tengas apagados con doble clic).
- La ventana dice «RawFlow · PRUEBA». Para volver a lo normal, cerrar RawFlow y abrirla como siempre.

## Crear una app instalable
- **Windows:** ejecuta `windows\build_windows.bat` → `dist\RawFlow\RawFlow.exe`
- **Mac:** ejecuta `./build_mac.sh` → `dist/RawFlow.app`

Hay que compilar en cada sistema (el .exe se genera en Windows, la .app en Mac).

## Estructura
- `rawflow/core.py` — detección de unidades, escaneo, copia, DxO (sin interfaz)
- `rawflow/app.py` — ventana principal y hilos de trabajo
- `rawflow/widgets.py` — tarjetas, barra de progreso, icono
- `rawflow/theme.py` — colores y estilos
- `rawflow/vm.py` — creación de máquinas virtuales en UTM (sin interfaz)
- `rawflow/vm_auto.py` — instalación desatendida de Windows (Autounattend + drivers UTM)
- `rawflow/vm_dialog.py` — diálogos «Crear VM» e «Instalar máquina virtual»
