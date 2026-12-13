terraform {
  required_version = ">= 1.7"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.60"
    }
  }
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
    Environment = "prod"
    ManagedBy   = "terraform"
  }
}

module "lakehouse" {
  source = "../../modules/lakehouse"

  project             = "mobility-lakehouse"
  environment         = "prod"
  aws_region          = var.aws_region
  athena_bytes_cutoff = var.athena_bytes_cutoff
  emr_max_cpu         = "32 vCPU"
  emr_max_memory      = "128 GB"
  tags                = local.tags
}
