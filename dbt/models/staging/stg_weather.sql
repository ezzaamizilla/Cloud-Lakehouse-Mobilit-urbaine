with source as (
    select * from {{ source('silver', 'weather_daily') }}
)

select
    weather_date,
    temp_avg_c,
    temp_min_c,
    temp_max_c,
    precipitation_mm,
    snow_mm,
    wind_max_kmh,
    weather_code,
    condition
from source
