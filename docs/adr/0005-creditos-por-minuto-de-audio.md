# ADR-0005: Créditos por minuto de audio

- **Estado:** aceptado (09/12/2026). Benji: «trae casos y créditos».
- **Fase:** F0 (precios y saldos) y F3 (cobro).

## Contexto

El localizador cobra créditos por consulta, con un precio por compañía (sus ADR-0010 y ADR-0011): saldo en la cápsula de la sesión, «Mis créditos» para pedir más, «Accesos → Créditos» para aprobar, recargar y poner precios, y bitácora de todo. Benji pidió traerlos. Aquí no hay compañías: lo que cuesta es transcribir, y un motor en la nube cobra por minuto de audio.

## Decisión

- **Un solo precio:** `audio_minute` («Minuto de audio»), de 0 a 1 000 créditos; empieza en 1. Se cambia en «Accesos → Créditos» y queda en la bitácora. No se agregan ni quitan precios.
- **Cuánto cuesta un audio:** cada minuto empezado cuenta, y al menos uno: `max(1, ceil(segundos / 60)) × precio`. Un audio de 35 s cuesta 1 minuto; uno de 61 s, 2.
- **Antes de subir** se dice cuánto se va a descontar y cuánto queda. El servidor revisa el saldo contando los audios que ya esperan en la cola; si no alcanza responde 409 `insufficient_credits`.
- **Se cobra al terminar** la transcripción. Si falla, no se cobra. «Volver a analizar» no transcribe de nuevo y no cobra.
- **Superusuarios:** ilimitados; se registra lo que habría costado.
- Saldos, solicitudes, aprobación, recarga y ajuste: igual que el localizador.

## Alternativas consideradas

- **Por audio, sin importar la duración:** más fácil de explicar, pero un audio de 30 min costaría lo mismo que uno de 20 s.
- **Por segundo:** exacto, pero los números se vuelven difíciles de leer en la pantalla.

## Consecuencias

- La duración la mide el servidor al recibir el audio; no se confía en lo que diga la pantalla.
- Los textos de créditos del localizador se adaptaron de «consulta» a «minuto de audio».
