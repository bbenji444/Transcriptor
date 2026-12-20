# ADR-0012: Rediseño «Cabina»: el texto como escenario y más movimiento

- **Estado:** aceptado por Benji en el chat (20/12/2026: «Sí, ve por ahí», tras ver la maqueta `docs/maqueta/rediseno-f8-v2.html`).
- **Fase:** F8 (después de la versión 0.8.0).

## Contexto

Benji vio la «Mesa de escucha» (ADR-0011) corriendo y la rechazó: no se notaba el cambio. Pidió algo «mucho más futurista», con prioridad al texto que baja como la letra de una canción, movimiento en las tarjetas de la izquierda al pasar el ratón («como en los otros módulos») y un «En proceso» que no fuera tan básico. El ADR-0011 ordenó el contenido pero casi no tocó el movimiento ni el tamaño del texto; eso es lo que faltó.

## Decisión

Se conserva el orden del ADR-0011 y encima se agrega:

1. **El texto es el escenario.** Letra más grande siempre (19 px). Mientras suena: 24 px, el renglón que se dice nítido y a tamaño completo, los demás más chicos, fuera de foco y atenuados (se enfocan al pasar el ratón); la caja se desvanece arriba y abajo y la palabra que se dice lleva un halo. El cambio de tamaño entre renglones va con `transform`, para no mover la lista.
2. **La ficha reacciona.** Cada tarjeta se inclina hacia el ratón, una luz lo sigue y sus dos escuadras crecen hasta cerrar el marco (`ui/tilt.ts` calcula; la hoja dibuja). Entran una tras otra desde la izquierda.
3. **El reproductor late.** Mientras suena, las rayitas cercanas a donde va el audio se mueven, más fuerte la más cercana, y el botón lleva un anillo que se expande. Es movimiento de adorno: no mide el sonido real.
4. **«En proceso» con radar.** Lo que se procesa lleva anillos que giran, un barrido y un arco con el avance, y los cinco pasos en vertical: el que va brilla y dice qué hace. Lo ya listo queda en un renglón chico.
5. **El porcentaje es estimado** (`queuePercent`): el servidor solo avisa en qué etapa va, así que dentro de cada etapa el número se acerca a su tope con el tiempo, sin alcanzarlo, y nunca retrocede. Llega a 100 solo cuando el audio está listo.
6. **La lista se mueve al pasar el ratón:** el renglón se recorre, lo cruza un barrido de luz y la orilla de color engrosa y brilla.
7. **Todo se apaga con «reducir movimiento».**

### Segunda vuelta (20/12/2026, tras verla correr)

Benji la vio en la app y pidió ajustes: un bloque de color tapaba una tarjeta, la letra se veía «genérica, de Word», el menú de secciones no se movía, faltaban entradas y el lápiz de corregir no se notaba.

8. **Letra de lectura: Exo 2.** Lo que se lee de corrido deja Roboto y pasa a Exo 2, «la otra letra de la consola» (así la usa el localizador en «Automáticas»). Títulos, botones y cifras siguen en Orbitron. Es una sola línea (`--font-sans` al final de `transcriptor.css`): se regresa borrándola. Exo 2 solo trae pesos 500 a 700; lo que pedía 300 o 400 toma el 500.
9. **Las escuadras nunca llevan fondo.** La tarjeta del tema usaba su `::before` para una raya del color de la categoría; el marco que crece lo reutilizaba y la pintaba entera. Corregido en la hoja.
10. **El menú de secciones se anima como el del localizador** (`localizador@aef139d`): cada ícono cuenta lo que hace (la onda late, el disco gira, el expediente se abre, el libro pasa hojas, el gafete se escanea), la sección elegida lo repite con calma y en la barra vertical flotan en ola. Las animaciones de Casos y Accesos son las mismas de allá.
11. **La valoración es un anillo** de tres tramos que se encienden uno tras otro mientras la cifra del centro sube contando (antes, tres barras).
12. **Corregir y unir se ven siempre**, a media luz, y se encienden en el renglón bajo el ratón y en el que se está diciendo.
13. **Entradas:** los datos de la cabecera entran uno tras otro, la caja del texto se abre desde su línea central, los renglones suben escalonados, «Datos» se desliza al abrir y cerrar, y las tarjetas llevan una retícula fina con una línea de barrido mientras el ratón está encima. Las entradas no dejan nada puesto al terminar (`backwards`), para no tapar los menús.

### Tercera vuelta: igual a la maqueta (21/12/2026)

Benji comparó la app con la maqueta y no eran iguales: la app se había quedado a medio camino. Pidió dejarla igual.

14. **El texto es escenario siempre**, no solo mientras suena (`is-escena`): un renglón al frente, grande (26 px) y nítido, y los demás chicos y fuera de foco. En pausa, al frente va el último que se dijo. Si se corrige, se busca o se filtra, el escenario se quita; si la persona mueve la lista a mano, todo se aclara para leer.
15. **La letra de lectura vuelve a ser Roboto**, la de la maqueta. El punto 8 (Exo 2) queda sin efecto.
16. **La onda del reproductor va pintada por hablante** en lo ya escuchado, y gris en lo que falta.
17. **La lista de audios es de tarjetas**, con título grande, una mini onda, la palabra del nivel con su color y la flecha que entra al pasar el ratón. La mini onda es adorno: sale del id del audio, no de su sonido (antes se había descartado por eso; Benji la pidió igual a la maqueta).
18. **Orbitron en todo el texto** (Benji, 21/12/2026: «ocupa Orbitron en todo el texto»). Lo que se lee deja Roboto; los puntos 8 y 15 quedan sin efecto. Como Orbitron es más ancha, el texto del escenario baja a 22 px. Es un bloque al final de `transcriptor.css`: se regresa borrándolo.

