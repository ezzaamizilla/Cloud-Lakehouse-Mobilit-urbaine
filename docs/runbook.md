# Runbook d'exploitation

Ce runbook couvre l'exploitation locale et la préparation d'un run cloud.
Toutes les commandes se lancent depuis `05_projets/cloud-lakehouse-mobility`.

## 1. Vérifications de santé

```powershell
python -m mobility status
python -m mobility quality
python -m mobility dashboard
```

- `status` : comptage Bronze/Silver/Gold et résumé qualité ;
- `quality` : dernier état des 18 contrôles ;
- `dashboard` : régénère la vue ops (runs + qualité).

Journaux : console (format homogène) et `data/logs/` si redirigés. Les runs sont
dans `ops.pipeline_runs`, les contrôles dans `ops.quality_checks`.

## 2. Procédure mensuelle

1. Vérifier que le mois TLC est publié :
   `ingest tlc --year AAAA --month MM`.
2. Ingérer la météo du même mois.
3. Lancer `pipeline` (ou laisser le DAG `mobility_monthly` le faire).
4. Contrôler `quality --strict` : aucun P1 en échec.
5. Vérifier le dashboard et le taux de quarantaine.
6. Archiver le manifeste et l'export Parquet si nécessaire.

## 3. Incidents

### 3.1 Téléchargement TLC en 404

**Symptôme** : `Ressource introuvable (404)`.
**Cause** : mois pas encore publié, URL changée ou année < 2019.
**Action** : choisir le mois précédent, vérifier l'URL dans `.env`, relancer.
Aucune donnée partielle n'est publiée (fichier `.part` supprimé).

### 3.2 Open-Meteo indisponible

**Symptôme** : `API inaccessible après 3 tentatives`.
**Action** : relancer plus tard ; les données déjà ingérées restent exploitables.
En attendant, `weather_missing` passe à vrai et l'alerte de couverture se
déclenche au-delà de 5 %.

### 3.3 Référentiel zones absent

**Symptôme** : `Téléchargement des zones impossible`.
**Action** : le CLI bascule automatiquement sur
`data/sample/taxi_zone_lookup.csv` (265 zones). Vérifier que ce fichier est
présent, sinon le restaurer depuis le dépôt.

### 3.4 Verrou DuckDB

**Symptôme** : `Could not set lock on file ...`.
**Cause** : un autre processus (notebook, dashboard, dbt) tient la base.
**Action** : fermer l'autre processus. Ne supprimer `mobility.duckdb.wal` que
si aucun processus n'utilise la base.

### 3.5 Test dbt en échec

**Symptôme** : `dbt build` retourne `ERROR` sur un test.
**Action** :
1. lire le test et la table concernée ;
2. inspecter les lignes fautives (`select * from ... where ...`) ;
3. corriger la règle ou la donnée source ;
4. relancer `dbt build`, puis `quality --strict`.
Ne jamais désactiver un test P1 sans décision documentée (ADR).

### 3.6 Taux de quarantaine > 2 %

**Symptôme** : contrôle `quarantine_rate_under_2pct` en P2.
**Diagnostic** :

```sql
SELECT reject_reason, count(*) AS rows
FROM silver.quarantine_trips
GROUP BY 1 ORDER BY rows DESC;
```

**Actions** : vérifier la source du mois, les valeurs extrêmes, les règles de
nettoyage. Un taux élevé peut être légitime (fichier atypique) : documenter.

### 3.7 Couverture météo < 95 %

**Symptôme** : `weather_coverage` en P2.
**Cause** : mois météo manquant, décalage de fuseau ou dates hors plage.
**Action** : ingérer le mois manquant, vérifier `WEATHER_TIMEZONE`, relancer
Silver.

### 3.8 Dashboard vide ou incomplet

**Cause** : Gold absent ou `fact_trips` vide.
**Action** : `python -m mobility pipeline` (ou `dbt build` puis `dashboard`).

### 3.9 Airflow : tâche en échec

1. Ouvrir le log de la tâche dans l'UI.
2. Corriger la cause (réseau, donnée, code).
3. `Clear` la tâche dans Airflow (relance idempotente).
4. Vérifier `quality --strict` avant de relancer l'export/dashboard.

### 3.10 SeaweedFS / S3

- Console SeaweedFS : http://localhost:9001 (aucun identifiant requis en local).
- Vérifier le bucket `mobility-lakehouse` et les préfixes `raw/`, `bronze/`.
- En cas d'endpoint S3 injoignable : `STORAGE_BACKEND=local` pour revenir au
  mode fichier sans perdre le code.

## 4. Sauvegarde et restauration

- **Source de vérité** : `raw/` + manifestes. Le reste est reconstructible.
- Sauvegarde minimale : `data/lakehouse/raw/` (ou le bucket S3).
- Restauration : recopier `raw/`, puis `bronze` → `silver` → `dbt build`.
- La base DuckDB n'a pas besoin d'être sauvegardée : elle est dérivée.

## 5. Coûts et garde-fous

- Local : 0 $, aucune ressource cloud.
- AWS : workgroup Athena avec quota de scan (`athena_bytes_cutoff`), EMR
  Serverless avec arrêt automatique après 15 min, cycle de vie S3 (IA/Glacier).
- Toujours faire `terraform plan` avant `apply` et surveiller AWS Budgets.
- Ne pas laisser tourner Airflow/EMR sans nécessité.

## 6. Sécurité

- Ne jamais committer `.env`, `dbt/profiles.yml` avec credentials, ou un state
  Terraform.
- Rotation des clés SeaweedFS/S3 en production.
- Restreindre l'accès au dashboard (données internes) derrière un reverse proxy.
- Vérifier les permissions IAM avant tout `apply` en prod.
