# RawFlow · 400 mejoras propuestas (20-dic-2026)

Son propuestas, no trabajo hecho. Salen de lo visto hoy en el código, en la pantalla de proceso y en el evento
«Boda - 19 dic 2026». No comprobé una por una contra todo el código: alguna puede existir ya en parte.
Las marcadas con ★ son las que yo haría primero.

**Estado (20-dic-2026):** 69 hechas, 55 ya estaban, 129 en parte ya estaban (falta el resto), 9 descartadas, 138 pendientes. Cada hecha tiene su prueba `m400_*` en tests/pruebas_rawflow.py.

## A. Animaciones e interfaz (100)

### Pantalla de proceso
1. ★ Fundido del renglón de estado al cambiar («Imagen AI…» → «Bridge exportando…»): hoy salta. — **hecha**
2. ★ El nombre grande cambia con un deslizamiento corto al pasar de «Imagen AI» a «Adobe Bridge». — **hecha**
3. El icono del anillo cambia al de Bridge mientras exporta Bridge (hoy sigue la varita de Imagen). — **hecha**
4. El anillo del paso se llena con el avance real del paso, no solo gira. — **ya estaba**
5. Al completar un paso, el anillo se cierra y se convierte en una palomita antes de pasar al siguiente. — **pendiente: animación nueva, no hecha aún**
6. La barra del paso en marcha avanza de forma continua entre foto y foto (interpolando al ritmo medido). — **en parte ya estaba: el avance visible sigue al real con suavidad (runscreen _frac); no interpola al ritmo medido — pendiente lo que falta**
7. Marca fina en la barra del paso donde la estimación decía que debía ir a esta hora. — **hecha**
8. El segundo renglón «faltan X» se funde al cambiar de valor en vez de saltar. — **en parte ya estaba: «faltan» de la cabecera sube y entra; el renglón bajo la barra salta — pendiente lo que falta**
9. La pastilla «43 fotos/min» late una vez cuando el ritmo cambia más de un 10 %. — **hecha**
10. La pastilla de velocidad cambia a ámbar con transición suave si el ritmo cae bajo la mitad de lo normal. — **hecha**
11. La miniatura «última foto» entra con fundido cruzado y un zoom de 2 %. — **en parte ya estaba: fundido cruzado de 0,4 s en la miniatura; sin zoom del 2 % — pendiente lo que falta**
12. Tira de las 5 últimas fotos terminadas bajo la miniatura, deslizándose a la izquierda. — **pendiente: animación nueva, no hecha aún**
13. Antes/después en la miniatura al pasar de Imagen a Retouch4me (media foto cada versión, 1 s). — **pendiente: animación nueva, no hecha aún**
14. El recuadro «EN VIVO» parpadea suave en su punto rojo, a 1 Hz, sin mover nada más. — **hecha**
15. Las cifras de CPU/GPU/RAM ruedan en vez de saltar (cifras de igual ancho ya puestas). — **pendiente: animación nueva, no hecha aún**
16. Mini-gráfica de 60 s de CPU y GPU dentro de «EN MARCHA». — **pendiente: animación nueva, no hecha aún**
17. El recuadro «PROBLEMAS» se despliega con altura animada al entrar el primer aviso. — **pendiente: animación nueva, no hecha aún**
18. Cada aviso nuevo entra desde la derecha; los viejos bajan 1 renglón con easing. — **pendiente: animación nueva, no hecha aún**
19. Al resolverse un aviso (reintento que salió bien) se tacha y se desvanece en 2 s. — **pendiente: animación nueva, no hecha aún**
20. Cabecera: «termina ≈ 7:49 PM» resalta 1 s cuando la hora cambia más de 2 min. — **hecha**
21. Cuando el total restante baja de 10 min, cuenta atrás con minutos y segundos. — **hecha**
22. Transición entre pasos: el número gigante sale hacia arriba y el nuevo entra desde abajo. — **en parte ya estaba: las cifras ruedan dentro de un paso; entre pasos, fundido — pendiente lo que falta**
23. El color de fondo de cada paso entra desde la barra de ese paso (onda radial corta). — **en parte ya estaba: el tinte del paso se funde en 0,8 s; sin onda radial — pendiente lo que falta**
24. Brillo del fondo más lento en modo ahorro en vez de congelado. — **hecha**
25. En modo ahorro (1 fps), fundido de 300 ms cuando cambia el número grande. — **pendiente: animación nueva, no hecha aún**
26. Confeti final con colores del tinte del último paso y caída con gravedad real. — **en parte ya estaba: confeti con gravedad; colores fijos — pendiente lo que falta**
27. Pantalla final: las 8 barras se iluminan en cascada de izquierda a derecha. — **hecha**
28. Pantalla final: cuenta ascendente de «fotos finales» con desaceleración al llegar. — **ya estaba (runscreen.py:2031 cuenta hasta las fotos finales frenando (1,1 s))**
29. Pantalla final: resumen de tiempos por paso que entra renglón a renglón. — **descartada: los tiempos de cada paso ya se ven bajo sus barras en la pantalla final; un resumen aparte los repetiría**
30. Pantalla de error: vibración horizontal corta del título, una sola vez. — **hecha**
31. Pantalla de error: la barra del paso fallido late en rojo 3 veces y queda fija. — **hecha**
32. Botón «Parar»: el anillo de «mantener pulsado» se llena con easing y vibra al completarse. — **en parte ya estaba: el anillo de «mantener» se llena lineal; sin easing ni vibración — pendiente lo que falta**
33. Botón «Apagar monitores»: icono que se atenúa en 400 ms antes de apagar. — **hecha**
34. Aviso «se encienden al tocar cualquier tecla» 2 s antes de apagar, con cuenta 3-2-1. — **hecha**
35. Al encenderse los monitores, la pantalla de proceso entra con fundido de 250 ms. — **hecha**
36. Paso desactivado: rayas diagonales que se desplazan muy despacio. — **en parte ya estaba: paso desactivado con borde discontinuo quieto — pendiente lo que falta**
37. Paso saltado («ya estaba hecho»): palomita gris en vez de verde, con entrada propia. — **hecha**
38. Cuando un paso va tarde, su tiempo cambia a ámbar con subrayado que se dibuja. — **ya estaba (runscreen.set_late: barra en ámbar si va tarde)**
39. Reintento en curso: insignia «intento 2 de 4» con giro, junto al nombre del paso. — **hecha (franja «intento 2 de 3», sin giro)**
40. Al retomar un evento: banda «retomado: 112 ya hechas» que se desliza y se va. — **hecha (paso desde el que sigue; sin el número de fotos)**

