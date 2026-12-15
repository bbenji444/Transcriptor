# Evaluación del análisis con IA

Generado por `make evaluar-ia` (`backend/scripts/evaluar_ia.py`). No se edita a mano: se vuelve a generar. La decisión va en el ADR-0007.

- **Fecha:** 14/12/2026 23:48
- **Modelo:** gpt-6-luna
- **Esfuerzo:** low
- **Transcripciones:** 7 de `transcripciones` y 8 guiones sin audio (todo sintético)
- **Diccionario:** el de inicio (migración 0003)

## Resumen

- **Categoría correcta:** 15/15 (100 %).
- **Valoración esperada:** 15/15 (100 %).
- **Con señales y en «none»** (categoría o valoración): 0 de 13.
- **Papeles correctos:** 18/18 (100 %).
- **Apodos bien puestos:** 23/24 (96 %); **apodos de más o en otra letra:** 0.
- **Título no vacío de ≤ 80 letras:** 15/15 (100 %).
- **Citas aterrizadas antes de descartar:** 108/109 (99 %).
- **Claves del guion como tema o hallazgo:** 64/82 (78 %).
- **Sugerencias que ya estaban en el diccionario:** 0.
- **Costo promedio:** 0.00057 USD por llamada.
- **Fallaron:** 0 de 15.

## Por audio

