select
    trip_date,
    hour,
    pickup_zone_id,
    count(*) as trip_count,
    round(avg(fare_amount), 2) as avg_fare,
    round(avg(duration_min), 2) as avg_duration_min,
    round(count(*) * 1.0 / avg(count(*)) over (partition by pickup_zone_id), 2) as demand_index
from {{ ref('fact_trips') }}
group by 1, 2, 3