### Ventana principal
41. ★ Botón «Empezar»: transición de deshabilitado a listo con relleno de color de izquierda a derecha. — **hecha**
42. «Empezar»: pulsación con escala 0,97 y rebote corto. — **en parte ya estaba: onda al pulsar «Empezar»; sin escala 0,97 — pendiente lo que falta**
43. Campo del nombre del evento: borde que se ilumina siguiendo el foco. — **en parte ya estaba: el borde se pone lima al enfocar, sin animar — pendiente lo que falta**
44. Botones «Boda» y «XV años»: el elegido crece 2 % y el otro se atenúa. — **en parte ya estaba: la pieza lima se desliza; el elegido no crece — pendiente lo que falta**
45. El icono de Boda/XV hace su salto solo al elegirlo, no al pasar el ratón. — **ya estaba (app.py:3588 el icono salta solo al elegirlo)**
46. Muro de fotos del fondo: paralaje muy leve con el ratón (2-3 px). — **descartada: el paralaje del muro se quitó a petición tuya (muro.py:455)**
47. Muro de fotos: cada foto entra con fundido escalonado al abrir. — **ya estaba (muro.py:520 cada foto entra fundida (0,35 s))**
48. Muro de fotos: cambia una foto cada 20 s con fundido cruzado. — **pendiente: animación nueva, no hecha aún**
49. Tarjeta central: sombra que crece al pasar el ratón. — **pendiente: animación nueva, no hecha aún**
50. Pastilla «Todo listo»: palomita que se dibuja al pasar a verde. — **hecha**
51. Pastilla de estado en ámbar: onda suave cada 4 s mientras falte algo. — **pendiente: animación nueva, no hecha aún**
52. Engranaje de ajustes: gira 60° al abrir y vuelve al cerrar. — **hecha**
53. Panel de ajustes: entra deslizando desde la derecha con el fondo oscureciéndose. — **en parte ya estaba: el menú ⚙ baja 8 px con fundido; no entra por la derecha — pendiente lo que falta**
54. Interruptores de ajustes: la palanca arrastra un halo del color de acento. — **pendiente: animación nueva, no hecha aún**
55. Lista de pasos del evento: al desactivar uno, se pliega con altura animada. — **pendiente: animación nueva, no hecha aún**
56. Al detectar una memoria: tarjeta que sube desde abajo con el icono de la tarjeta. — **en parte ya estaba: la tarjeta crece con fundido y ondas; no sube desde abajo — pendiente lo que falta**
57. Cuenta de fotos de la memoria: sube rodando mientras se analiza. — **en parte ya estaba: la cuenta sube al terminar de analizar, no durante — pendiente lo que falta**
58. Barra de espacio en disco: se llena al abrir y cambia de color según lo libre. — **en parte ya estaba: el texto del disco cambia de color; sin barra — pendiente lo que falta**
59. Cuenta atrás del autoarranque: anillo que se vacía alrededor del botón. — **pendiente: animación nueva, no hecha aún**
60. «Reintentar desde el paso N»: el botón entra con un destello de una pasada. — **ya estaba (app.py:4960 brillo sobre «Reintentar» al aparecer)**
61. Estimación «termina a las…»: fundido al recalcular, no salto. — **en parte ya estaba: el total se funde; el pie «termina…» cambia de golpe — pendiente lo que falta**
62. Panel de tiempos: cada fila aparece con retardo de 30 ms sobre la anterior. — **en parte ya estaba: chips escalonadas 40 ms; las filas de tiempos no — pendiente lo que falta**
63. Información al pasar el ratón: aparece con fundido de 120 ms y sin retardo al cambiar de control. — **pendiente: animación nueva, no hecha aún**
64. Avisos emergentes: barra fina que se vacía indicando cuánto falta para irse. — **ya estaba (ux.py:239 aviso con línea fina que se vacía)**
65. Avisos apilados: los de abajo se comprimen al entrar uno nuevo. — **en parte ya estaba: los avisos bajan al irse uno; no se comprimen — pendiente lo que falta**
66. Icono de problemas (abajo a la derecha): contador que salta al sumar uno. — **hecha**
67. Diálogo de problemas: filas con fundido escalonado y resaltado de la nueva. — **pendiente: animación nueva, no hecha aún**
68. Diálogo «Fotos malas»: miniaturas con carga progresiva (borrosa → nítida). — **en parte ya estaba: miniaturas con fundido; no de borrosa a nítida — pendiente lo que falta**
69. «Fotos malas»: al rescatar una foto, vuela hacia la pila de «buenas». — **pendiente: animación nueva, no hecha aún**
70. «Fotos malas»: comparación con su gemela con cortinilla deslizante. — **en parte ya estaba: cortinilla solo en Antes/Después — pendiente lo que falta**
71. Historial: gráfica de tiempos por evento que se dibuja de izquierda a derecha. — **pendiente: animación nueva, no hecha aún**
72. Barra de título propia: botones — ▢ ✕ con fondo que entra desde el centro. — **pendiente: animación nueva, no hecha aún**
73. Maximizar/restaurar: fundido corto del contenido para tapar el salto de Windows. — **pendiente: animación nueva, no hecha aún**
74. Arrastrar una carpeta sobre la ventana: borde punteado que «camina». — **ya estaba (widgets.py:1363 borde a rayas que avanza al arrastrar)**
75. Soltar la carpeta: onda desde el punto donde se soltó. — **pendiente: animación nueva, no hecha aún**
76. Cambio de tema de evento (Boda/XV): el color de acento cambia con transición global de 400 ms. — **pendiente: animación nueva, no hecha aún**
77. Novedades de versión: cada línea entra una a una con su viñeta. — **pendiente: animación nueva, no hecha aún**
78. Actualización disponible: pastilla que respira, sin tapar nada. — **en parte ya estaba: entra con fundido de 400 ms; no respira — pendiente lo que falta**
79. Descarga de la actualización: barra con velocidad y tiempo, como la del evento. — **en parte ya estaba: «Descargando… N %» con barra; sin velocidad ni tiempo — pendiente lo que falta**
80. Tour inicial: foco circular que viaja de un control al siguiente. — **pendiente: animación nueva, no hecha aún**

### Sistema y detalles
81. ★ Una sola tabla de duraciones y curvas (rápida 120, normal 220, lenta 380 ms) usada en todo. — **ya estaba (anim.py: ENTER/EXIT/MOVE)**
82. Curva de entrada distinta de la de salida en todo (salir más rápido que entrar). — **ya estaba (anim.py:19 entrar 220 ms OutCubic, salir 160 ms InCubic)**
83. Respetar «reducir movimiento» de Windows en todas las animaciones nuevas. — **ya estaba (theme.py:167 «reducir movimiento» de Windows respetado (reduce_motion))**
84. Con batería, bajar a 30 fps las animaciones de la ventana principal. — **en parte ya estaba: con batería ≤20 fps en muro y pantalla del Mac; el resto no — pendiente lo que falta**
85. Pausar todas las animaciones cuando la ventana está minimizada o tapada. — **ya estaba (muro.py:427 + anim.py:681 se paran minimizada o sin foco)**
86. Iconos de pasos con trazo que se dibuja al aparecer. — **pendiente: animación nueva, no hecha aún**
87. Iconos de programas (DxO, Imagen…) a color cuando se detectan, gris si faltan. — **en parte ya estaba: solo Imagen lleva icono verde/rojo — pendiente lo que falta**
88. Estados de foco con teclado visibles y animados (anillo de 2 px). — **en parte ya estaba: anillo de foco de 2 px con Tab; sin animar — pendiente lo que falta**
89. Botones secundarios: subrayado que crece desde el centro al pasar el ratón. — **pendiente: animación nueva, no hecha aún**
90. Degradado del botón principal que se desplaza 8 % con el ratón. — **pendiente: animación nueva, no hecha aún**
91. Sombras coherentes: tres niveles fijos en vez de valores sueltos. — **pendiente: animación nueva, no hecha aún**
92. Radios coherentes: tres radios fijos (botón, tarjeta, diálogo). — **en parte ya estaba: R_CARD/R_BTN/R_CHIP/R_INPUT existen; quedan radios sueltos — pendiente lo que falta**
93. Esqueletos de carga (bloques grises animados) mientras se analiza una memoria. — **en parte ya estaba: brillo que cruza la tarjeta al analizar; sin esqueletos — pendiente lo que falta**
94. Barras de desplazamiento finas que aparecen al mover y se van solas. — **en parte ya estaba: barras de 8 px siempre visibles — pendiente lo que falta**
95. Listas largas: inercia suave al soltar la rueda. — **pendiente: animación nueva, no hecha aún**
96. Cursor de espera propio (anillo de RawFlow) en operaciones de más de 400 ms. — **pendiente: animación nueva, no hecha aún**
97. Sonido corto opcional al terminar bien y otro al fallar. — **ya estaba (ux.chime, ⚙ «Sonido al terminar»)**
98. Notificación de Windows al terminar con miniatura de una foto final. — **ya estaba (app.py:4918 notificación con miniatura de una foto final)**
99. Icono de la barra de tareas con el avance del evento (barra verde, roja si falla). — **ya estaba (ux.py, ITaskbarList3)**
100. Miniatura de la barra de tareas con paso actual y tiempo restante. — **pendiente: animación nueva, no hecha aún**

## B. Datos reales y tiempos exactos (100)

