-- Météo journalière dérivée de la série horaire Open-Meteo.
CREATE OR REPLACE TABLE silver.weather_daily AS
WITH hourly AS (
    SELECT
        CAST(observed_at AS DATE) AS weather_date,
        temp_c,
        precipitation_mm,
        snow_mm,
        wind_kmh,
        weather_code
    FROM bronze.weather_hourly
    WHERE observed_at IS NOT NULL
),
daily AS (
    SELECT
        weather_date,
        ROUND(AVG(temp_c), 1) AS temp_avg_c,
        ROUND(MIN(temp_c), 1) AS temp_min_c,
        ROUND(MAX(temp_c), 1) AS temp_max_c,
        ROUND(SUM(precipitation_mm), 1) AS precipitation_mm,
        ROUND(SUM(snow_mm), 1) AS snow_mm,
        ROUND(MAX(wind_kmh), 1) AS wind_max_kmh,
        MAX(weather_code) AS weather_code
    FROM hourly
    GROUP BY 1
)
SELECT
    weather_date,
    temp_avg_c,
    temp_min_c,
    temp_max_c,
    precipitation_mm,
    snow_mm,
    wind_max_kmh,
    weather_code,
    CASE
        WHEN weather_code IN (95, 96, 99) THEN 'storm'
        WHEN weather_code IN (71, 73, 75, 77, 85, 86) OR snow_mm > 0 THEN 'snow'
        WHEN weather_code IN (51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 80, 81, 82)
             OR precipitation_mm > 0 THEN 'rain'
        WHEN weather_code IN (45, 48) THEN 'fog'
        WHEN weather_code IN (1, 2, 3) THEN 'cloudy'
        ELSE 'clear'
    END AS condition
FROM daily;
