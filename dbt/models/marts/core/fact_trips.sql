{{ config(
    materialized='incremental',
    unique_key='trip_id',
    incremental_strategy='delete+insert'
) }}

select
    trip_id,
    trip_date,
    pickup_ts,
    dropoff_ts,
    pickup_zone_id,
    dropoff_zone_id,
    vendor_id,
    passenger_count,
    payment_type,
    distance_km,
    duration_min,
    speed_kmh,
    fare_amount,
    tip_amount,
    tolls_amount,
    total_amount,
    co2_kg,
    hour,
    is_weekend,
    weather_condition_dim as weather_condition,
    weather_temp_avg_c as temp_avg_c,
    weather_precipitation_mm as precipitation_mm,
    weather_snow_mm as snow_mm,
    weather_wind_max_kmh as wind_max_kmh,
    weather_missing
from {{ ref('int_trips_enriched') }}

{% if is_incremental() %}
where trip_date >= (select coalesce(max(trip_date), date '1900-01-01') from {{ this }})
{% endif %}
