# Comandos del módulo localizador (CLAUDE.md §9).
#
# Se ejecutan en Ubuntu (WSL). Desde PowerShell, en la carpeta del proyecto:
#   wsl make <comando>
# Sin argumentos muestra la ayuda. Viene del Makefile del monitor de noticias
# (docs/piezas-del-monitor.md), sin Celery, geodatos de INEGI ni comandos de
# noticias.
#
# Las tareas del frontend usan el npm de Windows (cmd.exe /c npm ...) en WSL,
# porque sus dependencias están instaladas para Windows. En un Linux sin
# Windows (la futura VM de Proxmox) usan el npm de Linux.

SHELL := /bin/bash
.SHELLFLAGS := -euo pipefail -c
.DEFAULT_GOAL := help

ROOT_DIR := $(abspath $(dir $(lastword $(MAKEFILE_LIST))))
BACKEND_DIR := $(ROOT_DIR)/backend
FRONTEND_DIR := $(ROOT_DIR)/frontend

UV := $(HOME)/.local/bin/uv
# Entorno virtual en el disco de Linux, no en /mnt/d (más rápido), y distinto
# del del monitor para no mezclar dependencias.
export UV_PROJECT_ENVIRONMENT := $(HOME)/.venvs/localizador
UV_RUN := cd $(BACKEND_DIR) && $(UV) run --frozen
NPM_BIN := $(if $(shell command -v cmd.exe 2>/dev/null),cmd.exe /c npm,npm)
NPM := cd $(FRONTEND_DIR) && $(NPM_BIN)

# Cobertura mínima de domain/ y application/ (CLAUDE.md §7).
COVERAGE_MIN := 85

.PHONY: help bootstrap up down status logs migrate \
        test test-backend test-frontend lint lint-backend lint-frontend \
        format frontend-build geo-copiar verificar-copia db-shell db-dump demo-final \
        presentacion-final

help: ## Muestra esta ayuda
	@echo "Uso (desde PowerShell, en la carpeta del proyecto): wsl make <comando>"
	@echo
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-16s %s\n", $$1, $$2}'

bootstrap: ## Instala todo: programas en Ubuntu, base propia y dependencias de backend y frontend
	bash scripts/dev/instalar_wsl.sh
	@echo
	@echo "==> Instalando dependencias del frontend ($(NPM_BIN))"
	$(NPM) ci --no-fund --no-audit

up: ## Levanta PostgreSQL (5433), Redis (6380), la API (8001) y nginx (http://localhost:8081)
	bash scripts/dev/servicios.sh up

down: ## Detiene los procesos del módulo (no toca los del monitor)
	bash scripts/dev/servicios.sh down

status: ## Muestra qué procesos corren y el resultado de /health
	bash scripts/dev/servicios.sh status

logs: ## Sigue los logs de la API, nginx, PostgreSQL y Redis (Ctrl+C para salir)
	bash scripts/dev/servicios.sh logs

migrate: ## Aplica las migraciones de Alembic a la base de desarrollo
	$(UV_RUN) alembic upgrade head

test: test-backend test-frontend ## Pruebas de backend y frontend

test-backend: ## Pruebas del backend (unitarias + integración) con cobertura; antes migra la base de pruebas
	$(UV_RUN) env ALEMBIC_TARGET=test alembic upgrade head
	$(UV_RUN) pytest --cov=app.domain --cov=app.application --cov-fail-under=$(COVERAGE_MIN)

test-frontend: ## Pruebas del frontend (Vitest)
	$(NPM) run test

lint: lint-backend lint-frontend ## ruff + mypy + eslint + prettier + tipos de TypeScript

lint-backend: ## ruff (lint y formato) y mypy (estricto en domain/ y application/)
	$(UV_RUN) ruff check .
	$(UV_RUN) ruff format --check .
	$(UV_RUN) mypy
	$(UV_RUN) mypy --strict app/domain app/application

lint-frontend: ## ESLint, Prettier y verificación de tipos de TypeScript
	$(NPM) run lint
	$(NPM) run typecheck

format: ## Aplica el formato de ruff y Prettier
	$(UV_RUN) ruff format .
	$(UV_RUN) ruff check --fix .
	$(NPM) run format

frontend-build: ## Compila el frontend en frontend/dist (lo sirve nginx)
	$(NPM) run build

geo-copiar: ## Copia del monitor el mapa base, las texturas y las estrellas a geodata/output (~1.5 GB, solo lee del monitor)
	bash scripts/dev/geodatos.sh

verificar-copia: ## Compara cada pieza copiada contra su huella del inventario (docs/piezas-del-monitor.md)
	bash scripts/dev/verificar_copia.sh

db-shell: ## Abre una consola SQL (psql) en la base de desarrollo
	bash scripts/dev/base_datos.sh shell

db-dump: ## Respalda la base de desarrollo en backups/
	bash scripts/dev/base_datos.sh dump

demo-final: ## Crea o rehace la carpeta «Demo final» (4 números de prueba, 8 consultas cada uno) en la base de desarrollo
	$(UV_RUN) python -m scripts.demo_final

# Personas a las que se les arma la carpeta (sin valor, el script se niega).
# En producción (la VM) hace falta además CONFIRMO_PRODUCCION=si.
USUARIOS ?=
CONFIRMO_PRODUCCION ?=

presentacion-final: ## Crea o rehace la «Presentación final» (3 números de prueba, 100 geos c/u) de USUARIOS=benji,admin
	$(UV_RUN) python -m scripts.presentacion_final --usuarios "$(USUARIOS)" $(if $(filter si,$(CONFIRMO_PRODUCCION)),--confirmo-produccion)
