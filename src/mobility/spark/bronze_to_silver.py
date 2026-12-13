"""Job PySpark : Bronze -> Silver, équivalent du DAG SQL DuckDB.

Ce job n'est pas requis en local (DuckDB suffit) mais il montre le portage vers
Amazon EMR Serverless : mêmes règles, même format Parquet partitionné. Il peut
être exécuté avec ``spark-submit`` sur EMR ou en local avec Java 17.

Exemple local :
    spark-submit --master local[*] src/mobility/spark/bronze_to_silver.py \
        --bronze data/lakehouse/bronze --silver data/spark/silver \
        --quarantine data/spark/quarantine
"""

from __future__ import annotations

import argparse

from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F

CO2_KG_PER_KM = 0.192
REQUIRED_COLUMNS = (
    "dataset",
    "pickup_datetime",
    "dropoff_datetime",
    "pu_location_id",
    "do_location_id",
    "fare_amount",
    "trip_distance",
    "total_amount",
    "passenger_count",
)
OPTIONAL_COLUMNS = {
    "tip_amount": "double",
    "tolls_amount": "double",
    "_source_file": "string",
}


def get_spark(app_name: str = "mobility-bronze-to-silver") -> SparkSession:
    return (
        SparkSession.builder.appName(app_name)
        .config("spark.sql.session.timeZone", "UTC")
        .config("spark.sql.parquet.compression.codec", "zstd")
        .config("spark.sql.shuffle.partitions", "8")
        .getOrCreate()
    )


def transform(trips: DataFrame, co2_kg_per_km: float = CO2_KG_PER_KM) -> DataFrame:
    """Applique typage, métriques, déduplication et règles de quarantaine."""
    typed = trips
    for column in REQUIRED_COLUMNS:
        if column not in typed.columns:
            raise ValueError(f"Colonne Bronze manquante : {column}")
    for column, dtype in OPTIONAL_COLUMNS.items():
        if column not in typed.columns:
            typed = typed.withColumn(column, F.lit(None).cast(dtype))

    typed = (
        typed.withColumn("pickup_datetime", F.col("pickup_datetime").cast("timestamp"))
        .withColumn("dropoff_datetime", F.col("dropoff_datetime").cast("timestamp"))
        .withColumn("trip_distance", F.col("trip_distance").cast("double"))
        .withColumn("fare_amount", F.col("fare_amount").cast("double"))
        .withColumn("total_amount", F.col("total_amount").cast("double"))
        .withColumn("passenger_count", F.col("passenger_count").cast("integer"))
        .withColumn("pu_location_id", F.col("pu_location_id").cast("integer"))
        .withColumn("do_location_id", F.col("do_location_id").cast("integer"))
    )

    computed = (
        typed.withColumn(
            "duration_min",
            (F.unix_timestamp("dropoff_datetime") - F.unix_timestamp("pickup_datetime")) / 60.0,
        )
        .withColumn("distance_km", F.col("trip_distance") * 1.60934)
        .withColumn("trip_date", F.to_date("pickup_datetime"))
        .withColumn(
            "source_year",
            F.regexp_extract("_source_file", r"year=([0-9]{4})", 1).cast("int"),
        )
        .withColumn(
            "source_month",
            F.regexp_extract("_source_file", r"month=([0-9]{2})", 1).cast("int"),
        )
        .withColumn("hour", F.hour("pickup_datetime"))
        .withColumn("is_weekend", F.dayofweek("pickup_datetime").isin(1, 7))
        .withColumn(
            "speed_kmh",
            F.when(
                F.col("duration_min") > 0,
                F.round(F.col("distance_km") / (F.col("duration_min") / 60.0), 2),
            ),
        )
        .withColumn(
            "trip_id",
            F.xxhash64(
                "dataset",
                "pickup_datetime",
                "dropoff_datetime",
                "pu_location_id",
                "do_location_id",
                "fare_amount",
                "trip_distance",
                "total_amount",
            ),
        )
        .withColumn(
            "reject_reason",
            F.when(F.col("pickup_datetime").isNull(), F.lit("pickup_null"))
            .when(F.col("dropoff_datetime").isNull(), F.lit("dropoff_null"))
            .when(
                F.col("source_year").isNotNull()
                & F.col("source_month").isNotNull()
                & (
                    (
                        F.col("trip_date")
                        < F.date_sub(
                            F.make_date(
                                F.col("source_year"), F.col("source_month"), F.lit(1)
                            ),
                            7,
                        )
                    )
                    | (
                        F.col("trip_date")
                        >= F.date_add(
                            F.add_months(
                                F.make_date(
                                    F.col("source_year"), F.col("source_month"), F.lit(1)
                                ),
                                1,
                            ),
                            7,
                        )
                    )
                ),
                F.lit("date_out_of_range"),
            )
            .when(
                (F.col("source_year").isNull() | F.col("source_month").isNull())
                & (
                    (F.col("trip_date") < F.lit("2000-01-01").cast("date"))
                    | (F.col("trip_date") > F.lit("2100-01-01").cast("date"))
                ),
                F.lit("date_out_of_range"),
            )
            .when(F.col("duration_min") <= 0, F.lit("non_positive_duration"))
            .when(F.col("duration_min") >= 1440, F.lit("duration_over_24h"))
            .when(F.col("distance_km") < 0, F.lit("negative_distance"))
            .when(F.col("fare_amount") < 0, F.lit("negative_fare"))
            .when(
                (F.coalesce(F.col("total_amount"), F.lit(0.0)) < 0)
                | (F.coalesce(F.col("tip_amount"), F.lit(0.0)) < 0)
                | (F.coalesce(F.col("tolls_amount"), F.lit(0.0)) < 0),
                F.lit("negative_amount"),
            )
            .when(
                F.col("passenger_count").isNotNull()
                & ((F.col("passenger_count") < 0) | (F.col("passenger_count") > 8)),
                F.lit("invalid_passenger_count"),
            )
            .otherwise(F.lit(None).cast("string")),
        )
        .withColumn("is_valid", F.col("reject_reason").isNull())
        .withColumn(
            "co2_kg",
            F.when(
                F.col("is_valid"),
                F.round(F.greatest(F.col("distance_km"), F.lit(0.0)) * co2_kg_per_km, 3),
            ),
        )
        .withColumn("year", F.year("trip_date"))
        .withColumn("month", F.month("trip_date"))
    )

    return computed.dropDuplicates(["trip_id"])


