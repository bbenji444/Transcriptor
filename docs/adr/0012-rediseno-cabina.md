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

## Alternativas consideradas

- **Una librería de animación** (Framer Motion, GSAP). Todo lo pedido sale con CSS y unas líneas propias; una dependencia más pediría aprobación y pesaría en la carga. Descartada.
- **Medir el sonido real para el espectro** (Web Audio). El audio se sirve cifrado y a veces convertido; conectarlo a un analizador complica el reproductor por un adorno. Queda como mejora posible.
- **Avance real por etapa desde el servidor.** Sería exacto, pero pide cambios en el trabajador y en los avisos en vivo. Queda como mejora posible; por ahora, estimado.
- **Una mini onda por audio en la lista** (como en la maqueta). La lista no trae la onda de cada audio y dibujar una inventada diría algo falso. Se dejó fuera.

## Consecuencias

- Solo cambia la pantalla: sin migración, sin cambios en la API ni en los reportes.
- El porcentaje puede quedarse quieto cerca del tope de una etapa si esa etapa tarda más de lo normal.
- El desenfoque de los renglones usa `filter: blur`; en equipos lentos con audios muy largos puede costar. Si pasa, se quita el desenfoque y se deja solo la atenuación.
- La regla de CLAUDE.md «títulos sin brillo de neón» se mantiene: el brillo va en lo que se mueve (palabra que se dice, paso que va, orilla al pasar el ratón), no en los títulos.
