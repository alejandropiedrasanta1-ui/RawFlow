# 1000 mejoras para RawFlow

15-dic-2026 · sobre la 5.13. Salen del código (59 módulos, ~43.000 líneas) y de lo medido estos días: 1.776 DNG
comparados con Imagen AI, 822 fotos de BODA 27 y ZONA 11 en la Selección IA, los registros de los eventos reales y
las capturas de la interfaz.

**★ = las que más valen la pena empezar** (mucho beneficio, poco riesgo). Cada una dice qué hacer y, cuando se sabe,
por qué. Ninguna está hecha todavía.

| Tema | Mejoras |
|---|---|
| 1. Editar con RawFlow (nivelar, color, perfil) | 1–100 |
| 2. Selección IA (repetidas, movidas, ojos, caras) | 101–200 |
| 3. IA local nueva | 201–260 |
| 4. Rendimiento y uso del equipo | 261–340 |
| 5. Animaciones y microinteracciones | 341–430 |
| 6. Interfaz y diseño | 431–500 |
| 7. Pantalla de proceso y datos en vivo | 501–560 |
| 8. Ventana «Fotos malas» y revisión | 561–610 |
| 9. Automatización de programas (DxO, Bridge, Retouch4me, Luminar, JPEGmini) | 611–690 |
| 10. Mover, tarjetas y copias | 691–740 |
| 11. Entrega y carpetas finales | 741–780 |
| 12. Presentación (CineSlide) | 781–810 |
| 13. Registro, reportes y diagnóstico | 811–850 |
| 14. Mac | 851–880 |
| 15. Instalación y actualizaciones | 881–910 |
| 16. Pruebas y calidad del código | 911–950 |
| 17. Textos y accesibilidad | 951–970 |
| 18. El estudio: historial, clientes, estadísticas | 971–1000 |

---

## 1. Editar con RawFlow (nivelar, color, perfil)

1. ★ Aprender de cada evento editado con Imagen: guardar sus ajustes por foto y reentrenar el modelo solo, con validación por boda.
2. ★ Detectar las escenas de noche con focos fuertes (letras iluminadas, pista) y subirles la exposición: ahí RawFlow queda hasta 0,9 pasos más oscuro que Imagen.
3. ★ Panel «Comparar con Imagen»: si un DNG trae ajustes de Imagen, mostrar la diferencia de RawFlow foto a foto.
4. Recorte y enderezado automáticos opcionales, como hacía Imagen en ZONA 11 (horizonte y verticales).
5. Máscaras de fondo/sujeto en Camera Raw (como «Imagen Background Mask») para bajar fondos y aclarar personas.
6. Elegir el perfil de estilo (CLEAN & CRISP u otros) desde Ajustes, con vista previa de una foto del evento.
7. Aprender un perfil propio del usuario a partir de las fotos que retoca a mano después.
8. Nivelar por tramos del evento (ceremonia, recepción, fiesta): aprender cuánto cambia Imagen por tipo de luz.
9. Usar la hora del día de la toma como pista (atardecer, noche) además de la vista previa.
10. Leer el modo de flash del EXIF: con flash rebotado Imagen corrige distinto.
11. Medir la vista previa sin el recorte de DxO: comprobar que la vista previa es la del DNG final y no una vieja.
12. Si la vista previa del DNG es más pequeña de 256 px, leer otra más grande o el RAW original.
13. ★ Avisar en el panel cuando una cámara no está aprendida («Sony FX30 aprendida», «Canon R6: aún no, va con el general»).
14. Aprender cámaras nuevas automáticamente cuando hay al menos un evento editado con Imagen de esa cámara.
15. Perfil de cámara: comprobar que el .dcp que se pone existe en Camera Raw de este PC antes de escribirlo.
16. Matiz por cámara solo si mejora (como la FX30): decidirlo midiendo, no a mano.
17. Corregir el sesgo cálido de la A7 III (+168 K de media en «6 dic») cuando haya otro evento para validarlo.
18. Corregir el sesgo frío de la D7500 (−246 K en «6 diciembre») con el mismo método.
19. Balance de blancos por grupo de luz: las fotos seguidas con la misma luz comparten temperatura.
20. Piel como referencia del balance: si hay caras, que la piel quede en su tono natural.
21. Detectar luces de colores (morado, azul de la pista) y no corregirlas como si fueran un balance malo.
22. Altas luces: más bajada en vestidos blancos quemados (detectar blanco con textura).
23. Blancos: no subirlos en fotos de noche ya contrastadas.
24. Sombras por foto, no solo el +39 fijo: aprender cuándo Imagen las sube más.
25. Negros por foto: las fotos con mucho negro puro (traje oscuro) piden −6 o menos.
26. Claridad y textura más bajas en retratos de cerca (piel) y más altas en paisajes.
27. Intensidad/saturación por tipo de luz: las luces de neón saturan de más.
28. Corrección de lente activada si el usuario la quiere (Imagen no la usó en diciembre).
29. Reducción de ruido de Camera Raw desactivada siempre (DxO ya lo hizo): comprobarlo en el XMP.
30. Viñeteado suave opcional para retratos.
31. Guardar en el XMP qué versión del modelo editó cada foto (para rehacer solo las viejas).
32. Botón «Rehacer ajustes» que vuelve a nivelar un evento ya hecho sin pasar por DxO.
33. Vista previa antes de exportar: 12 fotos con los ajustes de RawFlow aplicados (render rápido propio).
34. Render propio aproximado de Camera Raw para previsualizar sin Bridge.
35. Exportar sin Bridge (motor propio o rawpy) como plan B si Bridge falla tres veces.
36. Medir el resultado del JPEG exportado (no solo el DNG) y reajustar si quedó fuera de rango.
37. Segunda pasada: si un JPEG sale muy oscuro/claro respecto a su momento, corregir y reexportar solo ese.
38. ★ Igualar la exposición entre las fotos que irán juntas en la presentación.
39. Respetar las fotos que el usuario ya editó a mano en Lightroom (no pisar su XMP).
40. Copiar los ajustes de una foto «modelo» elegida por el usuario a todo su momento.
41. Ajustes por tipo de evento (Boda, XV años) con perfiles distintos.
42. Ajuste global del evento: «todo un poco más claro» con un control en Ajustes.
43. Aprender del usuario cuando cambia el ajuste global (si siempre sube +0,2, que el modelo lo sepa).
44. Exposición en tercios de paso redondeados como Imagen (0,01 ahora): comprobar si redondear mejora.
45. Recortar a 4:5 o 9:16 para redes sociales como salida extra.
46. Detectar fotos en blanco y negro (con perfil monocromo) y no corregirles el color.
47. Fotos con el filtro «Look» de Camera Raw: respetar el Look si ya trae uno.
48. Mezclador de color: aprender el de Imagen por cámara (ahora es fijo).
49. Curva de tonos por tipo de luz (interior cálido, exterior de día).
50. Separación de tonos (split toning) fija de Imagen: verificar que se copia igual.
51. Comprobar que los DNG de DxO con «DeepPRIME XD3» no traen ya un ajuste de exposición base que duplique.
52. Leer BaselineExposure del DNG y descontarlo del modelo.
53. Validar el XMP escrito leyéndolo de vuelta antes de pasar a Bridge.
54. Escribir el XMP de forma atómica (al final del archivo y luego cambiar el puntero).
55. Compactar los DNG: el XMP viejo de Imagen queda dentro como bytes muertos.
56. Registrar en el resumen cuántas fotos fueron «sin vista previa que medir».
57. Gráfico en el panel: distribución de exposiciones del evento (para ver que niveló).
58. Detectar fotos subexpuestas a propósito (siluetas) y no aclararlas.
59. Detectar contraluces: subir sombras de la cara en vez de toda la exposición.
60. Retratos con fondo blanco quemado: priorizar la piel sobre el histograma.
61. Bodas en la playa: arena y cielo claros engañan al histograma; usar la piel.
62. Fotos de detalles (anillos, zapatos): exposición por el objeto central.
63. Fotos de comida/pastel: balance algo cálido como hace Imagen.
64. Panorámicas de salón: igualar con la foto anterior del mismo lugar.
65. Fotos con pantalla o proyector: no tomar la pantalla como blanco de referencia.
66. Fuegos artificiales y chispas: no bajar la exposición por los puntos brillantes.
67. Velas y luz cálida de noche: conservar el ambiente (no enfriar de más).
68. Luz mezclada (ventana + foco): elegir la temperatura de la cara.
69. Detección de rostro en la vista previa para medir la exposición de la cara principal.
70. Aprender la exposición por tamaño de cara (cara grande = retrato).
71. Usar la nitidez (nitz) de la Selección para no aclarar fotos movidas que irán a Fotos malas.
72. Compartir medidas entre Selección IA y nivelar (se leen las mismas vistas previas dos veces).
73. Guardar las medidas de nivelar en caché por foto (repetir un paso no las recalcula).
74. ★ Nivelar mientras DxO aún trabaja: medir los DNG según van saliendo.
75. Prioridad baja para los hilos de nivelar si Retouch4me o Luminar trabajan a la vez.
76. Explicar en el registro por qué una foto recibió +1,2 (oscura, contraluz, noche).
77. «Ajuste de seguridad»: limitar a ±1,5 pasos salvo foto muy oscura confirmada por la piel.
78. Avisar si más del 20 % del evento sale con ajustes extremos (posible cámara mal configurada).
79. Detectar balance de blancos manual mal puesto en la cámara (todo el evento azul).
80. Corregir la exposición de cámaras distintas en el mismo evento para que casen entre sí.
81. Igualar el color entre dos cámaras del mismo evento (Canon + Sony) con las fotos del mismo momento.
82. Detectar el segundo fotógrafo por número de serie y tratar sus fotos como otra cámara.
83. Aprender a partir de las fotos finales de Luminar (no solo de Imagen) cuál es el «look» final.
84. Evaluar contra Imagen con una métrica perceptual (ΔE2000) además del brillo.
85. Hoja A/B automática al acabar un evento con Imagen: «RawFlow lo habría hecho así».
86. ★ Modo «sombra»: con Imagen activado, calcular también lo de RawFlow y guardar la comparación.
87. Informe mensual de cuánto se acerca RawFlow a Imagen por cámara.
88. Exportar el modelo a un archivo propio (no a un .py) para actualizarlo sin nueva versión.
89. Firmar el archivo del modelo para que no se use uno dañado.
90. Volver al modelo anterior si uno nuevo empeora en la validación.
91. Probar un modelo no lineal pequeño cuando haya 10+ bodas de datos (hoy no mejora).
92. Separar el modelo por tipo de escena (interior/exterior/noche) cuando haya datos.
93. Ajustar «Highlights» y «Whites» juntos (hoy van por separado y a veces se contradicen).
94. Probar a redondear la temperatura a múltiplos de 50 K como Imagen.
95. Leer los ajustes de Imagen de los XMP de Lightroom para tener más datos de entrenamiento.
96. Herramienta interna para volver a medir todo el banco de eventos con un clic.
97. Guardar el banco de medidas (1.776 fotos) en tests/datos para pruebas de regresión.
98. Prueba de regresión: el error contra Imagen no puede subir más de 0,01 pasos entre versiones.
99. Documentar en el README cómo se reentrena el modelo (hoy el generador no está en el repo).
100. ★ Recuperar o reescribir el generador de nivelar_modelo.py y guardarlo en tools/.

