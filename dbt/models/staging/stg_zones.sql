with source as (
    select * from {{ source('silver', 'zones') }}
)

select
    zone_id,
    zone_name,
    borough,
    service_zone
from source
