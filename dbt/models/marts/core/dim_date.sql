with bounds as (
    select
        min(trip_date) as min_date,
        max(trip_date) as max_date
    from {{ ref('fact_trips') }}
),

days as (
    select cast(unnest(generate_series(
        cast(min_date as timestamp),
        cast(max_date as timestamp),
        interval 1 day
    )) as date) as date_id
    from bounds
    where min_date is not null and max_date is not null
)

select
    date_id,
    extract(year from date_id)::integer as year,
    extract(month from date_id)::integer as month,
    extract(day from date_id)::integer as day,
    dayofweek(date_id)::integer as weekday,
    dayname(date_id) as weekday_name,
    dayofweek(date_id) in (0, 6) as is_weekend,
    case
        when extract(month from date_id) in (12, 1, 2) then 'winter'
        when extract(month from date_id) in (3, 4, 5) then 'spring'
        when extract(month from date_id) in (6, 7, 8) then 'summer'
        else 'autumn'
    end as season
from days
