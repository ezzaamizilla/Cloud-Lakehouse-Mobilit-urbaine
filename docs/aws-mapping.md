# Migration locale → AWS

Le projet est **local-first** : rien n'est déployé par défaut. Ce document décrit
la correspondance des services et l'ordre de migration, sans engagement de coût.

## 1. Correspondance

| Local | AWS | Remarque |
|---|---|---|
| `data/lakehouse/` | **S3** | mêmes préfixes `raw/`, `bronze/`, `gold/` |
| DuckDB | **Athena** + Glue Data Catalog | dbt cible `aws` |
| dbt-duckdb | **dbt-athena** | mêmes modèles, profil différent |
| Job PySpark local | **EMR Serverless** | `src/mobility/spark/bronze_to_silver.py` |
| Airflow Docker | **MWAA** (ou EventBridge + Step Functions) | DAGs inchangés |
| Plotly HTML | QuickSight / Superset | consomme Gold |
| Manifestes locaux | S3 + versioning | audit et reprise |
| Terraform (validation CI) | `terraform apply` | S3, Glue, Athena, EMR, IAM |

## 2. Prérequis

- compte AWS avec budget/alerte configuré ;
- AWS CLI authentifié (`aws sts get-caller-identity`) ;
- Terraform ≥ 1.7 ;
- bucket de state distant (optionnel mais recommandé) ;
- droits IAM pour créer S3, Glue, Athena, EMR Serverless, IAM.

## 3. Ordre de migration

1. **Infrastructure** : `terraform apply` dans `infra/terraform/envs/dev`.
   Récupérer `bucket_name`, `glue_database`, `athena_workgroup`.
2. **Données** : uploader `raw/` vers `s3://<bucket>/raw/` (ou réingérer avec
   `STORAGE_BACKEND=s3`).
3. **Bronze** : exécuter `python -m mobility bronze` avec le backend S3
   (DuckDB httpfs écrit directement dans le bucket).
4. **Silver** : soit le DAG DuckDB sur une instance, soit le job PySpark sur EMR
   Serverless pour les gros volumes.
5. **Gold** : `dbt build --target aws` avec :
   - `DBT_ATHENA_STAGING_DIR=s3://<bucket>/athena-results/`
   - `DBT_ATHENA_DATABASE=<glue_database>`
   - `DBT_ATHENA_SCHEMA=gold`
6. **Qualité** : adapter les contrôles à Athena (mêmes requêtes SQL) ou les
   exécuter via dbt tests.
7. **Orchestration** : déployer les DAGs sur MWAA, configurer les connexions et
   les variables d'environnement.
8. **Restitution** : connecter QuickSight/Superset aux tables Gold.

## 4. Layout S3

```text
s3://<bucket>/
├── raw/source=tlc/dataset=yellow/year=2024/month=01/*.parquet
├── raw/source=weather/year=2024/month=01/*.json
├── raw/source=taxi_zones/*.csv
├── bronze/source=tlc/.../trips.parquet
├── bronze/source=weather/.../weather_hourly.parquet
├── gold/fact_trips/year=2024/month=1/*.parquet
├── gold/agg_demand_hourly.parquet
└── athena-results/
```

## 5. EMR Serverless

```bash
aws emr-serverless start-job-run \
  --application-id "$(terraform -chdir=infra/terraform/envs/dev output -raw emr_serverless_application_id)" \
  --execution-role-arn "$(terraform -chdir=infra/terraform/envs/dev output -raw emr_serverless_role_arn)" \
  --job-driver '{
    "sparkSubmit": {
      "entryPoint": "s3://<bucket>/code/bronze_to_silver.py",
      "entryPointArguments": [
        "--bronze", "s3://<bucket>/bronze",
        "--silver", "s3://<bucket>/silver",
        "--quarantine", "s3://<bucket>/quarantine"
      ],
      "sparkSubmitParameters": "--conf spark.executor.cores=2 --conf spark.executor.memory=4g"
    }
  }'
```

## 6. Garde-fous de coût

- Athena : `bytes_scanned_cutoff_per_query` (10 Gio en dev, 100 Gio en prod) ;
- EMR Serverless : arrêt auto après 15 min, capacité plafonnée ;
- S3 : résultats Athena expirés à 30 jours, `raw/` en IA après 90 jours ;
- pas de NAT Gateway ni de cluster permanent dans le module Terraform ;
- AWS Budgets + alertes avant tout `apply`.

## 7. Rollback

- Les données locales restent la source de vérité tant que la migration n'est
  pas validée.
- En cas d'incident cloud : repasser `STORAGE_BACKEND=local`, relancer le
  pipeline local, conserver les objets S3 pour analyse.
- Le state Terraform permet de détruire l'environnement dev
  (`terraform destroy`) sans toucher à la prod.

## 8. Points d'attention

- dbt-athena attend un `s3_staging_dir` accessible en écriture ;
- les types `UBIGINT` DuckDB doivent être mappés en `bigint` côté Athena ;
- les timestamps doivent rester cohérents (UTC pour les métadonnées) ;
- les tests dbt `relationships` restent valables sur Athena ;
- prévoir un catalogue de tables (Glue Crawler ou `CREATE TABLE` explicite)
  pour exposer Bronze/Silver aux analystes.
