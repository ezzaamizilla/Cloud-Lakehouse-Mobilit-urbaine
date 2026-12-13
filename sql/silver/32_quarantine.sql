-- Quarantaine : les lignes invalides ne bloquent pas le pipeline, elles sont
-- conservées avec une raison exploitable par le runbook.
CREATE OR REPLACE TABLE silver.quarantine_trips AS
SELECT
    trip_id,
    trip_date,
    pickup_datetime,
    dropoff_datetime,
    duration_min,
    distance_km,
    pickup_zone_id,
    dropoff_zone_id,
    vendor_id,
    passenger_count,
    fare_amount,
    total_amount,
    dataset,
    _source_file,
    reject_reason,
    CAST(current_timestamp AS TIMESTAMP) AS _quarantined_at
FROM silver_trips_flagged
WHERE NOT is_valid;
