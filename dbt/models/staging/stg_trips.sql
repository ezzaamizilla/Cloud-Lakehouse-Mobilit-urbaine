with source as (
    select * from {{ source('silver', 'trips') }}
)

select
    trip_id,
    trip_date,
    pickup_datetime as pickup_ts,
    dropoff_datetime as dropoff_ts,
    duration_min,
    distance_km,
    speed_kmh,
    pickup_zone_id,
    dropoff_zone_id,
    pickup_zone,
    pickup_borough,
    dropoff_zone,
    dropoff_borough,
    vendor_id,
    passenger_count,
    payment_type,
    fare_amount,
    tip_amount,
    tolls_amount,
    total_amount,
    hour,
    is_weekend,
    co2_kg,
    weather_condition,
    temp_avg_c,
    precipitation_mm,
    snow_mm,
    wind_max_kmh,
    weather_missing
from source