## 2. Selección IA (repetidas, movidas, ojos, caras)

101. ★ Mostrar cuántas aparta por motivo antes de mover nada («76: 42 repetidas, 33 movidas, 1 negra»).
102. ★ Umbral de repetidas ajustable en Ajustes (Pocas / Normal / Muchas) con lo medido en BODA 27.
103. Elegir la mejor de un grupo de repetidas por sonrisa, ojos y nitidez de la cara principal.
104. Agrupar repetidas por persona protagonista (novios) aunque cambie el encuadre.
105. Detectar ráfagas largas (más de 6 tomas) y dejar 2 aunque todas sean buenas.
106. Repetidas entre dos cámaras del mismo evento (mismo momento, distinto ángulo): no apartarlas.
107. Ordenar por hora corregida cuando las cámaras tienen la hora desfasada (detectar el desfase).
108. Detectar el desfase de hora entre cámaras con las fotos del mismo momento (CLIP muy parecido).
109. Repetidas con zoom distinto: tratarlas como distintas si el encuadre cambia mucho.
110. Repetidas con orientación distinta (vertical/horizontal): nunca apartarlas.
111. Usar SFace (identidad) para «misma gente» también en caras pequeñas con un umbral propio.
112. Fotos de grupo: elegir la que tiene más ojos abiertos entre las repetidas.
113. Ojos cerrados: confirmar con la malla facial de dos fotos seguidas (parpadeo).
114. Ojos cerrados a propósito (beso, oración): no apartarlas si el momento lo explica.
115. Detectar «mirando hacia abajo» para no confundirlo con ojos cerrados.
116. Movidas: usar la nitidez de la cara principal antes que la del fondo.
117. Movidas a propósito (barrido, fuegos): no apartarlas si el sujeto está nítido.
118. Fotos de baile con movimiento: aceptar más desenfoque de movimiento.
119. Desenfoque por foco fallido (fondo nítido, cara borrosa): motivo propio «foco atrás».
120. Gemma: pedir su opinión solo en las dudosas para ahorrar tiempo de GPU.
121. Gemma en lotes más grandes cuando hay memoria de GPU libre.
122. Cachear CLIP y Gemma por foto entre reintentos (ya existe cache_pruebas: llevarlo al evento real).
123. Selección incremental: si se añaden fotos, solo analizar las nuevas.
124. Explicar cada apartada con una frase corta y la foto que se queda al lado.
125. Mostrar en el registro las parejas dudosas (distancia CLIP entre 0,05 y 0,09).
126. Aprender de las recuperadas: si el usuario recupera repetidas a 0,07, subir el umbral.
127. ★ Guardar las correcciones del usuario y usarlas como banco de pruebas automático.
128. Detectar tomas «al techo/al piso» también en Windows con CLIP («foto del suelo»).
129. Detectar tomas fallidas sin nadie (pared, cielo) con CLIP en Windows.
130. Detectar fotos con la mano o el objetivo tapando parte.
131. Detectar fotos con flash que no disparó (muy oscuras pero no negras).
132. Detectar fotos quemadas parcialmente (ventana) sin apartarlas si la cara está bien.
133. Detectar personas cortadas por el borde (cabeza cortada) como motivo leve.
134. Detectar a alguien que se cruza delante (espalda en primer plano).
135. Detectar cámaras/teléfonos de invitados tapando a los novios.
136. Detectar caras de invitados con gesto raro en fotos de grupo (medio parpadeo).
137. Puntuación estética con CLIP («foto profesional de boda») para desempatar.
138. Proteger fotos únicas de personas que salen poco (abuelos, niños).
139. Proteger la primera foto de cada momento importante (anillos, beso, brindis).
140. Detectar momentos clave con CLIP (anillos, pastel, ramo) y nunca dejarlos vacíos.
141. Límite por momento: no apartar más del 70 % de un momento salvo que todas estén mal.
142. Modo «solo repetidas» y modo «solo defectos» en Ajustes.
143. Modo «agresivo» para eventos de 2.000+ fotos.
144. Mostrar el % apartado comparado con eventos anteriores del mismo tipo.
145. Avisar si aparta más del 30 % (posible problema) antes de mover.
146. Previsualizar la selección antes de moverla (botón «Revisar antes»).
147. Selección en el Mac igual de buena que en Windows (CLIP en Apple Silicon).
148. Usar las mismas reglas en Mac y Windows con las mismas escalas (unificar umbrales).
149. Calibrar el detector de caras YuNet en fotos de noche (falsos negativos).
150. Detectar caras de perfil (YuNet falla con perfiles).
151. Ignorar caras pintadas o en cuadros/pantallas (falsas caras).
152. ★ Extender la regla de «cara falsa en foto nítida» a más casos (hoy solo conf<0,75 y malla<0,1).
153. Usar la malla facial para medir sonrisa y elegir la mejor de un grupo.
154. Detectar la novia (vestido blanco) para darle prioridad en los grupos.
155. Recortes de cara a 100 % en la hoja de revisión para ver nitidez real.
156. Pasar la vista previa grande (no 256 px) a la nitidez para fotos dudosas.
157. Leer la vista previa grande del CR2/NEF (la mayor) solo cuando haga falta.
158. Medir la nitidez en la zona de enfoque que guarda la cámara (AF point en EXIF).
159. Usar el punto de enfoque del EXIF para saber qué cara debía estar nítida.
160. Detectar desenfoque por apertura muy abierta (f/1.4) sin llamarlo «movida».
161. Separar «trepidación» (cámara movida) de «sujeto movido».
162. Ajustar la nitidez esperada por ISO (ruido alto engaña a la medida).
163. Ajustar la nitidez esperada por distancia focal y velocidad (regla 1/focal).
164. Detectar fotos idénticas por error (mismo archivo copiado dos veces) y quitar la copia.
165. Detectar fotos de prueba de luz al inicio del evento (pared gris) y apartarlas.
166. Detectar fotos de la tarjeta de otro evento mezcladas (fecha muy distinta).
167. Separar automáticamente dos eventos del mismo día en la misma tarjeta.
168. Selección también para JPEG de la cámara (Modo selección) con las mismas reglas.
169. Selección para videos cortos (clips inútiles de 1 s).
170. Panel con el tiempo de cada parte de la Selección (caras, CLIP, Gemma).
171. Paralelizar la lectura de vistas previas de la Selección (hoy secuencial).
172. Usar numpy en la nitidez como se hizo en nivelar.
173. Reducir la resolución de CLIP en fotos muy parecidas (ráfagas) para ir más rápido.
174. Saltar Gemma en repetidas ya decididas por CLIP.
175. Descargar los modelos de IA en segundo plano antes del primer evento.
176. Verificar la integridad de los modelos (hash) al arrancar.
177. Avisar con tiempo si falta memoria de GPU para Gemma y usar la CPU.
178. Elegir el tamaño de Gemma según la GPU (pequeño en tarjetas de 6 GB).
179. Usar la GPU de forma compartida con DxO sin bloquearse (turnos).
180. Selección «en segundo plano» mientras DxO procesa las primeras fotos.
181. Repetidas entre la Selección y CineSlide: que la presentación no use dos casi iguales.
182. Banco de pruebas con BODA 27 y ZONA 11 completos (ya medidos) en tests/datos.
183. Prueba de regresión: el número de apartadas del banco no cambia sin querer.
184. Hoja de contacto automática de lo apartado en cada evento (como las de estos días).
185. Guardar la hoja en «Original/Fotos malas» para revisarla con calma.
186. Marcar en la hoja las dudosas en ámbar y las seguras en rojo.
187. Revisar la regla «se le ve la cara» con más eventos (hoy salvaba 35 repetidas).
188. Revisar la regla «tener algo mejor» con fotos de grupo grandes.
189. Ajustar CLIP_DUP_BURST (0,09) con eventos de baile rápido.
190. Probar CLIP_DUP_NEAR de 0,07 en eventos con muchas poses repetidas.
191. Mostrar en Ajustes «Esta boda: 18 % apartadas · media de tus bodas: 15 %».
192. Detectar fotos con mucho ruido (ISO 12.800) y mandarlas a revisar, no apartar.
193. Detectar aberraciones (flare fuerte) como motivo leve.
194. Avisar de suciedad en el sensor (mancha en la misma posición en muchas fotos).
195. Detectar el horizonte muy torcido y proponer enderezar en vez de apartar.
196. Elegir la mejor foto de cada momento para el resumen del cliente.
197. «Top 50» automático del evento con CLIP + caras + nitidez.
198. Detectar fotos favoritas del fotógrafo (estrellas en el EXIF) y protegerlas.
199. Respetar fotos marcadas con estrellas/color en la cámara.
200. ★ Documentar en el README todas las reglas de la Selección con sus umbrales actuales.

