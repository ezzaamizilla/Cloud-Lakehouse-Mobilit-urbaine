output "bucket_name" {
  description = "Bucket S3 du lakehouse."
  value       = aws_s3_bucket.lakehouse.bucket
}

output "bucket_arn" {
  description = "ARN du bucket S3."
  value       = aws_s3_bucket.lakehouse.arn
}

output "glue_database" {
  description = "Base Glue à utiliser dans dbt/Athena."
  value       = aws_glue_catalog_database.lakehouse.name
}

output "athena_workgroup" {
  description = "Workgroup Athena avec garde-fou de scan."
  value       = aws_athena_workgroup.lakehouse.name
}

output "emr_serverless_application_id" {
  description = "Identifiant de l'application EMR Serverless pour spark-submit."
  value       = aws_emrserverless_application.spark.id
}

output "emr_serverless_role_arn" {
  description = "Rôle d'exécution EMR Serverless."
  value       = aws_iam_role.emr_serverless.arn
}

output "athena_results_location" {
  description = "Préfixe S3 des résultats Athena."
  value       = "s3://${aws_s3_bucket.lakehouse.bucket}/athena-results/"
}
