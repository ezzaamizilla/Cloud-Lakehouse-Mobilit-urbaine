# Architecture

## 1. Contexte et objectifs

Le projet répond à une contrainte simple : démontrer un lakehouse complet
(ingestion, médaillon, qualité, orchestration, dashboard, IaC) **sans dépenser
un euro** et **sans dépendre d'un compte cloud**. Le code doit néanmoins rester
portable vers AWS.

Objectifs :

- sources publiques réelles et reproductibles ;
- couches `raw` / `bronze` / `silver` / `gold` avec contrats explicites ;
- qualité mesurée et quarantaine exploitable ;
- pipeline exécutable à la main, en CI et via Airflow ;
- un seul dépôt, une seule commande pour la démo.

Non-objectifs : streaming temps réel, scale au-delà de quelques dizaines de
millions de lignes en local, haute disponibilité, multi-tenant.

## 2. Vue logique

```mermaid
flowchart TB
    subgraph Ingestion
        CLI[CLI mobility]
        HTTP[Téléchargement HTTP<br/>retries + fichier .part]
        SAMPLE[Générateur déterministe<br/>hors ligne]
        MAN[Manifeste SHA256]
    end

    subgraph Stockage
        RAW[(raw/ immuable)]
        BR[(bronze/ Parquet)]
        GOLD[(gold/ Parquet)]
        DB[(DuckDB<br/>silver + gold + ops)]
    end

    subgraph Transformation
        SQL[DAG SQL Silver]
        DBT[dbt 11 modèles / 41 tests]
        QC[18 contrôles Python]
    end

    subgraph Restitution
        DASH[Dashboard HTML]
        EXP[Export partitionné]
        AIR[Airflow]
    end

    CLI --> HTTP --> RAW
    SAMPLE --> RAW
    RAW --> MAN
    RAW --> BR
    BR --> SQL --> DB
    SQL --> Q[(quarantaine)]
    DB --> DBT --> DB
    DB --> GOLD
    DB --> QC
    DB --> DASH
    GOLD --> EXP
    AIR --> CLI
```

## 3. Séquence d'un run

1. **Ingestion** : le CLI télécharge (ou génère) un fichier, calcule son SHA256,
   le copie dans `raw/` et écrit `_manifest.json`. Si le fichier et le manifeste
   existent avec le même checksum, l'étape est un `no-op`.
2. **Bronze** : DuckDB lit les fichiers `raw/`, applique un schéma canonique
   (`TRY_CAST`), écrit un Parquet ZSTD et rafraîchit les vues `bronze.*`.
3. **Silver** : les fichiers SQL de `sql/silver/` s'exécutent dans l'ordre :
   zones → météo journalière → vue de travail enrichie → `silver.trips` →
   `silver.quarantine_trips` → `ops.quality_summary`.
4. **Gold** : dbt construit les dimensions, la table de faits (incrémentale,
   `delete+insert` sur `trip_id`) et les agrégats, puis exécute ses tests.
5. **Qualité** : les 18 contrôles Python relisent les tables matérialisées,
   historisent leurs résultats et bloquent si un P1 échoue.
6. **Export / dashboard** : les tables Gold sont exportées en Parquet
   (faits partitionnés par année/mois) et le dashboard HTML est généré.

## 4. Stockage

```text
data/
├── sample/taxi_zone_lookup.csv       # versionné
├── downloads/                        # fichiers temporaires d'ingestion
├── lakehouse/
│   ├── raw/source=.../                # immuable + _manifest.json
│   ├── bronze/source=.../             # Parquet canonique
│   └── gold/                          # export Parquet
├── mobility.duckdb                   # silver, gold, ops
├── logs/
└── dashboards/mobility_dashboard.html
```

Les clés de stockage suivent le schéma Hive (`source=`, `dataset=`, `year=`,
`month=`), ce qui permet à Athena/Spark de découvrir les partitions sans table
externe complexe.

## 5. Idempotence et reprise

- clé de stockage déterministe ;
- checksum SHA256 comparé au manifeste précédent ;
- `content_sha256` pour les réponses contenant des champs volatils (météo) ;
- téléchargement via fichier `.part` puis `rename` atomique ;
- tables Silver/Gold reconstruites (`CREATE OR REPLACE`, `delete+insert`) ;
- `ops.pipeline_runs` conserve chaque tentative, succès ou échec ;
- les lignes invalides ne bloquent jamais le pipeline : elles sont quarantinées.

## 6. Modes de défaillance

| Panne | Effet | Comportement |
|---|---|---|
| Réseau indisponible | pas de nouvel ingestion | `sample`/`demo` restent possibles ; zones retombe sur le CSV local |
| Fichier TLC absent (404) | ingestion en erreur | message explicite, aucune donnée partielle publiée |
| Fichier corrompu | checksum différent | remplacement contrôlé, manifeste mis à jour |
| Données sales | quarantaine | poursuite du pipeline, taux visible et testé |
| Test dbt P1 en échec | `dbt build` échoue | Gold non publié, investigation via runbook |
| Verrou DuckDB | connexion refusée | fermer l'autre processus (dashboard/notebook) |
| Météo manquante | `weather_missing = true` | alerte si > 5 % des trajets |

## 7. Sécurité

- aucun secret versionné ; tout passe par `.env` (ignoré) ou l'environnement ;
- identifiants SeaweedFS de démonstration uniquement locaux ;
- IAM Terraform en moindre privilège (bucket limité, Glue limité) ;
- pas de données personnelles : les trajets TLC sont agrégés/anonymisés ;
- dashboards et exports ne contiennent aucune credential.

## 8. Performance

- DuckDB `preserve_insertion_order = false` pour les gros scans ;
- Parquet ZSTD, projection et filtres poussés par DuckDB ;
- faits partitionnés par année/mois à l'export ;
- dbt incrémental sur `fact_trips` ;
- index/partitions Athena à ajouter lors du passage cloud (`year`, `month`).

## 9. Évolution

Le point de bascule local → cloud est un changement de configuration
(`STORAGE_BACKEND=s3`, cible dbt `aws`), pas une réécriture. Le job PySpark est
fourni pour les volumes qui dépassent les capacités d'une seule machine. Voir
[`aws-mapping.md`](aws-mapping.md) et les ADR.