## 3. IA local nueva

201. ★ Elegir automáticamente las fotos de la presentación (CineSlide) con CLIP: variedad de momentos y las mejores caras.
202. Clasificar cada foto por momento de la boda (preparativos, ceremonia, fiesta) con CLIP.
203. Carpetas por momento en la entrega como opción («1 Preparativos», «2 Ceremonia»…).
204. Etiquetas automáticas en el XMP (anillos, pastel, baile) para buscar en Lightroom.
205. Reconocer a los novios con SFace y etiquetar las fotos donde salen.
206. «Fotos de cada invitado»: agrupar por cara para entregar por persona.
207. Buscar fotos por texto («el brindis», «la novia con su papá») con CLIP.
208. Pie de foto automático corto para redes con un modelo local.
209. Detectar la mejor foto de portada del álbum.
210. Proponer un orden de álbum por momentos y variedad.
211. Detectar fotos verticales buenas para historias de Instagram.
212. Recorte inteligente 9:16 y 1:1 centrado en las caras.
213. Enderezar el horizonte con detección de líneas.
214. Corregir verticales (perspectiva) en fotos de iglesia.
215. Quitar ojos rojos automáticamente.
216. Detectar granos/espinillas para mandar a retoque solo las fotos con piel visible.
217. Elegir qué fotos pasan por Retouch4me (solo las que tienen caras grandes) para ahorrar horas.
218. Retoque de piel local suave como plan B si Retouch4me no está.
219. Eliminación de ruido local con un modelo pequeño como plan B de DxO.
220. Escalado ×2 local para fotos recortadas.
221. Mejora de cielos (detectar cielo quemado).
222. Detección de basura en la escena (botellas, cables) para avisar.
223. Detectar el logotipo/marca de agua para no ponerla sobre caras.
224. Estimar la calidad de la luz de cada foto (dura, suave) para el informe.
225. Detectar sonrisas para el «Top» de fotos.
226. Detectar emociones (lágrimas, risa) para la presentación.
227. Detectar niños y priorizarlos en fotos familiares.
228. Detectar a la persona que habla (micrófono) en discursos.
229. Detectar el primer baile y la entrada de los novios por la escena.
230. Elegir la música de CineSlide según el ritmo del evento (fiesta vs. ceremonia).
231. Ajustar la duración de cada foto de la presentación a su interés.
232. Detectar fotos duplicadas entre eventos (misma pareja de sesión previa).
233. Modelo propio de «foto buena» entrenado con lo que el usuario entrega y aparta.
234. Afinar CLIP con fotos de boda del usuario (adaptador pequeño).
235. Medir cuánto acierta cada IA en cada evento y mostrarlo.
236. Usar la NPU del procesador si existe (DirectML) para CLIP.
237. Cuantizar CLIP a int8 para ir más rápido en CPU.
238. Cargar los modelos una sola vez y mantenerlos entre eventos si hay memoria.
239. Liberar la memoria de la GPU al terminar la Selección para que DxO vaya más rápido.
240. Elegir el dispositivo (GPU/CPU) según lo que esté usando DxO en ese momento.
241. Asistente local en lenguaje natural: «¿cuántas fotos de la ceremonia hay?».
242. Resumen escrito del evento al terminar (momentos, número de fotos, duración).
243. Detectar problemas de la cámara (siempre subexpone) y avisar al fotógrafo.
244. Consejos de toma tras el evento («muchas movidas a 1/60 en la fiesta»).
245. Detectar la hora de la puesta de sol para marcar la «hora dorada».
246. Agrupar fotos por lugar si traen GPS.
247. Transcribir los videos cortos para el tráiler (si los hay).
248. Elegir clips del tráiler con las mismas IA (enlace con Tráiler automático).
249. Detección de rostros con un modelo más nuevo que YuNet 2023 si mejora en noche.
250. Comparar YuNet con el detector de MediaPipe en el banco y quedarse con el mejor.
251. Probar SFace int8 vs. float en precisión de «misma persona».
252. Probar MobileNetV3 vs. CLIP para huella de parecido (¿hace falta aún MobileNet?).
253. Quitar modelos que ya no se usan para aligerar el instalador.
254. Descargar Gemma solo si la GPU la puede usar (ahorra GB en PCs sin GPU).
255. Pantalla «IA de RawFlow» con el estado de cada modelo y su tamaño.
256. Botón «Probar la IA» con 10 fotos de ejemplo incluidas.
257. Registro de la versión de cada modelo en el reporte.
258. Aviso claro si la IA se desactiva sola (falta de memoria) y por qué.
259. Opción para no usar nunca la GPU (PC compartido).
260. ★ Documentar qué hace cada IA local y en qué paso (hoy hay que leer el código).

## 4. Rendimiento y uso del equipo

261. ★ Usar numpy en la nitidez y medidas de la Selección (como nivelar: de 79 a 10 ms por foto).
262. ★ Leer las vistas previas de la Selección en varios hilos (Qt suelta el GIL al decodificar).
263. Medir con perfiles reales qué paso de RawFlow gasta CPU propia (no la de los programas).
264. Bajar la CPU de RawFlow mientras DxO trabaja (el i7 está limitado a 65 W).
265. Prioridad «por debajo de lo normal» para todo lo que no sea el programa del paso activo.
266. Mostrar en Ajustes el límite de potencia detectado y cuánto tiempo cuesta.
267. Elegir cuántas tandas de DxO lanzar según núcleos y potencia real.
268. Medir el disco: mover a un SSD temporal si el destino es un disco lento.
269. Copiar de la tarjeta con dos hilos (lectura y escritura solapadas).
270. Verificar la copia con xxhash en vez de comparar tamaños (más seguro, igual de rápido).
271. Evitar leer dos veces cada RAW (copia + vista previa): sacar la vista previa durante la copia.
272. Cachear miniaturas del evento para la pantalla de inicio y Fotos malas.
273. Miniaturas progresivas: primero 64 px, luego 380 px.
274. Cargar las miniaturas de Fotos malas en varios hilos.
275. Pausar las animaciones cuando la ventana está minimizada o tapada.
276. Bajar a 30 fps las animaciones de fondo durante un evento.
277. Repintar solo lo que cambia en el panel en vivo (no todo el panel).
278. Medir el tiempo de arranque de RawFlow y bajarlo (importar módulos pesados tarde).
279. Importar OpenCV, numpy y torch solo cuando se necesitan.
280. Precalentar Bridge solo si el evento lo va a usar (ya existe: revisar que no se abra de más).
281. Arrancar DxO antes de terminar de copiar (ya se hace a medias: ampliarlo).
282. Lanzar Retouch4me en cuanto haya 50 JPEG, sin esperar a todos.
283. Lanzar Luminar en paralelo por tandas si Retouch4me va lento.
284. Paralelizar JPEGmini con CineSlide siempre que haya 40+ fotos (ya existe: medir el ahorro real).
285. Estimar mejor los tiempos con el ritmo de las últimas 40 fotos en todos los pasos.
286. Aprender el ritmo de cada programa por cámara y resolución.
287. Detectar estrangulamiento térmico y avisar («la CPU baja a 2,7 GHz»).
288. Mantener el PC despierto solo durante el evento (no después).
289. Apagar monitores durante el evento sin afectar la lectura de pantalla.
290. Limitar la RAM de Gemma/CLIP para que no compita con Luminar.
291. Liberar memoria de Qt (imágenes en caché) al terminar cada paso.
292. Vigilar la memoria de Luminar y reiniciarlo si pasa de un límite antes de que se cuelgue.
293. Vigilar la memoria de Bridge (se colgó en la prueba A/B).
294. Exportar de Bridge en tandas de 300 si el evento es muy grande.
295. Reducir las capturas de pantalla de la automatización (cada captura cuesta CPU).
296. OCR solo de la zona de interés (no de toda la pantalla).
297. Cachear resultados de OCR entre comprobaciones seguidas sin cambios de pantalla.
298. Usar UI Automation en vez de OCR donde el programa lo permita.
299. Comprobar archivos con eventos del sistema (ReadDirectoryChanges) en vez de sondear.
300. Sondear carpetas cada 2 s en vez de 0,5 s cuando no hay cambios.
301. Escribir el registro con búfer (menos escrituras al disco).
302. Rotar registro.log por tamaño (hoy crece sin límite).
303. Comprimir los diagnósticos viejos.
304. Borrar diagnósticos de más de 30 días.
305. Medir el espacio libre antes de empezar con lo que ocupará todo el evento.
306. Borrar los archivos de paso en cuanto un paso queda verificado (no al final).
307. Usar enlaces duros en vez de copias donde sea posible (mismo disco).
308. Mover en vez de copiar entre carpetas del mismo disco (ya se hace: auditar todos los sitios).
309. Escribir los JPEG finales directamente en su carpeta final (menos movimientos).
310. Evitar que Windows Defender escanee cada DNG nuevo (sugerir exclusión al usuario).
311. Detectar el antivirus ralentizando la copia y avisar.
312. Detectar OneDrive sincronizando la carpeta del evento y avisar.
313. Detectar discos USB lentos (USB 2) y avisar antes de copiar.
314. Medir la velocidad del lector de tarjetas y mostrarla.
315. Copiar dos tarjetas a la vez si hay dos lectores.
316. Pipeline continuo: tarjeta 2 se copia mientras la 1 va por DxO.
317. Cola de eventos: empezar el siguiente evento en cuanto el primero libera DxO.
318. Procesar dos eventos pequeños a la vez si caben.
319. Modo nocturno: empezar a una hora para no molestar.
320. Pausar el evento y reanudarlo después (hoy solo cancelar/reintentar).
321. Reanudar tras un apagado: seguir exactamente desde la última foto hecha.
322. Guardar el estado del evento cada minuto para reanudar más fino.
323. Precalcular CineSlide mientras Luminar termina las últimas fotos.
324. Medir el tiempo que el usuario espera frente a la pantalla y reducirlo.
325. Comparar la duración de cada evento con los anteriores (más rápido/lento y por qué).
326. Detectar que un programa se volvió lento tras una actualización.
327. Usar la GPU para JPEGmini si existe la opción.
328. Ajustar la calidad de exportación de Bridge (12) solo donde hace falta (ya es fija).
329. Exportar JPEG de Bridge directamente a la calidad final para evitar JPEGmini en algunos casos.
330. Medir cuánto aligera JPEGmini por evento y avisar si casi no ahorra.
331. Saltar JPEGmini si el ahorro medido es menor al 5 %.
332. Paralelizar la verificación de JPEG cortados (lee el final de cada archivo).
333. Verificar JPEG cortados solo de los nuevos (no de todo el paso).
334. Reutilizar la lista de archivos entre comprobaciones (menos listados de carpeta).
335. Evitar glob repetidos en carpetas con miles de archivos.
336. Arrancar Python 3.15 con importación perezosa (lazy imports) donde ayude.
337. Reducir el tamaño del instalador (79 MB): quitar DLL de Qt no usadas.
338. Comprimir los modelos de IA en el instalador.
339. Cargar la interfaz antes que los módulos de IA (arranque visual inmediato).
340. ★ Panel de rendimiento oculto (Ctrl+Mayús+P) con tiempos de cada paso y de cada función lenta.

