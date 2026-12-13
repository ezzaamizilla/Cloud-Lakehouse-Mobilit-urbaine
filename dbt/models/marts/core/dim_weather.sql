select
    weather_date,
    temp_avg_c,
    temp_min_c,
    temp_max_c,
    precipitation_mm,
    snow_mm,
    wind_max_kmh,
    weather_code,
    condition as weather_condition
from {{ ref('stg_weather') }}
