# ADR 0001 — DuckDB comme moteur local principal (et non Spark)

- **Statut** : accepté
- **Date** : 2026-12-10
- **Contexte** : projet académique, poste unique, contrainte 0 $, volume cible d'un à
  quelques mois TLC (millions de lignes), besoin de démontrer un lakehouse et
  une migration cloud crédible.

## Décision

DuckDB est le moteur d'exécution local pour Bronze/Silver/Gold. Spark n'est pas
requis pour la démo ; un job PySpark équivalent est fourni pour le portage EMR
Serverless.

## Raisons

- zéro serveur, zéro cluster, installation pip, coût nul ;
- lecture/écriture Parquet et S3 (httpfs) native ;
- SQL analytique rapide sur des millions de lignes sur un laptop ;
- dbt-duckdb permet de réutiliser les mêmes modèles que dbt-athena ;
- les fichiers restent la source de vérité, donc le passage à Spark/Athena ne
  remet pas en cause le modèle de données.

## Conséquences

- limite de montée en charge sur une seule machine ;
- Spark reste nécessaire pour les très gros volumes ou un vrai parallélisme ;
- les types doivent rester compatibles Athena (`UBIGINT` → `bigint`,
  timestamps, etc.) ;
- la CI peut exécuter tout le pipeline sans Java ni cluster.

## Alternatives écartées

- **Spark local dès le départ** : lourd (Java, mémoire), lent en CI, sans
  bénéfice pour la démo.
- **SQLite** : pas adapté aux scans Parquet analytiques.
- **Postgres** : serveur à maintenir, moins bon sur les fichiers colonnaires.