### Estimaciones
101. ★ Mover: distinguir tarjeta, disco externo y mismo disco al estimar (hoy 14:34 estimado, 31 s real). — **hecha (D: es NVMe → ritmo de disco)**
102. ★ Al retomar un paso, el ritmo se calcula solo con lo avanzado desde entonces (hecho en código, sin instalar). — **hecha (prueba nueva)**
103. Guardar la velocidad real por unidad de origen (letra + número de serie) y usarla la próxima vez. — **en parte ya estaba: tarjeta y disco ya se aprenden aparte (nº 101); no por letra y número de serie — pendiente lo que falta**
104. Estimar DxO según megapíxeles y cámara, no solo por número de fotos. — **pendiente: dato o comprobación nueva, no hecha aún**
105. Estimar DxO según el ISO medio (el ruido alarga DeepPRIME XD3). — **pendiente: dato o comprobación nueva, no hecha aún**
106. Estimar Imagen por separado: crear proyecto, subir, editar en la nube, descargar. — **en parte ya estaba: subida, nube y descarga se anotan aparte; la estimación usa el paso entero — pendiente lo que falta**
107. Estimar la subida a Imagen con la velocidad de red medida en los primeros 20 s. — **en parte ya estaba: los MB/s de la subida mueven la cuenta atrás (imagen_win.py:2104); no la estimación — pendiente lo que falta**
108. Guardar cuánto tarda la nube de Imagen por foto y por hora del día. — **en parte ya estaba: se anota la nube por foto («nube»); no por hora del día — pendiente lo que falta**
109. Estimar Bridge con megapíxeles y con el ritmo de los últimos 3 eventos. — **en parte ya estaba: ritmo de los 8 últimos eventos (timing.rate); sin megapíxeles — pendiente lo que falta**
110. Estimar Retouch4me según cuántos motores caben en la memoria de la tarjeta ahora mismo. — **en parte ya estaba: los motores salen de la memoria libre (retouch_engine.py:942); la estimación no lo usa — pendiente lo que falta**
111. Estimar Retouch4me según cuántas caras tiene cada foto (más caras, más lento). — **pendiente: dato o comprobación nueva, no hecha aún**
112. Estimar Luminar separando abrir, catálogo, aplicar y exportar. — **pendiente: dato o comprobación nueva, no hecha aún**
113. Estimar CineSlide según fotos y tema elegido. — **pendiente: dato o comprobación nueva, no hecha aún**
114. Estimar JPEGmini según megabytes, no fotos. — **descartada: la estimación se hace antes de que existan los JPEG finales; sus MB no se saben hasta el paso 8 (y hoy JPEGmini acierta un 14 %)**
115. Intervalo de confianza en cada estimación («14-17 min») cuando hay pocas mediciones. — **hecha**
116. Mostrar de cuántos eventos sale cada estimación. — **ya estaba (Estimator.basis: «medido N veces»)**
117. Descartar de la historia los pasos que tuvieron reintentos (inflan el ritmo). — **ya estaba (app: con reintentos no se aprende el tiempo)**
118. Descartar mediciones hechas mientras el equipo tenía otra carga fuerte. — **pendiente: dato o comprobación nueva, no hecha aún**
119. Ponderar más los eventos recientes (el equipo y las versiones cambian). — **ya estaba (timing.rate: mediana ponderada de los recientes)**
120. Recalcular la estimación total cada vez que acaba un paso, con el error visto hasta ahora. — **hecha (con la 121: cada paso que acaba corrige lo que falta)**
121. Corregir el resto del evento por la desviación real (si DxO fue +6 %, ajustar lo demás). — **hecha**
122. Tener en cuenta el límite de 65 W del procesador en pasos largos. — **en parte ya estaba: detecta y avisa del límite de 65 W (cpu_limite.py); no entra en la estimación — pendiente lo que falta**
123. Detectar la temperatura alta y avisar de que los tiempos serán más largos. — **en parte ya estaba: temperatura de la gráfica en vivo (metrics.py:57); sin aviso de tiempos — pendiente lo que falta**
124. Aprender el tiempo de arranque de cada programa (frío y caliente). — **en parte ya estaba: parte fija por fase; sin separar arranque en frío y en caliente — pendiente lo que falta**
125. Estimar por separado la primera foto de cada paso. — **en parte ya estaba: el ritmo deja fuera la primera foto (Pace); no se estima aparte — pendiente lo que falta**

### Lo que se enseña mientras corre
126. ★ Segundos por foto de los últimos 30 s junto al promedio del paso. — **hecha**
127. «Quedan» calculado con mediana móvil, no con la media desde el inicio. — **en parte ya estaba: ventana de las últimas 30 fotos + suavizado (Countdown), no mediana — pendiente lo que falta**
128. Hora exacta de fin por paso («Retouch4me acaba 7:33 PM»). — **hecha**
129. Tiempo real de cada paso ya hecho en la barra (hoy «—» en los retomados). — **hecha**
130. En pasos retomados, mostrar «112 de antes + 3 ahora». — **hecha (Retouch4me)**
131. MB/s reales de lectura y escritura en disco por paso. — **en parte ya estaba: MB/s solo en el paso 1 — pendiente lo que falta**
132. Uso de la tarjeta gráfica por programa, no solo el total. — **en parte ya estaba: procesador por programa; gráfica solo el total — pendiente lo que falta**
133. Memoria de la tarjeta usada por cada motor de Retouch4me. — **en parte ya estaba: memoria por motor solo en el diagnóstico de fallos — pendiente lo que falta**
134. Megabytes por foto producidos en cada paso. — **en parte ya estaba: solo el tamaño medio de los DNG — pendiente lo que falta**
135. Tamaño total del evento por carpeta, actualizado en vivo. — **en parte ya estaba: tamaño por carpeta solo en el reporte de soporte — pendiente lo que falta**
136. Espacio libre restante y para cuántas fotos más alcanza. — **hecha**
137. Subida a Imagen: MB enviados y totales, no solo el porcentaje. — **en parte ya estaba: en el Mac, MB enviados/totales; en Windows solo el % — pendiente lo que falta**
138. Imagen en la nube: posición en la cola si la app la muestra. — **pendiente: dato o comprobación nueva, no hecha aún**
139. Fotos de prueba que quedan en Imagen antes y después del evento, en pantalla. — **en parte ya estaba: el botón enseña las fotos de prueba que quedan; no antes/después del evento — pendiente lo que falta**
140. Bridge: nombre del archivo que exporta ahora. — **pendiente: dato o comprobación nueva, no hecha aún**
141. Retouch4me: qué filtro va aplicando (Heal, Dodge Burn…). — **en parte ya estaba: el filtro en curso solo en el diagnóstico — pendiente lo que falta**
142. Luminar: fase real (abriendo, catálogo, preajuste, exportando) con su tiempo. — **en parte ya estaba: las fases de Luminar van al registro; no a la pantalla — pendiente lo que falta**
143. CineSlide: fotogramas renderizados y totales. — **en parte ya estaba: CineSlide da su texto y su %; sin fotogramas — pendiente lo que falta**
144. JPEGmini: ahorro en MB acumulado en vivo. — **en parte ya estaba: JPEGmini cuenta fotos en vivo; el ahorro en MB solo al final — pendiente lo que falta**
145. Contador de reintentos del evento visible en la pantalla. — **hecha**
146. Tiempo perdido en reintentos, sumado y mostrado al final. — **hecha**
147. Tiempo que la persona tuvo el ratón ocupado (esperas de RawFlow) sumado. — **hecha**
148. Diferencia entre estimado y real por paso al terminar, en la pantalla final. — **ya estaba (app.py:971 barra estimado/real por paso y su diferencia al terminar)**
149. Fotos por minuto de todo el evento al final. — **hecha**
150. Costo en fotos de Imagen del evento al final. — **hecha**