| Audio | Categoría | Título | Letras | Valoración IA | Papeles | Apodos (de más) | Temas | Citas aterrizadas | Descartado | Ecos del reloj | Claves del guion | Sugerencias ya en el diccionario | Fichas entrada/salida (razonamiento) · costo | Tiempo |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 01-bodega | drug_trafficking (sí; esperada drug_trafficking) | Llegada y reparto de diez kilos de droga | 40 | high (sí) | — | 1/2 (0) | 6 | 8/8 (100 %) | 1 | 0 | 5/8 (62 %) | 0 | 3326/1049 (0) · 0.00086 USD | 6.8 s |
| 02-cuota | extortion_kidnapping (sí; esperada extortion_kidnapping) | Cobro semanal de piso bajo amenaza a una tienda | 47 | high (sí) | 2/2 | 2/2 (0) | 5 | 7/7 (100 %) | 0 | 0 | 6/6 (100 %) | 0 | 3340/1058 (110) · 0.00060 USD | 6.3 s |
| 03-paquete | extortion_kidnapping (sí; esperada extortion_kidnapping) | Retención de una persona y solicitud de rescate | 47 | high (sí) | — | 2/2 (0) | 6 | 8/8 (100 %) | 0 | 0 | 6/6 (100 %) | 0 | 3291/964 (0) · 0.00054 USD | 5.4 s |
| 04-fierros | homicide_weapons (sí; esperada homicide_weapons) | Acuerdo para matar al Flaco y desechar una troca | 48 | high (sí) | — | 2/2 (0) | 6 | 11/11 (100 %) | 1 | 0 | 8/8 (100 %) | 0 | 3346/935 (0) · 0.00054 USD | 5.2 s |
| 05-facturas | laundering_fraud (sí; esperada laundering_fraud) | Plan para lavar dinero mediante facturas falsas | 47 | high (sí) | — | — | 4 | 7/7 (100 %) | 1 | 0 | 6/6 (100 %) | 0 | 3294/1073 (193) · 0.00060 USD | 6.1 s |
| 06-tienda | none (sí; esperada none) | Compra de productos para la casa | 32 | none (sí) | — | — | 0 | 2/2 (100 %) | 0 | 0 | — | 0 | 3178/393 (0) · 0.00025 USD | 2.4 s |
| 07-ducto | fuel_theft (sí; esperada fuel_theft/laundering_fraud) | Extracción y venta de gasolina de una toma clandestina | 54 | high (sí) | — | — | 7 | 10/10 (100 %) | 0 | 0 | 4/6 (67 %) | 0 | 3283/1175 (0) · 0.00065 USD | 6.2 s |
| 08-cruce (guion) | human_trafficking (sí; esperada human_trafficking) | Traslado de seis personas para cruzar la frontera | 49 | high (sí) | 2/2 | 2/2 (0) | 8 | 13/13 (100 %) | 0 | 0 | 6/9 (67 %) | 0 | 3268/1485 (360) · 0.00080 USD | 9.1 s |
| 09-detenidos (guion) | other_crime (sí; esperada corruption/drug_trafficking/extortion_kidnapping/other_crime) | Detención de dos jóvenes y traslado de algo guardado | 52 | medium (sí) | 2/2 | 2/2 (0) | 8 | 10/10 (100 %) | 1 | 0 | 6/7 (86 %) | 0 | 3235/1541 (274) · 0.00083 USD | 8.6 s |
| 10-halcon (guion) | other_crime (sí; esperada drug_trafficking/other_crime) | Aviso sobre el paso de patrullas y soldados | 43 | low (sí) | 2/2 | 2/2 (0) | 5 | 7/7 (100 %) | 2 | 0 | 5/5 (100 %) | 0 | 3196/1045 (297) · 0.00058 USD | 6.5 s |
| 11-saludo (guion) | none (sí; esperada none) | Asistencia a una comida familiar el domingo | 43 | none (sí) | 2/2 | 2/2 (0) | 0 | 2/2 (100 %) | 1 | 0 | — | 0 | 3181/336 (0) · 0.00022 USD | 2.4 s |
| 12-vuelos (guion) | human_trafficking (sí; esperada human_trafficking) | Coordinación de vuelos y traslado de siete personas | 51 | medium (sí) | 2/2 | 2/2 (0) | 5 | 7/7 (100 %) | 0 | 0 | 4/6 (67 %) | 0 | 3207/1318 (394) · 0.00071 USD | 7.9 s |
| 13-subieron (guion) | other_crime (sí; esperada corruption/drug_trafficking/extortion_kidnapping/other_crime) | Aviso de que se llevaron al primo en una caseta | 47 | low (sí) | 2/2 | 2/2 (0) | 3 | 5/5 (100 %) | 0 | 0 | 3/4 (75 %) | 0 | 3138/700 (183) · 0.00040 USD | 4.6 s |
| 14-tia (guion) | human_trafficking (sí; esperada human_trafficking) | Traslado de cinco personas a la central | 39 | medium (sí) | 2/2 | 2/2 (0) | 5 | 7/7 (100 %) | 0 | 0 | 3/6 (50 %) | 0 | 3195/1038 (263) · 0.00057 USD | 6.4 s |
| 15-diana (guion) | extortion_kidnapping (sí; esperada extortion_kidnapping) | Exigencia de dinero para liberar al hermano de Diana | 52 | high (sí) | 2/2 | 2/2 (0) | 3 | 4/5 (80 %) | 1 | 0 | 2/5 (40 %) | 0 | 3174/771 (131) · 0.00044 USD | 4.5 s |

- **Valoración IA**: entre paréntesis, si es la esperada (con señales, al menos «low»; sin ellas, «none»).
- **Papeles** y **apodos**: solo las letras donde el guion lo deja claro; entre paréntesis, los apodos puestos donde no van o con otro nombre.
- **(guion)**: un guion que todavía no tiene audio, analizado tal cual (un renglón por turno).
- **Citas aterrizadas**: las de hablantes, temas y claves sugeridas que están en su renglón o en uno vecino, antes de quitar repetidos o pasar topes.
- **Ecos del reloj**: «horas» que eran el minuto del renglón (la marca de la grabación); se quitan sin contarlas como descartadas.
- **Claves del guion**: las que salieron como tema de la IA o como hallazgo del diccionario de inicio.
- Las citas no van aquí: solo números y el título del tema (audios sintéticos).
