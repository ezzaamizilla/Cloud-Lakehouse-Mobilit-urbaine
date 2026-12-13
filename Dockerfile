# Image du pipeline : CLI + dbt + DuckDB, sans Spark ni Airflow.
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/*

COPY requirements-core.txt ./
RUN pip install -r requirements-core.txt

COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install --no-deps -e .

COPY dbt ./dbt
COPY sql ./sql
COPY data/sample ./data/sample
COPY dashboards ./dashboards

ENTRYPOINT ["python", "-m", "mobility"]
CMD ["--help"]
