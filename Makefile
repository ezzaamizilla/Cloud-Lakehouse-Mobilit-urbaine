# Raccourcis Unix/macOS. Sur Windows, utiliser les commandes PowerShell du README.
SHELL := /bin/bash
PY := .venv/bin/python
PIP := .venv/bin/pip
DBT := .venv/bin/dbt

.DEFAULT_GOAL := help

.PHONY: help install sample demo pipeline bronze silver dbt quality dashboard export test lint format docker-up docker-down docker-logs clean

help: ## Affiche cette aide
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-14s\033[0m %s\n", $$1, $$2}'

install: ## Crée le venv et installe les dépendances de développement
	python -m venv .venv
	$(PIP) install --upgrade pip
	$(PIP) install -r requirements-dev.txt

sample: ## Génère l'échantillon synthétique (2 000 trajets, 10 jours)
	$(PY) -m mobility sample --rows 2000 --days 10 --force

demo: ## Pipeline complet hors ligne + dashboard
	$(PY) -m mobility demo --rows 2000 --days 10 --force

pipeline: ## Bronze -> Silver -> dbt -> export -> qualité -> dashboard
	$(PY) -m mobility pipeline

bronze: ## Couche Bronze uniquement
	$(PY) -m mobility bronze

silver: ## Couche Silver uniquement
	$(PY) -m mobility silver

dbt: ## dbt build sur la cible locale DuckDB
	cd dbt && ../$(DBT) build --profiles-dir . --target local

quality: ## Contrôles de qualité (échec si un P1 est en erreur)
	$(PY) -m mobility quality --strict

dashboard: ## Génère le dashboard HTML
	$(PY) -m mobility dashboard

export: ## Exporte Gold en Parquet partitionné
	$(PY) -m mobility export

test: ## Tests pytest
	$(PY) -m pytest

lint: ## Ruff
	$(PY) -m ruff check .

format: ## Ruff autofix + format
	$(PY) -m ruff check . --fix
	$(PY) -m ruff format .

docker-up: ## Airflow + MinIO + dashboard
	docker compose up -d --build

docker-down: ## Arrête la stack Docker
	docker compose down

docker-logs: ## Logs Airflow
	docker compose logs -f airflow-webserver airflow-scheduler

clean: ## Supprime UNIQUEMENT les artefacts générés (pas le code)
	rm -rf data/downloads data/lakehouse data/mobility.duckdb data/mobility.duckdb.wal
	rm -rf dbt/target dbt/logs dbt/dbt_packages dashboards/*.html .pytest_cache .ruff_cache
