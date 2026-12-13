resource "aws_ecs_cluster" "this" {
  name = var.name
}

resource "aws_cloudwatch_log_group" "harness" {
  name              = "/ecs/${var.name}"
  retention_in_days = var.log_retention_days
}

locals {
  environment = {
    MODEL_SERVER        = "bedrock"
    BEDROCK_MODEL       = var.bedrock_model
    BEDROCK_JUDGE_MODEL = var.bedrock_judge_model
    AWS_REGION          = var.region
    EXPERIMENT          = var.experiment
    TASKS               = var.tasks
    RUNS                = tostring(var.runs)
    RESULTS_S3_URI      = local.results_s3_uri
  }
}

resource "aws_ecs_task_definition" "harness" {
  family                   = var.name
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = var.cpu
  memory                   = var.memory
  execution_role_arn       = aws_iam_role.execution.arn
  task_role_arn            = aws_iam_role.task.arn

  runtime_platform {
    operating_system_family = "LINUX"
    cpu_architecture        = "X86_64" # scripts/build_image.sh builds linux/amd64
  }

  container_definitions = jsonencode([{
    name        = "harness"
    image       = "${aws_ecr_repository.harness.repository_url}:${var.image_tag}"
    essential   = true
    stopTimeout = 120 # Fargate's maximum: time for a stopped pipeline to upload its results
    environment = [for key in sort(keys(local.environment)) : { name = key, value = local.environment[key] }]
    logConfiguration = {
      logDriver = "awslogs"
      options = {
        awslogs-group         = aws_cloudwatch_log_group.harness.name
        awslogs-region        = var.region
        awslogs-stream-prefix = "harness"
      }
    }
  }])

  lifecycle {
    precondition {
      condition     = var.bedrock_model != var.bedrock_judge_model
      error_message = "bedrock_judge_model must differ from bedrock_model: a model judging itself is biased."
    }
  }
}
