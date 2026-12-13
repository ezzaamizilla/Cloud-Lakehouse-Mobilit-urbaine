# ADR 0002 — Architecture médaillon avec quarantaine

- **Statut** : accepté
- **Date** : 2026-12-10
- **Contexte** : les données TLC contiennent des valeurs négatives, des durées
  aberrantes, des doublons et des zones inconnues. Un pipeline qui échoue à la
  première ligne sale est inexploitable ; un pipeline qui ignore tout produit
  des indicateurs faux.

## Décision

Adopter quatre couches (`raw`, `bronze`, `silver`, `gold`) et isoler les lignes
invalides dans `silver.quarantine_trips` avec un motif exploitable.

- `raw` : copie immuable + manifeste SHA256 ;
- `bronze` : schéma canonique, aucune règle métier ;
- `silver` : nettoyage, déduplication, enrichissement, quarantaine ;
- `gold` : modèle décisionnel (faits, dimensions, agrégats) testé par dbt.

## Raisons

- séparation claire entre fidélité à la source et règles métier ;
- reprise et audit possibles à chaque couche ;
- la quarantaine rend la qualité visible au lieu de la masquer ;
- les tests dbt portent sur le grain final, les contrôles Python sur les bornes
  et la fraîcheur ;
- migration cloud facilitée : chaque couche est un préfixe S3.

## Conséquences

- stockage supplémentaire (raw + bronze + silver + gold) ;
- nécessité de faire évoluer les règles avec des tests ;
- le taux de quarantaine devient un indicateur de production ;
- les dashboards ne lisent que Gold, jamais les données brutes.

## Alternatives écartées

- **Tout en une passe** : simple mais impossible à auditer et à reprendre.
- **Rejeter le pipeline en cas de ligne sale** : trop fragile sur des données
  publiques.
- **Corriger silencieusement** : risque de biais non traçable.
