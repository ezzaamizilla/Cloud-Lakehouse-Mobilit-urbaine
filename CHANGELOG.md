# Changelog

Toutes les évolutions notables de ce projet sont documentées ici.
Le format suit [Keep a Changelog](https://keepachangelog.com/fr/1.1.0/)
et le versionnement [SemVer](https://semver.org/lang/fr/).

## [1.0.0] - 2026-12-14

### Ajouté

- pipeline complet `raw` → Bronze → Silver → Gold sur NYC TLC et Open-Meteo ;
- CLI `python -m mobility` pour l'ingestion, la transformation, la qualité,
  l'export et le dashboard ;
- contrôles qualité P1/P2/P3 et quarantaine auditable par motif ;
- dashboard Plotly autonome, lisible hors ligne ;
- export Parquet partitionné des tables Gold ;
- DAGs Airflow et stack Docker Compose optionnelle (PostgreSQL, SeaweedFS, nginx) ;
- infrastructure Terraform pour S3, Glue, Athena et EMR Serverless ;
- CI GitHub Actions : lint, tests, pipeline hors ligne, Terraform et image Docker ;
- workflow de publication des releases, avec notes reprises du CHANGELOG ;
- documentation : dossier de conception, ADR, contrats de données, runbook et
  mapping AWS ;
- capture du dashboard dans `docs/assets/dashboard.png` ;
- fichiers communautaires : contribution, code de conduite, sécurité et citation.

### Corrigé

- dashboard : plotly.js est désormais chargé dans `<head>` avant les appels
  `Plotly.newPlot`, ce qui rend les six graphiques visibles hors ligne ;
- congestion : passage à la vitesse médiane par heure et borough, les moyennes
  étant faussées par des valeurs extrêmes ;
- météo : conversion des hauteurs de neige en millimètres et ingestion
  idempotente via `content_sha256` ;
- journaux compatibles Windows (encodage ASCII).

### Modifié

- cadrage entièrement académique de la documentation et du dossier de conception.