### Registro y comprobaciones
151. ★ Cada reintento escribe su causa y los segundos que costó, en formato fijo. — **hecha**
152. Resumen al final del registro: pasos, tiempos, reintentos, avisos. — **hecha en parte (resumen: fotos, tiempo, fotos/min, reintentos)**
153. Registro por evento en su carpeta además del general. — **pendiente: dato o comprobación nueva, no hecha aún**
154. Marcar en el registro la versión exacta y la hora de compilación al empezar. — **hecha**
155. Guardar la versión de cada programa externo usada en cada evento. — **en parte ya estaba: versiones de los programas al arrancar (actualizaciones.py); no se guardan por evento — pendiente lo que falta**
156. Comprobar el número de fotos entre pasos y decir cuál falta por nombre. — **en parte ya estaba: «N de M» por paso; sin los nombres que faltan — pendiente lo que falta**
157. Comprobar que cada JPEG final abre entero (ya se mide «ninguna cortada»): añadir dimensiones mínimas. — **en parte ya estaba: se comprueba que ninguna JPEG esté cortada; sin dimensiones mínimas — pendiente lo que falta**
158. Comprobar que el perfil de color de las finales es el esperado. — **hecha**
159. Comprobar que las finales conservan fecha de captura y orientación. — **hecha en parte: la fecha de la toma sí; la orientación no se puede juzgar sin la original**
160. Comprobar que el preajuste CINEMA aplicado es el mismo archivo (huella) que el de referencia. — **pendiente: dato o comprobación nueva, no hecha aún**
161. Comprobar en cada DNG que las 5 herramientas de Imagen quedaron escritas. — **en parte ya estaba: se comprueban las ediciones de Imagen por JPEG; no las 5 herramientas por DNG — pendiente lo que falta**
162. Verificar el perfil de Imagen usado leyendo el registro de Imagen tras crear el proyecto. — **en parte ya estaba: el perfil se comprueba en pantalla, no en el registro de Imagen — pendiente lo que falta**
163. Guardar la huella de cada foto de origen para detectar copias corruptas. — **pendiente: dato o comprobación nueva, no hecha aún**
164. Avisar si la hora del sistema cambió durante el evento (los tiempos saldrían mal). — **hecha**
165. Detectar suspensión del equipo y descontarla de los tiempos. — **en parte ya estaba: impide la suspensión durante el evento (pipeline.py:966); no la detecta ni la descuenta — pendiente lo que falta**
166. Anotar cuándo se apagaron y encendieron los monitores. — **hecha**
167. Anotar qué otras apps estaban abiertas y cuánto procesador usaban. — **en parte ya estaba: procesador de los programas conocidos en vivo; no al registro — pendiente lo que falta**
168. Captura de la pantalla de proceso al terminar cada paso, guardada en diagnóstico. — **hecha**
169. Reporte copiable con tabla de estimado contra real. — **en parte ya estaba: línea «Tiempos» estimado/real en el registro; sin tabla copiable — pendiente lo que falta**
170. Historial: gráfica de error de estimación por paso a lo largo de los eventos. — **pendiente: dato o comprobación nueva, no hecha aún**
171. Exportar el historial a CSV. — **hecha**
172. Aviso cuando un paso tarda el doble de su mediana histórica. — **hecha**
173. Aviso cuando el ritmo cae a cero más de 60 s (posible cuelgue) con el programa señalado. — **en parte ya estaba: vigías por programa (DxO 45 s, JPEGmini 3 min, Retouch4me 10 min) — pendiente lo que falta**
174. Latido por programa: última vez que produjo un archivo. — **pendiente: dato o comprobación nueva, no hecha aún**
175. Medir el OCR: cuánto tarda cada lectura y cuántas fallan por programa. — **pendiente: dato o comprobación nueva, no hecha aún**
176. Contar cuántas veces se usó cada vía de respaldo («lo pulso por su sitio»). — **hecha**
177. Guardar la captura cuando una lectura ×1 y ×2 no coinciden (calidad JPEG de Bridge). — **pendiente: dato o comprobación nueva, no hecha aún**
178. Estadística de rótulos que el OCR no lee, para cambiarlos por color o posición. — **pendiente: dato o comprobación nueva, no hecha aún**
179. Registro de versiones de Imagen en que cambió algún rótulo. — **en parte ya estaba: se anotan los cambios de versión de los programas; sin relacionarlos con rótulos — pendiente lo que falta**
180. Prueba automática que compara estimaciones contra los últimos eventos reales guardados. — **hecha (6 últimos eventos: DxO 5,6 %, CineSlide 6,4 %, Bridge 10,8 %, JPEGmini 14,3 %, Retouch4me 17,2 %, Imagen 18,6 %, Luminar 21,2 %; la Selección no vale: se anotan análisis sacados de la caché)**

### Exactitud de fondo
181. Reloj monotónico en todas las mediciones (sin saltos por cambio de hora). — **en parte ya estaba: casi todo con reloj monotónico; la subida y la nube de Imagen con la hora del sistema — pendiente lo que falta**
182. Separar tiempo de trabajo y tiempo de espera en cada paso. — **pendiente: dato o comprobación nueva, no hecha aún**
183. Medir el tiempo entre pasos (cerrar y abrir programas) como dato propio. — **hecha**
184. Guardar ritmo por tramos de 50 fotos para ver si un paso se va frenando. — **pendiente: dato o comprobación nueva, no hecha aún**
185. Detectar si la gráfica bajó de frecuencia por temperatura durante Retouch4me. — **en parte ya estaba: reloj y estado de la gráfica solo en el diagnóstico de fallos — pendiente lo que falta**
186. Medir la velocidad real del disco de trabajo al empezar (5 s) y avisar si va lento. — **pendiente: dato o comprobación nueva, no hecha aún**
187. Medir la red al empezar el paso 4 y avisar si la subida será lenta. — **en parte ya estaba: la subida de red se ve en vivo; sin prueba ni aviso en el paso 4 — pendiente lo que falta**
188. Estimación distinta según el plan de energía activo. — **en parte ya estaba: avisa del plan «Ahorro»; la estimación no cambia — pendiente lo que falta**
189. Estimación distinta con monitores apagados (menos carga de dibujo). — **pendiente: dato o comprobación nueva, no hecha aún**
190. Tener en cuenta el número de motores de Retouch4me que arrancaron de verdad. — **en parte ya estaba: la cuenta atrás en vivo divide por los motores; la estimación no — pendiente lo que falta**
191. Ajustar «fotos por minuto» a la ventana de los últimos 2 min. — **en parte ya estaba: ritmo del paso en 30 s (nº 126); no fotos/min del evento en 2 min — pendiente lo que falta**
192. Mostrar «sin datos aún» en vez de un tiempo inventado los primeros segundos. — **en parte ya estaba: «calculando el ritmo…» solo en DxO — pendiente lo que falta**
193. No enseñar «faltan» hasta tener 3 fotos medidas en el paso. — **hecha**
194. Redondeo coherente: mismos minutos en la barra, la cabecera y el detalle. — **en parte ya estaba: formatos de tiempo compartidos pero mezclados — pendiente lo que falta**
195. Formato de hora único (12 h o 24 h) según Windows en toda la app. — **descartada: pediste «formato 12 horas, AM o PM» (11-dic-2026): se mantiene fijo**
196. Zona horaria en el registro para no confundir eventos de viaje. — **hecha**
197. Guardar por foto cuánto tardó cada paso (para encontrar fotos lentas). — **en parte ya estaba: tiempos por foto solo en Retouch4me, en memoria — pendiente lo que falta**
198. Lista de las 10 fotos más lentas del evento al final. — **en parte ya estaba: solo la foto más lenta de Retouch4me — pendiente lo que falta**
199. Comparar este evento con el anterior del mismo tipo (Boda/XV) en la pantalla final. — **hecha (fotos/min frente al anterior del mismo tipo)**
200. Proyección de cuántos eventos caben en la cuenta de Imagen con lo que queda. — **en parte ya estaba: se compara la prueba que queda con este evento, no con los siguientes — pendiente lo que falta**

## C. Rendimiento (100)

### Paso 4 (Imagen y Bridge)
201. ★ Botones rojos de Imagen siempre por color, sin leer antes el texto (ahorra una lectura por clic). — **hecha, sin probar en vivo**
202. ★ «Revisar ediciones»: clic por posición a la primera cuando la fila dice «Lista». — **hecha, sin probar en vivo**
203. ★ Calidad JPEG de Bridge: recordar que ya es 12 del evento anterior y comprobar solo con una lectura ×3. — **hecha, sin probar en vivo**
204. Leer solo la franja del diálogo, no la ventana entera, en cada espera. — **en parte ya estaba: wait(region) lee solo ese trozo (imagen_win.py:612); cada 3.ª-4.ª vuelta, la ventana entera — pendiente lo que falta**
205. Guardar la posición de cada botón de Imagen por versión y probarla antes de buscar. — **pendiente: cambia cómo se maneja el programa, necesita probarse con él abierto**
206. Esperas por cambio de píxeles en vez de lecturas cada segundo. — **en parte ya estaba: wait_stable por píxeles existe (winscreen.py:372) pero solo en 3 sitios — pendiente lo que falta**
207. Abrir Bridge durante la subida (ya se hace): además precargar la carpeta de DNG. — **en parte ya estaba: Bridge se calienta con 1 DNG copiado (imagen_win.py:2677), no con la carpeta real — pendiente lo que falta**
208. Preparar la plantilla de exportación de Bridge una vez y reutilizarla. — **en parte ya estaba: la exportación se rehace cada vez; solo se recuerda la calidad 12 (nº 203) — pendiente lo que falta**
209. Exportar con Bridge en dos tandas paralelas si el procesador no está al tope. — **descartada (23-dic-2026): Bridge exporta un trabajo a la vez; el segundo espera al primero (su propio registro: 57 exportaciones, ninguna solapada)**
210. Evaluar exportar los JPEG sin Bridge (motor propio) para eventos grandes. — **pendiente: cambia cómo se maneja el programa, necesita probarse con él abierto**
211. Comprobar las ediciones de los DNG en paralelo (hoy 479 en 42 s incluida la descarga). — **pendiente: cambia cómo se maneja el programa, necesita probarse con él abierto**
212. No reabrir Imagen entre intentos si la ventana responde. — **pendiente: cambia cómo se maneja el programa, necesita probarse con él abierto**
213. Reducir de 20 s a 8 s las esperas de diálogos que suelen salir en 2 s. — **en parte ya estaba: «Siguiente» espera 6 s (imagen_win.py:922); el resto de diálogos 10-30 s — pendiente lo que falta**
214. Detectar el proyecto listo leyendo el registro de Imagen, sin mirar la pantalla. — **pendiente: cambia cómo se maneja el programa, necesita probarse con él abierto**
215. Detectar el fin de la subida por el registro de Imagen. — **pendiente: cambia cómo se maneja el programa, necesita probarse con él abierto**
216. Consultar el estado de la nube cada 15 s solo por el registro; la pantalla, de respaldo. — **pendiente: cambia cómo se maneja el programa, necesita probarse con él abierto**
217. Cerrar el aviso de subidas una sola vez por evento. — **pendiente: cambia cómo se maneja el programa, necesita probarse con él abierto**
218. Pasar a vista de lista una vez por cuenta y recordarlo. — **en parte ya estaba: pasa a lista (imagen_win.py:1237) pero lo comprueba cada vez — pendiente lo que falta**
219. Elegir carpeta escribiendo la ruta (ya) sin releer dos veces si coincide a la primera. — **ya estaba (imagen_win.py:1453 _path_ok lee el campo una vez y, si coincide, sigue)**
220. Quitar las pausas fijas de 0,8-1,2 s tras clics cuando el cambio ya se ve. — **en parte ya estaba: wait_stable en pocos sitios; click_box sigue con pausa fija de 0,8 s — pendiente lo que falta**

