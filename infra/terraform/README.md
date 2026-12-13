# Infrastructure Terraform — AWS

Module `lakehouse` + environnements `dev` et `prod`. **Rien n'est appliqué par
la CI** : seuls `fmt` et `validate` sont exécutés. Un `apply` crée des ressources
facturables.

## Contenu

- bucket S3 versionné, chiffré (SSE-S3), accès public bloqué, cycle de vie ;
- base Glue Data Catalog ;
- workgroup Athena avec résultats S3 et quota de scan par requête ;
- rôle IAM + application EMR Serverless pour le job PySpark.

## Commandes

```bash
cd infra/terraform/envs/dev
cp terraform.tfvars.example terraform.tfvars
terraform init
terraform fmt -recursive
terraform validate
terraform plan
# terraform apply   # uniquement avec un budget/alerte configuré
```

Pour un state distant :

```bash
cp backend.tf.example backend.tf
# éditer bucket/table DynamoDB, puis :
terraform init -migrate-state
```

## Sorties utiles

```bash
terraform output bucket_name
terraform output glue_database
terraform output athena_workgroup
terraform output emr_serverless_application_id
```

## Nettoyage

```bash
cd infra/terraform/envs/dev
terraform destroy
```

Le bucket dev est en `force_destroy = true` pour permettre le nettoyage complet.
En prod, `force_destroy = false` protège les données.

## Coûts

Le module ne crée aucun cluster permanent : EMR Serverless s'arrête après 15 min
d'inactivité, Athena est facturé au scan, S3 au stockage. Configurer AWS Budgets
avant tout `apply` et supprimer l'environnement dev après la démonstration.
