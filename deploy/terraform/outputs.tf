output "ecr_repository_url" {
  description = "Push the image here: scripts/build_image.sh <url>:latest, then docker push."
  value       = aws_ecr_repository.harness.repository_url
}

output "image" {
  description = "The image the task definition runs; scripts/push_image.sh pushes it."
  value       = "${aws_ecr_repository.harness.repository_url}:${var.image_tag}"
}

output "results_s3_uri" {
  description = "RESULTS_S3_URI; each task uploads to <this>/results-MM-DD-HH-MM/."
  value       = local.results_s3_uri
}

output "log_group" {
  value = aws_cloudwatch_log_group.harness.name
}

output "region" {
  value = var.region
}

output "cluster" {
  value = aws_ecs_cluster.this.name
}

output "run_task_command" {
  description = "Starts one pipeline run."
  value = join(" ", [
    "aws ecs run-task --region ${var.region}",
    "--cluster ${aws_ecs_cluster.this.name}",
    "--task-definition ${aws_ecs_task_definition.harness.family}",
    "--launch-type FARGATE",
    "--network-configuration 'awsvpcConfiguration={subnets=[${join(",", aws_subnet.private[*].id)}],securityGroups=[${aws_security_group.task.id}],assignPublicIp=DISABLED}'",
  ])
}