### Luminar
221. ★ Revisar los cuatro reintentos vistos (menú Archivo, preajuste, Pegar ajustes, Exportar) con el registro del evento real. — **hecha en parte, sin probar en vivo: búsqueda tapando el menú y preajuste lento; Acciones y Exportar sin causa visible en el diagnóstico**
222. Abrir Luminar mientras acaba Retouch4me. — **en parte ya estaba: _maybe_prep_luminar existe (pipeline.py:900) pero está apagado (PREP_LUMINAR_EARLY=False) — pendiente lo que falta**
223. Mantener un catálogo plantilla y copiarlo, en vez de crear uno nuevo cada vez. — **pendiente: cambia cómo se maneja el programa, necesita probarse con él abierto**
224. Aplicar el preajuste por atajo de teclado en vez de por menús. — **en parte ya estaba: el atajo «t» abre la vista; el preajuste se pulsa por OCR — pendiente lo que falta**
225. Seleccionar todas las fotos con Ctrl+A y comprobarlo por el contador, sin releer la tira. — **en parte ya estaba: Ctrl+A sin mirar el contador (solo se mira al exportar) — pendiente lo que falta**
226. Detectar el menú abierto por su ventana, no por lectura. — **pendiente: cambia cómo se maneja el programa, necesita probarse con él abierto**
227. No esperar «unos segundos sin ratón» si el monitor de trabajo no es el del ratón. — **pendiente: cambia cómo se maneja el programa, necesita probarse con él abierto**
228. Exportar en un solo lote y medir por archivos aparecidos (ya): quitar lecturas intermedias. — **ya estaba (luminar_win.py:1192 exportando solo cuenta archivos, sin OCR)**
229. Cerrar Luminar sin esperar a que guarde miniaturas. — **pendiente: cambia cómo se maneja el programa, necesita probarse con él abierto**
230. Evaluar aplicar el aspecto «CINEMA» sin abrir Luminar (tabla de color propia) para eventos urgentes. — **pendiente: cambia cómo se maneja el programa, necesita probarse con él abierto**

### DxO, Retouch4me y resto
231. ★ Retouch4me: probar 4 motores cuando sobran más de 5 GB de memoria gráfica (hoy 3 con 14 GB libres). — **descartada: medido 25-nov, 4 motores 17,4 s/foto contra 17,5 con 3 y 15,3 GB de 16; con 14 GB libres solo caben 3**
232. Retouch4me: ordenar las fotos por tamaño para llenar mejor los motores. — **descartada (23-dic-2026): en la boda de 682 fotos los 3 motores acabaron con 83 s de diferencia en 2 h 40; repartir mejor ahorraría unos 40 s, no compensa**
233. Retouch4me: saltar filtros sin efecto en fotos sin caras (Heal, Portrait Volumes). — **pendiente: cambia cómo se maneja el programa, necesita probarse con él abierto**
234. Retouch4me: mantener los motores vivos entre eventos seguidos. — **pendiente: cambia cómo se maneja el programa, necesita probarse con él abierto**
235. Retouch4me: leer y escribir en un disco distinto si el de trabajo está al tope. — **pendiente: cambia cómo se maneja el programa, necesita probarse con él abierto**
236. DxO: lanzar en tandas que quepan en la memoria gráfica sin paginar. — **pendiente: cambia cómo se maneja el programa, necesita probarse con él abierto**
237. DxO: empezar mientras aún se copia la memoria (por tandas ya copiadas). — **pendiente: cambia cómo se maneja el programa, necesita probarse con él abierto**
238. DxO: escribir los DNG en el disco más rápido disponible. — **pendiente: cambia cómo se maneja el programa, necesita probarse con él abierto**
239. Selección IA: analizar mientras DxO procesa, con el procesador que sobre. — **en parte ya estaba: la Selección mide mientras se copia (pipeline.py:2684), no durante DxO — pendiente lo que falta**
240. Selección IA: usar las miniaturas incrustadas del RAW para el primer filtro. — **ya estaba (seleccion_win.py:94 lee el JPEG incrustado del RAW)**
241. Selección IA: guardar los cálculos por foto para no repetirlos al reintentar. — **ya estaba (seleccion_win.py:933 caché por foto en SQLite)**
242. CineSlide: empezar con las primeras finales mientras Luminar exporta el resto. — **pendiente: no hecha aún**
243. JPEGmini: correr en paralelo con CineSlide. — **ya estaba (pipeline.py:1959 JPEGmini a la vez que CineSlide)**
244. Etiquetas: escribirlas en paralelo (hoy 9 s para 2 fotos). — **hecha (4 hilos: de 10,8 a 7,1 ms por foto)**
245. Copia de seguridad en segundo plano, sin bloquear el final del evento. — **ya estaba (app.py:272 copia de seguridad en un hilo, sin retrasar el final)**

