-- Une durée doit être strictement positive et inférieure à 24 h.
select *
from {{ ref('fact_trips') }}
where duration_min <= 0
   or duration_min >= 1440
   or dropoff_ts < pickup_ts
