-- Vue de travail : une ligne par trajet, enrichie et qualifiée.
-- Elle sert à la fois à publier silver.trips (valides) et silver.quarantine_trips.
CREATE OR REPLACE TEMP VIEW silver_trips_flagged AS
WITH computed AS (
    SELECT
        hash(
            dataset,
            pickup_datetime,
            dropoff_datetime,
            pu_location_id,
            do_location_id,
            fare_amount,
            trip_distance,
            total_amount
        )::UBIGINT AS trip_id,
        *,
        DATE_DIFF('second', pickup_datetime, dropoff_datetime) / 60.0 AS duration_min,
        trip_distance * 1.60934 AS distance_km,
        CAST(pickup_datetime AS DATE) AS trip_date,
        -- Mois source extrait de la clé (ex. year=2024/month=01), pour borner
        -- les dates aberrantes sans dépendre de la date d'exécution.
        TRY_CAST(regexp_extract(_source_file, 'year=([0-9]{4})', 1) AS INTEGER) AS source_year,
        TRY_CAST(regexp_extract(_source_file, 'month=([0-9]{2})', 1) AS INTEGER) AS source_month,
        EXTRACT(HOUR FROM pickup_datetime)::INTEGER AS hour,
        DAYOFWEEK(pickup_datetime) IN (0, 6) AS is_weekend,
        CASE
            WHEN DATE_DIFF('second', pickup_datetime, dropoff_datetime) > 0
            THEN ROUND((trip_distance * 1.60934) / (DATE_DIFF('second', pickup_datetime, dropoff_datetime) / 3600.0), 2)
        END AS speed_kmh
    FROM bronze.tlc_trips
),
deduped AS (
    SELECT * EXCLUDE (rn)
    FROM (
        SELECT *,
               ROW_NUMBER() OVER (
                   PARTITION BY trip_id
                   ORDER BY _ingested_at DESC, _source_file
               ) AS rn
        FROM computed
    )
    WHERE rn = 1
),
enriched AS (
    SELECT
        d.*,
        COALESCE(zp.zone_name, 'Unknown') AS pickup_zone,
        COALESCE(zp.borough, 'Unknown') AS pickup_borough,
        COALESCE(zd.zone_name, 'Unknown') AS dropoff_zone,
        COALESCE(zd.borough, 'Unknown') AS dropoff_borough,
        CASE WHEN zp.zone_id IS NULL THEN 0 ELSE d.pu_location_id END AS pickup_zone_id,
        CASE WHEN zd.zone_id IS NULL THEN 0 ELSE d.do_location_id END AS dropoff_zone_id,
        w.condition AS weather_condition,
        w.temp_avg_c,
        w.precipitation_mm,
        w.snow_mm,
        w.wind_max_kmh,
        w.weather_date IS NULL AS weather_missing
    FROM deduped d
    LEFT JOIN silver.zones zp ON d.pu_location_id = zp.zone_id
    LEFT JOIN silver.zones zd ON d.do_location_id = zd.zone_id
    LEFT JOIN silver.weather_daily w ON d.trip_date = w.weather_date
),
flagged AS (
    SELECT
        e.*,
        CASE
            WHEN pickup_datetime IS NULL THEN 'pickup_null'
            WHEN dropoff_datetime IS NULL THEN 'dropoff_null'
            WHEN source_year IS NOT NULL AND source_month IS NOT NULL AND (
                trip_date < (MAKE_DATE(source_year, source_month, 1) - INTERVAL 7 DAY)::DATE
                OR trip_date >= (
                    MAKE_DATE(source_year, source_month, 1) + INTERVAL 1 MONTH + INTERVAL 7 DAY
                )::DATE
            ) THEN 'date_out_of_range'
            WHEN (source_year IS NULL OR source_month IS NULL)
                 AND (trip_date < DATE '2000-01-01' OR trip_date > DATE '2100-01-01')
                THEN 'date_out_of_range'
            WHEN duration_min <= 0 THEN 'non_positive_duration'
            WHEN duration_min >= 1440 THEN 'duration_over_24h'
            WHEN distance_km < 0 THEN 'negative_distance'
            WHEN fare_amount < 0 THEN 'negative_fare'
            WHEN COALESCE(total_amount, 0) < 0
              OR COALESCE(tip_amount, 0) < 0
              OR COALESCE(tolls_amount, 0) < 0 THEN 'negative_amount'
            WHEN passenger_count IS NOT NULL AND (passenger_count < 0 OR passenger_count > 8)
                THEN 'invalid_passenger_count'
            ELSE NULL
        END AS reject_reason
    FROM enriched e
)
SELECT
    f.*,
    f.reject_reason IS NULL AS is_valid,
    CASE
        WHEN f.reject_reason IS NULL THEN ROUND(GREATEST(f.distance_km, 0) * {{ co2_kg_per_km }}, 3)
    END AS co2_kg
FROM flagged f;