### Arranque y general
246. ★ Solapar pasos que no comparten recurso: Luminar (procesador) con el final de Retouch4me (gráfica). — **pendiente: cambia el orden de la tubería, necesita prueba con programas reales**
247. No cerrar y reabrir programas que el paso siguiente va a usar. — **en parte ya estaba: reutiliza Luminar ya preparado (luminar_win.py:184); sin regla general — pendiente lo que falta**
248. Cerrar procesos en segundo plano una vez por sesión, no por evento (hoy 12-18 s cada vez). — **descartada: sin apps con ventana solo corre el barrido de fondo; con apps abiertas hay que cerrarlas (tu regla «cierra todo»); lo que costaba 12 s era RtkUWP (nº 249)**
249. No esperar 12 s a RtkUWP si nunca se cierra: recordarlo. — **hecha (aprendido: tras 2 eventos sin cerrarse con su X ya no se espera)**
250. Comprobar pasos ya hechos en paralelo al retomar. — **pendiente: no hecha aún**
251. Arranque de RawFlow: cargar el muro de fotos después de pintar la ventana. — **ya estaba (muro.py:336 el muro carga después del primer fotograma)**
252. Arranque: comprobar programas y actualizaciones en un hilo (ya) sin bloquear «Empezar». — **en parte ya estaba: programas con QTimer en el hilo de la ventana; las actualizaciones de RawFlow en un hilo — pendiente lo que falta**
253. Arranque: cargar OpenCV y los modelos solo cuando se usen. — **ya estaba (seleccion_win.py:288 OpenCV se importa solo al usarlo)**
254. Miniaturas de la última foto: decodificar a tamaño reducido directamente. — **ya estaba (runscreen.py:165 la miniatura se decodifica ya reducida)**
255. Vídeo de diagnóstico: grabar a menos fotogramas cuando la gráfica está al 99 %. — **hecha en parte: menos capturas sin ventana del evento (Retouch4me al 99 % de la gráfica) o en pasos largos; no mira la gráfica**
256. Capturas de «EN VIVO»: bajar a una cada 5 s en pasos largos. — **hecha**
257. Registro: escribir por bloques, no abrir y cerrar el archivo en cada línea. — **descartada: medido 0,35 ms por línea (≈1 s en un evento de 2.500 líneas); dejar el archivo abierto impediría moverlo o borrarlo con RawFlow abierto**
258. Registro: no escribir cada foto en pasos de miles (una línea cada 10). — **descartada: mismo motivo que la 257 (lo que cuesta escribir cada foto es despreciable y el detalle sirve)**
259. Lecturas de pantalla: reutilizar la última captura si no cambió ningún píxel. — **pendiente: no hecha aún**
260. OCR: una sola instancia del motor para todos los hilos. — **ya estaba (winscreen.py:422 un solo motor de OCR compartido, con candado)**
261. OCR: leer a ×2 solo la zona donde falló ×1. — **pendiente: no hecha aún**
262. OCR: caché de rótulos fijos por versión del programa. — **pendiente: no hecha aún**
263. Detección de ventanas por título y clase antes de leer nada. — **en parte ya estaba: selectores de archivo por título y exe; los avisos siguen por OCR — pendiente lo que falta**
264. Prioridad alta para el programa del paso y baja para RawFlow. — **en parte ya estaba: prioridad alta a los programas del evento (pipeline.py:910); RawFlow no baja — pendiente lo que falta**
265. Afinidad de núcleos: reservar los rápidos para el programa del paso. — **pendiente: no hecha aún**
266. Plan de energía de alto rendimiento durante el evento y restaurarlo al acabar. — **en parte ya estaba: detecta el plan «Ahorro» y avisa (core.py:1065); no lo cambia — pendiente lo que falta**
267. Evitar que el antivirus revise las carpetas del evento (aviso con instrucciones). — **pendiente: no hecha aún**
268. Pausar la indexación de Windows en la carpeta del evento. — **pendiente: no hecha aún**
269. Usar movimientos dentro del mismo disco en vez de copias siempre que se pueda. — **en parte ya estaba: renombra en el mismo disco solo en tandas (core.py:813) — pendiente lo que falta**
270. Comprobación de copias por tamaño y muestra de bloques, no leyendo todo dos veces. — **en parte ya estaba: comprueba el tamaño (core.py:787); sin muestra de bloques — pendiente lo que falta**
271. Copia desde la tarjeta con varios hilos si es un lector rápido. — **en parte ya estaba: un hilo por memoria (core.py:842), no varios por tarjeta — pendiente lo que falta**
272. Expulsar la tarjeta en cuanto se verifica, sin esperar al final. — **ya estaba (pipeline.py:2728 expulsa la memoria al acabar el paso 1)**
273. Escribir temporales en el disco más rápido. — **pendiente: no hecha aún**
274. Borrar temporales por tandas en segundo plano. — **pendiente: no hecha aún**
275. Liberar la memoria gráfica entre pasos (cerrar motores de verdad). — **en parte ya estaba: cierra DaVinci sin ventana (retouch_engine.py:1201); sin liberar la gráfica entre pasos — pendiente lo que falta**
276. Avisar si hay menos de 8 GB de RAM libres antes de DxO. — **hecha**
277. Reducir el uso de RAM del muro de fotos (miniaturas más pequeñas). — **descartada: medido, el muro usa 41 MB con fotos de ≤480 px; reducirlas ahorra poco**
278. Pantalla de proceso: no repintar la capa fija si solo cambia un número (ya parcial): medir a 4K. — **en parte ya estaba: solo repinta lo que se mueve (runscreen PARTIAL); sin medir a 4K — pendiente lo que falta**
279. Pantalla de proceso: fuente del número gigante en caché como imagen por cifra. — **pendiente: no hecha aún**
280. Animaciones a 30 fps cuando la gráfica está por encima del 95 %. — **en parte ya estaba: baja de 60 a 30 fps según lo que cuesta pintar, no según la gráfica — pendiente lo que falta**

### Robustez que ahorra tiempo
281. ★ Reintentar solo el subpaso que falló, no el paso entero (descarga, no subida). — **ya estaba (imagen_win.run: con el proyecto creado solo descarga; Bridge solo lo que falta)**
282. Punto de control dentro de cada paso para retomar donde quedó. — **en parte ya estaba: rehace solo lo que falta en DxO, Imagen/Bridge y Retouch4me; no en todos los pasos — pendiente lo que falta**
283. Límite de tiempo por subpaso con salida rápida y causa clara. — **ya estaba (imagen_win.py:639 cada espera tiene límite y causa clara («No apareció X»))**
284. Si una vía falla dos veces seguidas en un evento, usar la alternativa primero el resto del evento. — **pendiente: no hecha aún**
285. Recordar entre eventos qué vía funcionó en cada pantalla de cada programa. — **pendiente: no hecha aún**
286. Detectar avisos emergentes por ventana nueva, sin leer toda la pantalla. — **pendiente: cambia cómo se maneja el programa, necesita probarse con él abierto**
287. Lista de avisos conocidos por programa con su botón, actualizable sin recompilar. — **pendiente: cambia cómo se maneja el programa, necesita probarse con él abierto**
288. Comprobar actualizaciones de programas la noche anterior, no al empezar. — **pendiente: no hecha aún**
289. Calentar Imagen, Bridge y Luminar al abrir RawFlow si hay una memoria puesta. — **en parte ya estaba: calienta Imagen mientras DxO (pipeline.py:1269); nada al abrir RawFlow — pendiente lo que falta**
290. Avisar antes de empezar si alguna cuenta (Imagen, Retouch4me) no tiene sesión. — **pendiente: no hecha aún**
291. Comprobar el saldo de Imagen antes de subir, no al descargar. — **ya estaba (app.py:4120 mira el saldo de la prueba de Imagen antes de empezar)**
292. Cola de eventos: empezar el siguiente al acabar el primero. — **ya estaba (app.py:5041 cola de eventos: empieza el siguiente al acabar)**
293. Dos eventos a la vez cuando no comparten paso (uno en DxO, otro en Retouch4me). — **pendiente: no hecha aún**
294. Modo rápido: sin CineSlide ni JPEGmini, para entregar antes. — **en parte ya estaba: se pueden apagar pasos sueltos; no hay un «modo rápido» — pendiente lo que falta**
295. Modo borrador: 20 fotos de muestra por todo el flujo antes del evento entero. — **pendiente: no hecha aún**
296. Pruebas automáticas más rápidas: paralelizar la tanda (hoy varios minutos). — **pendiente: no hecha aún**
297. Compilación incremental del instalador cuando solo cambia código. — **pendiente: no hecha aún**
298. Instalar sin cortar el evento: aplicar la versión nueva al acabar el paso en curso. — **ya estaba (app.py:2767 la actualización se instala sola cuando RawFlow está libre)**
299. Opción de línea de órdenes oficial para retomar un evento desde un paso. — **en parte ya estaba: RAWFLOW_PRUEBA_EVENTO/DESDE solo para pruebas — pendiente lo que falta**
300. Medidor de regresiones: avisar si una versión nueva hace un paso más lento que la anterior. — **hecha**

## D. Selección de fotos y descarte de malas (100)

