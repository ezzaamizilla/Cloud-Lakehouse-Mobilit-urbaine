output "bucket_name" {
  value = module.lakehouse.bucket_name
}

output "glue_database" {
  value = module.lakehouse.glue_database
}

output "athena_workgroup" {
  value = module.lakehouse.athena_workgroup
}

output "emr_serverless_application_id" {
  value = module.lakehouse.emr_serverless_application_id
}

output "athena_results_location" {
  value = module.lakehouse.athena_results_location
}
