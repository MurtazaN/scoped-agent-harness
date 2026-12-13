# The image repository and the results bucket.

resource "aws_ecr_repository" "harness" {
  name                 = var.name
  image_tag_mutability = "MUTABLE" # build_image.sh pushes :latest again for each build

  image_scanning_configuration {
    scan_on_push = true
  }
}

resource "aws_ecr_lifecycle_policy" "harness" {
  repository = aws_ecr_repository.harness.name
  policy = jsonencode({
    rules = [{
      rulePriority = 1
      description  = "Drop untagged images left behind when :latest moves"
      selection    = { tagStatus = "untagged", countType = "sinceImagePushed", countUnit = "days", countNumber = 7 }
      action       = { type = "expire" }
    }]
  })
}

resource "aws_s3_bucket" "results" {
  count         = var.results_bucket == "" ? 1 : 0
  bucket_prefix = "${substr(var.name, 0, 28)}-results-"
  # A bucket that still holds results is not deleted by terraform destroy; empty it first if you mean to.
  force_destroy = false
}

resource "aws_s3_bucket_public_access_block" "results" {
  count                   = length(aws_s3_bucket.results)
  bucket                  = aws_s3_bucket.results[0].id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

locals {
  results_bucket     = var.results_bucket != "" ? var.results_bucket : aws_s3_bucket.results[0].id
  results_bucket_arn = "arn:aws:s3:::${local.results_bucket}"
  results_key_prefix = trim(var.results_prefix, "/") == "" ? "" : "${trim(var.results_prefix, "/")}/"
  results_s3_uri     = "s3://${local.results_bucket}/${trim(var.results_prefix, "/")}"
}
