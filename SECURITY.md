# Politique de sécurité

## Versions prises en charge

| Version | Correctifs de sécurité |
|---|---|
| 1.0.x | oui |
| < 1.0 | non |

## Signaler une vulnérabilité

N'ouvrez pas d'issue publique. Utilisez l'onglet **Security** du dépôt :
**Report a vulnerability** (GitHub Security Advisories). Décrivez la
vulnérabilité, les étapes de reproduction et l'impact estimé.

Une réponse sera apportée dès que possible ; ce projet académique n'a pas
d'astreinte de production.

## Périmètre

Sont concernés :

- le code Python du pipeline et du CLI ;
- les modèles dbt et les scripts SQL ;
- les images Docker et les workflows GitHub Actions ;
- le dashboard HTML généré.

Ne sont pas concernés :

- les données publiques NYC TLC et Open-Meteo ;
- les identifiants AWS personnels ou les ressources cloud déployées par un tiers ;
- les dépendances tierces (à signaler directement au projet amont).

## Bonnes pratiques

- Ne jamais versionner `.env` : il est ignoré par Git.
- Utiliser des identifiants AWS à privilèges limités et un profil dédié.
- Exécuter `terraform destroy` après une démonstration cloud.
- Vérifier les dépendances via Dependabot et la CI.
- Le dashboard est un fichier statique : il n'émet aucune requête réseau.
