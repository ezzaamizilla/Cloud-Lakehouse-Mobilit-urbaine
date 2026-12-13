select
    f.trip_date,
    z.borough,
    count(*) as trip_count,
    round(sum(f.co2_kg), 2) as co2_kg,
    round(sum(f.distance_km), 2) as distance_km
from {{ ref('fact_trips') }} f
left join {{ ref('dim_zone') }} z
    on f.pickup_zone_id = z.zone_id
group by 1, 2
