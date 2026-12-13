"""Tests du job PySpark (optionnels : ``RUN_SPARK_TESTS=1 pytest -m spark``)."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.spark

PROJECT_ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.skipif(
    os.getenv("RUN_SPARK_TESTS") != "1",
    reason="Spark est lent : définir RUN_SPARK_TESTS=1 pour l'exécuter.",
)
def test_transform_quarantines_invalid_rows() -> None:
    pytest.importorskip("pyspark")
    os.environ.setdefault("HADOOP_HOME", str(PROJECT_ROOT / ".hadoop"))
    os.environ.setdefault("PYSPARK_PYTHON", sys.executable)
    os.environ.setdefault("PYSPARK_DRIVER_PYTHON", sys.executable)
    hadoop_bin = str(PROJECT_ROOT / ".hadoop" / "bin")
    os.environ["PATH"] = hadoop_bin + os.pathsep + os.environ.get("PATH", "")

    from mobility.spark.bronze_to_silver import get_spark, transform

    spark = get_spark("mobility-test")
    try:
        rows = [
            # valide
            ("yellow", "2024-01-01 08:00:00", "2024-01-01 08:20:00", 1, 2, 15.0, 4.2, 22.0, 2),
            # durée négative
            ("yellow", "2024-01-01 09:00:00", "2024-01-01 08:00:00", 1, 2, 10.0, 3.0, 15.0, 1),
            # passagers invalides
            ("yellow", "2024-01-01 10:00:00", "2024-01-01 10:20:00", 1, 2, 10.0, 3.0, 15.0, 99),
        ]
        schema = (
            "dataset string, pickup_datetime string, dropoff_datetime string, "
            "pu_location_id int, do_location_id int, fare_amount double, "
            "trip_distance double, total_amount double, passenger_count int"
        )
        frame = spark.createDataFrame(rows, schema=schema)
        result = transform(frame)
        grouped = result.groupBy("is_valid").count().collect()
        counts = {row["is_valid"]: row["count"] for row in grouped}

        assert counts[True] == 1
        assert counts[False] == 2
        reasons = {
            row["reject_reason"]
            for row in result.filter("not is_valid").select("reject_reason").collect()
        }
        assert reasons == {"non_positive_duration", "invalid_passenger_count"}
    finally:
        spark.stop()
