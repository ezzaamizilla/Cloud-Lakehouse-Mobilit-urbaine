# Contribuer au projet

Ce dépôt contient un projet académique de data engineering : un lakehouse local
reproductible sur les données publiques NYC TLC et Open-Meteo. Les contributions
sont bienvenues dans le respect du périmètre et du niveau de qualité du projet.

## Code de conduite

Toute participation est soumise au [Code de conduite](CODE_OF_CONDUCT.md).
Signalez les comportements inacceptables au mainteneur via son profil GitHub.

## Signaler un problème

1. Vérifiez qu'une issue équivalente n'existe pas déjà.
2. Utilisez le modèle « Signaler un bug » et joignez les informations demandées.
3. Pour une faille de sécurité, suivez [SECURITY.md](SECURITY.md) et n'ouvrez
   pas d'issue publique.

## Proposer une évolution

Ouvrez une issue « Proposer une évolution » avant de coder. Décrivez le besoin,
le comportement attendu et l'impact sur le pipeline ou la documentation.

## Environnement de développement

Prérequis : Python 3.11 et Git. Docker et Java 17 sont optionnels.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
pip install -e . --no-deps
```

Sous Linux ou macOS :

```bash
make install
```

## Vérifications avant une pull request

```powershell
ruff check .
pytest
python -m mobility demo --rows 2000 --days 10 --force
```

Le test Spark est optionnel :

```powershell
$env:RUN_SPARK_TESTS="1"; pytest -m spark
```

La CI exécute également `terraform fmt -check`, `terraform validate` et la
construction de l'image Docker du pipeline.

## Conventions

- Code Python compatible 3.11, conforme à Ruff (`line-length = 100`).
- Tests dans `tests/`, isolés via `tmp_path` : aucun test n'écrit dans `data/`.
- Messages de commit explicites, au présent (`ajoute`, `corrige`, `documente`).
- Toute évolution du schéma ou des contrats met à jour `docs/data-contracts.md`.
- Aucun jeu de données volumineux, aucun secret, aucun fichier `.env` dans Git.
- Les modèles dbt restent documentés et testés (`dbt build`).

## Pull requests

Une pull request doit :

1. décrire le problème et la solution ;
2. passer `ruff`, `pytest` et la démo hors ligne ;
3. mettre à jour la documentation concernée ;
4. rester limitée à un sujet cohérent.

Le mainteneur relit et fusionne après validation de la CI.
