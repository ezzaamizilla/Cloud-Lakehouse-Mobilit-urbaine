# Image Airflow locale : Airflow + dépendances du projet + code monté dans l'image.
FROM apache/airflow:2.10.5-python3.11

USER airflow

COPY requirements-core.txt /tmp/requirements-core.txt
RUN pip install --no-cache-dir -r /tmp/requirements-core.txt

COPY --chown=airflow:root pyproject.toml README.md /opt/airflow/mobility/
COPY --chown=airflow:root src /opt/airflow/mobility/src
COPY --chown=airflow:root dbt /opt/airflow/mobility/dbt
COPY --chown=airflow:root sql /opt/airflow/mobility/sql
COPY --chown=airflow:root data/sample /opt/airflow/mobility/data/sample
COPY --chown=airflow:root dags /opt/airflow/mobility/dags
COPY --chown=airflow:root dashboards /opt/airflow/mobility/dashboards

RUN pip install --no-cache-dir --no-deps -e /opt/airflow/mobility

ENV PYTHONPATH=/opt/airflow/mobility/src \
    MOBILITY_HOME=/opt/airflow/mobility
