# Cloud Lakehouse — Mobilité urbaine

**Pipeline de données académique, 100 % local et gratuit, conçu pour être porté sur AWS sans réécriture.**

NYC TLC + Open-Meteo → `raw` → `Bronze` → `Silver` (DuckDB) → `Gold` (dbt) → qualité → dashboard Plotly → export Parquet partitionné.

[![CI](https://github.com/ezzaamizilla/Cloud-Lakehouse-Mobilit-urbaine/actions/workflows/ci.yml/badge.svg)](https://github.com/ezzaamizilla/Cloud-Lakehouse-Mobilit-urbaine/actions/workflows/ci.yml)
[![Version](https://img.shields.io/badge/version-1.0.0-0b4f6c)](CHANGELOG.md)
[![Licence](https://img.shields.io/badge/licence-MIT-0f766e)](LICENSE)
[![Python](https://img.shields.io/badge/Python-3.11-3776AB?logo=python&logoColor=white)](pyproject.toml)
[![DuckDB](https://img.shields.io/badge/DuckDB-1.5-FFF000?logo=duckdb&logoColor=black)](https://duckdb.org)
[![dbt](https://img.shields.io/badge/dbt-1.12-FF694B?logo=dbt&logoColor=white)](https://www.getdbt.com)
[![Ruff](https://img.shields.io/badge/lint-Ruff-261230?logo=ruff&logoColor=white)](https://docs.astral.sh/ruff/)
[![Coût local](https://img.shields.io/badge/co%C3%BBt%20local-0%20%24-0f766e)](#pourquoi-0-)

<p align="center">
  <img src="docs/assets/dashboard-preview.png" alt="Aperçu du dashboard mobilité urbaine" width="100%">
  <br>
  <sub>Dashboard autonome généré sur les données TLC de janvier 2024 — capture réelle.</sub>
</p>

[Documentation](docs/) · [Démarrage rapide](#démarrage-rapide) · [Contribuer](CONTRIBUTING.md) · [Changelog](CHANGELOG.md)

---

## Résultats vérifiés

### Données réelles — NYC TLC yellow, janvier 2024

| Indicateur | Valeur | Commentaire |
|---|---:|---|
| Lignes ingérées | **2 964 624** | fichier TLC officiel (~50 Mo) |
| Trajets valides | **2 926 170** | après déduplication et nettoyage |
| Lignes en quarantaine | **38 454** (1,30 %) | dont 37 442 prix négatifs |
| Zones du référentiel | **265 + Unknown** | jointure TLC |
| Jours de météo | **31** | Open-Meteo horaire (744 h) |
| Tests dbt | **52 / 52** | 11 modèles, 41 tests |
| Contrôles qualité Python | **18 / 18** | `--strict` sans échec |
| Tables Gold exportées | **7** | faits partitionnés année/mois |
| Dates dans `dim_date` | **33** | 31 jours + 2 dates adjacentes tolérées |
| Durée du pipeline | **≈ 1 min 30** | hors téléchargement réseau |

Reproductible avec :

```powershell
python -m mobility ingest zones
python -m mobility ingest tlc --year 2024 --month 1
python -m mobility ingest weather --year 2024 --month 1
python -m mobility pipeline
```

### Échantillon hors ligne — 2 000 trajets / 10 jours

| Indicateur | Valeur | Commentaire |
|---|---:|---|
| Trajets valides | **1 976** | après déduplication et nettoyage |
| Lignes en quarantaine | **24** (1,20 %) | motifs conservés et auditables |
| Zones couvertes | **252 / 265** | jointure référentiel TLC |
| Jours de météo | **10** | Open-Meteo horaire agrégé |
| Tests dbt | **52 / 52** | 11 modèles, 41 tests |
| Contrôles qualité Python | **18 / 18** | P1 bloquants, P2/P3 en alerte |
| Tables Gold exportées | **7** | 4 922 lignes, faits partitionnés |
| Durée du pipeline | **≈ 25 s** | hors téléchargement réseau |

Reproductible avec :

```powershell
python -m mobility demo --rows 2000 --days 10 --force
```

---

## Sommaire

- [Résultats vérifiés](#résultats-vérifiés)
- [Pourquoi ce projet](#pourquoi-ce-projet)
- [Architecture](#architecture)
- [Choix techniques](#choix-techniques)
- [Démarrage rapide](#démarrage-rapide)
- [Commandes](#commandes)
- [Les couches de données](#les-couches-de-données)
- [Qualité et observabilité](#qualité-et-observabilité)
- [Dashboard](#dashboard)
- [Orchestration Docker](#orchestration-docker)
- [Portabilité AWS](#portabilité-aws)
- [CI/CD](#cicd)
- [Tests](#tests)
- [Structure du projet](#structure-du-projet)
- [Limites et pistes](#limites-et-pistes)
- [Documentation](#documentation)
- [Contribuer](#contribuer)
- [Citation](#citation)
- [Licence](#licence)

---

## Pourquoi ce projet

Un projet académique doit démontrer une chaîne data complète sans dépendre d'un crédit cloud.
Ce lakehouse applique les principes d'une architecture médaillon sur des données
réelles de mobilité new-yorkaise, avec un moteur embarqué (DuckDB) qui remplace
Athena/Spark en local, tout en gardant des contrats de données, des tests, une
orchestration et une infrastructure as code prêtes pour AWS.

**Objectifs tenus :**

- aucun compte cloud, aucune carte bancaire, **0 $** ;
- pipeline reproductible hors ligne (échantillon déterministe) ;
- sources publiques réellement ingérées (TLC, Open-Meteo, référentiel zones) ;
- qualité mesurée, quarantaine exploitable, runs historisés ;
- dashboard autonome, lisible sans serveur ;
- portage cloud documenté et outillé (Terraform, PySpark, dbt Athena).

---

## Architecture

```mermaid
flowchart LR
    subgraph Sources
        T[NYC TLC<br/>yellow / green Parquet]
        W[Open-Meteo<br/>JSON horaire]
        Z[Taxi Zone Lookup<br/>CSV 265 zones]
    end

    subgraph Raw["raw/ (immuable)"]
        R[(Parquet / JSON / CSV<br/>+ _manifest.json SHA256)]
    end

    subgraph Bronze
        B[(Parquet typé<br/>schéma canonique)]
    end

    subgraph Silver["Silver (DuckDB)"]
        S[(trajets nettoyés<br/>enrichis zones + météo)]
        Q[(quarantaine<br/>+ motif)]
    end

    subgraph Gold["Gold (dbt)"]
        F[fact_trips]
        D[dim_zone / dim_date / dim_weather]
        A[agg_demand / congestion / co2]
    end

    T --> R
    W --> R
    Z --> R
    R --> B
    B --> S
    B --> Q
    S --> F
    S --> D
    F --> A
    F --> DASH[Dashboard Plotly]
    A --> DASH
    F --> EXP[Export Parquet partitionné]
    A --> EXP
    S --> OPS[(ops.pipeline_runs<br/>ops.quality_summary)]
```

Le même code d'ingestion écrit en local (`./data/lakehouse`) ou sur S3/SeaweedFS
(`STORAGE_BACKEND=s3`) : les traitements DuckDB reçoivent des URI, pas des chemins
codés en dur.

---

## Choix techniques

| Besoin | Choix local | Équivalent cloud | Pourquoi |
|---|---|---|---|
| Moteur SQL | **DuckDB** | Athena | in-process, 0 serveur, lit/écrit Parquet/S3 |
| Transformation | **dbt-duckdb** | dbt-athena | mêmes modèles, tests et documentation |
| Stockage | système de fichiers | **S3** | URI et manifestes identiques |
| Traitement distribué | PySpark local (option) | **EMR Serverless** | job `bronze_to_silver.py` fourni |
| Orchestration | Airflow Docker | MWAA | DAGs sans logique métier |
| Dashboard | Plotly HTML autonome | QuickSight / Superset | fonctionne hors ligne |
| Infra | Docker Compose | **Terraform** (S3, Glue, Athena, EMR) | reproductible, garde-fous de coût |
| CI/CD | GitHub Actions | idem | lint, tests, pipeline complet, Terraform validate |

**Pourquoi 0 $ ?** Toutes les briques locales sont open source et s'exécutent sur
le poste. Aucun service facturé n'est appelé : les données publiques sont
téléchargées à la demande, l'échantillon de démonstration est généré localement.

---

## Démarrage rapide

### Windows (PowerShell)

```powershell
cd 05_projets/cloud-lakehouse-mobility

python -m venv .venv
.\.venv\Scripts\Activate.ps1

pip install -r requirements-dev.txt
pip install -e . --no-deps

# Démo hors ligne : échantillon + pipeline complet + dashboard
python -m mobility demo --rows 2000 --days 10 --force
```

> Si PowerShell bloque l'activation : `Set-ExecutionPolicy -Scope Process Bypass`.

### Linux / macOS

```bash
cd 05_projets/cloud-lakehouse-mobility
make install
make demo
```

### Résultat

| Fichier | Contenu |
|---|---|
| `data/mobility.duckdb` | base DuckDB (Silver, Gold, ops, quarantaine) |
| `data/lakehouse/raw/` | sources immuables + manifestes SHA256 |
| `data/lakehouse/bronze/` | Parquet typé |
| `data/lakehouse/gold/` | export Parquet (faits partitionnés année/mois) |
| `dashboards/mobility_dashboard.html` | dashboard autonome (5 Mo, hors ligne) |

### Ingestion réelle

```powershell
python -m mobility ingest zones
python -m mobility ingest tlc --year 2024 --month 1
python -m mobility ingest weather --year 2024 --month 1
python -m mobility pipeline
```

Le fichier TLC mensuel fait environ 50 Mo (3 millions de trajets) ; le pipeline
DuckDB le traite en quelques secondes à quelques dizaines de secondes selon la
machine.

---

## Commandes

| Commande | Rôle |
|---|---|
| `python -m mobility demo --rows 2000 --days 10 --force` | démo hors ligne complète |
| `python -m mobility sample --rows 120000 --days 30` | génère un échantillon déterministe |
| `python -m mobility ingest zones` | référentiel TLC des zones |
| `python -m mobility ingest tlc --year 2024 --month 1 [--dataset green]` | un mois TLC |
| `python -m mobility ingest weather --year 2024 --month 1` | météo horaire Open-Meteo |
| `python -m mobility bronze` | normalise `raw/` vers `bronze/*.parquet` |
| `python -m mobility silver` | nettoie, déduplique, enrichit, quarantine |
| `python -m mobility pipeline [--skip-dbt] [--lax]` | pipeline sans régénérer l'échantillon |
| `python -m mobility quality [--strict]` | contrôles P1/P2/P3 |
| `python -m mobility dashboard [--open]` | dashboard HTML |
| `python -m mobility export` | export Gold en Parquet partitionné |
| `python -m mobility status` | comptage des lignes par couche |

Toutes les commandes sont idempotentes : un fichier déjà ingéré avec le même
SHA256 n'est pas republié, et les tables sont reconstruites avec `CREATE OR REPLACE`.

---

## Les couches de données

### Raw — sources immuables

Chaque fichier est publié sous une clé déterministe
(`raw/source=tlc/dataset=yellow/year=2024/month=01/...`) avec un manifeste JSON
contenant SHA256, taille, lignes, URL et date d'ingestion.

### Bronze — schéma canonique

Aucune règle métier. Les colonnes TLC (`VendorID`, `tpep_pickup_datetime`, …)
sont renommées et typées vers un schéma stable (`vendor_id`, `pickup_datetime`,
`pu_location_id`, …). Les JSON météo sont dépliés en table horaire.

### Silver — confiance

- référentiel zones nettoyé, zone `0 = Unknown` ajoutée ;
- météo journalière agrégée (`temp_avg_c`, pluie, neige, vent, condition) ;
- déduplication par `trip_id` (hash déterministe `UBIGINT`) ;
- calcul durée, distance km, vitesse, heure, week-end, CO₂ ;
- jointure zones et météo ;
- lignes invalides déplacées vers `silver.quarantine_trips` avec un motif :
  `pickup_null`, `dropoff_null`, `non_positive_duration`, `duration_over_24h`,
  `negative_distance`, `negative_fare`, `negative_amount`,
  `invalid_passenger_count`, `date_out_of_range` (hors du mois source ± 7 jours).

### Gold — modèle décisionnel

| Table | Grain | Usage |
|---|---|---|
| `fact_trips` | un trajet | métriques distance, durée, prix, CO₂ |
| `dim_zone` | une zone | borough, service zone |
| `dim_date` | un jour | année, mois, semaine, saison |
| `dim_weather` | un jour | météo |
| `agg_demand_hourly` | date × heure × zone | heatmap de demande |
| `agg_congestion` | date × heure × borough | vitesse moyenne |
| `agg_co2` | date × borough | émissions estimées |

Le contrat détaillé (colonnes, types, clés, tests) est dans
[`docs/data-contracts.md`](docs/data-contracts.md).

---

## Qualité et observabilité

Trois niveaux complémentaires :

1. **dbt (41 tests)** : `unique`, `not_null`, `relationships`, `accepted_values`
   et 5 tests SQL métier (fares positives, durée bornée, cohérence des agrégats,
   couverture météo, unicité du grain).
2. **Contrôles Python (18 checks)** : clés, bornes, zones, schéma attendu,
   fraîcheur (< 26 h), taux de quarantaine (< 2 %), couverture météo (> 95 %),
   CO₂ non négatif. Les échecs P1 bloquent avec `--strict`.
3. **Observabilité** : chaque run Bronze/Silver est historisé dans
   `ops.pipeline_runs` ; chaque contrôle dans `ops.quality_checks` ; le résumé
   courant dans `ops.quality_summary`.

Résultat sur l'échantillon : `PASS=52`, `18 OK`, quarantaine `1,20 %`.
Sur les données réelles de janvier 2024 : `PASS=52`, `18 OK`, quarantaine
`1,30 %`, `dim_date` limitée à 33 dates.

---

## Dashboard

`python -m mobility dashboard` produit un fichier HTML autonome (Plotly embarqué) :

- KPI : trajets, zones, CO₂, durée moyenne, quarantaine, couverture météo ;
- demande journalière et heatmap top 10 zones × heure ;
- congestion par heure et borough (vitesse médiane, robuste aux valeurs extrêmes) ;
- impact météo sur la durée ;
- empreinte carbone par borough ;
- motifs de quarantaine ;
- tableaux qualité et observabilité.

Aucun serveur, aucune connexion réseau : le fichier peut être partagé tel quel ou
présenté lors d'une démonstration. [Voir la capture complète](docs/assets/dashboard.png)
(qualité et observabilité incluses).

---

## Orchestration Docker

```powershell
docker compose up -d --build
```

| Service | URL | Identifiants |
|---|---|---|
| Airflow | http://localhost:8090 | `admin` / `admin` |
| Dashboard (nginx) | http://localhost:8088 | — |
| SeaweedFS (console) | http://localhost:9001 | — |

- `mobility_monthly` : ingestion TLC + météo + zones → Bronze → Silver → dbt →
  qualité stricte → export → dashboard, planifié le 1er du mois.
- `mobility_demo` : pipeline hors ligne sur 5 000 trajets, déclenchement manuel.

Les DAGs sont créés en pause ; les activer dans l'interface Airflow. Les données
sont stockées dans le volume `mobility-data` (isolé du `data/` local).
Pour utiliser SeaweedFS comme stockage S3 : `STORAGE_BACKEND=s3 docker compose up -d`.
Le port Airflow est `8090` car `8080` est souvent occupé par un autre service.

> MinIO n'est plus publié sur Docker Hub depuis 2025 ; SeaweedFS fournit la même
> API S3 avec un volume persistant, sans compte ni licence payante.

---

## Portabilité AWS

Le projet ne déploie rien par défaut (coût). Tout est préparé :

- `STORAGE_BACKEND=s3` + `S3_ENDPOINT` : SeaweedFS local ou S3 réel, même code ;
- `dbt/profiles.yml` cible `aws` (Athena) en plus de `local` (DuckDB) ;
- `src/mobility/spark/bronze_to_silver.py` : job PySpark pour EMR Serverless ;
- `infra/terraform` : S3 versionné/chiffré, Glue, Athena avec quota de scan,
  EMR Serverless et IAM, environnements `dev` et `prod` ;
- `docs/aws-mapping.md` : correspondance service par service et ordre de migration.

```bash
cd infra/terraform/envs/dev
cp terraform.tfvars.example terraform.tfvars
terraform init
terraform plan
```

La CI valide le format et la syntaxe Terraform ; aucun `apply` automatique.

---

## CI/CD

`.github/workflows/ci.yml` exécute à chaque push/PR :

1. `ruff check .` ;
2. `pytest` (stockage, checksums, pipeline sample → silver → qualité, export) ;
3. `python -m mobility demo` (dbt build + qualité + dashboard) ;
4. publication du dashboard en artefact ;
5. `terraform fmt -check` + `terraform validate` (dev/prod) ;
6. build de l'image Docker du pipeline.

Dependabot surveille pip, GitHub Actions, Docker et Terraform.

---

## Tests

```powershell
python -m pytest              # 13 tests rapides
ruff check .                  # lint
$env:RUN_SPARK_TESTS="1"; python -m pytest -m spark   # test Spark optionnel
```

Les tests n'écrivent jamais dans `data/` : ils utilisent un répertoire temporaire
et une base DuckDB isolée.

---

## Structure du projet

```text
cloud-lakehouse-mobility/
├── src/mobility/
│   ├── cli.py                 # point d'entrée python -m mobility
│   ├── config.py              # settings .env
│   ├── storage.py             # local / S3-SeaweedFS
│   ├── bronze.py              # raw -> Parquet canonique
│   ├── silver.py              # DAG SQL Silver
│   ├── quality.py             # 18 contrôles P1/P2/P3
│   ├── dashboard.py           # dashboard Plotly autonome
│   ├── export.py              # Gold -> Parquet partitionné
│   ├── ingest/                # TLC, météo, zones, échantillon
│   └── spark/                 # job PySpark EMR Serverless
├── sql/silver/                # DAG SQL lisible et versionné
├── dbt/                       # 11 modèles, 41 tests, sources, macros
├── tests/                     # pytest (isolation tmp_path)
├── dags/                      # Airflow (mensuel + démo)
├── docker/                    # images Airflow et nginx
├── infra/terraform/           # modules + environnements dev/prod
├── docs/                      # architecture, contrats, runbook, ADR, dossier, captures
├── data/sample/               # référentiel zones (seul fichier versionné)
├── dashboards/                # dashboard généré (non versionné)
├── docker-compose.yml
├── Dockerfile
├── Makefile
└── pyproject.toml
```

---

## Limites et pistes

- **Données** : un mois TLC à la fois, pas de streaming ; l'échantillon est
  synthétique (mais déterministe et volontairement bruité).
- **CO₂** : estimation `distance × 0,192 kg/km`, paramétrable via
  `CO2_KG_PER_KM` ; ne remplace pas un modèle d'émissions réel.
- **DuckDB** : excellent jusqu'à quelques dizaines de millions de lignes sur un
  poste ; au-delà, basculer sur Athena/EMR (prévu).
- **Dashboard** : statique par choix (0 $, hors ligne) ; Superset/QuickSight
  peuvent consommer les mêmes tables Gold.
- **Terraform** : validé en CI, non appliqué (éviter toute facturation).
- **Pistes** : Great Expectations, catalogue de données, streaming Kafka,
  Superset, alerting Airflow, partitionnement temporel incrémental.

---

## Documentation

| Document | Contenu |
|---|---|
| [`docs/design.html`](docs/design.html) | dossier de conception complet (27 sections) |
| [`docs/architecture.md`](docs/architecture.md) | architecture, flux, décisions |
| [`docs/data-contracts.md`](docs/data-contracts.md) | schémas, clés, règles, tests |
| [`docs/runbook.md`](docs/runbook.md) | exploitation et incidents |
| [`docs/aws-mapping.md`](docs/aws-mapping.md) | migration locale → AWS |
| [`docs/adr/`](docs/adr/) | décisions d'architecture (DuckDB, médaillon, Airflow) |
| [`infra/terraform/README.md`](infra/terraform/README.md) | déploiement AWS |
| [`CONTRIBUTING.md`](CONTRIBUTING.md) | environnement, tests, conventions |
| [`SECURITY.md`](SECURITY.md) | signalement des vulnérabilités |
| [`CHANGELOG.md`](CHANGELOG.md) | historique des versions |
| [`CITATION.cff`](CITATION.cff) | métadonnées de citation |

---

## Contribuer

Les contributions sont bienvenues. Lisez d'abord [CONTRIBUTING.md](CONTRIBUTING.md)
et le [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md). Pour une faille de sécurité,
suivez [SECURITY.md](SECURITY.md) et n'ouvrez pas d'issue publique.

## Citation

```bibtex
@software{ezzaami_mobility_lakehouse_2026,
  author  = {Ezzaami, Zakaria},
  title   = {Cloud Lakehouse — Mobilité urbaine},
  year    = {2026},
  version = {1.0.0},
  license = {MIT},
  url     = {https://github.com/ezzaamizilla/Cloud-Lakehouse-Mobilit-urbaine}
}
```

Les métadonnées sont également disponibles dans [`CITATION.cff`](CITATION.cff).

## Licence

MIT — voir [`LICENSE`](LICENSE).

---

**Auteur** : Zakaria Ezzaami · INPT · Projet académique 2027  
**Version** : 1.0.0 · **Dernière mise à jour** : 14/12/2026
