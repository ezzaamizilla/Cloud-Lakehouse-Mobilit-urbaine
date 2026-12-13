-- Résumé de qualité consultable par le dashboard ops et les DAGs.
CREATE OR REPLACE TABLE ops.quality_summary AS
WITH counts AS (
    SELECT
        (SELECT COUNT(*) FROM silver.trips) AS valid_trips,
        (SELECT COUNT(*) FROM silver.quarantine_trips) AS quarantined_trips,
        (SELECT COUNT(*) FROM silver.trips WHERE weather_missing) AS missing_weather_trips,
        (SELECT COUNT(DISTINCT pickup_zone_id) FROM silver.trips) AS zones_covered,
        (SELECT COUNT(*) FROM silver.zones) AS zones,
        (SELECT COUNT(*) FROM silver.weather_daily) AS weather_days,
        (SELECT MIN(trip_date) FROM silver.trips) AS min_trip_date,
        (SELECT MAX(trip_date) FROM silver.trips) AS max_trip_date
)
SELECT
    CAST(current_timestamp AS TIMESTAMP) AS measured_at,
    valid_trips,
    quarantined_trips,
    valid_trips + quarantined_trips AS rows_total,
    ROUND(quarantined_trips * 100.0 / NULLIF(valid_trips + quarantined_trips, 0), 3) AS quarantine_rate_pct,
    missing_weather_trips,
    ROUND(missing_weather_trips * 100.0 / NULLIF(valid_trips, 0), 3) AS missing_weather_rate_pct,
    zones_covered,
    zones,
    weather_days,
    min_trip_date,
    max_trip_date
FROM counts;
