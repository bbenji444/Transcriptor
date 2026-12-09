# Transcriptor — módulo de Oráculo

Sube un audio (una llamada corta o una nota de voz), lo pasa a texto separando a quién habla, marca los temas de interés para la fiscalía y las claves que usan los criminales, y hace un resumen con su reporte PDF o HTML.

Es gemelo del localizador de Oráculo: mismo stack, mismo acceso con llave detrás del gateway y la misma estética, sin globo ni mapa.

- **Qué hace y cómo está armado:** [`docs/ESPECIFICACION.md`](docs/ESPECIFICACION.md).
- **Cómo se trabaja:** [`CLAUDE.md`](CLAUDE.md).
- **Decisiones:** [`docs/adr/`](docs/adr/).
- **Qué viene del localizador:** [`docs/piezas-del-localizador.md`](docs/piezas-del-localizador.md).
- **Cambios:** [`CHANGELOG.md`](CHANGELOG.md).

## Arrancar en la computadora (WSL)

Desde PowerShell, en la carpeta del proyecto:

```
wsl make bootstrap   # la primera vez: programas, base propia y dependencias; crea .env
wsl make up          # PostgreSQL 5434, Redis 6381, API 8002 y nginx
```

Luego se abre <http://localhost:8082>. `wsl make status` dice qué corre; `wsl make down` lo apaga sin tocar el monitor ni el localizador.

## Pruebas

```
wsl make test        # backend (con integración y cobertura) y frontend
wsl make lint        # ruff, mypy, ESLint, Prettier y tipos de TypeScript
```

Los audios de prueba son sintéticos. Nunca se suben audios reales al repositorio.
