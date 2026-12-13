"""DAG mensuel : ingestion réelle NYC TLC + Open-Meteo, puis tout le pipeline.

L'orchestrateur ne contient aucune logique métier : il appelle le CLI, qui est
testé et exécutable à la main. Le même DAG fonctionne en local (Docker Compose)
et sur MWAA, à condition que les dépendances soient installées.
"""

from __future__ import annotations

import os
from datetime import datetime

from airflow import DAG
from airflow.operators.bash import BashOperator

PROJECT_DIR = os.getenv("MOBILITY_HOME", "/opt/airflow/mobility")
PYTHON = os.getenv("MOBILITY_PYTHON", "python")
DBT = os.getenv("MOBILITY_DBT", "dbt")

YEAR = "{{ data_interval_start.strftime('%Y') }}"
MONTH = "{{ data_interval_start.strftime('%m') }}"

default_args = {
    "owner": "data-engineering",
    "depends_on_past": False,
    "retries": 2,
    "retry_delay": 300,
}

with DAG(
    dag_id="mobility_monthly",
    description="NYC TLC + météo -> Bronze -> Silver -> Gold -> Qualité -> Dashboard",
    start_date=datetime(2024, 1, 1),
    schedule="0 6 1 * *",
    catchup=False,
    max_active_runs=1,
    default_args=default_args,
    tags=["mobility", "lakehouse", "production"],
) as dag:
    ingest_tlc = BashOperator(
        task_id="ingest_tlc",
        bash_command=(
            f"cd {PROJECT_DIR} && {PYTHON} -m mobility ingest tlc "
            f"--year {YEAR} --month {MONTH} --dataset yellow"
        ),
    )
    ingest_weather = BashOperator(
        task_id="ingest_weather",
        bash_command=(
            f"cd {PROJECT_DIR} && {PYTHON} -m mobility ingest weather "
            f"--year {YEAR} --month {MONTH}"
        ),
    )
    ingest_zones = BashOperator(
        task_id="ingest_zones",
        bash_command=f"cd {PROJECT_DIR} && {PYTHON} -m mobility ingest zones",
    )
    bronze = BashOperator(
        task_id="bronze",
        bash_command=f"cd {PROJECT_DIR} && {PYTHON} -m mobility bronze",
    )
    silver = BashOperator(
        task_id="silver",
        bash_command=f"cd {PROJECT_DIR} && {PYTHON} -m mobility silver",
    )
    dbt_build = BashOperator(
        task_id="dbt_build",
        bash_command=(
            f"cd {PROJECT_DIR}/dbt && {DBT} build --profiles-dir . --target local"
        ),
    )
    quality = BashOperator(
        task_id="quality_gate",
        bash_command=f"cd {PROJECT_DIR} && {PYTHON} -m mobility quality --strict",
    )
    export_gold = BashOperator(
        task_id="export_gold",
        bash_command=f"cd {PROJECT_DIR} && {PYTHON} -m mobility export",
    )
    dashboard = BashOperator(
        task_id="dashboard",
        bash_command=f"cd {PROJECT_DIR} && {PYTHON} -m mobility dashboard",
    )

    [ingest_tlc, ingest_weather, ingest_zones] >> bronze >> silver >> dbt_build
    dbt_build >> quality >> export_gold >> dashboard
