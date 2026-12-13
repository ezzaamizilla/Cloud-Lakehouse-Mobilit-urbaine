select
    f.trip_date,
    f.hour,
    z.borough,
    count(*) as trip_count,
    round(avg(f.speed_kmh), 2) as avg_speed_kmh,
    round(avg(f.duration_min), 2) as avg_duration_min
from {{ ref('fact_trips') }} f
left join {{ ref('dim_zone') }} z
    on f.pickup_zone_id = z.zone_id
group by 1, 2, 3
