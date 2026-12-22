# ADR-0014: Rediseño de Casos, Diccionario y Accesos, y un diccionario que propone

- **Estado:** aceptado por Benji en el chat (22/12/2026: «Sí, apruebo» al plan y «Sí, apruebo» a la maqueta `docs/maqueta/rediseno-f9.html`).
- **Fase:** F9.

## Contexto

«Transcribir» y «Audios» ya tenían el diseño nuevo (ADR-0011 y ADR-0012); «Casos», «Diccionario» y «Accesos» seguían como listas planas. Benji pidió llevarlas al mismo nivel, con efectos, cuidando primero que todo funcione.

Del diccionario dijo además: «la gente tiene que poner muchas palabras de manera manual para que se detecte». Lo que había:

- 42 palabras de inicio en cuatro temas; cada una nueva se escribía a mano, una por una.
- El análisis de cada audio ya dejaba anotadas posibles claves (`code_suggestions`), pero solo se veían dentro de ese audio.
- No se sabía qué palabras servían: ninguna pantalla decía en cuántos audios había salido cada una.

Condición de Benji: no gastar en el servicio de análisis. Todo lo de esta fase lee lo ya guardado.

## Decisión

1. **Una hoja propia, `styles/secciones.css`**, con clases `f9-…`: la portada sobre el piso de ondas (`SectionCover`), fichas con escuadras que crecen y entradas una tras otra. No toca las hojas copiadas.
2. **Casos.** Cada carpeta es una ficha con el espectro de sus audios (una barra por audio, del color de su valoración) y la cuenta por valoración. La carpeta abierta lleva un tablero (audios, tiempo de escucha, franja de valoraciones y tema que más sale) y la franja filtra la tabla. El servidor cuenta por valoración con la misma seguridad por filas; la valoración vive en `analyses.insight ->> 'ai_level'` y lleva índice (migración 0008).
3. **Diccionario que propone**, en tres piezas:
   - **Claves sugeridas:** una bandeja que junta las `code_suggestions` de los audios que ve la persona, sin las que ya están en el diccionario ni las que descartó. Agregar es agregar una palabra como cualquier otra; descartar es por persona (`dismissed_suggestions`, migración 0009) y queda en la bitácora.
   - **Pegar una lista:** un cuadro donde se pegan varias de golpe (`clave = significado`, una por renglón). Se mandan una tras otra por el mismo camino que una sola, así que cada una queda en la bitácora.
   - **Uso:** debajo de cada palabra, en cuántos audios salió (de `findings`).
4. **Una lista amplia de inicio queda como propuesta**, no en la base: `docs/diccionario-claves-propuestas.md`, 253 claves medidas contra 17 llamadas reales ya transcritas. Benji la revisa y la pega por temas.
5. **Accesos** toma la portada, las fichas con iniciales y la bitácora como línea de tiempo.
6. **Colores mates** (Benji, 22/12/2026): el naranja y el rojo de fábrica pasan a ocre `#c8a15c` y terracota `#c76b63` en pantalla y en el reporte HTML, del mismo peso que el azul acero que sustituyó al morado.

## Alternativas consideradas

- **Meter la lista amplia directo con una migración.** Más rápido, pero Benji pidió revisarla antes, y una palabra mala marca audios que no son. Descartada: queda como documento.
- **Un endpoint para agregar en bloque.** Una sola petición, pero duplica las reglas de «quién agrega qué» y la bitácora. Descartada: la pantalla llama al de siempre, una por una.
- **Buscar sinónimos o parecidos con un modelo.** Encontraría más, pero cuesta por audio y Benji pidió no gastar. Descartada por ahora.
- **Descartar una sugerencia para todo el equipo.** Lo que a una persona no le sirve a otra sí. Descartada: es personal.

## Consecuencias

- La bandeja depende de lo que el análisis ya anotó: con pocos audios analizados trae poco (2 sugerencias en la base de desarrollo). Crece sola con el uso.
- Agregar o pegar palabras no cambia los audios de antes: sigue haciendo falta «Volver a analizar».
- La medición de la lista dice qué palabras no estorban en llamadas comunes, no cuántas claves reales va a encontrar: 17 llamadas son pocas.
- Dos migraciones nuevas (0008 y 0009), sin cambios destructivos.
