# Contrats de données

Ce document décrit les schémas exposés par chaque couche. Toute évolution doit
être accompagnée d'un test dbt ou d'un contrôle Python.

Conventions :

- timestamps en heure locale de New York pour les trajets, UTC pour les
  métadonnées d'ingestion ;
- montants en dollars US ;
- distances en miles dans les sources, converties en kilomètres en Silver/Gold ;
- `trip_id` est un hash déterministe `UBIGINT` calculé sur les champs métier.

## 1. Manifeste d'ingestion

Fichier `_manifest.json`, un par répertoire de source.

| Champ | Type | Description |
|---|---|---|
| `source` | string | `tlc`, `weather`, `taxi_zones`, `sample` |
| `file` | string | nom du fichier publié |
| `storage_key` | string | clé relative dans le lakehouse |
| `sha256` | string | empreinte du fichier |
| `content_sha256` | string | empreinte stable du contenu métier (optionnel, météo) |
| `bytes` | integer | taille |
| `rows` | integer | lignes annoncées (si connues) |
| `ingested_at` | ISO8601 | date de publication |
| `status` | string | `success` ou `skipped` |

## 2. Bronze

### `bronze.tlc_trips`

| Colonne | Type | Règle |
|---|---|---|
| `vendor_id` | INTEGER | nullable |
| `pickup_datetime` | TIMESTAMP | nullable si source incomplète |
| `dropoff_datetime` | TIMESTAMP | nullable |
| `passenger_count` | INTEGER | nullable |
| `trip_distance` | DOUBLE | miles, nullable |
| `ratecode_id` | INTEGER | nullable |
| `store_and_fwd_flag` | VARCHAR | nullable |
| `pu_location_id` | INTEGER | zone TLC |
| `do_location_id` | INTEGER | zone TLC |
| `payment_type` | INTEGER | nullable |
| `fare_amount` | DOUBLE | nullable |
| `extra` | DOUBLE | nullable |
| `mta_tax` | DOUBLE | nullable |
| `tip_amount` | DOUBLE | nullable |
| `tolls_amount` | DOUBLE | nullable |
| `improvement_surcharge` | DOUBLE | nullable |
| `total_amount` | DOUBLE | nullable |
| `congestion_surcharge` | DOUBLE | nullable |
| `airport_fee` | DOUBLE | nullable |
| `trip_type` | INTEGER | green taxi uniquement |
| `dataset` | VARCHAR | `yellow` ou `green` |
| `_source_file` | VARCHAR | traçabilité |
| `_ingested_at` | TIMESTAMP | traçabilité |

### `bronze.zones`

`zone_id INTEGER`, `borough VARCHAR`, `zone_name VARCHAR`,
`service_zone VARCHAR`, `_source_file VARCHAR`, `_ingested_at TIMESTAMP`.

### `bronze.weather_hourly`

`observed_at TIMESTAMP`, `temp_c DOUBLE`, `precipitation_mm DOUBLE`,
`snow_mm DOUBLE`, `wind_kmh DOUBLE`, `weather_code INTEGER`,
`_source_file VARCHAR`.

Open-Meteo renvoie `snowfall` en centimètres ; Bronze le convertit en
millimètres (`× 10`) pour respecter le nom `snow_mm`.

## 3. Silver

### `silver.trips` (grain : un trajet valide)