## 5. Animaciones y microinteracciones

341. ★ Miniaturas que aparecen con fundido también en la pantalla de inicio (como en Fotos malas).
342. ★ Transición suave entre la pantalla de inicio y la de proceso (deslizar + fundido).
343. Cada paso que termina hace un pequeño «pulso» verde en su icono.
344. El paso activo respira suavemente (ya en Empezar: llevarlo a los pasos).
345. Barra de progreso con avance suavizado (sin saltos al recibir lotes de fotos).
346. Número de fotos que cuenta hacia arriba al cambiar (ya existe en algunos sitios: unificar).
347. Contador de tiempo «quedan» que baja parejo (ya en Bridge: llevarlo a todos los pasos).
348. Animación de «copiando» con tarjetas que vuelan a la carpeta.
349. Animación de DxO con la foto que se aclara de ruido.
350. Animación de la Selección IA: fotos que se separan en dos montones.
351. Animación de nivelar: histograma que se centra.
352. Animación de Retouch4me: un brillo que pasa por la cara.
353. Animación de Luminar: la foto toma color.
354. Animación de CineSlide: miniaturas que forman una película.
355. Animación de JPEGmini: el archivo que se encoge.
356. Confeti discreto al terminar el evento bien.
357. Sonido opcional al terminar (desactivado por defecto).
358. Al fallar un paso, sacudida corta del icono (sin parpadear).
359. Aviso que entra desde abajo con rebote suave.
360. Avisos apilados que se recolocan deslizándose (existe: revisar la prueba 161, a veces se salta fotogramas).
361. Tooltips con fundido de 120 ms.
362. Botones con hundimiento de 1 px al pulsar.
363. Botones con brillo que sigue al ratón (sutil).
364. Interruptores con deslizamiento elástico.
365. Casillas con marca dibujada (trazo animado).
366. Menú ⚙ que se despliega con escala desde el botón.
367. Diálogos que aparecen con escala 0,96 → 1 y fundido.
368. Diálogos que se cierran más rápido de lo que se abren.
369. Desenfoque del fondo cuando hay un diálogo.
370. Indicador de carga con esqueleto (bloques grises) en vez de vacío.
371. Esqueletos en la lista de eventos anteriores mientras carga.
372. Fotos malas: tarjeta que se va encogiendo y desapareciendo al recuperarla.
373. Fotos malas: las demás tarjetas se recolocan deslizándose.
374. Fotos malas: selección con un aro que crece.
375. Fotos malas: vista grande que se abre desde la tarjeta (zoom desde su sitio).
376. Fotos malas: cambiar entre «Apartada / Se quedó» con un deslizamiento.
377. Contador «Recuperar 3» que cambia con un giro de número.
378. Calendario con los días que entran deslizándose al cambiar de mes.
379. Botones Boda / XV con transición de color entre los dos.
380. Pantalla de inicio: tarjeta de la memoria USB que entra al conectarla.
381. Pantalla de inicio: animación al quitar la memoria (se va hacia abajo).
382. Muro de fotos del evento con desplazamiento lento tipo «Ken Burns».
383. Panel en vivo: cada carril (CPU, GPU, red) con gráfico de línea que se desplaza.
384. Panel en vivo: el programa que usa el equipo aparece con fundido.
385. Panel en vivo: números con cifras de ancho fijo en todos (ya en algunos).
386. Pasos que se tachan suavemente al terminar.
387. Línea de tiempo del evento que se rellena de izquierda a derecha.
388. Resumen final que aparece línea por línea.
389. Panel COMPROBADO con cada comprobación que se marca en cascada.
390. Respetar «reducir movimiento» de Windows/macOS (desactivar animaciones grandes).
391. Duraciones y curvas de animación en un solo sitio (anim.py) para toda la app.
392. Curvas de animación iguales en todos los componentes (hoy hay varias).
393. Evitar animaciones durante la lectura de pantalla de otros programas (no gastar CPU).
394. Animaciones a 60 fps con temporizador preciso (Qt.PreciseTimer).
395. Medir los fotogramas perdidos en las pruebas de animación con carga simulada.
396. Prueba que falle si una animación salta más de 16 px de golpe (como la 161).
397. Escalado de Windows 125 %/150 %: sin temblores de 1 px (ya medido: ampliarlo a todas las pantallas).
398. Icono de la barra de tareas con el progreso del evento (verde que se rellena).
399. Icono de la bandeja que gira suave mientras trabaja.
400. Notificación de Windows animada al terminar.
401. Cursor de espera solo cuando realmente bloquea.
402. Al arrastrar una carpeta a la ventana, borde que brilla.
403. Al soltar una carpeta, la tarjeta del evento se crea con un pequeño salto.
404. Lista de eventos: filas que aparecen escalonadas al abrir.
405. Barra de título propia con botones que se iluminan al pasar.
406. Maximizar/restaurar con transición de tamaño.
407. Cambio de tema (si se añade claro) con fundido.
408. Indicador de pasos desactivados (doble clic) con tachado animado.
409. Reactivar un paso con desvanecimiento del tachado.
410. Microanimación en «Copiar reporte» (el icono se convierte en ✓).
411. Botón «Reintentar» que gira su flecha al pulsar.
412. Botón «Cancelar» que pide confirmación con un deslizamiento lateral.
413. Barra de espacio libre en disco que se llena según lo que ocupará el evento.
414. Animación de «Bridge se colgó y se reabre» (icono que se reinicia).
415. Animación de reintento: el paso vuelve atrás y avanza otra vez.
416. Indicador de «modo tranquilo» que late lento cuando RawFlow toma el ratón.
417. Aviso visual cuando RawFlow devuelve el ratón al usuario.
418. Animación de enfoque con Tab (aro de foco que se desliza entre botones).
419. Placeholder de miniaturas con el color medio de la foto (como Google Fotos).
420. Fundido cruzado al cambiar la miniatura pequeña por la grande.
421. Hoja de contacto de Fotos malas con desplazamiento inercial.
422. Rueda del ratón suave en todas las listas (ya en Fotos malas).
423. Barra de desplazamiento que se adelgaza cuando no se usa.
424. Pestañas de Ajustes con indicador que se desliza.
425. Valores que cambian en Ajustes con un pequeño resaltado.
426. Al guardar Ajustes, ✓ que aparece en el botón.
427. Al encontrar un problema, el aviso empuja suavemente el contenido (no lo tapa).
428. Animaciones de error en rojo con desvanecimiento lento (no parpadeo).
429. Revisar todas las animaciones con capturas a 125/150/175 % (método de estos días).
430. ★ Catálogo de animaciones en una ventana de prueba para revisarlas todas juntas.

## 6. Interfaz y diseño

