terraform {
  required_version = ">= 1.7"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.60"
    }
  }

  # Backend distant recommandé : copier backend.tf.example vers backend.tf.
}

provider "aws" {
  region = var.aws_region

  default_tags {
    tags = local.tags
  }
}

locals {
  tags = {
    Project     = "mobility-lakehouse"
    Environment = "dev"
    ManagedBy   = "terraform"
  }
}

module "lakehouse" {
  source = "../../modules/lakehouse"

  project             = "mobility-lakehouse"
  environment         = "dev"
  aws_region          = var.aws_region
  athena_bytes_cutoff = var.athena_bytes_cutoff
  emr_max_cpu         = "16 vCPU"
  emr_max_memory      = "64 GB"
  tags                = local.tags
}