### Quemadas y exposición
301. ★ Quemada medida en el RAW (canales saturados de verdad), no en la vista previa. — **pendiente: medir en el RAW exige revelar cada foto (~1 s/foto), coste sin medir**
302. ★ Separar «quemado recuperable» (un canal) de «sin detalle» (los tres canales). — **hecha**
303. Quemado medido sobre las caras y la ropa blanca por separado (vestido de novia). — **en parte ya estaba: caras quemadas por su luz (seleccion.py:342); falta la ropa blanca aparte — pendiente lo que falta**
304. No apartar por quemado si lo blanco es ventana, cielo o luces del fondo. — **en parte ya estaba: el quemado global solo aparta sin caras (seleccion.py:528); no distingue ventana, cielo o luces — pendiente lo que falta**
305. Quemado por zonas: apartar solo si cae sobre el sujeto principal. — **en parte ya estaba: con caras solo cuenta la cara quemada; falta mapa por zonas del sujeto — pendiente lo que falta**
306. Detectar flash rebotado demasiado cerca (cara plana y blanca, fondo negro). — **pendiente: detector nuevo; calibrarlo necesita fotos etiquetadas (nº 397)**
307. Detectar el flash que no saltó comparando con la foto anterior y la siguiente. — **en parte ya estaba: caras oscuras frente a su vecina casi igual (seleccion.py:716); no el flash en concreto — pendiente lo que falta**
308. Subexposición medida en pasos de luz respecto a la mediana del momento. — **pendiente: detector nuevo; calibrarlo necesita fotos etiquetadas (nº 397)**
309. Oscura recuperable contra oscura con ruido imposible, según el ISO. — **pendiente: detector nuevo; calibrarlo necesita fotos etiquetadas (nº 397)**
310. Histograma por canal para detectar dominantes de luces de fiesta que tapan la piel. — **pendiente: detector nuevo; calibrarlo necesita fotos etiquetadas (nº 397)**
311. Caras con un solo color (láser o luz LED) marcadas como dudosas, no malas. — **pendiente: detector nuevo; calibrarlo necesita fotos etiquetadas (nº 397)**
312. Contraluz fuerte: cara negra con fondo quemado, salvo silueta intencionada. — **pendiente: detector nuevo; calibrarlo necesita fotos etiquetadas (nº 397)**
313. Reconocer siluetas intencionadas (pose clara, horizonte) para no apartarlas. — **pendiente: detector nuevo; calibrarlo necesita fotos etiquetadas (nº 397)**
314. Humo o niebla de pista que lava toda la foto. — **pendiente: detector nuevo; calibrarlo necesita fotos etiquetadas (nº 397)**
315. Destello de lente que tapa la cara. — **pendiente: detector nuevo; calibrarlo necesita fotos etiquetadas (nº 397)**
316. Bandas de luz LED (parpadeo) cruzando la foto. — **pendiente: detector nuevo; calibrarlo necesita fotos etiquetadas (nº 397)**
317. Media foto negra por sincronía del flash. — **pendiente: detector nuevo; calibrarlo necesita fotos etiquetadas (nº 397)**
318. Exposición desigual en una ráfaga: quedarse con la más cercana a la mediana. — **en parte ya estaba: nota() premia la luz de cara ≈140 (seleccion.py:1114); no la mediana de la ráfaga — pendiente lo que falta**
319. Umbrales de quemado distintos para día, noche y salón. — **pendiente: detector nuevo; calibrarlo necesita fotos etiquetadas (nº 397)**
320. Mostrar en el motivo cuánto está quemado y dónde («38 % sobre la cara»). — **en parte ya estaba: el motivo dice el % quemado (seleccion.py:530); falta dónde (sobre la cara) — pendiente lo que falta**

### Piso, cielo, techo y disparos sin querer
321. ★ Usar el giroscopio/orientación del EXIF cuando la cámara lo guarda, para saber si apunta abajo o arriba. — **pendiente: el EXIF estándar no guarda la inclinación (solo notas propias de cada marca)**
322. ★ Detectar horizonte y líneas verticales: muy inclinadas sin sujeto es disparo accidental. — **pendiente: señal nueva sin calibrar con eventos reales**
323. Piso: textura repetida (baldosa, grama, alfombra) en más del 80 % sin personas. — **ya estaba (seleccion.py:322 rejilla 4×4 del mismo color sin personas → toma al piso)**
324. Piso con pies o zapatos solamente: apartar, salvo toma de detalle nítida y centrada. — **en parte ya estaba: CLIP suelo ≥0,95 sin nadie (seleccion.py:325); sin detector de pies — pendiente lo que falta**
325. Cielo: azul o gris liso en más del 80 % sin personas ni edificios. — **ya estaba (seleccion.py:318 cielo o liso sin nadie ni detalle)**
326. Techo: lámparas o vigas sin personas, salvo decoración enfocada. — **en parte ya estaba: CLIP techo sin nadie (seleccion.py:327); la excepción de decoración solo en el Mac — pendiente lo que falta**
327. Pared lisa sin sujeto. — **ya estaba (seleccion.py:327 «toma a la pared o al techo (sin nadie)»)**
328. Diferenciar «detalle de decoración» de «pared»: nitidez y composición centrada. — **en parte ya estaba: DETAIL por etiquetas (Mac, seleccion.py:151); sin nitidez ni composición en Windows — pendiente lo que falta**
329. Tomas desde la cadera: personas cortadas por el cuello en el borde de arriba. — **en parte ya estaba: caras solo en el 10 % de arriba + CLIP suelo (seleccion.py:295) — pendiente lo que falta**
330. Tomas con la cámara colgando: desenfoque de movimiento vertical más suelo. — **pendiente: detector nuevo; calibrarlo necesita fotos etiquetadas (nº 397)**
331. Foto de la propia mano, correa o tapa del objetivo. — **en parte ya estaba: la tapa puesta sale como toma negra (seleccion.py:313); mano o correa no — pendiente lo que falta**
332. Foto de prueba de luz (carta gris, pared, mesa) al principio de cada escena. — **pendiente: detector nuevo; calibrarlo necesita fotos etiquetadas (nº 397)**
333. Disparo dentro de la mochila o con el parasol tapando. — **en parte ya estaba: mochila = toma negra (seleccion.py:313); parasol tapando no — pendiente lo que falta**
334. Dedo o tela tapando una esquina. — **pendiente: detector nuevo; calibrarlo necesita fotos etiquetadas (nº 397)**
335. Ráfaga accidental: muchas tomas casi idénticas en menos de 1 s sin sujeto. — **en parte ya estaba: las casi iguales se agrupan como repetidas (seleccion.py:891); no se marcan accidentales — pendiente lo que falta**
336. Distancia de enfoque del EXIF al mínimo sin sujeto cercano. — **pendiente: detector nuevo; calibrarlo necesita fotos etiquetadas (nº 397)**
337. Enfoque al infinito con sujeto cercano desenfocado. — **pendiente: detector nuevo; calibrarlo necesita fotos etiquetadas (nº 397)**
338. Combinar las señales en una nota de «disparo accidental» con umbral ajustable. — **pendiente: detector nuevo; calibrarlo necesita fotos etiquetadas (nº 397)**
339. Límite por evento: si se apartan más del 5 % como accidentales, revisar antes de mover. — **en parte ya estaba: tope de reglas finas (seleccion.py:1236): se anulan, no se piden revisar — pendiente lo que falta**
340. Lista de casos de piso y techo que el usuario rescató, usada como ejemplos fijos de prueba. — **en parte ya estaba: casos fijos de suelo en test_duplicados.py:1531; no salen de tus rescates — pendiente lo que falta**

### Nitidez y movimiento
341. ★ Nitidez medida en los ojos del sujeto principal, no en toda la cara. — **hecha en parte: se mide «nitojos»; usarla para decidir necesita calibración**
342. Distinguir desenfoque de movimiento (dirección) de fuera de foco. — **pendiente: detector nuevo; calibrarlo necesita fotos etiquetadas (nº 397)**
343. Movimiento del sujeto contra trepidación de la cámara. — **pendiente: detector nuevo; calibrarlo necesita fotos etiquetadas (nº 397)**
344. Barrido intencionado (fondo corrido, sujeto nítido): no apartar. — **ya estaba (seleccion.py:463 cara congelada nítida con fondo barrido no se aparta)**
345. Baile con algo de movimiento: tolerancia mayor de noche. — **en parte ya estaba: con >12 caras (pista) Gemma no aparta (seleccion.py:410); no depende de la noche — pendiente lo que falta**
346. Foco en el fondo en vez de en la persona (enfoque trasero). — **ya estaba (seleccion.py:451 todas las caras borrosas aunque el fondo esté nítido → movida)**
347. Foco en la persona equivocada de un grupo. — **pendiente: detector nuevo; calibrarlo necesita fotos etiquetadas (nº 397)**
348. Nitidez relativa dentro de la ráfaga: quedarse con la más nítida. — **ya estaba (seleccion.py:1062 en el grupo, la más movida va detrás)**
349. Umbral de nitidez según megapíxeles y tamaño de la cara. — **en parte ya estaba: nitidez de cara independiente del tamaño (seleccion_win.py:379); sin megapíxeles — pendiente lo que falta**
350. Usar la velocidad y la focal del EXIF para prever trepidación. — **pendiente: detector nuevo; calibrarlo necesita fotos etiquetadas (nº 397)**
351. Ruido extremo por ISO que arruina la piel. — **pendiente: detector nuevo; calibrarlo necesita fotos etiquetadas (nº 397)**
352. Nitidez medida al 100 % en una zona, no en la miniatura. — **ya estaba (seleccion.py:393 SigLIP2 mira cara y ojos a tamaño real)**
353. Doble contorno por flash lento. — **pendiente: detector nuevo; calibrarlo necesita fotos etiquetadas (nº 397)**
354. Desenfoque parcial por objeto delante (cabeza de un invitado). — **pendiente: detector nuevo; calibrarlo necesita fotos etiquetadas (nº 397)**
355. Motivo con la cifra: «ojos al 40 % de la nitidez normal del evento». — **hecha**

