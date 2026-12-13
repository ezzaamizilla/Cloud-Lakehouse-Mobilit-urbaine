locals {
  name    = "${var.project}-${var.environment}"
  glue_db = replace("${var.project}_${var.environment}", "-", "_")
  common_tags = merge(
    {
      Project     = var.project
      Environment = var.environment
      ManagedBy   = "terraform"
      Purpose     = "cloud-lakehouse-mobility"
    },
    var.tags,
  )
}

# ---------------------------------------------------------------------------
# Data lake S3 : une seule zone, préfixes raw/bronze/silver/gold/athena-results
# ---------------------------------------------------------------------------
resource "aws_s3_bucket" "lakehouse" {
  bucket_prefix = "${local.name}-"
  force_destroy = var.environment == "dev"

  tags = merge(local.common_tags, { Name = "${local.name}-lakehouse" })
}

resource "aws_s3_bucket_versioning" "lakehouse" {
  bucket = aws_s3_bucket.lakehouse.id
  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "lakehouse" {
  bucket = aws_s3_bucket.lakehouse.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
    bucket_key_enabled = true
  }
}

resource "aws_s3_bucket_public_access_block" "lakehouse" {
  bucket                  = aws_s3_bucket.lakehouse.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_lifecycle_configuration" "lakehouse" {
  bucket = aws_s3_bucket.lakehouse.id

  rule {
    id     = "expire-athena-results"
    status = "Enabled"
    filter {
      prefix = "athena-results/"
    }
    expiration {
      days = 30
    }
    abort_incomplete_multipart_upload {
      days_after_initiation = 3
    }
  }

  rule {
    id     = "archive-raw"
    status = "Enabled"
    filter {
      prefix = "raw/"
    }
    transition {
      days          = 90
      storage_class = "STANDARD_IA"
    }
    transition {
      days          = 365
      storage_class = "GLACIER_IR"
    }
    noncurrent_version_expiration {
      noncurrent_days = 90
    }
  }
}

# ---------------------------------------------------------------------------
# Glue Data Catalog : base unique pour Bronze/Silver/Gold
# ---------------------------------------------------------------------------
resource "aws_glue_catalog_database" "lakehouse" {
  name        = local.glue_db
  description = "Catalogue du lakehouse mobilité (${var.environment})."
}

# ---------------------------------------------------------------------------
# Athena : workgroup dédié, résultats dans S3, quota de scan par requête
# ---------------------------------------------------------------------------
resource "aws_athena_workgroup" "lakehouse" {
  name          = local.name
  force_destroy = var.environment == "dev"

  configuration {
    enforce_workgroup_configuration    = true
    publish_cloudwatch_metrics_enabled = true
    bytes_scanned_cutoff_per_query     = var.athena_bytes_cutoff

    result_configuration {
      output_location = "s3://${aws_s3_bucket.lakehouse.bucket}/athena-results/"
      encryption_configuration {
        encryption_option = "SSE_S3"
      }
    }
  }

  tags = local.common_tags
}

# ---------------------------------------------------------------------------
# EMR Serverless : exécution du job PySpark Bronze -> Silver en cloud
# ---------------------------------------------------------------------------
data "aws_iam_policy_document" "emr_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["emr-serverless.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "emr_serverless" {
  name               = "${local.name}-emr-serverless"
  assume_role_policy = data.aws_iam_policy_document.emr_assume.json
  tags               = local.common_tags
}

data "aws_iam_policy_document" "emr_permissions" {
  statement {
    sid       = "LakehouseBucket"
    actions   = ["s3:GetBucketLocation", "s3:ListBucket", "s3:ListBucketMultipartUploads"]
    resources = [aws_s3_bucket.lakehouse.arn]
  }

  statement {
    sid = "LakehouseObjects"
    actions = [
      "s3:GetObject",
      "s3:PutObject",
      "s3:DeleteObject",
      "s3:AbortMultipartUpload",
    ]
    resources = ["${aws_s3_bucket.lakehouse.arn}/*"]
  }

  statement {
    sid = "GlueCatalog"
    actions = [
      "glue:GetDatabase",
      "glue:GetDatabases",
      "glue:CreateTable",
      "glue:UpdateTable",
      "glue:DeleteTable",
      "glue:GetTable",
      "glue:GetTables",
      "glue:GetPartition",
      "glue:GetPartitions",
      "glue:BatchCreatePartition",
      "glue:BatchGetPartition",
      "glue:BatchDeletePartition",
    ]
    resources = [
      "arn:aws:glue:${var.aws_region}:*:catalog",
      "arn:aws:glue:${var.aws_region}:*:database/${local.glue_db}",
      "arn:aws:glue:${var.aws_region}:*:table/${local.glue_db}/*",
    ]
  }

  statement {
    sid       = "CloudWatchLogs"
    actions   = ["logs:CreateLogGroup", "logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["arn:aws:logs:${var.aws_region}:*:log-group:/aws/emr-serverless/*"]
  }
}

resource "aws_iam_policy" "emr_serverless" {
  name   = "${local.name}-emr-serverless"
  policy = data.aws_iam_policy_document.emr_permissions.json
  tags   = local.common_tags
}

resource "aws_iam_role_policy_attachment" "emr_serverless" {
  role       = aws_iam_role.emr_serverless.name
  policy_arn = aws_iam_policy.emr_serverless.arn
}

resource "aws_emrserverless_application" "spark" {
  name          = "${local.name}-spark"
  release_label = "emr-7.2.0"
  type          = "SPARK"

  auto_start_configuration {
    enabled = true
  }

  auto_stop_configuration {
    enabled              = true
    idle_timeout_minutes = 15
  }

  maximum_capacity {
    cpu    = var.emr_max_cpu
    memory = var.emr_max_memory
  }

  tags = local.common_tags
}
