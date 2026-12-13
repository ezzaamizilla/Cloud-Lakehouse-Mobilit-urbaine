-- Référentiel des zones TLC, complété par une zone 0 « Unknown ».
CREATE OR REPLACE TABLE silver.zones AS
WITH cleaned AS (
    SELECT
        TRY_CAST(zone_id AS INTEGER) AS zone_id,
        COALESCE(NULLIF(TRIM(zone_name), ''), 'Unknown') AS zone_name,
        COALESCE(NULLIF(TRIM(borough), ''), 'Unknown') AS borough,
        COALESCE(NULLIF(TRIM(service_zone), ''), 'Unknown') AS service_zone
    FROM bronze.zones
    WHERE TRY_CAST(zone_id AS INTEGER) IS NOT NULL
),
deduped AS (
    SELECT zone_id, zone_name, borough, service_zone
    FROM (
        SELECT *, ROW_NUMBER() OVER (PARTITION BY zone_id ORDER BY zone_name) AS rn
        FROM cleaned
    )
    WHERE rn = 1
)
SELECT zone_id, zone_name, borough, service_zone
FROM deduped
UNION ALL
SELECT 0, 'Unknown', 'Unknown', 'Unknown'
WHERE NOT EXISTS (SELECT 1 FROM deduped WHERE zone_id = 0);