| Colonne | Type | Règle |
|---|---|---|
| `trip_id` | UBIGINT | clé primaire déterministe |
| `trip_date` | DATE | date de prise en charge |
| `pickup_datetime` / `dropoff_datetime` | TIMESTAMP | non nulles |
| `duration_min` | DOUBLE | `> 0` et `< 1440` |
| `distance_km` | DOUBLE | `>= 0` |
| `speed_kmh` | DOUBLE | calculée si durée > 0 |
| `pickup_zone_id` / `dropoff_zone_id` | INTEGER | 0 si zone inconnue |
| `pickup_zone` / `pickup_borough` | VARCHAR | libellés TLC |
| `dropoff_zone` / `dropoff_borough` | VARCHAR | libellés TLC |
| `vendor_id`, `passenger_count`, `payment_type` | INTEGER | nullable |
| `fare_amount`, `tip_amount`, `tolls_amount`, `total_amount` | DOUBLE | `>= 0` |
| `hour` | INTEGER | 0–23 |
| `is_weekend` | BOOLEAN | samedi/dimanche |
| `co2_kg` | DOUBLE | `distance_km × 0,192`, `>= 0` |
| `weather_condition` | VARCHAR | `clear`, `cloudy`, `rain`, `snow`, `fog`, `storm` |
| `temp_avg_c`, `precipitation_mm`, `snow_mm`, `wind_max_kmh` | DOUBLE | météo du jour |
| `weather_missing` | BOOLEAN | vrai si aucune météo |
| `dataset`, `_source_file`, `_ingested_at` | — | traçabilité |

### `silver.zones`

`zone_id INTEGER`, `zone_name VARCHAR`, `borough VARCHAR`,
`service_zone VARCHAR`. Contient la zone `0 = Unknown`.

### `silver.weather_daily`

`weather_date DATE`, `temp_avg_c`, `temp_min_c`, `temp_max_c`,
`precipitation_mm`, `snow_mm`, `wind_max_kmh`, `weather_code INTEGER`,
`condition VARCHAR`.

### `silver.quarantine_trips`

Sous-ensemble de `silver.trips` avec `reject_reason` :

| Motif | Condition |
|---|---|
| `pickup_null` | date de prise en charge nulle |
| `dropoff_null` | date de dépose nulle |
| `date_out_of_range` | hors du mois source ± 7 jours |
| `non_positive_duration` | durée ≤ 0 |
| `duration_over_24h` | durée ≥ 24 h |
| `negative_distance` | distance < 0 |
| `negative_fare` | prix < 0 |
| `negative_amount` | pourboire, péages ou total < 0 |
| `invalid_passenger_count` | passagers hors 0–8 |

## 4. Gold

### `gold.fact_trips`

Clé `trip_id`, grain un trajet. Colonnes : `trip_id`, `trip_date`,
`pickup_ts`, `dropoff_ts`, `pickup_zone_id`, `dropoff_zone_id`, `vendor_id`,
`passenger_count`, `payment_type`, `distance_km`, `duration_min`, `speed_kmh`,
`fare_amount`, `tip_amount`, `tolls_amount`, `total_amount`, `co2_kg`, `hour`,
`is_weekend`, `weather_condition`, `temp_avg_c`, `precipitation_mm`, `snow_mm`,
`wind_max_kmh`, `weather_missing`.

### Dimensions

- `gold.dim_zone` : `zone_id`, `zone_name`, `borough`, `service_zone` ;
- `gold.dim_date` : `date_id`, `year`, `month`, `day`, `weekday`,
  `weekday_name`, `is_weekend`, `season` ;
- `gold.dim_weather` : `weather_date`, températures, précipitations, neige,
  vent, `weather_code`, `weather_condition`.

### Agrégats

- `gold.agg_demand_hourly` : `trip_date`, `hour`, `pickup_zone_id`,
  `trip_count`, `avg_fare`, `avg_duration_min`, `demand_index` ;
- `gold.agg_congestion` : `trip_date`, `hour`, `borough`, `trip_count`,
  `avg_speed_kmh`, `avg_duration_min` ;
- `gold.agg_co2` : `trip_date`, `borough`, `trip_count`, `co2_kg`,
  `distance_km`.

## 5. Règles de qualité

| Sévérité | Signification | Effet |
|---|---|---|
| P1 | critique | bloque la publication avec `--strict` |
| P2 | majeure | avertissement + dashboard |
| P3 | mineure | avertissement |

Contrôles P1 : unicité/non-nullité de `trip_id`, dates, durée positive, montants
et distance non négatifs, zones existantes, schéma attendu, fraîcheur < 26 h,
unicité et relations de `fact_trips`.

Contrôles P2 : durée < 24 h, quarantaine < 2 %, couverture météo > 95 %, CO₂ non
négatif, cohérence des agrégats.

Contrôle P3 : nombre de passagers entre 0 et 8.