431. ★ Pantalla de resumen final con las cifras clave (fotos, apartadas, tiempo, peso ahorrado).
432. Tema claro opcional.
433. Tamaño de la interfaz ajustable (volver a ofrecer 90/100/115 % bien hecho).
434. Atajos de teclado visibles (Ctrl+N nuevo evento, Ctrl+R reintentar).
435. Paleta de comandos (Ctrl+K) para todas las acciones.
436. Arrastrar y soltar la carpeta del evento en la ventana.
437. Pantalla de inicio con los últimos 5 eventos y su estado.
438. Abrir la carpeta de entrega con un clic desde el resumen.
439. Vista de «qué hará este evento» antes de empezar (pasos y tiempo estimado).
440. Editor de pasos: activar/desactivar con interruptores además del doble clic.
441. Perfiles de evento guardados (Boda completa, XV rápida, Solo selección).
442. Mostrar los programas que faltan instalar en la pantalla de inicio.
443. Indicador de salud del sistema (disco, GPU, programas) siempre visible.
444. Ventana compacta (mini) para tenerla en una esquina durante el evento.
445. Modo pantalla completa para el monitor del evento.
446. Recordar la posición y tamaño de la ventana por monitor.
447. Nombres de evento sugeridos con fecha y tipo (ya existe: añadir el nombre de los novios).
448. Campo para el nombre de los novios que se usa en carpetas y presentación.
449. Vista de calendario de eventos pasados.
450. Buscador de eventos por nombre o fecha.
451. Iconos de paso coherentes en grosor y tamaño (revisar stepicons).
452. Contraste AA en todos los textos (ya en FAINT: revisar el resto).
453. Unificar los radios de esquina (R_CARD, R_BTN…) en todos los diálogos.
454. Unificar márgenes con una escala de 4/8/12/16/24.
455. Tipografía: un solo tamaño base por tipo de texto (ya hay FS: auditar los sueltos).
456. Cifras tabulares en todos los números que cambian.
457. Botones primarios con un solo estilo en toda la app.
458. Estados vacíos con ilustración y una acción («Aún no hay eventos · Empezar»).
459. Mensajes de error con qué pasó, por qué y qué hacer.
460. Enlace «Ver en el registro» junto a cada aviso.
461. Ajustes organizados por pestañas (Proceso, IA, Entrega, Avanzado).
462. Ajustes con buscador.
463. Explicación corta bajo cada ajuste.
464. Restablecer ajustes por sección.
465. Exportar/importar ajustes a un archivo (para el Mac o un PC nuevo).
466. Vista previa de la entrega (estructura de carpetas) antes de empezar.
467. Panel de «programas detectados» con versión de cada uno.
468. Aviso de programa desactualizado (Luminar, DxO) con enlace.
469. Selector de monitor para los programas del evento más visible.
470. Botón «Mostrar lo que hace RawFlow» que trae al frente el programa activo.
471. Mostrar en qué monitor está trabajando RawFlow.
472. Bloqueo visual cuando RawFlow usa el ratón (franja arriba «RawFlow está pulsando»).
473. Barra de título con el nombre del evento en curso.
474. Indicador del paso en el icono de la barra de tareas (número).
475. Menú contextual en la bandeja (Abrir, Pausar, Ver registro).
476. Ventana «Acerca de» con versión, novedades y modelos de IA.
477. Novedades de la versión al abrir tras actualizar (NOVEDADES no se actualiza desde la 4.86).
478. ★ Rellenar NOVEDADES con las versiones 4.87–5.13 para que se vean al actualizar.
479. Página de ayuda integrada con los flujos (evento, recuperar fotos, reintentar).
480. Primer arranque guiado (programas, carpeta de entrega, IA).
481. Comprobar permisos y programas en el primer arranque con botones para arreglar.
482. Iconos de estado de cada programa (instalado, licencia, versión).
483. Avisar licencias vencidas de Imagen/Luminar/DxO antes de empezar.
484. Diálogo de «¿seguro?» solo para acciones destructivas.
485. Deshacer la última acción (recuperar foto, desactivar paso).
486. Mostrar dónde está cada carpeta del evento con rutas cortas.
487. Copiar ruta de una carpeta con un clic.
488. Abrir el evento en Lightroom/Bridge desde RawFlow.
489. Pantalla de inicio con el espacio libre de cada disco.
490. Selector de carpeta de entrega con discos favoritos.
491. Avisar si la carpeta de entrega está en el Escritorio de OneDrive.
492. Diseño responsive para ventanas pequeñas (1366×768).
493. Revisar la interfaz a 1080p y 1440p con capturas automáticas.
494. Iconos SVG nítidos a cualquier escala (revisar los PNG que quedan).
495. Cursor de mano en todo lo pulsable (ya instalado: auditar).
496. Foco visible con teclado en todos los controles.
497. Ventana de Fotos malas más grande por defecto en monitores grandes.
498. Diálogos con botón primario a la derecha siempre.
499. Textos de botones como verbos («Recuperar», «Seguir»), revisar los que no.
500. ★ Revisión de diseño completa con capturas offscreen de todas las pantallas en cada versión.

## 7. Pantalla de proceso y datos en vivo

501. ★ Mostrar la foto que se está procesando en cada paso (miniatura que cambia).
502. ★ Tiempo total estimado del evento siempre visible, recalculado con el ritmo real.
503. Hora estimada de fin («termina a las 03:40»).
504. Tiempo de cada paso comparado con lo estimado (verde/ámbar).
505. Fotos por minuto de cada paso en vivo.
506. Gráfico pequeño del ritmo de cada paso.
507. Mostrar qué fotos se reintentaron y por qué.
508. Mostrar cuántas fotos quedan por paso, no solo el total.
509. Indicar en qué tanda va DxO («tanda 2 de 4»).
510. Estado de Bridge: exportando, esperando, reabriendo.
511. Estado de Retouch4me con la foto actual.
512. Estado de Luminar con el porcentaje que muestra Luminar.
513. Estado de CineSlide con el render del video.
514. Estado de JPEGmini con MB ahorrados en vivo.
515. Uso de CPU/GPU/RAM por programa en el panel (ya hay «Usan el equipo»: añadir cifras).
516. Temperatura de la CPU/GPU si se puede leer.
517. Velocidad del disco de destino en vivo.
518. Espacio libre del disco en vivo con aviso si baja de lo necesario.
519. Línea de tiempo con cada paso y su duración real al terminar.
520. Historial de eventos con la duración de cada paso para comparar.
521. Panel «¿Por qué tarda?»: el paso más lento y la razón probable.
522. Aviso si un programa lleva mucho sin avanzar (antes del tiempo de reintento).
523. Mostrar el siguiente reintento programado y cuándo será.
524. Mostrar si RawFlow está esperando al usuario (diálogo abierto).
525. Mostrar «Fotos malas se cierra sola en 1:58» también en la pantalla principal.
526. Mostrar las apartadas por motivo en la pantalla de proceso.
527. Botón para abrir Fotos malas durante el evento sin pararlo.
528. Mostrar las fotos niveladas por RawFlow con su ajuste (+0,3, −0,2).
529. Mostrar el ahorro de JPEGmini en GB al terminar.
530. Mostrar el número de caras detectadas y momentos del evento.
531. Panel COMPROBADO con enlaces a cada carpeta comprobada.
532. Mostrar las fotos que no pasaron la comprobación y su motivo.
533. Botón «Rehacer solo estas» desde COMPROBADO.
534. Mostrar el número de la foto final que recibió cada original.
535. Exportar el resumen del evento a PDF para el cliente o el archivo.
536. Captura automática del resumen final en la carpeta del evento.
537. Notificación al móvil al terminar (si el usuario la configura).
538. Mensaje de Telegram/WhatsApp propio al terminar (opcional, con su token).
539. Página web local con el estado del evento para verlo desde el móvil en la misma red.
540. Panel en vivo que no cambie de alto (ya en «Usan el equipo»: aplicarlo al resto).
541. Textos del panel cortos que no se corten a 1080p.
542. Cifras con separador de miles en todos lados.
543. Tiempos siempre en mm:ss o h:mm:ss coherentes.
544. Avisos del evento agrupados al final (no mezclados con el progreso).
545. Filtro en el registro en vivo (solo avisos, solo un paso).
546. Buscar texto en el registro en vivo.
547. Copiar una línea del registro con clic derecho.
548. Colores por paso en el registro en vivo.
549. Marcar en el registro la hora de inicio de cada paso.
550. Contador de reintentos por paso en la pantalla.
551. Indicador de que la pantalla del evento está apagada (monitores) y cómo encenderla.
552. Modo «presentación» para enseñar el proceso a un cliente.
553. Botón «Pausar después de este paso».
554. Botón «Saltar este paso» con confirmación.
555. Reordenar pasos opcionales (CineSlide antes de JPEGmini).
556. Mostrar el uso de la red (Imagen AI sube fotos).
557. Ritmo de subida a Imagen y tiempo restante de subida.
558. Mostrar la cola de eventos pendientes.
559. Barra de progreso global ponderada por el tiempo de cada paso (no por número de pasos).
560. ★ Mantener el número gigante de la pantalla de proceso sin saltos al cambiar de paso.

## 8. Ventana «Fotos malas» y revisión