def run(
    bronze_path: str,
    silver_path: str,
    quarantine_path: str,
    *,
    co2_kg_per_km: float = CO2_KG_PER_KM,
) -> dict[str, int]:
    """Lit Bronze, écrit Silver/Quarantaine en Parquet partitionné, retourne les comptes."""
    spark = get_spark()
    trips = spark.read.parquet(bronze_path)
    transformed = transform(trips, co2_kg_per_km).cache()

    valid = transformed.filter(F.col("is_valid"))
    invalid = transformed.filter(~F.col("is_valid"))

    (
        valid.drop("is_valid")
        .write.mode("overwrite")
        .partitionBy("year", "month")
        .parquet(silver_path)
    )
    (
        invalid.drop("is_valid")
        .write.mode("overwrite")
        .partitionBy("year", "month")
        .parquet(quarantine_path)
    )

    counts = {
        "valid_trips": valid.count(),
        "quarantined_trips": invalid.count(),
        "rows_total": transformed.count(),
    }
    transformed.unpersist()
    spark.stop()
    return counts


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Bronze -> Silver avec PySpark")
    parser.add_argument("--bronze", required=True, help="répertoire Parquet Bronze")
    parser.add_argument("--silver", required=True, help="répertoire Parquet Silver")
    parser.add_argument("--quarantine", required=True, help="répertoire Parquet quarantaine")
    parser.add_argument("--co2-kg-per-km", type=float, default=CO2_KG_PER_KM)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    counts = run(
        args.bronze,
        args.silver,
        args.quarantine,
        co2_kg_per_km=args.co2_kg_per_km,
    )
    print(f"Silver Spark : {counts['valid_trips']:,} valides, "
          f"{counts['quarantined_trips']:,} en quarantaine "
          f"({counts['rows_total']:,} lignes)")


if __name__ == "__main__":
    main()
