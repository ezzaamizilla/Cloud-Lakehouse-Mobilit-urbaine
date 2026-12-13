"""DAG de démonstration : pipeline complet hors ligne sur un échantillon.

Pratique pour valider une image Docker ou une nouvelle version du code sans
télécharger 50 Mo de données ni dépendre du réseau.
"""

from __future__ import annotations

import os
from datetime import datetime

from airflow import DAG
from airflow.operators.bash import BashOperator

PROJECT_DIR = os.getenv("MOBILITY_HOME", "/opt/airflow/mobility")
PYTHON = os.getenv("MOBILITY_PYTHON", "python")

with DAG(
    dag_id="mobility_demo",
    description="Démo hors ligne : échantillon 5 000 trajets -> dashboard",
    start_date=datetime(2024, 1, 1),
    schedule=None,
    catchup=False,
    max_active_runs=1,
    default_args={"owner": "data-engineering", "retries": 1},
    tags=["mobility", "demo", "offline"],
) as dag:
    demo = BashOperator(
        task_id="demo_pipeline",
        bash_command=(
            f"cd {PROJECT_DIR} && {PYTHON} -m mobility demo "
            "--rows 5000 --days 14 --force"
        ),
    )