561. ★ Ver la apartada y la que se quedó lado a lado directamente en la tarjeta (al pasar el ratón).
562. ★ Atajos: flechas para moverse, Espacio para elegir, R para recuperar.
563. Comparar a 100 % con zoom sincronizado entre las dos fotos.
564. Agrupar las tarjetas por momento con un encabezado de hora.
565. Ordenar por motivo, por hora o por duda de Gemma.
566. Filtro rápido por motivo con chips.
567. Mostrar la distancia CLIP de cada repetida (para entender la decisión).
568. Mostrar la nitidez medida en las movidas.
569. Marcar «nunca apartar fotos así» para aprender.
570. Recuperar todo un grupo de repetidas de una vez.
571. Cambiar cuál se queda en un grupo de repetidas (intercambiar).
572. Vista de grupo: todas las fotos del momento con la elegida resaltada.
573. Estrella para marcar favoritas desde la revisión.
574. Exportar la lista de recuperadas para el informe.
575. Deshacer la última recuperación.
576. Ver la foto original a pantalla completa con doble clic (ya existe: añadir flechas).
577. Cargar la vista grande en segundo plano mientras se mira la tarjeta.
578. Indicar las fotos ya vistas (tenues).
579. Contador «revisadas 20 de 76».
580. Barra de progreso de miniaturas mientras cargan.
581. Pausar la cuenta atrás al mover el ratón sobre la ventana.
582. Extender la cuenta atrás con un clic («+2 min»).
583. Recordar el tamaño de la ventana y de las tarjetas.
584. Control de tamaño de tarjetas (pequeñas/grandes).
585. Modo lista con detalles (nombre, motivo, hora, cámara).
586. Abrir la carpeta de la foto en el Explorador.
587. Mostrar la hora de la toma en cada tarjeta.
588. Mostrar la cámara en cada tarjeta si hay varias.
589. Mostrar la cara recortada en las de ojos cerrados.
590. Mostrar la zona movida en las movidas (resaltado).
591. Revisar después del evento sin prisa (abrir Fotos malas de eventos pasados, ya existe: hacerlo visible).
592. Recuperar después del evento y procesarlas solas (ya existe: explicarlo mejor).
593. Borrar definitivamente las malas con confirmación (hoy nunca se borran).
594. Mover las malas a la papelera en vez de borrar.
595. Exportar las malas a otra carpeta para el cliente que las pida.
596. Estadística de cuántas recupera el usuario por motivo.
597. Aviso si el usuario recupera más del 30 % (la Selección se equivoca en este evento).
598. Tarjetas accesibles con lector de pantalla (nombre y motivo).
599. Contraste de las etiquetas de motivo revisado (gris sobre gris).
600. Etiqueta de motivo con icono además del color.
601. Fotos verticales con su tarjeta adaptada (sin hueco).
602. Miniaturas con el recorte de la cara en las verticales.
603. Cargar las miniaturas visibles primero (las de abajo después).
604. Liberar las miniaturas que salen de la vista en listas muy largas.
605. Probar la ventana con 1.000 apartadas (rendimiento).
606. Probar la ventana con nombres muy largos.
607. Probar la ventana a 125/150/175 % de escala.
608. Probar la ventana sin Gemma (texto de Gemma vacío).
609. Tooltip con el motivo completo y la foto que se queda.
610. ★ Abrir la ventana en el monitor donde está el usuario, no en el del evento.

## 9. Automatización de programas

611. ★ Detectar ventanas de error de todos los programas (no solo Bridge) y reabrir al momento.
612. ★ Cerrar a la fuerza cualquier programa colgado en el reintento (no solo Bridge y Luminar).
613. Reintentar solo las fotos que faltan en todos los pasos (ya en Bridge y Retouch: auditar el resto).
614. Captura de diagnóstico en cada reintento con lo que veía el OCR.
615. Detectar actualizaciones de programas que cambian menús (texto no encontrado) y avisar.
616. Lista de textos esperados por versión de cada programa.
617. Probar la automatización con capturas guardadas (sin abrir el programa).
618. Banco de capturas de cada diálogo de cada programa para pruebas.
619. Usar UI Automation en Bridge para el menú Exportar (más fiable que OCR).
620. Usar línea de comandos de DxO si existe (sin interfaz).
621. Usar la API/CLI de Luminar si aparece.
622. Usar la API de Imagen AI directamente (si la ofrecen) en vez de la app.
623. Retouch4me por su motor (retouch_engine) siempre que se pueda.
624. JPEGmini por línea de comandos si la versión lo permite.
625. Verificar que DxO usa DeepPRIME XD3 y DNG comprimido en cada evento (ya se verificó a mano).
626. Leer los ajustes de DxO del archivo de preferencias en vez de la pantalla.
627. Detectar DxO sin licencia antes de empezar.
628. Detectar Luminar pidiendo iniciar sesión y avisar al usuario.
629. Detectar Luminar con anuncio y cerrarlo (ya existe: ampliar a más anuncios).
630. Detectar Luminar en blanco y reabrir con pantallas encendidas (ya existe: medir cuántas veces pasa).
631. Detectar diálogos de Windows (UAC, actualización) que tapan al programa.
632. Detectar notificaciones de Windows que tapan botones y cerrarlas.
633. Modo «no molestar» de Windows durante el evento.
634. Detectar que el usuario movió la ventana del programa y devolverla.
635. Trabajar en el monitor izquierdo siempre (ya existe: verificar con un solo monitor).
636. Con un solo monitor, minimizar la ventana del usuario mientras se pulsa (o avisar).
637. Clic atómico en todos los sitios (ya existe: auditar los que no).
638. Devolver el teclado al usuario lo antes posible tras escribir.
639. No escribir nunca en una ventana que no es la esperada (comprobar el título antes).
640. Comprobar el foco antes de cada tecla en diálogos de guardado.
641. Escribir rutas con el portapapeles respaldando el del usuario.
642. Restaurar el portapapeles del usuario después.
643. Tiempos de espera adaptativos según la velocidad medida del programa.
644. Reintentos con espera creciente (1, 2, 4 s) en vez de fijos.
645. Detectar «No responde» en el título y esperar antes de cerrar.
646. Distinguir colgado de ocupado (uso de CPU del proceso).
647. Registrar cada clic con su captura en un modo depuración.
648. Repetir automáticamente el paso entero solo si nada avanzó en N minutos.
649. Salvar lo hecho y seguir (ya existe _salvage: mostrar qué se apartó).
650. Comprobar el resultado de cada programa con su propio criterio (JPEG enteros, ya existe).
651. Comprobar que Retouch4me aplicó el retoque (comparar con el original).
652. Comprobar que Luminar aplicó CINEMA (ya existe: ajustar el umbral «casi no cambia»).
653. Comprobar que Bridge exportó con calidad 12 (leer la tabla de cuantización del JPEG).
654. Comprobar que el perfil de color de los JPEG es sRGB.
655. Comprobar la resolución de los JPEG finales.
656. Comprobar que los metadatos (fecha, cámara) siguen en los JPEG finales.
657. Copiar los metadatos si un programa los borra.
658. Copyright y autor en los metadatos de todas las fotos finales.
659. Quitar el GPS de las fotos entregadas (opción de privacidad).
660. Detectar que Imagen AI cambió el proyecto o perfil por su cuenta.
661. Verificar el perfil de Imagen antes de subir (ya existe: mostrarlo en el panel).
662. Imagen AI: reanudar subidas cortadas sin subir todo.
663. Imagen AI: detectar créditos insuficientes antes de subir.
664. Imagen AI: estimar coste del evento en créditos.
665. Bridge: limpiar su caché si crece demasiado.
666. Bridge: abrir sin generar miniaturas de alta calidad (más rápido).
667. Bridge: desactivar la generación de previsualizaciones de 100 %.
668. Bridge: usar «Exportar a JPEG» por script de ExtendScript si está disponible.
669. Bridge: exportar en segundo plano sin traer la ventana al frente.
670. DxO: procesar por tandas de tamaño adaptativo a la GPU.
671. DxO: detectar fotos que DxO rechaza (formato) y avisar.
672. DxO: no reabrir si ya está abierto con el lote correcto.
673. Retouch4me: elegir solo las fotos con caras (ahorra horas).
674. Retouch4me: intensidad por tipo de foto (retrato vs. grupo).
675. Luminar: aplicar el preset por lotes más pequeños si se cuelga con 1.000.
676. Luminar: cerrar catálogos viejos que lo ralentizan.
677. Luminar: limpiar su caché al terminar.
678. CineSlide: reintento con menos fotos si falla por memoria.
679. JPEGmini: comprobar que no reduce la resolución.
680. JPEGmini: saltar fotos ya optimizadas.
681. Cerrar al final todos los programas que abrió RawFlow (y solo esos).
682. No cerrar programas que el usuario tenía abiertos antes del evento.
683. Lista de programas que nunca se cierran (ya existe _KEEP_BG_WORDS: hacerla visible en Ajustes).
684. Registrar los programas que se cerraron y por qué.
685. Programas que tardan en cerrar: esperar y luego forzar con aviso.
686. Detectar dos instancias del mismo programa y cerrar la sobrante.
687. Lanzar los programas con su directorio y PATH limpios (evita que Bridge cargue DLL de RawFlow).
688. Lanzar Bridge sin heredar el directorio de DLL de RawFlow (causa del bloqueo del instalador).
689. Reintento rápido en el menú cuando Bridge recién abierto no despliega (ya existe: medir).
690. ★ Prueba con Bridge real semanal (A/B de 14 fotos) para detectar cambios de Adobe.

## 10. Mover, tarjetas y copias