### Cuarta vuelta: lo que Benji marcó al verla (21/12/2026)

19. **El texto se desliza como la letra de una canción.** El renglón del frente queda siempre al centro, sin barra de desplazamiento; el avance es un deslizamiento propio de 0.9 s con freno, no el brinco del navegador.
20. **Sin morado.** El violeta de la paleta se ve azul acero mate (el de las cuentas 3D del localizador), en pantalla y en los reportes PDF y HTML. La clave sigue siendo `violet` en la base.
21. **Valoración y datos en una sola ficha:** la valoración arriba y los datos del archivo debajo, a la vista. La palabra del nivel y el anillo llevan relieve y se mecen.
22. **El anillo ya no lleva «3/3»:** no se entendía. Quedan los tres tramos y la palabra.
23. **Piso de cuadrícula con ola** detrás del texto de la llamada y de la zona de subida: tiras en perspectiva que suben y bajan una tras otra.
24. **«En proceso» como la maqueta:** radar más grande y pasos numerados del 01 al 05.
25. **«Transcribir» ya no tiene recuadro punteado:** es un receptor (anillos, pulsos y un núcleo mate con la onda); con un archivo encima, los pulsos van hacia adentro.
26. **Las filas ya listas de «En proceso»** dejan la palomita verde neón y los cinco cuadritos cian: son tarjetas en colores mate con relieve, con una cuenta verde, los pasos como barra de tramos que una luz recorre, la mini onda y la flecha que entra.
27. **El relleno del texto tiene tope** (140 px): sin él, en pantallas bajas empujaba el reproductor fuera de su caja y salía cortado.
28. **La pantalla de un audio mide justo la ventana** (de 700 px de alto para arriba): el lienzo ocupa lo que sobra bajo la cabecera, en vez de restar 290 px a ojo. Antes la página quedaba unos 50 px más alta que la ventana, se movía y el lienzo salía recortado abajo.
29. **A todo el monitor:** la pantalla de un audio ya no se queda en una columna de 96rem; usa todo el ancho, y al alejar el zoom cabe más texto. Con zoom acercado o ventana baja la página se desplaza, pero el lienzo mide lo que cabe bajo la barra, así que se ve entero.
30. **La cuadrícula llena todo el recuadro** (menos inclinada y sin desvanecer) en la zona de subida y en la fila que se procesa; detrás del texto de una llamada va más tenue.
31. **La ficha de la izquierda va entera** (corrige el 29): ya no vive en una caja con barra propia que la cortaba a la altura del reproductor; se desliza la página y el texto con su reproductor se queda pegado arriba.
32. **La cuadrícula es una ola de verdad** (`WaveFloor`, corrige el 30): cada línea horizontal es una curva senoidal entera que avanza, no tiras que suben y bajan; se desvanece hacia el fondo y los lados, y lleva puntos de luz en algunas crestas. Se probó un barrido de luz y Benji lo quitó.
33. **El reproductor, derecho:** la onda se salía de su caja; ahora van en tres pisos (puntos de hallazgos, onda, franja de quién habla), centrados con los mandos, y las barras son delgadas con el centro encendido.
34. **Oleaje:** cada fila de la cuadrícula avanza a su paso y además se hincha y se aplana con desfase; un solo recorrido de lado a lado se veía «medio normal».
35. **Menos inclinación** de la ficha al pasar el ratón: de 3.5° a 1.2°.
36. **Más texto a la vista:** al bajar la página, el espacio del título se le da al texto, que crece hasta el pie de la ventana y baja el reproductor (animación ligada al desplazamiento; donde no existe, el alto se queda fijo).

## Alternativas consideradas

- **Una librería de animación** (Framer Motion, GSAP). Todo lo pedido sale con CSS y unas líneas propias; una dependencia más pediría aprobación y pesaría en la carga. Descartada.
- **Medir el sonido real para el espectro** (Web Audio). El audio se sirve cifrado y a veces convertido; conectarlo a un analizador complica el reproductor por un adorno. Queda como mejora posible.
- **Avance real por etapa desde el servidor.** Sería exacto, pero pide cambios en el trabajador y en los avisos en vivo. Queda como mejora posible; por ahora, estimado.
- **Pausar las animaciones tras 10 s sin uso**, como el localizador (`store/rest.ts`). Aquí detendría el radar y la letra justo cuando alguien solo mira o escucha. No se trajo; si el equipo lo nota pesado, se trae con excepciones para «sonando» y «en proceso».
- **Una mini onda por audio en la lista** (como en la maqueta). La lista no trae la onda de cada audio y dibujar una inventada diría algo falso. Se dejó fuera.

## Consecuencias

- Solo cambia la pantalla: sin migración, sin cambios en la API ni en los reportes.
- El porcentaje puede quedarse quieto cerca del tope de una etapa si esa etapa tarda más de lo normal.
- El desenfoque de los renglones usa `filter: blur`; en equipos lentos con audios muy largos puede costar. Si pasa, se quita el desenfoque y se deja solo la atenuación.
- La regla de CLAUDE.md «títulos sin brillo de neón» se mantiene: el brillo va en lo que se mueve (palabra que se dice, paso que va, orilla al pasar el ratón), no en los títulos.
