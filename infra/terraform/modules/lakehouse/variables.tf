variable "project" {
  description = "Nom du projet, utilisé comme préfixe des ressources."
  type        = string
  default     = "mobility-lakehouse"
}

variable "environment" {
  description = "Environnement (dev, prod)."
  type        = string

  validation {
    condition     = contains(["dev", "prod"], var.environment)
    error_message = "environment doit valoir dev ou prod."
  }
}

variable "aws_region" {
  description = "Région AWS."
  type        = string
  default     = "eu-west-3"
}

variable "athena_bytes_cutoff" {
  description = "Garde-fou Athena : quantité maximale de données scannée par requête (octets)."
  type        = number
  default     = 10737418240 # 10 Gio
}

variable "emr_max_cpu" {
  description = "Capacité CPU maximale de l'application EMR Serverless."
  type        = string
  default     = "16 vCPU"
}

variable "emr_max_memory" {
  description = "Capacité mémoire maximale de l'application EMR Serverless."
  type        = string
  default     = "64 GB"
}

variable "tags" {
  description = "Tags supplémentaires appliqués à toutes les ressources."
  type        = map(string)
  default     = {}
}