691. ★ Copia de seguridad simultánea a un segundo disco mientras se copia de la tarjeta.
692. Verificar la copia con suma de comprobación antes de formatear la tarjeta.
693. Botón «Expulsar tarjeta» seguro al terminar la copia.
694. Recordar qué tarjetas ya se copiaron (por número de serie del volumen).
695. Avisar si se mete una tarjeta ya copiada.
696. Importar solo las fotos nuevas de una tarjeta parcialmente copiada (ya existe: mostrarlo).
697. Detectar fotos con fecha de cámara equivocada (año 2000) y avisar.
698. Corregir la fecha de una cámara desfasada en todas sus fotos.
699. Renombrar por fecha y hora al importar (opción).
700. Mantener el nombre original en los metadatos.
701. Separar por cámara al importar si hay varias.
702. Importar videos a su propia carpeta.
703. Importar desde el teléfono (MTP) además de tarjetas.
704. Importar desde una carpeta de red.
705. Copiar a la vez desde dos lectores.
706. Copiar en orden de toma para que DxO empiece por las primeras.
707. Mostrar la velocidad de copia y el tiempo restante.
708. Copiar en segundo plano mientras el usuario prepara el evento.
709. Detectar tarjetas con errores de lectura y reintentar solo esos archivos.
710. Guardar un informe de archivos ilegibles de la tarjeta.
711. Recuperar fotos borradas de la tarjeta (avisar que existe esa opción, con un programa aparte).
712. Detectar archivos RAW dañados (cabecera mala) al importar.
713. No importar archivos ocultos del sistema de la cámara.
714. Importar los XMP de la cámara si existen.
715. Copiar con el atributo de fecha original.
716. Avisar si el disco de destino no tiene espacio para la tarjeta entera.
717. Elegir disco de destino automáticamente por espacio libre.
718. Política de borrado de originales configurable (hoy se borran los RAW al final).
719. Mantener los RAW originales una semana antes de borrarlos (papelera propia).
720. Archivar eventos viejos a un disco de archivo con un clic.
721. Comprimir eventos archivados (DNG ya comprimidos: medir si vale la pena).
722. Índice de eventos archivados para encontrarlos.
723. Copia en la nube opcional al terminar.
724. Verificar la copia de seguridad al día siguiente (sumas).
725. Avisar si el disco de copias se está llenando.
726. Rotación de copias (borrar las más viejas del disco de copias).
727. Detectar el disco de copias por su nombre de volumen.
728. Importar varias tarjetas en un mismo evento con un solo botón.
729. Unir eventos que se importaron por separado.
730. Separar un evento en dos si se importó junto.
731. Deshacer una importación (borrar lo copiado si fue error).
732. Mostrar miniaturas de la tarjeta antes de importar.
733. Elegir solo algunas fotos de la tarjeta para importar.
734. Detectar duplicados al importar dos veces la misma tarjeta.
735. Importar con nombres de cámara (A/B) si hay segundo fotógrafo.
736. Leer el número de serie de la cámara para identificar fotógrafo.
737. Avisar de batería baja en portátiles antes de copiar.
738. Avisar si el PC se va a suspender durante la copia.
739. Seguir la copia si la tarjeta se desconecta un momento (reintento).
740. ★ Prueba de copia con una tarjeta simulada que falla a mitad (para que nunca se pierda nada).

## 11. Entrega y carpetas finales

741. ★ Galería web local de entrega (HTML) con las fotos finales para enseñar al cliente.
742. Carpeta de entrega para redes (1080 px, ligera).
743. Carpeta de entrega para imprimir (alta resolución, sRGB/AdobeRGB).
744. Marca de agua opcional en la versión para redes.
745. Nombres de archivo con el nombre de los novios.
746. Numeración continua por momentos.
747. Archivo LEEME para el cliente con lo que contiene la entrega.
748. Comprimir la entrega en ZIP partido para enviar.
749. Subir la entrega a un servicio (Drive/Dropbox) con el enlace al terminar.
750. Generar un código QR del enlace de la entrega.
751. Contraseña para la galería del cliente.
752. Selección del cliente: página donde marca sus favoritas.
753. Recibir las favoritas del cliente y armar el álbum.
754. Carpeta de favoritas del fotógrafo.
755. Carpeta «Top 50» automática.
756. Presentación + fotos en una sola carpeta lista para USB.
757. Copiar la entrega a una memoria USB del cliente con un clic.
758. Etiqueta de la memoria USB con el nombre del evento.
759. Verificar la copia a la USB del cliente.
760. Formatear la USB del cliente (con confirmación).
761. Entregar también los DNG si el cliente los pide (opción).
762. Quitar los archivos de paso de la entrega (ya existe: revisar que no quede nada).
763. Informe de la entrega (número de fotos, tamaño, fecha).
764. Historial de entregas por cliente.
765. Reenviar una entrega antigua.
766. Plantillas de nombre de carpeta (ya sin números: revisar que quede como el usuario pidió).
767. Mantener la estructura «Fotos finales / Presentación» en todos los eventos.
768. Comprobar la entrega final con COMPROBADO antes de dar el evento por terminado (ya existe).
769. Proteger la carpeta de entrega contra cambios accidentales (solo lectura).
770. Copia de seguridad de la entrega en el disco de copias.
771. Avisar si la entrega pesa más que la USB del cliente.
772. Reducir automáticamente para que quepa en la USB.
773. Exportar en HEIC además de JPEG (más ligero).
774. Exportar en AVIF para la galería web.
775. Miniaturas de la galería generadas en segundo plano.
776. Página de la galería con la presentación incrustada.
777. Enlace a la galería en un mensaje listo para copiar.
778. Plantilla de mensaje al cliente con el número de fotos.
779. Recordatorio de entrega pendiente (eventos terminados sin entregar).
780. ★ Carpeta «Original» con los DNG renombrados al evento (ya hecho: añadir un índice de equivalencias).

## 12. Presentación (CineSlide)

781. ★ Elegir las fotos de la presentación con la IA (variedad y mejores caras).
782. No repetir fotos casi iguales en la presentación.
783. Orden cronológico por momentos.
784. Duración de la presentación según el número de fotos.
785. Música por tipo de evento.
786. Ritmo de cortes sincronizado con la música.
787. Título con el nombre de los novios y la fecha.
788. Créditos finales con el estudio.
789. Versión corta (1 min) para redes además de la larga.
790. Versión vertical 9:16 para historias.
791. Vista previa de la presentación antes de renderizar.
792. Renderizar en segundo plano mientras termina JPEGmini.
793. Usar la GPU para el render si CineSlide lo permite.
794. Verificar el video entero (ya existe mp4_cut: añadir duración esperada).
795. Comprobar que el audio está en el video.
796. Comprobar la resolución del video.
797. Reintentar con menos fotos si CineSlide falla por memoria.
798. Plantillas de presentación elegibles.
799. Plantilla por defecto por tipo de evento.
800. Incluir clips de video cortos del evento.
801. Transiciones según el momento (suaves en ceremonia, rápidas en fiesta).
802. Ken Burns centrado en las caras.
803. No recortar caras en los movimientos.
804. Fotos verticales con fondo desenfocado en vez de bandas negras.
805. Exportar también un GIF corto para WhatsApp.
806. Subir la presentación con la galería.
807. Comprimir el video para enviarlo por mensaje.
808. Mostrar el progreso del render en el panel.
809. Avisar si CineSlide no tiene licencia antes de empezar.
810. ★ Prueba de la presentación con 40, 200 y 1.000 fotos para medir tiempo y memoria.

## 13. Registro, reportes y diagnóstico

811. ★ Rotar registro.log por tamaño (hoy crece sin límite y ya tiene más de 3.000 líneas por día).
812. ★ Un archivo de registro por evento dentro de su carpeta.
813. Resumen de cada evento en una línea (fotos, tiempo, avisos) al final del registro.
814. Niveles de registro (info, aviso, error) con color en el visor.
815. Registro estructurado (JSON) además del texto, para analizarlo.
816. Copiar reporte con las capturas de diagnóstico adjuntas en un ZIP.
817. Enviar el reporte por correo con un clic (opcional, con confirmación).
818. Quitar datos personales del reporte (rutas con el nombre de usuario).
819. Diagnóstico automático al fallar: qué programa, qué veía, qué se intentó.
820. Captura de la pantalla del programa al fallar (ya existe diag: revisar que siempre se guarde).
821. Borrar diagnósticos viejos automáticamente.
822. Detectar caídas de RawFlow (evento 1000) y guardarlas en fallos.log.
823. Volcado de memoria al caer (minidump) para investigar.
824. Registro de tiempos de cada función lenta (> 1 s).
825. Registro de los reintentos con su causa.
826. Estadística de fallos por programa a lo largo de los eventos.
827. Panel «Problemas frecuentes» con lo que más falla y cómo se arregló.
828. Detectar que el mismo error se repite en varios eventos y avisar.
829. Avisar de errores de disco (SMART) del disco de destino.
830. Avisar si Windows tiene actualizaciones pendientes que reiniciarán el PC.
831. Registro de la versión de cada programa en cada evento.
832. Registro de los ajustes usados en cada evento.
833. Registro del hardware (CPU, GPU, RAM) en el reporte.
834. Registro del límite de potencia de la CPU (65 W) en el reporte.
835. Visor de registro con búsqueda y filtros.
836. Exportar el registro de un evento a texto para enviarlo.
837. Comparar dos eventos en el registro (qué cambió).
838. Línea «Imagen: …» sin repetir en todos los programas (ya en Imagen: generalizarlo).
839. Juntar líneas de progreso repetidas en una que se actualiza.
840. Registro más corto para el usuario y uno detallado para depurar.
841. Explicar en lenguaje claro cada aviso del registro.
842. Enlace desde cada aviso a su explicación en la ayuda.
843. Detectar que una prueba dejó rastros en el Escritorio real (ya pasó con la p80).
844. Avisar si el reloj del PC está mal (afecta a la Selección por hora).
845. Comprobar la integridad de la instalación al arrancar (archivos de _internal).
846. Reparar la instalación si faltan archivos.
847. Registro de cambios de ajustes (quién y cuándo).
848. Telemetría local (sin internet) de qué funciones se usan.
849. Informe semanal de uso y fallos.
850. ★ Reporte copiable con lo esencial en menos de 2.000 caracteres para pegarlo en un chat.

## 14. Mac

