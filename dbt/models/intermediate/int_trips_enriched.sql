select
    t.*,
    coalesce(w.condition, 'unknown') as weather_condition_dim,
    w.temp_avg_c as weather_temp_avg_c,
    w.precipitation_mm as weather_precipitation_mm,
    w.snow_mm as weather_snow_mm,
    w.wind_max_kmh as weather_wind_max_kmh
from {{ ref('stg_trips') }} t
left join {{ ref('stg_weather') }} w
    on t.trip_date = w.weather_date
