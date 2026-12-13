-- Plus de 5 % de trajets sans météo doit déclencher une alerte.
select
    count(*) as total_trips,
    sum(case when weather_condition = 'unknown' then 1 else 0 end) as missing_weather
from {{ ref('fact_trips') }}
having sum(case when weather_condition = 'unknown' then 1 else 0 end) * 1.0 / nullif(count(*), 0) > 0.05
