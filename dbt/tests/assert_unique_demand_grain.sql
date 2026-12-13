-- L'agrégat demande doit être unique au grain (date, heure, zone).
select trip_date, hour, pickup_zone_id
from {{ ref('agg_demand_hourly') }}
group by 1, 2, 3
having count(*) > 1
