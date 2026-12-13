-- Les montants négatifs doivent être absents de la table de faits.
select *
from {{ ref('fact_trips') }}
where fare_amount < 0
   or tip_amount < 0
   or tolls_amount < 0
   or total_amount < 0