### Caras y expresiones
356. ★ Ojos cerrados por persona, con peso mayor para los protagonistas. — **ya estaba (ojos cerrados por persona y protagonistas, seleccion.py)**
357. Parpadeo a medias (ojos entrecerrados) separado de ojos cerrados. — **ya estaba (seleccion.py:1050 «half»: medio cerrados aparte de cerrados)**
358. Mirada: quién mira a cámara en fotos posadas. — **en parte ya estaba: la «mirada» resta al elegir repetidas (seleccion.py:1093); sin detectar foto posada — pendiente lo que falta**
359. Boca a medio hablar o masticando. — **ya estaba (seleccion.py:1092 boca abierta sin sonrisa resta al elegir)**
360. Gesto raro a mitad de movimiento. — **en parte ya estaba: Gemma da «mal momento» (gemma_run.py:41) pero no decide — pendiente lo que falta**
361. Sonrisa real contra forzada, para elegir la mejor de una serie. — **en parte ya estaba: mide la sonrisa (seleccion_win.py:573); no distingue real de forzada — pendiente lo que falta**
362. Cara tapada por brazo, ramo, copa o teléfono. — **en parte ya estaba: entre repetidas se queda la que deja ver la cara (seleccion.py:958) — pendiente lo que falta**
363. Protagonista de espaldas cuando hay otra toma de frente. — **en parte ya estaba: igual que 362; no detecta espaldas — pendiente lo que falta**
364. Cabezas cortadas por el borde. — **en parte ya estaba: nota() penaliza la cara en el borde (seleccion.py:1116), solo para elegir — pendiente lo que falta**
365. Extremidades cortadas en articulaciones en fotos posadas. — **pendiente: detector nuevo; calibrarlo necesita fotos etiquetadas (nº 397)**
366. Invitado que cruza delante y tapa. — **pendiente: detector nuevo; calibrarlo necesita fotos etiquetadas (nº 397)**
367. Fotógrafo o videógrafo dentro del cuadro. — **pendiente: detector nuevo; calibrarlo necesita fotos etiquetadas (nº 397)**
368. En grupos: elegir la toma donde más personas salen bien. — **ya estaba (seleccion.py:1051 gana la toma con menos personas con ojos cerrados)**
369. Combinación sugerida: avisar «en esta sale bien A y en esta B». — **en parte ya estaba: conserva las dos si cada una tiene algo (seleccion.py:1207); sin avisar — pendiente lo que falta**
370. Reconocer a los protagonistas del evento y no apartar nunca su única foto de un momento. — **ya estaba (seleccion.py:1131 protagonistas por huella + keep_unique)**
371. Niños: tolerancia mayor de movimiento y gestos. — **pendiente: detector nuevo; calibrarlo necesita fotos etiquetadas (nº 397)**
372. Mayores: no apartar por ojos pequeños (falsos «cerrados»). — **pendiente: detector nuevo; calibrarlo necesita fotos etiquetadas (nº 397)**
373. Lentes con reflejo que tapan los ojos. — **pendiente: detector nuevo; calibrarlo necesita fotos etiquetadas (nº 397)**
374. Caras muy pequeñas (lejos): no medir ojos. — **ya estaba (seleccion.py:261 ojos solo con cara ≥60 px (_measurable))**
375. Caras falsas (cuadros, estampados, pantallas) excluidas de la cuenta. — **en parte ya estaba: caras dudosas sin malla se ignoran (seleccion.py:513); no cuadros o pantallas — pendiente lo que falta**

### Repetidas y momentos
376. ★ Agrupar por momento con hora, parecido y personas, y dejar un número fijo según la importancia. — **pendiente: falta saber la importancia del momento (nº 378)**
377. Momentos clave (anillos, beso, vals, brindis, pastel): conservar más tomas. — **pendiente: detector nuevo; calibrarlo necesita fotos etiquetadas (nº 397)**
378. Detectar el momento por contenido (pastel, ramo, anillos) para nombrarlo. — **en parte ya estaba: momentos por CLIP en las finales (etiquetas.py:299); no en la Selección — pendiente lo que falta**
379. Dos cámaras: sincronizar relojes y agrupar el mismo momento. — **ya estaba (seleccion_win.py:1368 diferencia de reloj entre cámaras y mismo instante)**
380. Misma pose con distinto encuadre: conservar horizontal y vertical. — **ya estaba (seleccion.py:867 otra orientación nunca es repetida)**
381. Series de grupo: conservar la mejor y una de respaldo. — **en parte ya estaba: respaldo de serie existe pero apagado (BACKUP_FROM=0, seleccion.py:83) — pendiente lo que falta**
382. No dejar ningún momento sin foto aunque todas tengan defecto (ya): elegir la menos mala con motivo. — **en parte ya estaba: se queda la menos mala (seleccion.py:1400); sin anotar el motivo — pendiente lo que falta**
383. Variedad: evitar 20 fotos seguidas de la misma mesa. — **pendiente: detector nuevo; calibrarlo necesita fotos etiquetadas (nº 397)**
384. Cobertura: avisar si falta un momento esperado (sin fotos del vals). — **pendiente: detector nuevo; calibrarlo necesita fotos etiquetadas (nº 397)**
385. Equilibrio de personas: avisar si un protagonista casi no aparece. — **pendiente: detector nuevo; calibrarlo necesita fotos etiquetadas (nº 397)**

### Aprender, revisar y medir
386. ★ Reentrenar los umbrales con las 34 correcciones y 692 apartadas ya guardadas. — **pendiente: 34 correcciones (20 repetidas, 9 movidas, 4 ojos cerrados) no bastan sin conjunto etiquetado (nº 397)**
387. ★ Informe por evento: cuántas apartó cada regla y cuántas rescató el usuario de cada una. — **hecha (medido: movida 315/9, repetida 301/20, ojos cerrados 25/4)**
388. Bajar sola la sensibilidad de la regla que más rescates acumula. — **pendiente: detector nuevo; calibrarlo necesita fotos etiquetadas (nº 397)**
389. Subir la sensibilidad de una regla cuando el usuario aparta a mano fotos que dejó pasar. — **pendiente: detector nuevo; calibrarlo necesita fotos etiquetadas (nº 397)**
390. Zona de dudosas: una carpeta «para revisar» entre buenas y malas. — **en parte ya estaba: dudosas primero y en ámbar (malas_dialog.py:701); sin carpeta propia — pendiente lo que falta**
391. Nota de 0 a 100 por foto con sus componentes, visible en «Fotos malas». — **en parte ya estaba: nota 0-1 interna (seleccion.py:1098); no se enseña en «Fotos malas» — pendiente lo que falta**
392. Ordenar «Fotos malas» por duda, para revisar primero las menos seguras. — **ya estaba (malas_dialog: primero las dudosas)**
393. Ver la foto apartada junto a la que se quedó en su lugar (ya en parte): con zoom sincronizado en los ojos. — **ya estaba (malas_dialog.py:272 lado a lado; Z: 100 % sincronizado en la cara)**
394. Atajos de teclado para rescatar o confirmar en «Fotos malas». — **ya estaba (malas_dialog: R/Intro recupera, flechas)**
395. Deshacer la selección entera de un evento con un clic. — **ya estaba (botón «Todas» + «Recuperar»)**
396. Perfiles de exigencia: estricto, normal, permisivo, por tipo de evento. — **pendiente: detector nuevo; calibrarlo necesita fotos etiquetadas (nº 397)**
397. Conjunto de prueba fijo de fotos reales etiquetadas para medir aciertos y fallos antes de cada versión. — **en parte ya estaba: banco con cifras y 184 borrosas marcadas (test_duplicados.py:589); pocas etiquetas — pendiente lo que falta**
398. Medir falsos descartes y malas que pasaron en cada versión, y publicar la cifra. — **en parte ya estaba: tools/calibrar/banco.py cuenta buenas apartadas; no publica cifra por versión — pendiente lo que falta**
399. Motivos escritos en la foto (metadatos) para verlos en Bridge o Lightroom. — **hecha**
400. Nunca borrar: todo lo apartado queda en «Fotos malas» con su motivo y fecha (ya), con aviso antes de vaciar. — **ya estaba (nunca se borra; no hay «vaciar»)**
