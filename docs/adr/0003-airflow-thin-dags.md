# ADR 0003 — Airflow pour l'orchestration, DAGs sans logique métier

- **Statut** : accepté
- **Date** : 2026-12-10
- **Contexte** : le pipeline doit être planifié mensuellement, observable et
  portable sur MWAA, tout en restant exécutable à la main et en CI.

## Décision

Utiliser Airflow (Docker Compose en local) avec deux DAGs :

- `mobility_monthly` : ingestion réelle → Bronze → Silver → dbt → qualité →
  export → dashboard, planifié le 1er du mois ;
- `mobility_demo` : démo hors ligne manuelle.

Les DAGs n'implémentent aucune transformation : ils appellent le CLI
`python -m mobility` et `dbt`, déjà testés.

## Raisons

- orchestration standard, compétences transférables à MWAA ;
- séparation nette entre logique métier (CLI/SQL/dbt) et planification ;
- les tâches sont rejouables et idempotentes ;
- la CI peut exécuter les mêmes commandes sans Airflow.

## Conséquences

- stack Docker plus lourde (Postgres, webserver, scheduler) ;
- nécessité de gérer les permissions du volume de données ;
- en production, prévoir MWAA ou une alternative serverless ;
- les DAGs doivent rester minces pour éviter le test de logique dans Airflow.

## Alternatives écartées

- **cron** : pas d'UI, pas de reprise, pas d'historique ;
- **logique dans les DAGs** : difficile à tester et à réutiliser ;
- **Step Functions** : pertinent mais moins proche de l'écosystème data et du
  dossier de conception.