851. ★ Llevar «Editar con RawFlow» con numpy al Mac (hoy va en Python puro, 8 veces más lento).
852. Incluir numpy en el build del Mac.
853. CLIP en Apple Silicon (Core ML o MPS) para la Selección.
854. Gemma en el Mac con MLX.
855. Las mismas reglas de repetidas que en Windows (orden por hora, umbrales por segundos).
856. Lectura de la hora de la toma en el Mac (shot_time solo se usa en Windows).
857. Fotos malas con tarjetas también en el Mac (probarla allí).
858. Animaciones revisadas con escalado Retina.
859. Barra de título nativa del Mac coherente con el diseño.
860. Menú de la app del Mac completo (Preferencias, Acerca de).
861. Atajos de teclado del Mac (⌘).
862. Notificaciones del Mac al terminar.
863. Mantener el Mac despierto durante el evento (caffeinate).
864. Permisos de accesibilidad y grabación de pantalla con guía clara.
865. Detectar permisos revocados tras actualizar macOS.
866. Luminar en el Mac probado con un evento real (hoy a ciegas).
867. Bridge en el Mac con la misma detección de cuelgues.
868. Imagen AI en el Mac: subida y descarga verificadas.
869. DxO PureRAW en el Mac: esperar tras actualizaciones (ya existe: medir).
870. JPEGmini en el Mac con «Reemplazar originales» automático (ya existe).
871. CineSlide en el Mac con su instalador en orden (Windows primero).
872. Prueba completa en un Mac de GitHub en cada versión.
873. Build universal (Intel y Apple Silicon) o avisar en Intel.
874. Firmar y notarizar la app del Mac.
875. Actualizaciones automáticas del Mac sin pasos manuales.
876. Instalador del Mac con arrastrar a Aplicaciones claro.
877. Leer los .ips de caídas en el reporte (ya existe: probar en un Mac real).
878. Selección IA del Mac con la IA de Apple y CLIP combinadas.
879. Medir el rendimiento del Mac por paso y compararlo con el PC.
880. ★ Publicar la 5.13 también para el Mac cuando se suba a GitHub.

## 15. Instalación y actualizaciones

881. ★ Cerrar Bridge y Adobe Crash Processor automáticamente antes de instalar (evita el rollback roto).
882. ★ Comprobar después de instalar que _internal está completo y RawFlow arranca (autoprueba).
883. Instalador que no se puede ejecutar con un evento en marcha (avisa y espera).
884. Actualización que se instala al terminar el evento, no durante.
885. Descargar la actualización en segundo plano.
886. Notas de la versión en español al actualizar.
887. Volver a la versión anterior con un clic si la nueva falla.
888. Guardar el instalador anterior en «Versiones anteriores» (ya existe).
889. Canal de pruebas (beta) separado del estable.
890. Verificar la firma del instalador descargado.
891. Firmar el instalador de Windows (evita el aviso de SmartScreen).
892. Instalador más pequeño (quitar DLL de Qt que no se usan).
893. Instalar los modelos de IA aparte (actualizar la app sin bajarlos otra vez).
894. Comprobar el espacio libre antes de instalar.
895. Instalación silenciosa documentada para reinstalar rápido.
896. Desinstalar sin dejar restos (ajustes opcionales).
897. Migrar ajustes entre versiones sin perder nada.
898. Copia de seguridad de los ajustes antes de actualizar.
899. Avisar si hay una versión nueva al abrir (ya existe update.check).
900. Mostrar la versión instalada en la pantalla de inicio.
901. Compilar en el PC sin que el entorno corte el proceso (lo que pasó anoche).
902. Compilación incremental (no reinstalar librerías si no cambian).
903. Fijar versiones de librerías para builds reproducibles (hoy baja «las últimas»).
904. Probar el build con una versión de librerías nueva antes de usarla.
905. Comprobar que numpy, OpenCV y PySide6 cargan en el .exe compilado (autoprueba de módulos).
906. Autoprueba que también mida una foto con nivelar (numpy congelado).
907. Publicar en GitHub con el commit solo de los archivos de cada cambio (varias sesiones a la vez).
908. Revisar el staged antes de etiquetar (ya es costumbre: automatizarlo en un script).
909. Script «publicar.ps1» que sube versión, README, commit y etiqueta con comprobaciones.
910. ★ Guardar en git la 5.13 (hoy solo está instalada en este PC).

## 16. Pruebas y calidad del código

911. ★ Hacer estable la prueba 161 (avisos apilados): falla a veces con el equipo cargado.
912. ★ Que las pruebas nunca toquen los ajustes ni el Escritorio reales (ya hay comprobación: hacerla obligatoria).
913. Separar pruebas lentas y rápidas (rápidas en cada cambio, lentas antes de compilar).
914. Ejecutar las pruebas en paralelo.
915. Informe de cobertura de pruebas por módulo.
916. Pruebas de la Selección con el banco completo de BODA 27 y ZONA 11.
917. Pruebas de nivelar con el banco de 1.776 fotos (resultado fijo).
918. Pruebas de interfaz con capturas de referencia (comparar píxeles).
919. Pruebas de animación con fotogramas perdidos simulados.
920. Pruebas a 125/150/175 % de escala en cada versión.
921. Pruebas con un solo monitor y con dos.
922. Pruebas de automatización con capturas reales guardadas.
923. Prueba de evento completo simulado (ya existe p132: ampliarla con fallos).
924. Pruebas de reanudación tras apagado a mitad de cada paso.
925. Pruebas con discos llenos.
926. Pruebas con rutas con acentos y espacios.
927. Pruebas con nombres de archivo raros (emojis, puntos).
928. Pruebas con 10.000 fotos (rendimiento de listas y carpetas).
929. Pruebas con cámaras de todas las marcas (CR3, NEF, ARW, RAF, ORF).
930. Dividir app.py (más de 5.000 líneas) en módulos por pantalla.
931. Dividir pipeline.py por paso.
932. Dividir imagen_win.py (Bridge e Imagen separados).
933. Tipos (type hints) completos y comprobación con mypy.
934. Linter (ruff) en cada cambio.
935. Quitar código muerto de versiones viejas.
936. Constantes de umbrales en un solo archivo documentado.
937. Comentarios con fecha útiles: resumirlos en el README cuando ya no hacen falta en el código.
938. Pruebas de los scripts de compilación.
939. Comprobación de que cada «mejora» del README tiene su prueba.
940. Pruebas que no dependan de la hora del día ni del idioma de Windows.
941. Pruebas que limpien sus carpetas temporales siempre.
942. Pruebas con QT_QPA_PLATFORM=offscreen y fuentes reales (ya es costumbre).
943. Herramientas de medición de estos días guardadas en tools/ (hoy están en el scratchpad).
944. Guardar medir_ab.py y ab_grande.py (comparación con Imagen) en tools/calibrar.
945. Guardar ajustar_nivel.py y wb_fx30.py en tools/calibrar.
946. Guardar las hojas de contacto (hoja_pares, hoja_motivo) en tools/calibrar.
947. Pruebas de memoria (que no crezca tras 5 eventos seguidos).
948. Pruebas de hilos (nivelar con 4 hilos y parar a mitad, ya existe pa18).
949. Integración continua en GitHub con las pruebas en cada push, no solo en etiquetas.
950. ★ Revisión de código periódica de los módulos más cambiados (pipeline, seleccion, imagen_win).

## 17. Textos y accesibilidad

951. ★ Revisar todos los textos para que digan qué pasó y qué hacer, sin jerga.
952. Mensajes de error sin nombres de excepciones de Python.
953. Mismo vocabulario en toda la app (paso, evento, foto final).
954. Nombres de pasos iguales en la pantalla y en el registro.
955. Tooltips en todos los iconos.
956. Lector de pantalla: nombres accesibles en todos los botones (ya en algunos).
957. Navegación completa con teclado.
958. Tamaño mínimo de objetivos de clic de 32 px (ya en chips: auditar).
959. Contraste AA en etiquetas de color (motivos de Fotos malas).
960. No depender solo del color (iconos en estados).
961. Respetar «reducir movimiento».
962. Texto escalable sin romper el diseño.
963. Inglés como segundo idioma para vender RawFlow.
964. Formato de números y fechas según la región.
965. Horas en formato AM/PM o 24 h según preferencia (ya existe AM/PM: hacerlo ajustable).
966. Glosario en la ayuda (DNG, DeepPRIME, CLIP).
967. Explicaciones de cada IA en lenguaje sencillo.
968. Mensajes de éxito breves y concretos.
969. Revisar mayúsculas y comillas en todos los textos.
970. ★ Guía de estilo de textos de RawFlow en el README.

## 18. El estudio: historial, clientes, estadísticas

971. ★ Historial de eventos con fotos, duración, apartadas y entrega (historial.json ya existe: mostrarlo).
972. Estadísticas por mes: eventos, fotos, horas de proceso.
973. Tiempo ahorrado frente a hacerlo a mano.
974. Coste ahorrado al no usar Imagen AI (créditos por foto).
975. Fichas de clientes con sus eventos.
976. Notas por evento (lugar, contacto, observaciones).
977. Fecha de entrega comprometida y aviso.
978. Estado del evento: procesado, revisado, entregado, cobrado.
979. Exportar el historial a Excel.
980. Calendario de próximos eventos.
981. Preparar la tarjeta y los ajustes antes del evento (lista de comprobación).
982. Lista de equipo para llevar (opcional).
983. Comparar cámaras: cuál da más fotos movidas o subexpuestas.
984. Estadística de fotos por hora del evento (cuándo se dispara más).
985. Estadística de apartadas por fotógrafo (si hay segundo fotógrafo).
986. Informe para el cliente con el resumen del día.
987. Encuesta de satisfacción al cliente con la galería.
988. Plantillas de contrato/entrega (fuera de RawFlow o enlazadas).
989. Copia de seguridad del historial.
990. Sincronizar el historial entre el PC y el Mac.
991. Varios usuarios (asistente y fotógrafo) con sus permisos.
992. Modo «asistente»: solo empezar eventos y ver el estado.
993. Licencia de RawFlow para otros fotógrafos.
994. Página web de RawFlow con novedades.
995. Vídeo corto de cómo funciona RawFlow.
996. Comunidad/soporte para otros usuarios.
997. Encargos de prueba con eventos de ejemplo para enseñar RawFlow.
998. Integración con el calendario de Google para crear eventos.
999. Integración con la facturación del estudio.
1000. ★ Panel anual: eventos, fotos entregadas, horas ahorradas y lo que más mejoró RawFlow.
