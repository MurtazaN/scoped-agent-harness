variable "name" {
  description = "Prefix for every resource's name."
  type        = string
  default     = "scoped-agent-harness"
}

variable "region" {
  description = "The AWS region for everything; both Bedrock models must be enabled in it. Becomes the task's AWS_REGION."
  type        = string
  default     = "us-east-1"
}

variable "vpc_cidr" {
  description = "The VPC's address range; each private subnet gets a /24 of it."
  type        = string
  default     = "10.42.0.0/16"
}

variable "az_count" {
  description = "How many availability zones get a private subnet and an endpoint interface (each interface costs hourly)."
  type        = number
  default     = 2

  validation {
    condition     = var.az_count >= 1 && var.az_count <= 3
    error_message = "az_count must be 1, 2 or 3."
  }
}

# ----- what the task runs (the pipeline's environment variables) -----

variable "bedrock_model" {
  description = "BEDROCK_MODEL: the agent's Bedrock model ID or inference profile ID."
  type        = string
}

variable "bedrock_judge_model" {
  description = "BEDROCK_JUDGE_MODEL: the judge's Bedrock model ID; must differ from bedrock_model."
  type        = string
  default     = "openai.gpt-oss-120b-1:0"
}

variable "experiment" {
  description = "EXPERIMENT: the results folder name."
  type        = string
  default     = "pilot"

  validation {
    condition     = can(regex("^[A-Za-z0-9._]+$", var.experiment)) && trim(var.experiment, ".") != ""
    error_message = "experiment may hold only letters, digits, '.' and '_', and not only dots."
  }
}

variable "tasks" {
  description = "TASKS: pilot, all, or comma-separated task IDs."
  type        = string
  default     = "pilot"
}

variable "runs" {
  description = "RUNS: trials of each task and condition."
  type        = number
  default     = 1
}

variable "image_tag" {
  description = "The tag of the image in the ECR repository this creates."
  type        = string
  default     = "latest"
}

# ----- where the results go -----

variable "results_bucket" {
  description = "An existing S3 bucket for the results; leave empty to create one."
  type        = string
  default     = ""
}

variable "results_prefix" {
  description = "The folder in the bucket; each task uploads to <prefix>/results-MM-DD-HH-MM/."
  type        = string
  default     = "harness"
}

# ----- task size and logs -----

variable "cpu" {
  description = "Fargate CPU units; two JVMs and the runner share the task."
  type        = number
  default     = 2048
}

variable "memory" {
  description = "Fargate memory in MiB."
  type        = number
  default     = 4096
}

variable "log_retention_days" {
  description = "How long CloudWatch keeps the task's logs."
  type        = number
  default     = 30
}
