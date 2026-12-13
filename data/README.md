# Données locales

Ce dossier n'est **pas versionné**, à l'exception de :

- `sample/taxi_zone_lookup.csv` : référentiel officiel des 265 zones TLC, utilisé
  par la démo hors ligne et les tests.

Après un `python -m mobility demo`, on y trouve :

| Chemin | Contenu | Producteur |
|---|---|---|
| `downloads/` | fichiers téléchargés ou générés avant publication | ingestion |
| `lakehouse/raw/` | sources immuables + `_manifest.json` (SHA256) | `mobility ingest` / `sample` |
| `lakehouse/bronze/` | Parquet typé, sans règle métier | `mobility bronze` |
| `lakehouse/gold/` | export Parquet des tables Gold (faits partitionnés) | `mobility export` |
| `mobility.duckdb` | base DuckDB (Silver + Gold + ops) | `mobility silver` / dbt |
| `dashboards/mobility_dashboard.html` | dashboard autonome | `mobility dashboard` |

Tout est reproductible : supprimer ce dossier (sauf `sample/`) puis relancer
`mobility demo` recrée les données à l'identique.
