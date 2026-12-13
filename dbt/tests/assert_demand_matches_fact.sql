-- La somme des agrégats horaires doit égaler le nombre de trajets.
with agg as (
    select coalesce(sum(trip_count), 0) as aggregated
    from {{ ref('agg_demand_hourly') }}
),
fact as (
    select count(*) as total
    from {{ ref('fact_trips') }}
)
select *
from agg, fact
where agg.aggregated <> fact.total
